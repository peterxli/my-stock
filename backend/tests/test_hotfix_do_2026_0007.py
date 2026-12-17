import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager

import httpx
import pytest

from app import config, db, news, predict, sentinel
from app.workers import kronos_runner

API = "/api/v1"
CODE = "600519"
DAY = "2026-12-16"


@pytest.fixture(autouse=True)
def reset_llm_state(monkeypatch):
    monkeypatch.setattr(config, "llm_ok", None)
    news.interpret.cache_clear()
    yield
    news.interpret.cache_clear()


def _make_vendor(root, body):
    vendor = root / "Kronos"
    vendor.mkdir(exist_ok=True)
    (vendor / "model.py").write_text(body)
    return vendor


def _runner_request(vendor):
    return dict(
        stocks=[dict(code=CODE, bars=[dict(date=DAY, close=10)], dates=["2026-12-17"])],
        tier="small",
        paths=10,
        vendor=str(vendor),
    )


def _run_kronos_subprocess(request, env_updates=None, remove_keys=()):
    env = os.environ.copy()
    for key in ("HF_HUB_OFFLINE", "MY_STOCK_HF_OFFLINE", "HF_ENDPOINT", *remove_keys):
        env.pop(key, None)
    if env_updates:
        env.update(env_updates)
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "app.workers.kronos_runner"],
        input=json.dumps(request),
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        check=True,
    )
    return json.loads(proc.stdout)


def test_kronos_runner_default_online_does_not_force_offline(storage):
    vendor = _make_vendor(
        storage,
        """
import os
import pandas as pd

class Kronos:
    @classmethod
    def from_pretrained(cls, name):
        print("stdout noise that must be redirected")
        assert os.environ.get("HF_HUB_OFFLINE") is None
        return cls()

KronosTokenizer = Kronos

class KronosPredictor:
    def __init__(self, model, tokenizer, device, max_context):
        self.device = device

    def predict_batch(self, frames, x, y, n, sample_count, T, top_p, verbose):
        return [pd.DataFrame({"close": [12 + j] * n}) for j in range(len(frames))]
""",
    )
    output = _run_kronos_subprocess(_runner_request(vendor))
    assert output["results"][CODE]["status"] == "OK"


@contextmanager
def _restore_hf_hub_state():
    import huggingface_hub
    import huggingface_hub.constants as hf_constants
    import huggingface_hub.file_download as hf_file_download
    import huggingface_hub.utils as hf_utils

    orig_env = os.environ.get("HF_ENDPOINT")
    orig_const_endpoint = hf_constants.ENDPOINT
    orig_const_template = hf_constants.HUGGINGFACE_CO_URL_TEMPLATE
    orig_fd_template = hf_file_download.HUGGINGFACE_CO_URL_TEMPLATE
    orig_fd_has_endpoint = hasattr(hf_file_download, "ENDPOINT")
    orig_fd_endpoint = getattr(hf_file_download, "ENDPOINT", None)
    orig_pkg_has_template = "HUGGINGFACE_CO_URL_TEMPLATE" in huggingface_hub.__dict__
    orig_pkg_template = huggingface_hub.__dict__.get("HUGGINGFACE_CO_URL_TEMPLATE")
    hf_api = sys.modules.get("huggingface_hub.hf_api")
    orig_api_endpoint = getattr(hf_api, "ENDPOINT", None) if hf_api else None
    api_client = getattr(hf_api, "api", None) if hf_api else None
    orig_client_endpoint = getattr(api_client, "endpoint", None) if api_client else None
    try:
        yield hf_constants, hf_file_download
    finally:
        if orig_env is None:
            os.environ.pop("HF_ENDPOINT", None)
        else:
            os.environ["HF_ENDPOINT"] = orig_env
        hf_constants.ENDPOINT = orig_const_endpoint
        hf_constants.HUGGINGFACE_CO_URL_TEMPLATE = orig_const_template
        hf_file_download.HUGGINGFACE_CO_URL_TEMPLATE = orig_fd_template
        if orig_fd_has_endpoint:
            hf_file_download.ENDPOINT = orig_fd_endpoint
        if orig_pkg_has_template:
            huggingface_hub.HUGGINGFACE_CO_URL_TEMPLATE = orig_pkg_template
        else:
            huggingface_hub.__dict__.pop("HUGGINGFACE_CO_URL_TEMPLATE", None)
        if hf_api is not None:
            if hasattr(hf_api, "ENDPOINT"):
                hf_api.ENDPOINT = orig_api_endpoint
            if api_client is not None and hasattr(api_client, "endpoint"):
                api_client.endpoint = orig_client_endpoint
        hf_utils.reset_sessions()


