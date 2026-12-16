"""One JSON request on stdin, one JSON response on stdout. Never imported by API."""

import contextlib
import gc
import json
import os
import resource
import sys
import time

HF_MIRROR = "https://hf-mirror.com"


def _is_offline():
    if os.getenv("MY_STOCK_HF_OFFLINE", "").strip().lower() in ("1", "true", "yes"):
        os.environ["HF_HUB_OFFLINE"] = "1"
        return True
    return os.getenv("HF_HUB_OFFLINE", "").strip() == "1"


def _load_pretrained(cls, repo_id):
    offline = _is_offline()
    try:
        return cls.from_pretrained(repo_id)
    except Exception:
        endpoint = os.getenv("HF_ENDPOINT", "").strip().rstrip("/").lower()
        if offline or endpoint == HF_MIRROR:
            raise
        os.environ["HF_ENDPOINT"] = HF_MIRROR
        try:
            import huggingface_hub.constants as hf_constants

            hf_constants.ENDPOINT = HF_MIRROR
        except ImportError:
            pass
        return cls.from_pretrained(repo_id)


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
    use_mps = torch.backends.mps.is_available()
    if use_mps:
        torch.mps.set_per_process_memory_fraction(
            min(1, 1150000000 / torch.mps.recommended_max_memory())
        )
    paths = request["paths"]
    if not 6 <= paths <= 20:
        raise ValueError
    result = {}
    for stock in request["stocks"]:
        start = time.monotonic()
        code = stock["code"]
        result[code] = {"status": "UNAVAILABLE"}
        for device, n in ([("mps", paths), ("mps", paths // 2)] if use_mps else []) + [
            ("cpu", paths)
        ]:
            samples = predictor = None
            try:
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
            except Exception:
                pass
            finally:
                del samples, predictor
                gc.collect()
                if use_mps:
                    torch.mps.empty_cache()
    return result


if __name__ == "__main__":
    _is_offline()
    request = json.load(sys.stdin)
    with contextlib.redirect_stdout(sys.stderr):
        try:
            result = predict(request)
        except Exception:
            result = {s["code"]: {"status": "UNAVAILABLE"} for s in request["stocks"]}
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024
    )
    print(json.dumps(dict(results=result, peakBytes=peak)))
