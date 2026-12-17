"""Compare live ASGI requests with the independently loaded, locked contract."""

from collections import Counter
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from openpyxl import load_workbook

from app import main

API = "/api/v1"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def nullable(value):
    """The locked 3.1 document retains OpenAPI 3.0 nullable markers."""
    if isinstance(value, list):
        return [nullable(element) for element in value]
    if isinstance(value, dict):
        mapped = {k: nullable(v) for k, v in value.items()}
        if mapped.get("nullable") is True:
            return {"anyOf": [mapped, {"type": "null"}]}
        return mapped
    return value


class RuntimeContract:
    def __init__(self, client):
        self.client = client
        path = Path(__file__).resolve().parents[2] / "docs/architecture/openapi.yaml"
        doc = yaml.safe_load(path.read_text())
        assert doc["info"]["version"] == "3.0.0"
        assert doc == main.contract
        self.components = nullable(doc["components"])
        self.ops = {
            op["operationId"]: (method.upper(), API + path, op)
            for path, methods in doc["paths"].items()
            for method, op in methods.items()
        }
        expected = Counter(
            (method, path, key) for key, (method, path, _) in self.ops.items()
        )
        actual = Counter(
            (method, route.path, route.operation_id)
            for route in main.app.routes
            if route.path.startswith(API + "/")
            for method in route.methods
        )
        assert len(doc["paths"]) == 66 and len(expected) == 75 and actual == expected
        self.cases = {
            (key, int(status))
            for key, (_, _, op) in self.ops.items()
            for status in op["responses"]
        }
        assert len(self.cases) == 83
        self.seen = set()

    def verify(self, group):
        def category(key, status):
            if status >= 400:
                return "errors"
            return "radar" if "Radar" in self.ops[key][2]["tags"] else "core"

        target = {pair for pair in self.cases if category(*pair) == group}
        assert len(target) == {"core": 50, "radar": 25, "errors": 8}[group]
        assert target == self.seen
        print(f"\nCOVERAGE {group} {len(self.seen)}/{len(target)}")

    def __call__(
        self, key, body=None, query=None, *, status=None, error=None, **params
    ):
        method, path, op = self.ops[key]
        responses = op["responses"]
        if status is None:
            (status,) = [int(code) for code in responses if code.startswith("2")]
        url = path.format(**params)
        res = self.client.request(
            method, url, params=query, json=body, follow_redirects=False
        )
        assert res.status_code == status, (key, status, res.status_code)
        content = responses[str(status)]["content"]
        media = res.headers["content-type"].split(";")[0]
        assert media in content, (key, media)
        schema = content[media]["schema"]
        if media == XLSX:
            assert schema == {"type": "string", "format": "binary"}
            assert res.content.startswith(b"PK")
            disposition = unquote(res.headers["content-disposition"])
            assert disposition.startswith("attachment;") and disposition.endswith(
                ".xlsx"
            )
            book = load_workbook(BytesIO(res.content), read_only=True)
            try:
                assert len(book.worksheets) == 1
                sheet = book.active
                header = next(sheet.values)
                assert header and all(isinstance(x, str) and x.strip() for x in header)
                rows = sum(1 for _ in sheet.values) - 1
                assert rows > 0
                detail = f"XLSX {sheet.title} columns={len(header)} rows={rows}"
            finally:
                book.close()
            data = None
        else:
            assert media == "application/json"
            payload = res.json()
            Draft202012Validator(
                nullable(schema) | {"components": self.components},
                format_checker=FormatChecker(),
            ).validate(payload)
            assert payload["code"] == (error or "OK") and payload["requestId"]
            data = payload["data"]
            detail = schema.get("$ref", "inline").split("/")[-1] + " " + payload["code"]
            if error:
                assert payload["message"] and data["fieldErrors"]
                detail += " " + data["fieldErrors"][0]["field"]
        if (key, status) not in self.seen:
            print(
                f"\nCONTRACT {method} {path} {key} {res.status_code} {media} {detail}"
            )
        self.seen.add((key, status))
        return data