@pytest.mark.parametrize("env_name", ["MY_STOCK_HF_OFFLINE", "HF_HUB_OFFLINE"])
@pytest.mark.parametrize(
    "flag", ["1", "true", "TRUE", "yes", "YES", "on", "ON", "  Yes  ", "  on  "]
)
def test_kronos_offline_flag_enables_hf_hub_offline(monkeypatch, env_name, flag):
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.delenv("MY_STOCK_HF_OFFLINE", raising=False)
    monkeypatch.delenv("HF_ENDPOINT", raising=False)
    monkeypatch.setenv(env_name, flag)
    assert kronos_runner._is_offline() is True
    assert os.environ.get("HF_HUB_OFFLINE") == "1"

    calls = []

    class OfflineModel:
        @classmethod
        def from_pretrained(cls, repo_id):
            calls.append((repo_id, os.environ.get("HF_ENDPOINT")))
            raise OSError("offline cache miss")

    with pytest.raises(OSError):
        kronos_runner._load_pretrained(OfflineModel, "NeoQuasar/Kronos-small")
    assert len(calls) == 1
    assert os.environ.get("HF_ENDPOINT") is None


@pytest.mark.parametrize("env_name", ["MY_STOCK_HF_OFFLINE", "HF_HUB_OFFLINE"])
@pytest.mark.parametrize("flag", ["0", "false", "no", "off", "", "   "])
def test_kronos_offline_flag_falsy_values(monkeypatch, env_name, flag):
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.delenv("MY_STOCK_HF_OFFLINE", raising=False)
    monkeypatch.setenv(env_name, flag)
    assert kronos_runner._is_offline() is False


def test_kronos_runner_subprocess_explicit_offline_mode(storage):
    vendor = _make_vendor(
        storage,
        """
import os
import pandas as pd

class Kronos:
    @classmethod
    def from_pretrained(cls, name):
        assert os.environ.get("HF_HUB_OFFLINE") == "1"
        return cls()

KronosTokenizer = Kronos

class KronosPredictor:
    def __init__(self, model, tokenizer, device, max_context):
        self.device = device

    def predict_batch(self, frames, x, y, n, sample_count, T, top_p, verbose):
        return [pd.DataFrame({"close": [11 + j] * n}) for j in range(len(frames))]
""",
    )
    output = _run_kronos_subprocess(
        _runner_request(vendor), env_updates={"MY_STOCK_HF_OFFLINE": "True"}
    )
    assert output["results"][CODE]["status"] == "OK"


def test_kronos_load_pretrained_mirror_fallback_and_guards(monkeypatch):
    with _restore_hf_hub_state() as (hf_constants, hf_file_download):
        # 1. Online mode: first call fails -> switches to hf-mirror and retries once.
        monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
        monkeypatch.delenv("MY_STOCK_HF_OFFLINE", raising=False)
        monkeypatch.delenv("HF_ENDPOINT", raising=False)
        kronos_runner._apply_hf_endpoint(kronos_runner.HF_DEFAULT_ENDPOINT)
        monkeypatch.delenv("HF_ENDPOINT", raising=False)

        seen = []

        class FlakyModel:
            @classmethod
            def from_pretrained(cls, repo_id):
                seen.append(
                    (
                        repo_id,
                        os.environ.get("HF_ENDPOINT"),
                        hf_constants.ENDPOINT,
                        hf_file_download.hf_hub_url(repo_id, "model.safetensors"),
                    )
                )
                if len(seen) == 1:
                    raise ConnectionError("hf unreachable")
                return "LOADED:" + repo_id

        assert kronos_runner._load_pretrained(FlakyModel, "NeoQuasar/Kronos-small") == (
            "LOADED:NeoQuasar/Kronos-small"
        )
        assert len(seen) == 2
        assert seen[0][1] is None
        assert (
            seen[0][3]
            == "https://huggingface.co/NeoQuasar/Kronos-small/resolve/main/model.safetensors"
        )
        assert seen[1][1] == "https://hf-mirror.com"
        assert seen[1][2] == "https://hf-mirror.com"
        assert (
            seen[1][3]
            == "https://hf-mirror.com/NeoQuasar/Kronos-small/resolve/main/model.safetensors"
        )

        # 2. Offline mode (MY_STOCK_HF_OFFLINE): no mirror retry.
        monkeypatch.delenv("HF_ENDPOINT", raising=False)
        monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
        monkeypatch.setenv("MY_STOCK_HF_OFFLINE", "yes")
        kronos_runner._apply_hf_endpoint(kronos_runner.HF_DEFAULT_ENDPOINT)
        monkeypatch.delenv("HF_ENDPOINT", raising=False)
        offline_calls = []

        class OfflineFailModel:
            @classmethod
            def from_pretrained(cls, repo_id):
                offline_calls.append(repo_id)
                raise OSError("missing local cache")

        with pytest.raises(OSError):
            kronos_runner._load_pretrained(OfflineFailModel, "NeoQuasar/Kronos-small")
        assert len(offline_calls) == 1
        assert os.environ.get("HF_ENDPOINT") is None

        # 3. Offline mode (HF_HUB_OFFLINE=1): no mirror retry.
        monkeypatch.delenv("MY_STOCK_HF_OFFLINE", raising=False)
        monkeypatch.setenv("HF_HUB_OFFLINE", "1")
        offline_calls.clear()
        with pytest.raises(OSError):
            kronos_runner._load_pretrained(OfflineFailModel, "NeoQuasar/Kronos-small")
        assert len(offline_calls) == 1

        # 4. Already pointing to hf-mirror (with trailing slash): no duplicate retry.
        monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
        monkeypatch.setenv("HF_ENDPOINT", "https://hf-mirror.com/")
        mirror_calls = []

        class MirrorFailModel:
            @classmethod
            def from_pretrained(cls, repo_id):
                mirror_calls.append(repo_id)
                raise ConnectionError("mirror down")

        with pytest.raises(ConnectionError):
            kronos_runner._load_pretrained(MirrorFailModel, "NeoQuasar/Kronos-small")
        assert len(mirror_calls) == 1


