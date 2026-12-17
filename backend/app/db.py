import json
import os
import re
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, InvalidOperation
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


_MARKET_INGEST_ACTIVE = threading.Event()
_MARKET_INGEST_LOCK = threading.Lock()
_MARKET_INGEST_DEPTH = 0


def is_market_ingesting() -> bool:
    return _MARKET_INGEST_ACTIVE.is_set()


@contextmanager
def market_ingest_guard():
    global _MARKET_INGEST_DEPTH
    with _MARKET_INGEST_LOCK:
        _MARKET_INGEST_DEPTH += 1
        _MARKET_INGEST_ACTIVE.set()
    try:
        yield
    finally:
        with _MARKET_INGEST_LOCK:
            _MARKET_INGEST_DEPTH = max(0, _MARKET_INGEST_DEPTH - 1)
            if _MARKET_INGEST_DEPTH == 0:
                _MARKET_INGEST_ACTIVE.clear()


def connect_duckdb(path, config, retries=20, delay=0.25):
    for attempt in range(retries + 1):
        try:
            return duckdb.connect(str(path), config=config)
        except duckdb.IOException as exc:
            if "lock" not in str(exc).lower() or attempt >= retries:
                raise
            time.sleep(delay)


def market():
    tmp_dir = data() / ".duckdb_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    config = {
        "threads": int(os.getenv("MY_STOCK_DUCKDB_THREADS", "2")),
        "memory_limit": os.getenv("MY_STOCK_DUCKDB_MEMORY_LIMIT", "180MB"),
        "preserve_insertion_order": False,
        "temp_directory": str(tmp_dir),
    }
    return connect_duckdb(data() / "market.duckdb", config=config)


_DEFAULT_MARKET = market


_ALERT_LOGS_V2_COLUMNS = (
    "id",
    "trade_date",
    "triggered_at",
    "level",
    "queue_type",
    "code",
    "name",
    "signal_type",
    "dedup_key",
    "trigger_price",
    "reference_price",
    "t1_sellable_shares",
    "t1_frozen_shares",
    "title",
    "plain_advice",
    "markdown_payload",
    "push_status",
    "retry_count",
    "error_detail",
)

_ALERT_LOGS_V2_DDL = """
CREATE TABLE alert_logs_v2 (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_date          TEXT    NOT NULL,
    triggered_at        TEXT    NOT NULL,
    level               TEXT    NOT NULL CHECK (level IN ('RED', 'ORANGE', 'GREEN', 'BLUE')),
    queue_type          TEXT    NOT NULL CHECK (queue_type IN ('PORTFOLIO', 'WATCHLIST', 'MARKET', 'BRIEF', 'SYSTEM', 'RADAR')),
    code                TEXT    NULL,
    name                TEXT    NULL,
    signal_type         TEXT    NOT NULL,
    dedup_key           TEXT    NOT NULL,
    trigger_price       TEXT    NULL,
    reference_price     TEXT    NULL,
    t1_sellable_shares  INTEGER NULL,
    t1_frozen_shares    INTEGER NULL,
    title               TEXT    NOT NULL,
    plain_advice        TEXT    NOT NULL,
    markdown_payload    TEXT    NOT NULL,
    push_status         TEXT    NOT NULL CHECK (push_status IN ('DELIVERED', 'SUPPRESSED', 'MUTED', 'FAILED', 'SKIPPED_NO_WEBHOOK')),
    retry_count         INTEGER NOT NULL DEFAULT 0,
    error_detail        TEXT    NULL
)
"""

_DEFAULT_RADAR_SOURCE_HEALTH = (
    ("YAHOO", "Yahoo Finance（外盘/汇率/美股）", "UP", "待首次采集或连通体检"),
    (
        "SEC_EDGAR",
        "SEC EDGAR Form 8-K",
        "PAUSED",
        "未配置包含联系邮箱的合规 User-Agent，已静默暂停（不影响其他数据源）",
    ),
    ("RSS", "全球权威财经与科技官网 RSS", "UP", "待首次采集或连通体检"),
    ("THS_FUTURES", "同花顺公开期货/资讯/机构", "UP", "待首次采集或连通体检"),
    ("AKSHARE", "AKShare 公开日历与现货", "UP", "待首次采集或连通体检"),
)


