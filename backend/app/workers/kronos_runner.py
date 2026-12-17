"""One JSON request on stdin, one JSON response on stdout. Never imported by API."""

import contextlib
import gc
import json
import os
import re
import resource
import signal
import sys
import threading
import time

HF_DEFAULT_ENDPOINT = "https://huggingface.co"
HF_MIRROR = "https://hf-mirror.com"
_ENV_TRUE_VALUES = {"1", "true", "yes", "on"}
_ROPE_CACHE_ATTRS = ("seq_len_cached", "cos_cached", "sin_cached")
_URL_RE = re.compile(r"https?://[^\s'\"<>]+", re.IGNORECASE)
_AUTH_SCHEME_RE = re.compile(r"(?i)\b(bearer|basic)\s+[^\s,;'\")}\]<>]+")
_KV_SECRET_RE = re.compile(
    r"(?i)(['\"]?(?:x-api-key|api[_-]?key|authorization|access[_-]?token|refresh[_-]?token|"
    r"token|secret|password|passwd|pwd|signature|sig)['\"]?\s*[:=]\s*)"
    r"(?:\"(?:\\.|[^\"])*\"|'(?:\\.|[^'])*'|[^\s,;'\")}\]&<>]+)"
)
_TOKEN_PREFIX_RE = re.compile(
    r"\b(?:hf_[A-Za-z0-9]{8,}|sk-[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]{8,}|AKIA[0-9A-Z]{8,})\b"
)


def _reset_rope_caches(*objects) -> None:
    seen: set[int] = set()
    for obj in objects:
        if obj is None:
            continue
        candidates = [obj]
        modules_fn = getattr(obj, "modules", None)
        if callable(modules_fn):
            try:
                candidates.extend(modules_fn())
            except Exception:
                pass
        for module in candidates:
            if module is None:
                continue
            mod_id = id(module)
            if mod_id in seen:
                continue
            seen.add(mod_id)
            for attr in _ROPE_CACHE_ATTRS:
                if hasattr(module, attr):
                    setattr(module, attr, None)


def _sanitize_err_msg(exc: BaseException) -> str:
    msg = re.sub(r"\s+", " ", str(exc)).strip()
    msg = _URL_RE.sub("[REDACTED_URL]", msg)
    msg = _AUTH_SCHEME_RE.sub(r"\1 [REDACTED]", msg)
    msg = _KV_SECRET_RE.sub(r"\1[REDACTED]", msg)
    msg = _TOKEN_PREFIX_RE.sub("[REDACTED]", msg)
    return msg[:200]


def _log_error(code, device, paths, exc: BaseException) -> None:
    clean_msg = _sanitize_err_msg(exc)
    print(
        f"[kronos_runner] code={code} device={device} paths={paths} err={type(exc).__name__}: {clean_msg[:200]}",
        file=sys.stderr,
        flush=True,
    )