def test_kronos_load_pretrained_custom_endpoint_and_default_trailing_slash(monkeypatch):
    with _restore_hf_hub_state() as (_, hf_file_download):
        monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
        monkeypatch.delenv("MY_STOCK_HF_OFFLINE", raising=False)

        # 1. Explicit custom enterprise HF_ENDPOINT must never be overridden.
        custom = "https://custom-mirror.internal"
        kronos_runner._apply_hf_endpoint(custom)
        monkeypatch.setenv("HF_ENDPOINT", custom)
        custom_calls = []

        class CustomFailModel:
            @classmethod
            def from_pretrained(cls, repo_id):
                custom_calls.append(os.environ.get("HF_ENDPOINT"))
                raise ConnectionError("custom mirror unreachable")

        with pytest.raises(ConnectionError):
            kronos_runner._load_pretrained(CustomFailModel, "NeoQuasar/Kronos-small")
        assert custom_calls == [custom]
        assert os.environ.get("HF_ENDPOINT") == custom
        assert (
            hf_file_download.hf_hub_url("NeoQuasar/Kronos-small", "model.safetensors")
            == "https://custom-mirror.internal/NeoQuasar/Kronos-small/resolve/main/model.safetensors"
        )

        # 2. Explicit default HF_ENDPOINT with trailing slash still falls back to hf-mirror.
        kronos_runner._apply_hf_endpoint(kronos_runner.HF_DEFAULT_ENDPOINT)
        monkeypatch.setenv("HF_ENDPOINT", "https://huggingface.co/")
        default_calls = []

        class DefaultTrailingSlashModel:
            @classmethod
            def from_pretrained(cls, repo_id):
                default_calls.append(
                    (
                        os.environ.get("HF_ENDPOINT"),
                        hf_file_download.hf_hub_url(repo_id, "model.safetensors"),
                    )
                )
                if len(default_calls) == 1:
                    raise ConnectionError("default hf unreachable")
                return "LOADED_VIA_MIRROR"

        assert (
            kronos_runner._load_pretrained(
                DefaultTrailingSlashModel, "NeoQuasar/Kronos-small"
            )
            == "LOADED_VIA_MIRROR"
        )
        assert default_calls == [
            (
                "https://huggingface.co/",
                "https://huggingface.co/NeoQuasar/Kronos-small/resolve/main/model.safetensors",
            ),
            (
                "https://hf-mirror.com",
                "https://hf-mirror.com/NeoQuasar/Kronos-small/resolve/main/model.safetensors",
            ),
        ]


