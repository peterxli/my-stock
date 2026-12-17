import json
import math
import os
import subprocess
import sys
import tempfile
import time

import psutil

from .adapters.vendor_resolver import resolve
from .db import dumps

DEFAULT_TIMEOUT_SEC = 360
DEFAULT_MAX_BYTES = 1500000000


def _timeout_sec():
    try:
        value = float(
            os.getenv("MY_STOCK_KRONOS_TIMEOUT_SEC", str(DEFAULT_TIMEOUT_SEC))
        )
        return (
            value if math.isfinite(value) and value > 0 else float(DEFAULT_TIMEOUT_SEC)
        )
    except ValueError:
        return float(DEFAULT_TIMEOUT_SEC)


def _max_bytes():
    try:
        value = int(os.getenv("MY_STOCK_KRONOS_MAX_BYTES", str(DEFAULT_MAX_BYTES)))
        return value if value > 0 else DEFAULT_MAX_BYTES
    except ValueError:
        return DEFAULT_MAX_BYTES


def run(stocks, tier, paths=None):
    if not stocks:
        return {}
    results = {}
    try:
        deadline = min(
            time.monotonic() + _timeout_sec(), stocks[0].get("deadline", float("inf"))
        )
        req = dict(
            stocks=stocks,
            tier=tier,
            paths=paths or int(os.getenv("MY_STOCK_KRONOS_PATHS", "10")),
            vendor=str(resolve("Kronos")),
        )
        while req["stocks"] and time.monotonic() < deadline:
            stalled = _batch(
                req, results, deadline, min(_max_bytes(), DEFAULT_MAX_BYTES)
            )
            if stalled is None:
                break
            # A blocked native device call can delay Python's signal handler.
            # Resume the remaining batch in a fresh worker, never retry the stalled code.
            results[stalled] = {"status": "UNAVAILABLE"}
            req["stocks"] = [x for x in req["stocks"] if x["code"] not in results]
    except Exception:
        pass
    return results


def _batch(req, results, deadline, max_bytes):
    with (
        tempfile.TemporaryFile() as src,
        tempfile.TemporaryFile() as dest,
        tempfile.TemporaryFile() as progress,
    ):
        src.write(dumps(req | dict(progress_fd=progress.fileno())).encode())
        src.seek(0)
        with subprocess.Popen(
            [sys.executable, "-B", "-m", "app.workers.kronos_runner"],
            stdin=src,
            stdout=dest,
            stderr=subprocess.DEVNULL,
            pass_fds=(progress.fileno(),),
        ) as child:
            monitor = psutil.Process(child.pid)
            offset = 0
            active = None
            while child.poll() is None:
                try:
                    rss = monitor.memory_info().rss
                except psutil.NoSuchProcess:
                    break
                if time.monotonic() > deadline or rss > max_bytes:
                    child.kill()
                    return None
                for line in os.pread(progress.fileno(), 1024 * 1024, offset).splitlines(
                    keepends=True
                ):
                    if not line.endswith(b"\n"):
                        break
                    offset += len(line)
                    code, started, result = json.loads(line)
                    if result is None:
                        active = (code, started)
                    else:
                        results[code] = result
                        active = None
                if active and time.monotonic() - active[1] > 15:
                    child.kill()
                    return active[0]
                time.sleep(0.05)
        dest.seek(0)
        response = json.load(dest)
        if response["peakBytes"] <= max_bytes:
            results.update(response["results"])
        else:
            for stock in req["stocks"]:
                results.pop(stock["code"], None)
        return None