def _migrate_alert_logs_if_needed(c):
    row = one(
        c,
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='alert_logs'",
    )
    ddl = row.get("sql") or ""
    if not ddl or "'RADAR'" in ddl:
        return
    existing_cols = [
        r[1] for r in c.execute("PRAGMA table_info(alert_logs)").fetchall()
    ]
    cols = [col for col in _ALERT_LOGS_V2_COLUMNS if col in existing_cols]
    col_list = ", ".join(cols)
    c.execute("BEGIN IMMEDIATE")
    try:
        c.execute("DROP TABLE IF EXISTS alert_logs_v2")
        c.execute(_ALERT_LOGS_V2_DDL)
        c.execute(
            f"INSERT INTO alert_logs_v2 ({col_list}) SELECT {col_list} FROM alert_logs"
        )
        c.execute("DROP TABLE alert_logs")
        c.execute("ALTER TABLE alert_logs_v2 RENAME TO alert_logs")
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_alert_logs_query ON alert_logs(triggered_at DESC, level, push_status)"
        )
        c.execute(
            "CREATE INDEX IF NOT EXISTS idx_alert_logs_dedup ON alert_logs(dedup_key, push_status)"
        )
        c.execute("COMMIT")
    except Exception:
        if c.in_transaction:
            c.execute("ROLLBACK")
        raise


def _seed_radar_source_health(c):
    c.executemany(
        """INSERT OR IGNORE INTO radar_source_health
        (source_key, display_name, status, consecutive_failures, message)
        VALUES (?, ?, ?, 0, ?)""",
        _DEFAULT_RADAR_SOURCE_HEALTH,
    )


def init_market(m):
    m.execute(OLAP[OLAP.index("\n") :])


def _expand_v3(c):
    for table in (
        "paper_positions",
        "paper_trades",
        "backtest_trades",
        "backtest_runs",
    ):
        columns = {
            "pick_style": "TEXT NOT NULL DEFAULT 'LURK'",
            "entry_temp_level": "TEXT NOT NULL DEFAULT 'GREEN'",
        }
        if table.endswith("_trades"):
            columns["stop_loss_price"] = "TEXT"
        if table == "backtest_runs":
            columns = {
                "strategy_style": "TEXT NOT NULL DEFAULT 'BALANCED'",
                "style_stats_json": "TEXT NOT NULL DEFAULT '{}'",
            }
        existing = {r[1] for r in c.execute(f"pragma table_info({table})")}
        for name, spec in columns.items():
            if name not in existing:
                c.execute(f"alter table {table} add column {name} {spec}")
    c.execute("insert or ignore into v3_engine_settings(id) values(1)")


def init():
    with db() as c:
        c.executescript(SQL)
        _migrate_alert_logs_if_needed(c)
    with db(True) as c:
        _expand_v3(c)
        _seed_radar_source_health(c)
    with market() as m:
        init_market(m)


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
            "red_trial_mode",
            "in_wide_net",
            "passed_preliminary",
            "catalyst_matched",
            "notice_missing",
            "ai_veto",
        )
        else v
        for k, v in r.items()
        if not k.endswith("_json")
    }


def dumps(o):
    return json.dumps(o, ensure_ascii=False, default=str)


def money(v, unit="0.01"):
    return str(D(str(v)).quantize(D(unit), rounding=ROUND_HALF_UP))


def format_price(v, min_decimals=2, max_decimals=4):
    if max_decimals < min_decimals:
        max_decimals = min_decimals
    unit = D("1") if max_decimals == 0 else D("1").scaleb(-max_decimals)
    q = D(str(v)).quantize(unit, rounding=ROUND_HALF_UP)
    if q == 0:
        q = D(0).quantize(unit)
    text = f"{q:f}"
    if "." not in text:
        return text
    int_part, frac_part = text.split(".", 1)
    trimmed = frac_part.rstrip("0")
    if len(trimmed) < min_decimals:
        trimmed = trimmed.ljust(min_decimals, "0")
    return f"{int_part}.{trimmed}" if trimmed else int_part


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


_PLAIN_DECIMAL_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")
_PRICE_DECIMAL_RE = re.compile(r"^[0-9]{1,14}(?:\.[0-9]{1,4})?$")
_MONEY_DECIMAL_RE = re.compile(r"^[0-9]{1,14}(?:\.[0-9]{1,2})?$")


def price_amount(v, key, label="成交价格"):
    invalid_msg = f"请填写大于 0 的{label}"
    if not isinstance(v, str):
        raise Error(camel(key), invalid_msg)
    s = v.strip()
    if not s or not _PLAIN_DECIMAL_RE.fullmatch(s):
        raise Error(camel(key), invalid_msg)
    try:
        num = D(s)
    except InvalidOperation:
        raise Error(camel(key), invalid_msg) from None
    if not num.is_finite() or num <= 0:
        raise Error(camel(key), invalid_msg)
    if not _PRICE_DECIMAL_RE.fullmatch(s):
        raise Error(camel(key), "价格最多支持 4 位小数")
    return num