def test_kronos_load_pretrained_real_hub_mixin_mirror_fallback(tmp_path):
    script = """
import io
import json
import os
import sys
import tempfile

import requests
import torch
import huggingface_hub
from huggingface_hub import PyTorchModelHubMixin
import huggingface_hub.constants as hf_constants
import huggingface_hub.file_download as hf_file_download
import huggingface_hub.utils as hf_utils
from app.workers import kronos_runner


class _DummyHubModel(torch.nn.Module, PyTorchModelHubMixin):
    def __init__(self, in_features: int = 2, out_features: int = 2):
        super().__init__()
        self.linear = torch.nn.Linear(in_features, out_features)


orig_env = os.environ.get("HF_ENDPOINT")
orig_const_endpoint = hf_constants.ENDPOINT
orig_const_template = hf_constants.HUGGINGFACE_CO_URL_TEMPLATE
orig_fd_template = hf_file_download.HUGGINGFACE_CO_URL_TEMPLATE
orig_pkg_has_template = "HUGGINGFACE_CO_URL_TEMPLATE" in huggingface_hub.__dict__
orig_pkg_template = huggingface_hub.__dict__.get("HUGGINGFACE_CO_URL_TEMPLATE")
orig_request = requests.Session.request
hf_api = sys.modules.get("huggingface_hub.hf_api")
orig_api_endpoint = getattr(hf_api, "ENDPOINT", None) if hf_api else None
api_client = getattr(hf_api, "api", None) if hf_api else None
orig_client_endpoint = getattr(api_client, "endpoint", None) if api_client else None

try:
    with tempfile.TemporaryDirectory() as work_dir:
        src_dir = os.path.join(work_dir, "src")
        cache_dir = os.path.join(work_dir, "cache")
        source_model = _DummyHubModel(2, 2)
        source_model.save_pretrained(src_dir)
        payloads = {}
        for fname in os.listdir(src_dir):
            with open(os.path.join(src_dir, fname), "rb") as fh:
                payloads[fname] = fh.read()

        os.environ["HF_HUB_CACHE"] = cache_dir
        hf_constants.HF_HUB_CACHE = cache_dir
        hf_file_download.HUGGINGFACE_HUB_CACHE = cache_dir

        recorded = []

        def fake_request(self, method, url, *args, **kwargs):
            recorded.append((method.upper(), url))
            if url.startswith("https://huggingface.co/"):
                raise requests.ConnectionError("simulated hf.co timeout")
            if url.startswith("https://hf-mirror.com/"):
                fname = url.rsplit("/", 1)[-1]
                resp = requests.Response()
                resp.url = url
                resp.request = requests.Request(method, url).prepare()
                if fname in payloads:
                    body = payloads[fname]
                    resp.status_code = 200
                    resp.headers["Content-Length"] = str(len(body))
                    resp.headers["ETag"] = f'"{fname}-etag"'
                    resp.headers["X-Repo-Commit"] = "0" * 40
                    content = b"" if method.upper() == "HEAD" else body
                    resp.raw = io.BytesIO(content)
                    resp._content = content
                else:
                    resp.status_code = 404
                    resp.headers["X-Error-Code"] = "EntryNotFound"
                    resp._content = b"not found"
                return resp
            raise AssertionError(f"unexpected url: {url}")

        requests.Session.request = fake_request
        loaded = kronos_runner._load_pretrained(
            _DummyHubModel, "NeoQuasar/Kronos-small"
        )
        assert isinstance(loaded, _DummyHubModel)
        assert torch.equal(source_model.linear.weight, loaded.linear.weight)
        assert (
            hf_file_download.hf_hub_url("NeoQuasar/Kronos-small", "model.safetensors")
            == "https://hf-mirror.com/NeoQuasar/Kronos-small/resolve/main/model.safetensors"
        )
        primary = [u for _, u in recorded if u.startswith("https://huggingface.co/")]
        mirror = [u for _, u in recorded if u.startswith("https://hf-mirror.com/")]
        assert primary, f"expected primary attempts, got {recorded}"
        assert mirror, f"expected mirror retry attempts, got {recorded}"
        first_mirror_idx = next(
            idx for idx, (_, u) in enumerate(recorded) if u.startswith("https://hf-mirror.com/")
        )
        assert all(
            u.startswith("https://hf-mirror.com/")
            for _, u in recorded[first_mirror_idx:]
        )
        print(json.dumps({"primary": len(primary), "mirror": len(mirror)}))
finally:
    requests.Session.request = orig_request
    if orig_env is None:
        os.environ.pop("HF_ENDPOINT", None)
    else:
        os.environ["HF_ENDPOINT"] = orig_env
    hf_constants.ENDPOINT = orig_const_endpoint
    hf_constants.HUGGINGFACE_CO_URL_TEMPLATE = orig_const_template
    hf_file_download.HUGGINGFACE_CO_URL_TEMPLATE = orig_fd_template
    if orig_pkg_has_template:
        huggingface_hub.HUGGINGFACE_CO_URL_TEMPLATE = orig_pkg_template
    else:
        huggingface_hub.__dict__.pop("HUGGINGFACE_CO_URL_TEMPLATE", None)
    if hf_api is not None:
        if hasattr(hf_api, "ENDPOINT"):
            hf_api.ENDPOINT = orig_api_endpoint
        if api_client is not None and hasattr(api_client, "endpoint"):
            api_client.endpoint = orig_client_endpoint
    hf_utils.reset_sessions()
"""
    env = os.environ.copy()
    for key in ("HF_HUB_OFFLINE", "MY_STOCK_HF_OFFLINE", "HF_ENDPOINT"):
        env.pop(key, None)
    env["HF_HUB_CACHE"] = str(tmp_path / "hf_cache")
    proc = subprocess.run(
        [sys.executable, "-B", "-c", script],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        check=True,
    )
    summary = json.loads(proc.stdout.strip().splitlines()[-1])
    assert summary["primary"] >= 1
    assert summary["mirror"] >= 2
    assert "torch" not in sys.modules


