import os
import subprocess
from pathlib import Path

from app.db import ROOT


def resolve(name):
    if name not in ("Kronos", "Financial-API"):
        raise ValueError
    for root in (os.getenv("MY_STOCK_VENDOR_ROOT"), ROOT):
        if root and (Path(root) / name).is_dir():
            return (Path(root) / name).resolve()
    main = (
        subprocess.check_output(
            ["git", "worktree", "list", "--porcelain"], cwd=ROOT, text=True
        )
        .splitlines()[0]
        .removeprefix("worktree ")
    )
    path = Path(main) / name
    if not path.is_dir():
        raise FileNotFoundError(name)
    return path