def amount(v, key, zero=False):
    invalid_msg = "请填写非负金额" if zero else "请填写大于 0 的有效金额"
    if not isinstance(v, str):
        raise Error(camel(key), invalid_msg)
    s = v.strip()
    if not s or not _PLAIN_DECIMAL_RE.fullmatch(s):
        raise Error(camel(key), invalid_msg)
    try:
        num = D(s)
    except InvalidOperation:
        raise Error(camel(key), invalid_msg) from None
    if not num.is_finite() or (num < 0 if zero else num <= 0):
        raise Error(camel(key), invalid_msg)
    if not _MONEY_DECIMAL_RE.fullmatch(s):
        raise Error(camel(key), "金额最多支持 2 位小数")
    return num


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
        return d.weekday() < 5


_URL_USERINFO_RE = re.compile(r"(https?://)[^/\s'\"<>?#@]+@")
_URL_QUERY_RE = re.compile(r"(https?://[^\s'\"<>?]+)\?[^\s'\"<>]+")
_AUTH_HEADER_RE = re.compile(
    r"(?i)(['\"]?authorization['\"]?\s*[:=]\s*)"
    r"(?:"
    r"\"(?:\\.|[^\"])*\""
    r"|'(?:\\.|[^'])*'"
    r"|(?:digest|aws4-hmac-sha256)\s+(?:[\w.-]+\s*=\s*(?:\"(?:\\.|[^\"])*\"|'(?:\\.|[^'])*'|[^\s,;'\")}\]<>]+)"
    r"(?:\s*,\s*[\w.-]+\s*=\s*(?:\"(?:\\.|[^\"])*\"|'(?:\\.|[^'])*'|[^\s,;'\")}\]<>]+))*|[^\s,;'\")}\]<>]+)"
    r"|(?:bearer|basic|api[_-]?key|token)\s+(?:\[REDACTED\]|[^\s,;'\")}\]&<>]+)"
    r"|(?:\[REDACTED\]|[^\s,;'\")}\]&<>]+)"
    r")"
)
_BEARER_RE = re.compile(r"(?i)\b(bearer)\s+(?:\[REDACTED\]|[^\s,;'\")}\]<>]+)")
_KV_SECRET_RE = re.compile(
    r"(?i)(['\"]?(?:x-api-key|api[_-]?key|authorization|access[_-]?token|token|secret|"
    r"presigned_url|x-amz-signature|x-amz-credential|x-amz-security-token|"
    r"signature|sig)['\"]?\s*[:=]\s*)(?:\[REDACTED\]|\"(?:\\.|[^\"])*\"|'(?:\\.|[^'])*'|[^\s,;'\")}\]&<>]+)"
)
_AKIA_RE = re.compile(r"\bAKIA[0-9A-Z]{8,}\b")


def sanitize(text, extra_secrets=()):
    """Redact API keys, auth headers, tokens, URL userinfo, and presigned S3 query strings."""
    s = "" if text is None else str(text)
    for sec in extra_secrets or ():
        if sec and isinstance(sec, str) and len(sec) >= 4:
            s = s.replace(sec, "[REDACTED]")
    s = _URL_USERINFO_RE.sub(r"\1[REDACTED]@", s)
    s = _URL_QUERY_RE.sub(r"\1?[REDACTED]", s)
    s = _AUTH_HEADER_RE.sub(r"\1[REDACTED]", s)
    s = _BEARER_RE.sub(r"\1 [REDACTED]", s)
    s = _KV_SECRET_RE.sub(r"\1[REDACTED]", s)
    s = _AKIA_RE.sub("[REDACTED]", s)
    return s.strip()[:300]


class StageError(ValueError):
    """Structured, sanitized stage exception for sync/funnel observability."""

    def __init__(self, stage, detail, extra_secrets=()):
        self.stage = stage
        self.detail = sanitize(detail, extra_secrets=extra_secrets)
        super().__init__(f"[{stage}] {self.detail}")


def future_trading_days(m, day, count):
    """Return exactly `count` strictly increasing trading dates > `day`.

    Queries `trading_calendar` first; when THS official calendar ends at today,
    extrapolates future weekdays (Mon-Fri) excluding known closed holidays.
    """
    if count <= 0:
        return []
    known_open = [
        str(r[0])
        for r in m.execute(
            "select trade_date from trading_calendar where is_open and trade_date>? order by 1 limit ?",
            [day, count],
        ).fetchall()
    ]
    if len(known_open) >= count:
        return known_open[:count]
    cursor = date.fromisoformat(known_open[-1] if known_open else str(day))
    closed = {
        str(r[0])
        for r in m.execute(
            "select trade_date from trading_calendar where not is_open and trade_date>?",
            [cursor],
        ).fetchall()
    }
    dates = list(known_open)
    while len(dates) < count:
        cursor += timedelta(days=1)
        iso = cursor.isoformat()
        if cursor.weekday() < 5 and iso not in closed:
            dates.append(iso)
    return dates