def test_kronos_load_pretrained_handles_missing_huggingface_hub(monkeypatch):
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.delenv("MY_STOCK_HF_OFFLINE", raising=False)
    monkeypatch.delenv("HF_ENDPOINT", raising=False)
    monkeypatch.setitem(sys.modules, "huggingface_hub", None)
    monkeypatch.setitem(sys.modules, "huggingface_hub.constants", None)

    calls = []

    class MockOnlyModel:
        @classmethod
        def from_pretrained(cls, repo_id):
            calls.append(os.environ.get("HF_ENDPOINT"))
            if len(calls) == 1:
                raise RuntimeError("primary failed")
            return "OK"

    assert kronos_runner._load_pretrained(MockOnlyModel, "demo/repo") == "OK"
    assert calls == [None, "https://hf-mirror.com"]


def test_kronos_runner_subprocess_mirror_fallback(storage):
    vendor = _make_vendor(
        storage,
        """
import os
import huggingface_hub.constants as hf_constants
import pandas as pd

class Kronos:
    attempts = {}

    @classmethod
    def from_pretrained(cls, name):
        n = cls.attempts.get(name, 0) + 1
        cls.attempts[name] = n
        if n == 1 and os.environ.get("HF_ENDPOINT") != "https://hf-mirror.com":
            raise ConnectionError("primary blocked")
        assert os.environ.get("HF_ENDPOINT") == "https://hf-mirror.com"
        assert hf_constants.ENDPOINT == "https://hf-mirror.com"
        return cls()

KronosTokenizer = Kronos

class KronosPredictor:
    def __init__(self, model, tokenizer, device, max_context):
        self.device = device

    def predict_batch(self, frames, x, y, n, sample_count, T, top_p, verbose):
        return [pd.DataFrame({"close": [15 + j] * n}) for j in range(len(frames))]
""",
    )
    output = _run_kronos_subprocess(_runner_request(vendor))
    assert output["results"][CODE]["status"] == "OK"


@pytest.mark.parametrize("raw", ["inf", "-inf", "nan", "0", "-5", "", "invalid"])
def test_predict_timeout_sec_rejects_non_finite_and_non_positive(monkeypatch, raw):
    monkeypatch.setenv("MY_STOCK_KRONOS_TIMEOUT_SEC", raw)
    assert predict._timeout_sec() == 360.0


