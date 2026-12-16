import json
import os
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import date, datetime
from decimal import ROUND_HALF_UP
from decimal import Decimal as D
from pathlib import Path
from zoneinfo import ZoneInfo

import _duckdb as duckdb

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs/architecture"
SQL, OLAP = (DOC / "schema.sql").read_text().split("-- PART 2:")
TZ = ZoneInfo("Asia/Shanghai")


def now():
    return datetime.now(TZ)


def stamp():
    return now().isoformat(timespec="seconds")


def today():
    return now().date().isoformat()


def data():
    p = Path(os.getenv("MY_STOCK_DATA_DIR", ROOT / "data"))
    p.mkdir(exist_ok=True, parents=True)
    return p


def connect():
    c = sqlite3.connect(data() / "app.sqlite")
    c.row_factory = sqlite3.Row
    for p in [
        "journal_mode=WAL",
        "foreign_keys=ON",
        "synchronous=FULL",
        "busy_timeout=5000",
    ]:
        c.execute("PRAGMA " + p)
    return c


@contextmanager
def db(write=False):
    with closing(connect()) as c, c:
        if write:
            c.execute("BEGIN IMMEDIATE")
        yield c


def market():
    return duckdb.connect(
        str(data() / "market.duckdb"), config={"threads": 2, "memory_limit": "180MB"}
    )


def init():
    with db() as c:
        c.executescript(SQL)
    with market() as m:
        m.execute(OLAP[OLAP.index("\n") :])


def rows(c, q, *args):
    cur = c.execute(q, args)
    keys = [v[0] for v in cur.description]
    return [dict(zip(keys, r, strict=False)) for r in cur.fetchall()]


def one(c, q, *args):
    return next(iter(rows(c, q, *args)), {})


def insert(c, t, fields):
    return c.execute(
        f"INSERT INTO {t} ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})",
        tuple(fields.values()),
    ).lastrowid


def update(c, t, fields, where="1", *args):
    if fields:
        return c.execute(
            f"UPDATE {t} SET {','.join(k + '=?' for k in fields)} WHERE {where}",
            (*fields.values(), *args),
        )


def camel(k):
    return re.sub(r"_([a-z0-9])", lambda m: m[1].upper(), k)


def snake(k):
    return re.sub("[A-Z]", lambda m: "_" + m[0].lower(), k).replace(
        "turnover20d", "turnover_20d"
    )


def dto(r):
    return {
        camel(k): bool(v)
        if k.endswith("_enabled")
        or k
        in (
            "trailing_activated",
            "board_allowed",
            "capital_insufficient",
            "removed_from_today",
            "llm_degraded",
        )
        else v
        for k, v in r.items()
        if not k.endswith("_json")
    }


def dumps(o):
    return json.dumps(o, ensure_ascii=False, default=str)


def money(v, unit="0.01"):
    return str(D(str(v)).quantize(D(unit), rounding=ROUND_HALF_UP))


def settings(c):
    return one(c, "select * from system_settings")


def boards(s):
    return [
        k.split("_")[1].upper() for k, v in s.items() if k.startswith("board_") and v
    ]


class Error(Exception):
    def __init__(self, field, message, code="VALIDATION_ERROR", status=400):
        self.fields = [dict(field=field, message=message)]
        self.message, self.code, self.status = message, code, status


def require(r):
    if not r:
        raise Error("code", "记录不存在", "NOT_FOUND", 404)
    return r


def amount(v, key, zero=False):
    if (
        not isinstance(v, str)
        or not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,2})?", v)
        or (not zero and D(v) == 0)
    ):
        raise Error(camel(key), "请输入有效金额，最多两位小数")
    return D(v)


def stock(code):
    with market() as m:
        return require(
            one(m, "select code,thscode,name,board from dim_stocks where code=?", code)
        )


def trading(day):
    with market() as m:
        r = one(m, "select is_open from trading_calendar where trade_date=?", day)
    if r:
        return r["is_open"]
    return calendar_fallback(day)


def calendar_fallback(day):
    import chinese_calendar

    d = date.fromisoformat(str(day))
    try:
        return d.weekday() < 5 and chinese_calendar.is_workday(d)
    except NotImplementedError:
        return False