def _env_is_true(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in _ENV_TRUE_VALUES


def _is_offline() -> bool:
    if _env_is_true("MY_STOCK_HF_OFFLINE") or _env_is_true("HF_HUB_OFFLINE"):
        os.environ["HF_HUB_OFFLINE"] = "1"
        return True
    return False


def _should_fallback_to_mirror() -> bool:
    if _is_offline():
        return False
    endpoint = (os.environ.get("HF_ENDPOINT") or "").strip().rstrip("/").lower()
    return endpoint in ("", HF_DEFAULT_ENDPOINT)


def _apply_hf_endpoint(endpoint: str) -> None:
    target = endpoint.strip().rstrip("/")
    os.environ["HF_ENDPOINT"] = target
    template = f"{target}/{{repo_id}}/resolve/{{revision}}/{{filename}}"
    try:
        import huggingface_hub
        import huggingface_hub.constants as hf_constants
    except ImportError:
        return
    hf_constants.ENDPOINT = target
    hf_constants.HUGGINGFACE_CO_URL_TEMPLATE = template
    if hasattr(huggingface_hub, "HUGGINGFACE_CO_URL_TEMPLATE"):
        huggingface_hub.HUGGINGFACE_CO_URL_TEMPLATE = template
    try:
        import huggingface_hub.file_download as hf_file_download

        hf_file_download.HUGGINGFACE_CO_URL_TEMPLATE = template
        if hasattr(hf_file_download, "ENDPOINT"):
            hf_file_download.ENDPOINT = target
    except ImportError:
        pass
    hf_api = sys.modules.get("huggingface_hub.hf_api")
    if hf_api is not None:
        if hasattr(hf_api, "ENDPOINT"):
            hf_api.ENDPOINT = target
        api_client = getattr(hf_api, "api", None)
        if api_client is not None and hasattr(api_client, "endpoint"):
            api_client.endpoint = target
    try:
        import huggingface_hub.utils as hf_utils

        reset_sessions = getattr(hf_utils, "reset_sessions", None)
        if callable(reset_sessions):
            reset_sessions()
    except Exception:
        pass


def _load_pretrained(cls, repo_id):
    offline = _is_offline()
    try:
        return cls.from_pretrained(repo_id)
    except Exception:
        if offline or not _should_fallback_to_mirror():
            raise
        _apply_hf_endpoint(HF_MIRROR)
        return cls.from_pretrained(repo_id)


def timeout_stock(*_):
    raise TimeoutError("单票推理超过15秒")


def predict(request):
    _is_offline()
    sys.path.insert(0, request["vendor"])
    import numpy as np
    import pandas as pd
    import torch
    from model import Kronos, KronosPredictor, KronosTokenizer

    tier = request["tier"]
    tokenizer = _load_pretrained(
        KronosTokenizer,
        "NeoQuasar/Kronos-Tokenizer-" + ("2k" if tier == "mini" else "base"),
    )
    model = _load_pretrained(Kronos, "NeoQuasar/Kronos-" + tier)
    if callable(getattr(tokenizer, "eval", None)):
        tokenizer.eval()
    if callable(getattr(model, "eval", None)):
        model.eval()
    use_mps = torch.backends.mps.is_available()
    if use_mps:
        torch.mps.set_per_process_memory_fraction(
            min(1, 1150000000 / torch.mps.recommended_max_memory())
        )
    paths = request["paths"]
    if not 6 <= paths <= 20:
        raise ValueError
    result = {}
    timed = threading.current_thread() is threading.main_thread() and hasattr(
        signal, "setitimer"
    )
    if timed:
        previous = signal.signal(signal.SIGALRM, timeout_stock)
    for stock in request["stocks"]:
        start = time.monotonic()
        code = stock["code"]
        if "progress_fd" in request:
            os.write(
                request["progress_fd"],
                (json.dumps([code, start, None]) + "\n").encode(),
            )
        result[code] = {"status": "UNAVAILABLE"}
        for device, n in ([("mps", paths), ("mps", paths // 2)] if use_mps else []) + [
            ("cpu", paths)
        ]:
            samples = predictor = None
            if time.monotonic() - start >= 15:
                break
            try:
                if timed:
                    signal.setitimer(
                        signal.ITIMER_REAL, max(0.001, 15 - time.monotonic() + start)
                    )
                _reset_rope_caches(model, tokenizer)
                df = pd.DataFrame(stock["bars"]).rename(columns={"turnover": "amount"})
                x = pd.to_datetime(df.pop("date"))
                y = pd.to_datetime(pd.Series(stock["dates"]))
                predictor = KronosPredictor(
                    model, tokenizer, device=device, max_context=512
                )
                with torch.inference_mode():
                    samples = predictor.predict_batch(
                        [df.copy() for _ in range(n)],
                        [x] * n,
                        [y] * n,
                        len(y),
                        sample_count=1,
                        T=1.0,
                        top_p=0.9,
                        verbose=False,
                    )
                bands = np.quantile(
                    [v.close.to_numpy() for v in samples], [0.2, 0.5, 0.8], axis=0
                )
                if not np.isfinite(bands).all() or bands.min() <= 0:
                    raise ValueError
                points = [
                    dict(date=d, lowerBand=low, medianClose=m, upperBand=h)
                    for d, (low, m, h) in zip(stock["dates"], bands.T, strict=False)
                ]
                result[code] = dict(
                    status="OK",
                    points=points,
                    device=device,
                    paths=n,
                    target=max(bands[1]),
                    ms=int((time.monotonic() - start) * 1000),
                )
                break
            except Exception as exc:
                _log_error(code, device, n, exc)
            finally:
                if timed:
                    signal.setitimer(signal.ITIMER_REAL, 0)
                _reset_rope_caches(model, tokenizer)
                del samples, predictor
                gc.collect()
                if use_mps:
                    torch.mps.empty_cache()
        if "progress_fd" in request:
            os.write(
                request["progress_fd"],
                (json.dumps([code, start, result[code]]) + "\n").encode(),
            )
    if timed:
        signal.signal(signal.SIGALRM, previous)
    return result


if __name__ == "__main__":
    _is_offline()
    request = json.load(sys.stdin)
    with contextlib.redirect_stdout(sys.stderr):
        try:
            result = predict(request)
        except Exception as exc:
            _log_error(
                "ALL",
                "init",
                request.get("paths", 0) if isinstance(request, dict) else 0,
                exc,
            )
            result = {s["code"]: {"status": "UNAVAILABLE"} for s in request["stocks"]}
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024
    )
    print(json.dumps(dict(results=result, peakBytes=peak)))