def test_predict_env_timeout_and_max_bytes(storage, monkeypatch):
    monkeypatch.delenv("MY_STOCK_KRONOS_TIMEOUT_SEC", raising=False)
    monkeypatch.delenv("MY_STOCK_KRONOS_MAX_BYTES", raising=False)
    assert predict._timeout_sec() == 360
    assert predict._max_bytes() == 1500000000

    monkeypatch.setenv("MY_STOCK_KRONOS_TIMEOUT_SEC", "420")
    monkeypatch.setenv("MY_STOCK_KRONOS_MAX_BYTES", "1600000000")
    assert predict._timeout_sec() == 420
    assert predict._max_bytes() == 1600000000

    monkeypatch.setenv("MY_STOCK_KRONOS_TIMEOUT_SEC", "invalid")
    monkeypatch.setenv("MY_STOCK_KRONOS_MAX_BYTES", "-1")
    assert predict._timeout_sec() == 360
    assert predict._max_bytes() == 1500000000

    # Verify custom max_bytes kills/rejects subprocess output.
    _make_vendor(
        storage,
        """
import pandas as pd
class Kronos:
    @classmethod
    def from_pretrained(cls, name):
        return cls()
KronosTokenizer = Kronos
class KronosPredictor:
    def __init__(self, model, tokenizer, device, max_context):
        pass
    def predict_batch(self, frames, x, y, n, sample_count, T, top_p, verbose):
        return [pd.DataFrame({"close": [12 + j] * n}) for j in range(len(frames))]
""",
    )
    monkeypatch.setenv("MY_STOCK_VENDOR_ROOT", str(storage))
    stocks = [dict(code=CODE, bars=[dict(date=DAY, close=10)], dates=["2026-12-17"])]
    monkeypatch.setenv("MY_STOCK_KRONOS_TIMEOUT_SEC", "60")
    monkeypatch.setenv("MY_STOCK_KRONOS_MAX_BYTES", "1")
    assert predict.run(stocks, "small", paths=10) == {}

    # Verify custom timeout kills slow subprocess.
    _make_vendor(
        storage,
        """
import time
time.sleep(5)
""",
    )
    monkeypatch.setenv("MY_STOCK_KRONOS_MAX_BYTES", "1500000000")
    monkeypatch.setenv("MY_STOCK_KRONOS_TIMEOUT_SEC", "0.2")
    assert predict.run(stocks, "small", paths=10) == {}
    assert "torch" not in sys.modules


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('{"a": 1, "b": "ok"}', {"a": 1, "b": "ok"}),
        ('```json\n{"a": 1, "b": "fenced"}\n```', {"a": 1, "b": "fenced"}),
        ('```JSON\n{"a": 2}\n```', {"a": 2}),
        ('```\n{"a": 3}\n```', {"a": 3}),
        (
            '以下是为您生成的点评：\n```json\n{"why_focus": "趋势向好"}\n```\n祝投资顺利。',
            {"why_focus": "趋势向好"},
        ),
        (
            '说明文字 {"msg": "包含{内部花括号}和\\"转义引号\\"与反斜杠\\\\", "nested": {"k": "}"}} 尾部文字',
            {
                "msg": '包含{内部花括号}和"转义引号"与反斜杠\\',
                "nested": {"k": "}"},
            },
        ),
        (
            '前置伪 {非JSON} 后接合法 {"sentiment": "POSITIVE", "plainInterpretation": "业绩增长"}',
            {"sentiment": "POSITIVE", "plainInterpretation": "业绩增长"},
        ),
        (
            '未闭合前缀 { 后面才是 {"k": "v"}',
            {"k": "v"},
        ),
        (
            '结果: {"ok": 1}',
            {"ok": 1},
        ),
        (
            "{}",
            {},
        ),
        (
            '```json\n[{"a": 1}]\n```\n```json\n{"ok": 1}\n```',
            {"ok": 1},
        ),
    ],
)
def test_extract_json_object_valid_cases(raw, expected):
    assert config.extract_json_object(raw) == expected


@pytest.mark.parametrize(
    "invalid",
    [
        None,
        123,
        "",
        "   \n\t  ",
        "[1, 2, 3]",
        '[{"why_focus": "array_item"}]',
        '```json\n[{"a": 1}]\n```',
        '说明：\n```json\n[{"a": 1}]\n```\n结束',
        "{{{}",
        "完全没有JSON的一段话",
        "{not: valid json}",
        "```json\nnot json\n```",
    ],
)
def test_extract_json_object_invalid_raises(invalid):
    with pytest.raises(ValueError):
        config.extract_json_object(invalid)


@pytest.mark.parametrize(
    "payload",
    [
        "{" * 200_000,
        "{" * 200_000 + "}",
        '{"a":' * 20_000 + "1",
        '{"a":' * 20_000 + "1}",
    ],
)
def test_extract_json_object_adversarial_fast_and_no_recursion_error(payload):
    start = time.monotonic()
    with pytest.raises(ValueError):
        config.extract_json_object(payload)
    elapsed = time.monotonic() - start
    assert elapsed < 0.5, f"extract_json_object took {elapsed:.3f}s"


def test_summary_and_news_interpret_with_markdown_fenced_llm(monkeypatch):
    fenced_summary = (
        "好的，下面是三句大白话点评：\n"
        "```json\n"
        '{"why_focus": "缩量回踩均线{支撑位}明显", '
        '"risk_tips": "注意\\"大盘\\"波动风险", '
        '"tomorrow_plan": "企稳后分批低吸"}\n'
        "```\n"
        "以上仅供参考。"
    )
    monkeypatch.setattr(config, "llm", lambda s, prompt: fenced_summary)
    item = dict(
        name="贵州茅台",
        sector_name="白酒",
        latest_close="1500.00",
        buy_low="1480.00",
        buy_high="1510.00",
        stop_loss_price="1420.00",
        target_price="1650.00",
        tier="TOP_PICK",
    )
    out = config.summary({}, item)
    assert out["summary_source"] == "LLM"
    assert out["plain_why_focus"] == "缩量回踩均线{支撑位}明显"
    assert out["plain_risk_tips"] == '注意"大盘"波动风险'
    assert out["plain_tomorrow_plan"] == "企稳后分批低吸"

    fenced_news = (
        "解读如下：\n```\n"
        '{"sentiment": "POSITIVE", "plainInterpretation": "公司签约大额订单，有助提升业绩。"}\n'
        "```"
    )
    monkeypatch.setattr(config, "llm", lambda s, prompt: fenced_news)
    sentiment, text = news.interpret(
        db.data(), "600519.SH", "n-0007-1", "公司签订重大合同", "预计增厚利润"
    )
    assert sentiment == "POSITIVE"
    assert text == "公司签约大额订单，有助提升业绩。"

    # URL injection guard still falls back to rule template.
    unsafe_news = '```json\n{"sentiment": "POSITIVE", "plainInterpretation": "查看 http://bad.example"}\n```'
    monkeypatch.setattr(config, "llm", lambda s, prompt: unsafe_news)
    sentiment2, text2 = news.interpret(
        db.data(), "600519.SH", "n-0007-2", "公司中标重大项目", ""
    )
    assert sentiment2 == "POSITIVE"
    assert "://" not in text2


