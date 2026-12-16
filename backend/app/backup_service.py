import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from .db import data, db, insert, now, settings

_lock = threading.Lock()


def publish(destination, source=None):
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as temp:
        path = Path(temp.name)
    try:
        if source:
            shutil.copyfile(source, path)
        with closing(sqlite3.connect(path)) as target:
            if not source:
                with db() as c:
                    c.backup(target, pages=256)
            if target.execute("pragma integrity_check").fetchall() != [("ok",)]:
                raise ValueError("备份校验失败")
        os.replace(path, destination)
    finally:
        path.unlink(missing_ok=True)


def prune(root, cutoff):
    for folder in root.iterdir():
        if (
            folder.is_symlink()
            or not folder.is_dir()
            or not re.fullmatch("[0-9]{8}", folder.name)
        ):
            continue
        try:
            day = datetime.strptime(folder.name, "%Y%m%d").date()
        except ValueError:
            continue
        if day >= cutoff:
            continue
        for file in folder.iterdir():
            if (
                file.is_file()
                and not file.is_symlink()
                and re.fullmatch(rf"app_{folder.name}_[0-9]{{6}}\.sqlite", file.name)
            ):
                file.unlink()
        if not any(folder.iterdir()):
            folder.rmdir()


def run(scheduled=False, clock=None):
    from . import sentinel

    with _lock:
        start = time.monotonic()
        clock = clock or now()
        day = clock.strftime("%Y%m%d")
        root = data() / "backups"
        folder = root / day
        file = folder / f"app_{day}_{clock:%H%M%S}.sqlite"
        with db() as c:
            s = settings(c)
        nas = s["nas_backup_dir"]
        result = dict(
            localOk=False,
            localPath="",
            nasStatus="UNCONFIGURED" if not nas else "FAILED",
            nasMessage=None,
            executedAt=clock.isoformat(timespec="seconds"),
        )
        summary = "本地备份失败"
        state = "FAILED"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if root.is_symlink() or folder.is_symlink():
                raise OSError
            publish(file)
            result.update(localOk=True, localPath=str(file))
            state = "SUCCESS"
            summary = "本地备份已校验"
        except (OSError, sqlite3.Error, ValueError):
            pass
        if result["localOk"]:
            try:
                prune(
                    root, clock.date() - timedelta(days=s["backup_retention_days"] - 1)
                )
            except OSError:
                state = "WARN"
                summary += "，过期清理失败"
            if nas:
                try:
                    dest = Path(nas)
                    if not dest.is_dir() or not dest.stat().st_mode & 0o222:
                        raise OSError
                    publish(dest / file.name, file)
                    result.update(nasStatus="SUCCESS", nasMessage="网络备份已校验")
                except (OSError, sqlite3.Error, ValueError):
                    state = "WARN"
                    summary += "，网络备份失败"
                    result["nasMessage"] = "网络目录不可用或复制校验失败"
                    sentinel.emit(
                        "OPS_NAS_BACKUP_FAILED",
                        "网络备份失败",
                        summary,
                        job_name="job_daily_backup",
                    )
        with db(True) as c:
            insert(
                c,
                "system_job_logs",
                dict(
                    job_name="job_daily_backup" if scheduled else "job_manual_backup",
                    trade_date=str(clock.date()),
                    status=state,
                    duration_ms=int((time.monotonic() - start) * 1000),
                    summary=summary,
                    local_path=result["localPath"],
                    nas_status=result["nasStatus"],
                    created_at=result["executedAt"],
                ),
            )
        return result
