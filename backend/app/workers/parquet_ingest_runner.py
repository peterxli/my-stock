"""One JSON request on stdin, one JSON response on stdout. Never imported by API."""

import argparse
import contextlib
import json
import os
import resource
import sys
from pathlib import Path

from app import db
from app.adapters import ths


def _load_request(argv=None):
    if argv:
        parser = argparse.ArgumentParser(add_help=False)
        parser.add_argument("--db-path", required=True)
        parser.add_argument("--parquet-path", required=True)
        parser.add_argument("--action", action="store_true")
        parser.add_argument("--temp-dir", default="")
        ns = parser.parse_args(argv)
        return {
            "db_path": ns.db_path,
            "parquet_path": ns.parquet_path,
            "action": bool(ns.action),
            "temp_dir": ns.temp_dir,
        }
    return json.load(sys.stdin)


def ingest_parquet(request):
    db_path = Path(request["db_path"])
    parquet_path = Path(request["parquet_path"])
    action = bool(request.get("action", False))
    temp_dir = Path(request.get("temp_dir") or (db_path.parent / ".duckdb_tmp"))

    db_path.parent.mkdir(parents=True, exist_ok=True)
    temp_dir.mkdir(parents=True, exist_ok=True)

    config = {
        "threads": int(os.getenv("MY_STOCK_DUCKDB_INGEST_THREADS", "2")),
        "memory_limit": os.getenv("MY_STOCK_DUCKDB_INGEST_MEMORY_LIMIT", "1536MB"),
        "preserve_insertion_order": False,
        "temp_directory": str(temp_dir),
    }
    m = db.connect_duckdb(db_path, config=config)
    try:
        db.init_market(m)
        rows_ingested = ths.ingest(m, parquet_path, action=action)
    finally:
        m.close()

    peak_bytes = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024
    )
    return {
        "ok": True,
        "rows_ingested": int(rows_ingested or 0),
        "peak_bytes": int(peak_bytes),
    }


def main(argv=None):
    try:
        request = _load_request(argv)
        with contextlib.redirect_stdout(sys.stderr):
            stats = ingest_parquet(request)
    except Exception as exc:
        sys.stderr.write(db.sanitize(f"{type(exc).__name__}: {exc}") + "\n")
        return 1
    print(json.dumps(stats))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