def _mock_response(url, status_code, payload):
    request = httpx.Request("POST", url)
    return httpx.Response(status_code, json=payload, request=request)


def test_llm_v1_chat_completions_404_fallback(monkeypatch):
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append((url, headers, json, timeout))
        if url == "http://llm.local/chat/completions":
            return _mock_response(url, 404, {"error": "not found"})
        if url == "http://llm.local/v1/chat/completions":
            return _mock_response(
                url,
                200,
                {"choices": [{"message": {"content": '{"ok": true}'}}]},
            )
        raise AssertionError(f"unexpected url: {url}")

    monkeypatch.setattr(config.httpx, "post", fake_post)
    s = dict(
        llm_base_url="http://llm.local/",
        llm_model_name="demo-model",
        llm_timeout_sec=30,
        llm_api_key_plain="fixture-token-0007",
    )
    ans = config.llm(s, "hello")
    assert ans == '{"ok": true}'
    assert config.llm_ok is True
    assert [c[0] for c in calls] == [
        "http://llm.local/chat/completions",
        "http://llm.local/v1/chat/completions",
    ]
    assert calls[0][1] == {"Authorization": "Bearer fixture-token-0007"}
    assert calls[1][1] == {"Authorization": "Bearer fixture-token-0007"}
    assert calls[0][3] == 20 and calls[1][3] == 20

    # Base URL already ending in /v1 must NOT retry /v1/v1.
    calls.clear()

    def always_404(url, headers, json, timeout):
        calls.append(url)
        return _mock_response(url, 404, {"error": "not found"})

    monkeypatch.setattr(config.httpx, "post", always_404)
    s_v1 = dict(
        llm_base_url="http://llm.local/v1/",
        llm_model_name="demo-model",
        llm_timeout_sec=10,
        llm_api_key_plain="__CLEAR__",
    )
    with pytest.raises(httpx.HTTPStatusError):
        config.llm(s_v1, "hello")
    assert calls == ["http://llm.local/v1/chat/completions"]
    assert config.llm_ok is False

    # Echoed API key in answer must fail and mark llm_ok = False.
    monkeypatch.setattr(
        config.httpx,
        "post",
        lambda url, headers, json, timeout: _mock_response(
            url,
            200,
            {"choices": [{"message": {"content": "leaked fixture-token-0007"}}]},
        ),
    )
    with pytest.raises(ValueError):
        config.llm(s, "hello")
    assert config.llm_ok is False


