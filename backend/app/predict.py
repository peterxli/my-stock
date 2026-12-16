import json
import os
import subprocess
import sys
import tempfile
import time

import psutil

from .adapters.vendor_resolver import resolve
from .db import dumps


def run(stocks, tier, paths=None):
    if not stocks:
        return {}
    try:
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
                deadline = time.monotonic() + 260
                while child.poll() is None:
                    try:
                        rss = monitor.memory_info().rss
                    except psutil.NoSuchProcess:
                        break
                    if time.monotonic() > deadline or rss > 1500000000:
                        child.kill()
                        return {}
                    time.sleep(0.05)
            dest.seek(0)
            r = json.load(dest)
            return r["results"] if r["peakBytes"] <= 1500000000 else {}
    except Exception:
        return {}
