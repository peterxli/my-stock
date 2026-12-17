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
    try:
        timeout_sec = _timeout_sec()
        max_bytes = _max_bytes()
        req = dict(
            stocks=stocks,
            tier=tier,
            paths=paths or int(os.getenv("MY_STOCK_KRONOS_PATHS", "10")),
            vendor=str(resolve("Kronos")),
        )
        with tempfile.TemporaryFile() as src, tempfile.TemporaryFile() as dest:
            src.write(dumps(req).encode())
            src.seek(0)
            with subprocess.Popen(
                [sys.executable, "-B", "-m", "app.workers.kronos_runner"],
                stdin=src,
                stdout=dest,
                stderr=subprocess.DEVNULL,
            ) as child:
                monitor = psutil.Process(child.pid)
                deadline = time.monotonic() + timeout_sec
                while child.poll() is None:
                    try:
                        rss = monitor.memory_info().rss
                    except psutil.NoSuchProcess:
                        break
                    if time.monotonic() > deadline or rss > max_bytes:
                        child.kill()
                        return {}
                    time.sleep(0.05)
            dest.seek(0)
            r = json.load(dest)
            return r["results"] if r["peakBytes"] <= max_bytes else {}
    except Exception:
        return {}