def test_llm_status_tristate_transitions(client, monkeypatch):
    def get_statuses():
        h = client.get(API + "/health").json()["data"]["llmStatus"]
        d = client.get(API + "/dashboard").json()["data"]["sentinel"]["llmStatus"]
        return h, d

    # 1. Unconfigured (missing both URL and model).
    assert get_statuses() == ("UNCONFIGURED", "UNCONFIGURED")

    # Missing model only -> still UNCONFIGURED.
    res = client.put(API + "/settings", json=dict(llmBaseUrl="http://llm.local"))
    assert res.status_code == 200
    assert get_statuses() == ("UNCONFIGURED", "UNCONFIGURED")
    assert sentinel.llm_status({"llm_base_url": "", "llm_model_name": "m"}) == (
        "UNCONFIGURED"
    )

    # 2. Startup / freshly configured initial state (llm_ok=None) -> OK.
    res = client.put(
        API + "/settings",
        json=dict(llmBaseUrl="http://llm.local", llmModelName="demo-v1"),
    )
    assert res.status_code == 200
    assert config.llm_ok is None
    assert get_statuses() == ("OK", "OK")

    # 3. After real config.llm failure -> DEGRADED_TEMPLATE.
    monkeypatch.setattr(
        config.httpx,
        "post",
        lambda *a, **kw: (_ for _ in ()).throw(TimeoutError("down")),
    )
    with db.db() as c:
        s = db.settings(c)
    with pytest.raises(TimeoutError):
        config.llm(s, "ping")
    assert config.llm_ok is False
    assert get_statuses() == ("DEGRADED_TEMPLATE", "DEGRADED_TEMPLATE")

    # Saving unrelated setting with empty llmApiKeyPlain does NOT reset llm_ok.
    res = client.put(
        API + "/settings",
        json=dict(totalCapital="250000", llmApiKeyPlain=""),
    )
    assert res.status_code == 200
    assert config.llm_ok is False
    assert get_statuses() == ("DEGRADED_TEMPLATE", "DEGRADED_TEMPLATE")

    # 4a. config.llm succeeding again -> llm_ok=True, OK.
    monkeypatch.setattr(
        config.httpx,
        "post",
        lambda url, **kw: _mock_response(
            url, 200, {"choices": [{"message": {"content": "正常"}}]}
        ),
    )
    assert config.llm(s, "ping") == "正常"
    assert config.llm_ok is True
    assert get_statuses() == ("OK", "OK")

    # Helper to force degraded state before testing each settings reset trigger.
    def force_degraded():
        config.llm_ok = False
        assert get_statuses() == ("DEGRADED_TEMPLATE", "DEGRADED_TEMPLATE")

    # 4b. Updating llmBaseUrl resets llm_ok=None -> OK.
    force_degraded()
    assert (
        client.put(
            API + "/settings", json=dict(llmBaseUrl="http://llm2.local")
        ).status_code
        == 200
    )
    assert config.llm_ok is None
    assert get_statuses() == ("OK", "OK")

    # 4c. Updating llmModelName resets llm_ok=None -> OK.
    force_degraded()
    assert (
        client.put(API + "/settings", json=dict(llmModelName="demo-v2")).status_code
        == 200
    )
    assert config.llm_ok is None
    assert get_statuses() == ("OK", "OK")

    # 4d. Updating llmApiKeyPlain (new key) resets llm_ok=None -> OK.
    force_degraded()
    assert (
        client.put(
            API + "/settings", json=dict(llmApiKeyPlain="demo-key-updated-0007")
        ).status_code
        == 200
    )
    assert config.llm_ok is None
    assert get_statuses() == ("OK", "OK")

    # 4e. Updating llmApiKeyPlain="__CLEAR__" resets llm_ok=None -> OK.
    force_degraded()
    assert (
        client.put(API + "/settings", json=dict(llmApiKeyPlain="__CLEAR__")).status_code
        == 200
    )
    assert config.llm_ok is None
    assert get_statuses() == ("OK", "OK")


@pytest.mark.parametrize(
    ("base_url", "model_name"),
    [
        ("http://llm.local", "   "),
        ("  \t ", "demo-model"),
        ("   ", " \n "),
    ],
)
def test_llm_whitespace_config_treated_as_unconfigured(
    client, monkeypatch, base_url, model_name
):
    called = []

    def fail_if_called(*args, **kwargs):
        called.append((args, kwargs))
        raise AssertionError("httpx.post must not be called when unconfigured")

    monkeypatch.setattr(config.httpx, "post", fail_if_called)
    s = dict(
        llm_base_url=base_url,
        llm_model_name=model_name,
        llm_timeout_sec=10,
        llm_api_key_plain="",
    )
    assert sentinel.llm_status(s) == "UNCONFIGURED"
    config.llm_ok = None
    with pytest.raises(ValueError):
        config.llm(s, "ping")
    assert called == []
    assert config.llm_ok is None

    # Also verify persisted whitespace model name reports UNCONFIGURED via API.
    if base_url.strip():
        res = client.put(
            API + "/settings",
            json=dict(llmBaseUrl=base_url, llmModelName=model_name),
        )
        assert res.status_code == 200
        assert client.get(API + "/health").json()["data"]["llmStatus"] == "UNCONFIGURED"
        assert (
            client.get(API + "/dashboard").json()["data"]["sentinel"]["llmStatus"]
            == "UNCONFIGURED"
        )


def test_llm_strips_base_url_and_model_name_before_request(monkeypatch):
    seen = []

    def fake_post(url, headers, json, timeout):
        seen.append((url, json))
        return _mock_response(url, 200, {"choices": [{"message": {"content": "ok"}}]})

    monkeypatch.setattr(config.httpx, "post", fake_post)
    s = dict(
        llm_base_url="  http://llm.local/  ",
        llm_model_name="  demo-model  ",
        llm_timeout_sec=10,
        llm_api_key_plain="",
    )
    assert sentinel.llm_status(s) == "OK"
    assert config.llm(s, "hi") == "ok"
    assert seen == [
        (
            "http://llm.local/chat/completions",
            {"model": "demo-model", "messages": [{"role": "user", "content": "hi"}]},
        )
    ]
