import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from itertools import batched
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import httpx

from app import db as db_mod
from app.config import secret
from app.db import TZ, D, StageError, market, money, rows, sanitize

INDEX = "a-share-index/"
SPECIAL = "a-share/special-data/"
BROAD = {"000001.SH": ("上证指数", "BROAD"), "000300.SH": ("沪深300", "BROAD")}
RETRY_DELAYS = (0, 0.5, 1.5, 3.0)
RETRY_AFTER_MAX_SEC = 10.0
THS_MIN_INTERVAL_SEC = 0.16
THS_MIN_INTERVAL_MAX_SEC = 5.0
INDEX_RETRY_COOLDOWNS = (1.5, 3.0)
INDEX_MAX_WORKERS = 2
INDEX_BISECT_MAX_REQUESTS = 24
INDEX_RETRY_BUDGET_SEC = 220.0
CONSTITUENTS_SYNC_BUDGET_SEC = 45.0
_DEADLINE_MIN_REMAINING_SEC = 0.05
LEADER_COLLAPSE_THRESHOLD = 20
LEADER_FALLBACK_MIN_SECTORS = 50
LEADER_FALLBACK_LOOKBACK_DAYS = 15
_SHANGHAI_OFFSET_MS = 8 * 60 * 60 * 1000
_LOG = logging.getLogger("my_stock")
_THROTTLE_LOCK = threading.Lock()
_LAST_REQUEST_AT = 0.0
_SINGLE_ATTEMPT_TLS = threading.local()
_BAD_CODE_RE = re.compile(r"(?<![A-Za-z0-9_])code=(3001|3004)(?!\d)")
_NON_BISECT_RE = re.compile(
    r"(?:\bHTTP\s*(?:429|5\d\d)\b|(?<![A-Za-z0-9_])code=(?:4001|5001|5002|5003)(?!\d)|同花顺未配置)",
    re.IGNORECASE,
)
_LEADER_RANKS_SQL = """with b as (select *,row_number() over(partition by index_code order by trade_date desc) n from index_daily_bars where trade_date<=? and index_type!='BROAD')
 select index_code,index_name,max(close) filter(n=1) latest,max(close) filter(n=6) p5,
 max(close) filter(n=11) p10,sum(turnover::decimal(24,2)) filter(n<=5) t5,sum(turnover::decimal(24,2)) t20
 from b where n<=20 group by 1,2 having count(*)=20 and max(trade_date)=?"""


class ThsApiError(ValueError):
    """Structured THS API error preserving business code and transport classification."""

    def __init__(
        self,
        message: str,
        *,
        ths_code: int | None = None,
        http_status: int | None = None,
        is_network: bool = False,
        is_budget_exceeded: bool = False,
    ) -> None:
        super().__init__(message)
        self.ths_code = ths_code
        self.http_status = http_status
        self.is_network = is_network
        self.is_budget_exceeded = is_budget_exceeded


@contextmanager
def _single_attempt_request():
    prev = bool(getattr(_SINGLE_ATTEMPT_TLS, "enabled", False))
    _SINGLE_ATTEMPT_TLS.enabled = True
    try:
        yield
    finally:
        _SINGLE_ATTEMPT_TLS.enabled = prev


def _current_deadline() -> float | None:
    return getattr(_SINGLE_ATTEMPT_TLS, "deadline_monotonic", None)


def _deadline_remaining(deadline: float | None = None) -> float | None:
    effective = _current_deadline() if deadline is None else deadline
    if effective is None:
        return None
    return effective - time.monotonic()


def _budget_error(message: str = "同花顺请求达到时间预算上限") -> ThsApiError:
    return ThsApiError(message, is_network=True, is_budget_exceeded=True)


@contextmanager
def _request_deadline(deadline_monotonic: float | None):
    prev = getattr(_SINGLE_ATTEMPT_TLS, "deadline_monotonic", None)
    if deadline_monotonic is None:
        effective = prev
    elif prev is None:
        effective = float(deadline_monotonic)
    else:
        effective = min(prev, float(deadline_monotonic))
    _SINGLE_ATTEMPT_TLS.deadline_monotonic = effective
    try:
        yield effective
    finally:
        _SINGLE_ATTEMPT_TLS.deadline_monotonic = prev


def _ths_extra_secrets(explicit_key: str | None = None) -> list[str]:
    secrets: list[str] = []
    if explicit_key:
        secrets.append(str(explicit_key))
    try:
        current_key = secret("ths_api_key")
        if current_key:
            key_str = str(current_key)
            if key_str not in secrets:
                secrets.append(key_str)
    except Exception:
        pass
    return secrets


def _sanitize_exc(exc: Exception, explicit_key: str | None = None) -> str:
    return sanitize(
        f"{type(exc).__name__}: {exc}",
        extra_secrets=_ths_extra_secrets(explicit_key),
    )


def _min_interval_sec() -> float:
    max_sec = float(THS_MIN_INTERVAL_MAX_SEC)
    raw = os.getenv("MY_STOCK_THS_MIN_INTERVAL_SEC")
    if raw is not None and raw.strip() != "":
        try:
            val = float(raw.strip())
            if math.isfinite(val):
                return min(max(0.0, val), max_sec)
        except ValueError:
            pass
    default_val = float(THS_MIN_INTERVAL_SEC)
    if not math.isfinite(default_val):
        return 0.16
    return min(max(0.0, default_val), max_sec)


def _throttle_wait() -> None:
    global _LAST_REQUEST_AT
    deadline = _current_deadline()
    interval = _min_interval_sec()
    if interval <= 0:
        if (
            deadline is not None
            and (deadline - time.monotonic()) <= _DEADLINE_MIN_REMAINING_SEC
        ):
            raise _budget_error()
        return
    with _THROTTLE_LOCK:
        now = time.monotonic()
        if deadline is not None:
            remaining = deadline - now
            if remaining <= _DEADLINE_MIN_REMAINING_SEC:
                raise _budget_error()
        target = max(now, _LAST_REQUEST_AT + interval)
        wait = target - now
        if deadline is not None:
            remaining = deadline - now
            if wait >= remaining or (remaining - wait) <= _DEADLINE_MIN_REMAINING_SEC:
                raise _budget_error()
        _LAST_REQUEST_AT = target
    if wait > 0:
        time.sleep(wait)
        if (
            deadline is not None
            and (deadline - time.monotonic()) <= _DEADLINE_MIN_REMAINING_SEC
        ):
            raise _budget_error()


def _parse_retry_after(resp) -> float | None:
    headers = getattr(resp, "headers", None)
    if not headers:
        return None
    raw = headers.get("Retry-After")
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    max_sec = float(RETRY_AFTER_MAX_SEC)
    try:
        val = float(text)
    except (TypeError, ValueError):
        val = None
    if val is not None:
        if not math.isfinite(val):
            return None
        return min(max(0.0, val), max_sec)
    try:
        dt = parsedate_to_datetime(text)
    except Exception:
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    delta = (dt.astimezone(timezone.utc) - datetime.now(timezone.utc)).total_seconds()
    if not math.isfinite(delta):
        return None
    return min(max(0.0, delta), max_sec)


def _is_bad_code_error(exc: Exception) -> bool:
    if isinstance(exc, (httpx.HTTPError, TimeoutError, ConnectionError, OSError)):
        return False
    if isinstance(exc, ThsApiError):
        if exc.is_network:
            return False
        if exc.http_status is not None and (
            exc.http_status == 429 or exc.http_status >= 500
        ):
            return False
        if exc.ths_code is not None:
            return exc.ths_code in (3001, 3004)
        return False
    msg = str(exc)
    if _NON_BISECT_RE.search(msg):
        return False
    return bool(_BAD_CODE_RE.search(msg))


def _extract_url_secrets(url):
    if not url or not isinstance(url, str):
        return []
    secrets = [url]
    try:
        parsed = urlsplit(url)
        for part in (parsed.username, parsed.password):
            if not part:
                continue
            for candidate in (part, unquote(part)):
                if candidate and candidate not in secrets:
                    secrets.append(candidate)
        for values in parse_qs(parsed.query).values():
            for v in values:
                if v and len(v) >= 4 and v not in secrets:
                    secrets.append(v)
    except Exception:
        pass
    return secrets


def _parse_date(value):
    if not value:
        return None
    if isinstance(value, date):
        return value
    s = str(value).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        try:
            return date.fromisoformat(s[:10])
        except ValueError:
            return None
    if len(s) == 8 and s.isdigit():
        try:
            return date.fromisoformat(s)
        except ValueError:
            return None
    return None


def get(path, **params):
    key = secret("ths_api_key")
    if not key:
        raise ValueError("同花顺未配置")
    is_snapshot = path.endswith("prices/snapshot")
    single_attempt = is_snapshot or bool(getattr(_SINGLE_ATTEMPT_TLS, "enabled", False))
    deadline = _current_deadline()
    delays = (0,) if single_attempt else RETRY_DELAYS
    timeout = 4 if is_snapshot else 15
    last_reason = "同花顺数据暂不可用"
    last_ths_code: int | None = None
    last_http_status: int | None = None
    last_is_network = False
    has_last_err = False
    next_delay: float | None = None
    for attempt, delay in enumerate(delays):
        sleep_sec = delay if next_delay is None else next_delay
        next_delay = None
        if sleep_sec > 0:
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if (
                    remaining <= 0
                    or sleep_sec >= remaining
                    or (remaining - sleep_sec) <= _DEADLINE_MIN_REMAINING_SEC
                ):
                    if has_last_err:
                        break
                    raise _budget_error()
            time.sleep(sleep_sec)
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= _DEADLINE_MIN_REMAINING_SEC:
                if has_last_err:
                    break
                raise _budget_error()
            effective_timeout: int | float = min(float(timeout), remaining)
        else:
            effective_timeout = timeout
        try:
            resp = httpx.get(
                "https://fuyao.aicubes.cn/api/" + path,
                params=params,
                headers={"X-api-key": key},
                timeout=effective_timeout,
            )
            if resp.status_code in (429, 502, 503, 504):
                last_reason = f"同花顺接口限流或异常(HTTP {resp.status_code})"
                last_http_status = resp.status_code
                last_ths_code = None
                last_is_network = False
                has_last_err = True
                if attempt < len(delays) - 1:
                    if resp.status_code == 429 and not single_attempt:
                        retry_after = _parse_retry_after(resp)
                        if retry_after is not None:
                            next_delay = retry_after
                    continue
                break
            resp.raise_for_status()
            r = resp.json()
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            last_reason = f"同花顺网络异常({type(exc).__name__}): {exc}"
            last_http_status = None
            last_ths_code = None
            last_is_network = True
            has_last_err = True
            if attempt < len(delays) - 1:
                continue
            break
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code if exc.response is not None else None
            code_label = status_code if status_code is not None else "unknown"
            raise ThsApiError(
                sanitize(
                    f"同花顺HTTP错误({code_label}): {exc}",
                    extra_secrets=_ths_extra_secrets(key),
                ),
                http_status=status_code,
            ) from None
        except Exception as exc:
            raise ThsApiError(
                sanitize(
                    f"同花顺响应解析失败({type(exc).__name__}): {exc}",
                    extra_secrets=_ths_extra_secrets(key),
                )
            ) from None

        biz_code = r.get("code")
        if biz_code == 0:
            return r.get("data")
        biz_msg = r.get("message", "")
        last_reason = f"同花顺接口错误(code={biz_code}): {biz_msg}"
        try:
            last_ths_code = int(biz_code) if biz_code is not None else None
        except (TypeError, ValueError):
            last_ths_code = None
        last_http_status = None
        last_is_network = False
        has_last_err = True
        if last_ths_code not in (4001, 5001, 5002, 5003):
            break
    raise ThsApiError(
        sanitize(last_reason, extra_secrets=_ths_extra_secrets(key)),
        ths_code=last_ths_code,
        http_status=last_http_status,
        is_network=last_is_network,
    )


def items(path, **params):
    data = get(path, **params)
    if not isinstance(data, dict):
        return []
    return data.get("item") or []


def _finite_double_expr(col):
    return f"CASE WHEN isfinite(CAST({col} AS DOUBLE)) THEN CAST({col} AS DOUBLE) END"


def _date_column_expr(col, col_type):
    t = str(col_type or "").upper()
    if "TIME ZONE" in t or "TIMESTAMPTZ" in t:
        return f"cast({col} at time zone 'Asia/Shanghai' as date)"
    return f"cast({col} as date)"


def backfill_calendar_from_bars(m):
    """Fill missing historical trading_calendar dates from daily_bars without overwriting official rows."""
    bounds = m.execute(
        "select min(trade_date), max(trade_date) from daily_bars"
    ).fetchone()
    if not bounds or bounds[0] is None or bounds[1] is None:
        return
    min_d, max_d = bounds[0], bounds[1]
    m.execute(
        "insert or ignore into trading_calendar(trade_date, is_open) "
        "select distinct trade_date, true from daily_bars"
    )
    m.execute(
        "insert or ignore into trading_calendar(trade_date, is_open) "
        "select cast(d as date), false "
        "from generate_series(?::date, ?::date, interval 1 day) t(d)",
        [min_d, max_d],
    )


def ingest(m, path, action=False):
    cols = {
        r[0]: r[1]
        for r in m.execute(
            "describe select * from read_parquet(?)", [str(path)]
        ).fetchall()
    }
    if not cols or "thscode" not in cols:
        raise ValueError("Parquet 缺少 thscode 列")

    if action:
        if "ex_date_ms" in cols:
            date_expr = f"cast(epoch_ms(cast(ex_date_ms as bigint) + {_SHANGHAI_OFFSET_MS}) as date)"
            date_not_null = "ex_date_ms is not null"
        elif "ex_date" in cols:
            date_expr = _date_column_expr("ex_date", cols["ex_date"])
            date_not_null = "ex_date is not null"
        else:
            raise ValueError("Parquet 缺少除权日期列")

        def adj_expr(col):
            return (
                f"coalesce({_finite_double_expr(col)}, 0.0)" if col in cols else "0.0"
            )

        m.execute("begin transaction")
        try:
            m.execute("delete from adjustment_factors")
            row = m.execute(
                f"""insert or replace into adjustment_factors
                select
                    cast(thscode as varchar),
                    {date_expr},
                    {adj_expr("dividend_per_share")},
                    {adj_expr("per_share_bonus")},
                    {adj_expr("allotment_ratio")},
                    {adj_expr("allotment_price")}
                from read_parquet(?)
                where thscode is not null and {date_not_null}""",
                [str(path)],
            ).fetchone()
            m.execute("commit")
        except Exception:
            try:
                m.execute("rollback")
            except Exception:
                pass
            raise
        m.execute("CHECKPOINT")
        return int(row[0]) if row and row[0] is not None else 0

    if "date_ms" in cols:
        date_expr = (
            f"cast(epoch_ms(cast(date_ms as bigint) + {_SHANGHAI_OFFSET_MS}) as date)"
        )
        date_not_null = "date_ms is not null"
    elif "trade_date" in cols:
        date_expr = _date_column_expr("trade_date", cols["trade_date"])
        date_not_null = "trade_date is not null"
    elif "date" in cols:
        date_expr = _date_column_expr("date", cols["date"])
        date_not_null = "date is not null"
    elif "time" in cols:
        date_expr = _date_column_expr("time", cols["time"])
        date_not_null = "time is not null"
    else:
        raise ValueError("Parquet 缺少交易日期列")

    open_col = "open_price" if "open_price" in cols else "open"
    high_col = "high_price" if "high_price" in cols else "high"
    low_col = "low_price" if "low_price" in cols else "low"
    close_col = "close_price" if "close_price" in cols else "close"
    for req_col in (open_col, high_col, low_col, close_col):
        if req_col not in cols:
            raise ValueError(f"Parquet 缺少价格列 {req_col}")

    vol_expr = (
        f"coalesce({_finite_double_expr('volume')}, 0.0)" if "volume" in cols else "0.0"
    )
    turn_expr = (
        f"coalesce({_finite_double_expr('turnover')}, 0.0)"
        if "turnover" in cols
        else "0.0"
    )
    adjusted_filter = (
        "and (adjusted = 'none' or adjusted is null)" if "adjusted" in cols else ""
    )

    bounds = m.execute(
        f"""select min(year(d)), max(year(d))
        from (
            select {date_expr} as d
            from read_parquet(?)
            where thscode is not null and {date_not_null}
        )""",
        [str(path)],
    ).fetchone()
    min_year, max_year = bounds if bounds else (None, None)

    base_sql = f"""insert or replace into daily_bars
        select
            cast(thscode as varchar),
            {date_expr},
            cast({open_col} as double),
            cast({high_col} as double),
            cast({low_col} as double),
            cast({close_col} as double),
            {vol_expr},
            {turn_expr}
        from read_parquet(?)
        where thscode is not null
          and {date_not_null}
          and {open_col} is not null
          and {high_col} is not null
          and {low_col} is not null
          and {close_col} is not null
          and isfinite(cast({open_col} as double))
          and isfinite(cast({high_col} as double))
          and isfinite(cast({low_col} as double))
          and isfinite(cast({close_col} as double))
          and cast({open_col} as double) > 0
          and cast({high_col} as double) > 0
          and cast({low_col} as double) > 0
          and cast({close_col} as double) > 0
          {adjusted_filter}"""

    rows_ingested = 0
    if min_year is not None and max_year is not None:
        if int(max_year) > int(min_year):
            for yr in range(int(min_year), int(max_year) + 1):
                row = m.execute(
                    base_sql
                    + f" and {date_expr} >= make_date(?, 1, 1)"
                    + f" and {date_expr} <= make_date(?, 12, 31)",
                    [str(path), yr, yr],
                ).fetchone()
                if row and row[0] is not None:
                    rows_ingested += int(row[0])
                m.execute("CHECKPOINT")
        else:
            row = m.execute(base_sql, [str(path)]).fetchone()
            if row and row[0] is not None:
                rows_ingested = int(row[0])
            m.execute("CHECKPOINT")

    backfill_calendar_from_bars(m)
    m.execute("CHECKPOINT")
    return rows_ingested


def needs_full_daily_sync(m, day):
    last, distinct_days = m.execute(
        "select max(trade_date), count(distinct trade_date) from daily_bars"
    ).fetchone()
    if not last or distinct_days < 250:
        return True
    adj_count = m.execute("select count(*) from adjustment_factors").fetchone()[0]
    if adj_count == 0:
        return True
    target = date.fromisoformat(str(day))
    last_d = last if isinstance(last, date) else date.fromisoformat(str(last))
    if last_d >= target:
        return False
    open_gap = m.execute(
        "select count(*) from trading_calendar where is_open and trade_date>? and trade_date<=?",
        [last_d, target],
    ).fetchone()[0]
    if open_gap > 7:
        return True
    natural_gap = (target - last_d).days
    if natural_gap > 11:
        cal_min = m.execute("select min(trade_date) from trading_calendar").fetchone()[
            0
        ]
        if cal_min is None or last_d < cal_min:
            return True
        cal_days = m.execute(
            "select count(*) from trading_calendar where trade_date>? and trade_date<=?",
            [last_d, target],
        ).fetchone()[0]
        if cal_days < natural_gap:
            return True
    return False


def _cleanup_duckdb_tmp(tmp_dir: Path):
    if not tmp_dir.is_dir():
        return
    for entry in tmp_dir.iterdir():
        try:
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
        except OSError:
            pass


def _ingest_in_subprocess(
    parquet_path: Path, action: bool, stage: str, extra_secrets=()
):
    backend_dir = Path(__file__).resolve().parents[2]
    data_dir = db_mod.data()
    db_path = data_dir / "market.duckdb"
    tmp_dir = data_dir / ".duckdb_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    timeout_sec = float(os.getenv("MY_STOCK_DUCKDB_INGEST_TIMEOUT_SEC", "300"))
    if (left := _deadline_remaining()) is not None:
        timeout_sec = min(timeout_sec, max(0.01, left))
    payload = json.dumps(
        {
            "db_path": str(db_path),
            "parquet_path": str(parquet_path),
            "action": bool(action),
            "temp_dir": str(tmp_dir),
        }
    )
    with db_mod.market_ingest_guard():
        try:
            proc = subprocess.Popen(
                [sys.executable, "-B", "-m", "app.workers.parquet_ingest_runner"],
                cwd=str(backend_dir),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                try:
                    stdout, stderr = proc.communicate(payload, timeout=timeout_sec)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                    detail = sanitize(
                        f"行情入库子进程超时({timeout_sec:g}s)",
                        extra_secrets=extra_secrets,
                    )
                    _LOG.error("[%s] %s", stage, detail)
                    raise StageError(stage, detail) from None
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
            if proc.returncode != 0:
                err_text = (stderr or stdout or "").strip()
                detail = sanitize(
                    f"行情入库子进程失败(exit={proc.returncode}): {err_text}",
                    extra_secrets=extra_secrets,
                )
                _LOG.error("[%s] %s", stage, detail)
                raise StageError(stage, detail)
            lines = [ln for ln in (stdout or "").splitlines() if ln.strip()]
            if not lines:
                detail = "行情入库子进程未返回有效结果"
                _LOG.error("[%s] %s", stage, detail)
                raise StageError(stage, detail)
            return json.loads(lines[-1])
        finally:
            _cleanup_duckdb_tmp(tmp_dir)


def download(kind):
    stage = (
        "eod_sync:adjustment_factors"
        if kind == "adjustment-factors"
        else "eod_sync:daily_bars"
    )
    extra_secrets = []
    tmp_path = None
    try:
        payload = get("dump/market-dumps/" + kind + "/download-url") or {}
        url = payload.get("presigned_url", "")
        extra_secrets = _extract_url_secrets(url)
        if not isinstance(url, str) or not url.startswith("https://"):
            raise ValueError("无效的下载链接")
        with tempfile.NamedTemporaryFile(suffix=".parquet", delete=False) as f:
            tmp_path = Path(f.name)
            with httpx.stream(
                "GET",
                url,
                timeout=httpx.Timeout(max(0.01, min(15.0, left)))
                if (left := _deadline_remaining()) is not None
                else httpx.Timeout(connect=15.0, read=240.0, write=30.0, pool=15.0),
            ) as res:
                res.raise_for_status()
                try:
                    chunks = res.iter_bytes(chunk_size=1024 * 1024)
                except TypeError:
                    chunks = res.iter_bytes()
                for chunk in chunks:
                    if (left := _deadline_remaining()) is not None and left <= 0:
                        raise TimeoutError("行情同步超时")
                    f.write(chunk)
            f.flush()
        is_action = kind == "adjustment-factors"
        use_subprocess = (
            kind in ("daily-k", "adjustment-factors")
            and db_mod.market is db_mod._DEFAULT_MARKET
            and market is db_mod._DEFAULT_MARKET
        )
        if use_subprocess:
            _ingest_in_subprocess(
                tmp_path,
                action=is_action,
                stage=stage,
                extra_secrets=extra_secrets,
            )
        else:
            market_fn = (
                market if market is not db_mod._DEFAULT_MARKET else db_mod.market
            )
            with market_fn() as m:
                ingest(m, str(tmp_path), is_action)
    except StageError:
        raise
    except Exception as exc:
        detail = sanitize(
            f"行情文件同步失败({type(exc).__name__}): {exc}",
            extra_secrets=extra_secrets,
        )
        _LOG.error("[%s] %s", stage, detail)
        raise StageError(stage, detail) from None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


_DEFAULT_DOWNLOAD = download


def calendar():
    from pypinyin import Style, lazy_pinyin

    raw_days = items("a-share/calendar/trading-days")
    days = []
    for i in raw_days:
        d = _parse_date(i.get("date"))
        if d is None and i.get("date_ms") is not None:
            d = dayof(i["date_ms"])
        if d is not None:
            days.append(d)

    all_tickers = []
    offset = 0
    limit = 10000
    for _ in range(10):
        params = dict(asset_type="a-share", limit=limit)
        if offset:
            params["offset"] = offset
        page = items("meta/tickers/list", **params)
        if not page:
            break
        all_tickers.extend(page)
        if len(page) < limit:
            break
        offset += limit

    with market() as m:
        if days:
            m.execute(
                "insert or replace into trading_calendar select unnest(?::date[]),true",
                [days],
            )
            m.execute(
                "insert or ignore into trading_calendar select d,false from generate_series(?::date,?::date,interval 1 day) t(d)",
                [min(days), max(days)],
            )
        records = []
        for i in all_tickers:
            code = i.get("ticker")
            name = i.get("name")
            thscode = i.get("thscode")
            if not code or not name or not thscode:
                continue
            board = next(
                (
                    b
                    for prefixes, b in [
                        (("60", "00"), "MAIN"),
                        (("300", "301"), "CHINEXT"),
                        (("688",), "STAR"),
                        (("8", "92", "4"), "BSE"),
                    ]
                    if code.startswith(prefixes)
                ),
                None,
            )
            if board:
                list_d = _parse_date(i.get("list_date"))
                records.append(
                    [
                        thscode,
                        code,
                        name,
                        "".join(lazy_pinyin(name, style=Style.FIRST_LETTER)).upper(),
                        board,
                        list_d.isoformat() if list_d else None,
                        "ST" in name.upper(),
                        "退" in name,
                    ]
                )
        if records:
            m.execute("begin")
            try:
                m.executemany(
                    "insert or replace into dim_stocks values (?,?,?,?,?,?,?,?,current_timestamp)",
                    records,
                )
                m.execute("commit")
            except Exception:
                try:
                    m.execute("rollback")
                except Exception:
                    pass
                raise


def ms(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=TZ).timestamp() * 1000)


def dayof(v):
    return datetime.fromtimestamp(v / 1000, TZ).date()


def _notice_date(item):
    d = _parse_date(item.get("date"))
    if d is not None:
        return d
    raw_time = item.get("time")
    if raw_time is not None:
        try:
            ts = float(raw_time)
            if ts > 1e12:
                ts /= 1000.0
            return datetime.fromtimestamp(ts, TZ).date()
        except (ValueError, TypeError, OSError):
            return None
    return None


def notices(thscode, day):
    cursor = "0"
    target_day = date.fromisoformat(day)
    since = target_day - timedelta(days=90)
    output = []
    for _ in range(5):
        if not cursor:
            break
        r = get("news/notice/list", thscode=thscode, ctime=cursor, limit=100) or {}
        page = r.get("items") or []
        for i in page:
            d = _notice_date(i)
            if d is None:
                continue
            if d < since:
                return output
            if d <= target_day:
                output.append(i)
        next_cursor = r.get("next_ctime")
        if not page or not next_cursor or cursor == next_cursor:
            break
        cursor = str(next_cursor)
    return output


def news(thscode):
    output = []
    for path, params in [
        ("news/notice/list", dict(limit=10)),
        ("news/stock/timeline-list", dict(offset="first", size=10)),
    ]:
        try:
            r = get(path, thscode=thscode, **params) or {}
            for i in r.get("items") or []:
                published = i.get("date")
                if not published and isinstance(i.get("publish_time_ms"), (int, float)):
                    published = datetime.fromtimestamp(
                        i["publish_time_ms"] / 1000, TZ
                    ).isoformat()
                if not published or not i.get("title"):
                    continue
                title = re.sub(r"https?://\S+", "", str(i["title"]))
                summary = i.get("summary")
                output.append(
                    dict(
                        id=str(
                            i.get("seq")
                            or i.get("id")
                            or i.get("notice_id")
                            or published + title
                        ),
                        publishedAt=published,
                        title=title,
                        plainInterpretation=re.sub(r"https?://\S+", "", summary)
                        if isinstance(summary, str)
                        else "",
                    )
                )
        except Exception:
            continue
    return sorted(output, key=lambda r: r["publishedAt"], reverse=True)


def risk_history(r):
    try:
        return json.loads(r["risk_summary"]).get("history", {})
    except (ValueError, AttributeError, TypeError):
        return {}


def fundamentals(m, codes, day):
    unique_codes = list(dict.fromkeys(c for c in codes if c))
    if not unique_codes:
        return set()

    cutoff_ms = ms(day) + 86400000
    values = {}
    failed_codes = set()
    for group in batched(unique_codes, 100):
        try:
            for i in items("a-share/valuations/snapshot", thscodes=",".join(group)):
                if i.get("thscode"):
                    values[i["thscode"]] = i
        except Exception as exc:
            failed_codes.update(group)
            _LOG.warning(
                "[funnel:fundamentals] 估值快照批查询降级: %s",
                _sanitize_exc(exc),
            )

    profits = {}

    deadline = _current_deadline()

    def fetch_income_batch(group):
        with _request_deadline(deadline):
            return income(group)

    def income(group):
        try:
            return (
                True,
                group,
                items(
                    "a-share/financials/income-statements-batch",
                    thscodes=",".join(group),
                    period="quarterly",
                    limit=4,
                ),
            )
        except Exception as exc:
            _LOG.warning(
                "[funnel:fundamentals] 利润表批查询降级: %s",
                _sanitize_exc(exc),
            )
            return False, group, []

    sem = threading.Semaphore(4)

    def fetch_notice_one(code):
        with sem, _request_deadline(deadline):
            try:
                rows_notice = notices(code, day)
                titles = " ".join(str(n.get("title") or "") for n in rows_notice)
                return code, (
                    bool(re.search("预亏|预计亏损|首亏|续亏", titles)),
                    bool(re.search("立案|违规减持|减持违规", titles)),
                )
            except Exception as exc:
                _LOG.warning(
                    "[funnel:fundamentals] 个股公告查询降级 code=%s err=%s",
                    code,
                    _sanitize_exc(exc),
                )
                return code, None

    with ThreadPoolExecutor(max_workers=4) as pool:
        for ok, group, batch_items in pool.map(
            fetch_income_batch, batched(unique_codes, 10)
        ):
            if not ok:
                failed_codes.update(group)
                continue
            for f in batch_items:
                code = f.get("thscode")
                if not code:
                    continue
                valid_reports = [
                    x
                    for x in (f.get("item") or [])
                    if x.get("report_date_ms") is not None
                    and x["report_date_ms"] < cutoff_ms
                ]
                if not valid_reports:
                    profits[code] = None
                    continue
                latest = max(valid_reports, key=lambda x: x["report_date_ms"])
                profits[code] = latest.get("net_profit")

        notice_results = dict(pool.map(fetch_notice_one, unique_codes))

    records = []
    for code in unique_codes:
        notice_flags = notice_results.get(code)
        if notice_flags is None:
            failed_codes.add(code)
            continue
        if code in failed_codes:
            continue
        has_loss_warning, has_regulatory_risk = notice_flags
        v = values.get(code, {})
        records.append(
            [
                code,
                v.get("pe_ttm"),
                v.get("pb_mrq"),
                None,
                profits.get(code),
                has_loss_warning,
                has_regulatory_risk,
                "",
                day,
            ]
        )

    if records:
        # Preserve the dated safety facts before replacing the latest snapshot.
        prior = {
            r["thscode"]: r
            for r in rows(
                m,
                "select * from stock_fundamental_risks where thscode in (select unnest(?::varchar[]))",
                unique_codes,
            )
        }
        for record in records:
            if old := prior.get(record[0]):
                history = risk_history(old)
                if str(old["updated_at"]) < day:
                    history[str(old["updated_at"])] = [
                        old[k]
                        for k in (
                            "latest_net_profit",
                            "has_loss_warning",
                            "has_regulatory_risk",
                        )
                    ]
                record[7] = json.dumps({"history": history}, separators=(",", ":"))
        m.execute("begin")
        try:
            m.executemany(
                "insert or replace into stock_fundamental_risks values (?,?,?,?,?,?,?,?,?)",
                records,
            )
            m.execute("commit")
        except Exception:
            try:
                m.execute("rollback")
            except Exception:
                pass
            raise
    return failed_codes


def indexes(m, day):
    started_at = time.monotonic()
    deadline = min(
        started_at + float(INDEX_RETRY_BUDGET_SEC), _current_deadline() or float("inf")
    )
    catalog = BROAD.copy()
    for tag, kind in [("industry", "INDUSTRY"), ("cn_concept", "CONCEPT")]:
        try:
            with _request_deadline(deadline):
                _throttle_wait()
                catalog.update(
                    {
                        i["thscode"]: (i["name"], kind)
                        for i in items(INDEX + "catalog/ths-index-list", tag=tag)
                        if i.get("thscode") and i.get("name")
                    }
                )
        except Exception as exc:
            _LOG.warning(
                "[eod_sync:indexes] 拉取板块目录降级 tag=%s err=%s",
                tag,
                _sanitize_exc(exc),
            )

    existing = {
        r[0]: (r[1], r[2])
        for r in m.execute(
            "select index_code, count(*), max(trade_date) from index_daily_bars where trade_date<=? group by 1",
            [day],
        ).fetchall()
    }
    target_d = date.fromisoformat(day)
    day_start_ms = ms(day)
    end_ms = day_start_ms + 86400000 - 1

    def window_start(group):
        incremental = True
        for code in group:
            cnt, last_d = existing.get(code, (0, None))
            if cnt < 25 or last_d is None or (target_d - last_d).days > 10:
                incremental = False
                break
        lookback = 15 if incremental else 120
        return day_start_ms - lookback * 86400000

    broad_codes = list(BROAD)
    other_codes = [c for c in catalog if c not in BROAD]

    def fetch_group_raw(group):
        _throttle_wait()
        series_list = items(
            INDEX + "prices/historical-batch",
            thscodes=",".join(group),
            interval="1d",
            start=window_start(group),
            end=end_ms,
        )
        batch_records = []
        for series in series_list:
            code = series.get("thscode")
            if not code or code not in catalog:
                continue
            for i in series.get("item") or []:
                if i.get("date_ms") is None or i.get("close_price") is None:
                    continue
                batch_records.append(
                    [
                        code,
                        *catalog[code],
                        dayof(i["date_ms"]),
                        *[
                            i.get(k)
                            for k in (
                                "open_price",
                                "high_price",
                                "low_price",
                                "close_price",
                                "volume",
                                "turnover",
                            )
                        ],
                    ]
                )
        return batch_records

    bisect_lock = threading.Lock()
    bisect_used = 0
    bisect_budget_warned = False

    def _budget_exceeded() -> bool:
        return (deadline - time.monotonic()) <= _DEADLINE_MIN_REMAINING_SEC

    def _consume_bisect_budget() -> bool:
        nonlocal bisect_used, bisect_budget_warned
        with bisect_lock:
            if bisect_used >= INDEX_BISECT_MAX_REQUESTS:
                should_warn = not bisect_budget_warned
                bisect_budget_warned = True
                if should_warn:
                    _LOG.warning(
                        "[eod_sync:indexes] %s",
                        sanitize(
                            f"板块指数二分拆批请求预算已耗尽，停止继续拆批 budget={INDEX_BISECT_MAX_REQUESTS}",
                            extra_secrets=_ths_extra_secrets(),
                        ),
                    )
                return False
            bisect_used += 1
            return True

    def _fetch_with_bisect(group):
        if _budget_exceeded() or not _consume_bisect_budget():
            return [], list(group)
        try:
            with _request_deadline(deadline), _single_attempt_request():
                return fetch_group_raw(group), []
        except Exception as exc:
            if len(group) <= 1:
                _LOG.warning(
                    "[eod_sync:indexes] 单板块指数补拉失败 code=%s err=%s",
                    group[0] if group else "",
                    _sanitize_exc(exc),
                )
                return [], list(group)
            if not _is_bad_code_error(exc):
                _LOG.warning(
                    "[eod_sync:indexes] 二分探测遇非坏代码异常，立即停止拆批 size=%d err=%s",
                    len(group),
                    _sanitize_exc(exc),
                )
                return [], list(group)
            return _bisect_children(group)

    def _bisect_children(group):
        mid = len(group) // 2
        left_recs, left_failed = _fetch_with_bisect(group[:mid])
        right_recs, right_failed = _fetch_with_bisect(group[mid:])
        return left_recs + right_recs, left_failed + right_failed

    with _request_deadline(deadline):
        all_records = fetch_group_raw(broad_codes)
    groups = [tuple(g) for g in batched(other_codes, 10)]
    ok_batches = 0
    failed_batches = 0
    retried_batches = 0
    round1_budget_skipped = 0
    failed_codes: list[str] = []
    pending_groups: list[tuple[tuple[str, ...], Exception]] = []

    if groups:
        round1_warn_lock = threading.Lock()
        round1_budget_warned = False

        def _fetch_round1(group):
            nonlocal round1_budget_warned
            if _budget_exceeded():
                with round1_warn_lock:
                    should_warn = not round1_budget_warned
                    round1_budget_warned = True
                if should_warn:
                    _LOG.warning(
                        "[eod_sync:indexes] %s",
                        sanitize(
                            f"板块指数首轮拉取达到时间预算上限，跳过剩余排队批次 budget={float(INDEX_RETRY_BUDGET_SEC):g}s",
                            extra_secrets=_ths_extra_secrets(),
                        ),
                    )
                return (
                    False,
                    group,
                    [],
                    _budget_error("板块指数首轮拉取达到时间预算上限"),
                    True,
                )
            try:
                with _request_deadline(deadline):
                    return True, group, fetch_group_raw(group), None, False
            except Exception as exc:
                return False, group, [], exc, False

        with ThreadPoolExecutor(max_workers=INDEX_MAX_WORKERS) as pool:
            for ok, group, batch_records, exc, skipped in pool.map(
                _fetch_round1, groups
            ):
                if ok:
                    all_records.extend(batch_records)
                    ok_batches += 1
                else:
                    if skipped:
                        round1_budget_skipped += 1
                    else:
                        _LOG.warning(
                            "[eod_sync:indexes] 板块指数首轮批量拉取失败，加入补拉队列 size=%d err=%s",
                            len(group),
                            _sanitize_exc(exc),
                        )
                    pending_groups.append((group, exc))

    cooldowns = tuple(INDEX_RETRY_COOLDOWNS)
    for round_idx, cooldown in enumerate(cooldowns):
        if not pending_groups:
            break
        if _budget_exceeded():
            _LOG.warning(
                "[eod_sync:indexes] %s",
                sanitize(
                    f"板块指数补拉达到时间预算上限，停止后续重试 remaining={len(pending_groups)} skipped_round1={round1_budget_skipped} budget={float(INDEX_RETRY_BUDGET_SEC):g}s",
                    extra_secrets=_ths_extra_secrets(),
                ),
            )
            break
        if cooldown > 0:
            remaining = deadline - time.monotonic()
            if remaining <= cooldown + _DEADLINE_MIN_REMAINING_SEC:
                _LOG.warning(
                    "[eod_sync:indexes] %s",
                    sanitize(
                        f"板块指数补拉剩余预算不足冷却等待，停止后续重试 remaining={len(pending_groups)} skipped_round1={round1_budget_skipped} budget={float(INDEX_RETRY_BUDGET_SEC):g}s",
                        extra_secrets=_ths_extra_secrets(),
                    ),
                )
                break
            time.sleep(cooldown)
        is_last_round = round_idx == len(cooldowns) - 1
        next_pending: list[tuple[tuple[str, ...], Exception]] = []
        for group, prev_exc in pending_groups:
            if _budget_exceeded():
                next_pending.append((group, prev_exc))
                continue
            retried_batches += 1
            if _is_bad_code_error(prev_exc):
                if len(group) > 1:
                    recs, bad = _bisect_children(group)
                    all_records.extend(recs)
                    if bad:
                        failed_batches += 1
                        failed_codes.extend(bad)
                    else:
                        ok_batches += 1
                else:
                    _LOG.warning(
                        "[eod_sync:indexes] 单板块指数命中坏代码，跳过重试 code=%s err=%s",
                        group[0] if group else "",
                        _sanitize_exc(prev_exc),
                    )
                    failed_batches += 1
                    failed_codes.extend(group)
                continue
            try:
                with _request_deadline(deadline), _single_attempt_request():
                    batch_records = fetch_group_raw(group)
                all_records.extend(batch_records)
                ok_batches += 1
            except Exception as exc:
                if _is_bad_code_error(exc) and len(group) > 1:
                    _LOG.warning(
                        "[eod_sync:indexes] 板块指数命中坏代码，执行二分拆批 size=%d round=%d err=%s",
                        len(group),
                        round_idx + 1,
                        _sanitize_exc(exc),
                    )
                    recs, bad = _bisect_children(group)
                    all_records.extend(recs)
                    if bad:
                        failed_batches += 1
                        failed_codes.extend(bad)
                    else:
                        ok_batches += 1
                elif is_last_round:
                    _LOG.warning(
                        "[eod_sync:indexes] 板块指数最终补拉失败 codes=%s err=%s",
                        ",".join(group),
                        _sanitize_exc(exc),
                    )
                    failed_batches += 1
                    failed_codes.extend(group)
                else:
                    next_pending.append((group, exc))
        pending_groups = next_pending

    for group, _exc in pending_groups:
        failed_batches += 1
        failed_codes.extend(group)

    if all_records:
        m.execute("begin")
        try:
            m.executemany(
                "insert or replace into index_daily_bars values (?,?,?,?,?,?,?,?,?,?)",
                all_records,
            )
            m.execute("commit")
        except Exception:
            try:
                m.execute("rollback")
            except Exception:
                pass
            raise

    synced_today = m.execute(
        "select count(distinct index_code) from index_daily_bars where trade_date=? and index_type!='BROAD'",
        [day],
    ).fetchone()[0]
    has_issue = bool(failed_codes) or (
        len(other_codes) >= LEADER_COLLAPSE_THRESHOLD
        and synced_today < LEADER_COLLAPSE_THRESHOLD
    )
    log_fn = _LOG.warning if has_issue else _LOG.info
    log_fn(
        "[eod_sync:indexes] 板块指数同步完成 day=%s catalog_total=%d ok_batches=%d/%d retried_batches=%d failed_batches=%d failed_codes=%d synced_today=%d",
        day,
        len(catalog),
        ok_batches,
        len(groups),
        retried_batches,
        failed_batches,
        len(failed_codes),
        synced_today,
    )


def leaders(m, day, hot, refresh=False):
    ranks = rows(m, _LEADER_RANKS_SQL, day, day)
    if len(ranks) < LEADER_COLLAPSE_THRESHOLD:
        min_fallback = (
            date.fromisoformat(day) - timedelta(days=LEADER_FALLBACK_LOOKBACK_DAYS)
        ).isoformat()
        cand_dates = [
            str(r[0])
            for r in m.execute(
                "select distinct trade_date from index_daily_bars "
                "where trade_date>=? and trade_date<? and index_type!='BROAD' "
                "order by trade_date desc",
                [min_fallback, day],
            ).fetchall()
        ]
        for cand_day in cand_dates:
            cand_ranks = rows(m, _LEADER_RANKS_SQL, cand_day, cand_day)
            if len(cand_ranks) >= LEADER_FALLBACK_MIN_SECTORS:
                _LOG.warning(
                    "[eod_sync:leaders] 当日有效板块数坍塌，回退至近%d自然日内前序完整交易日 day=%s collapsed_count=%d fallback_day=%s fallback_count=%d",
                    LEADER_FALLBACK_LOOKBACK_DAYS,
                    day,
                    len(ranks),
                    cand_day,
                    len(cand_ranks),
                )
                ranks = cand_ranks
                break
    for row in ranks:
        p, p5, p10, t5, t20 = (
            D(str(row[k] or 0)) for k in ("latest", "p5", "p10", "t5", "t20")
        )
        row["score"] = (
            100 * (p / p5 + p / p10 - 2) + 4 * t5 / t20 if p5 and p10 and t20 else D(0)
        )
    ranks = sorted(ranks, key=lambda row: (-row["score"], row["index_code"]))[:20]

    if refresh and ranks:
        constituents_deadline = min(
            time.monotonic() + float(CONSTITUENTS_SYNC_BUDGET_SEC),
            _current_deadline() or float("inf"),
        )
        constituents_budget_hit = False

        def _constituents_budget_exceeded() -> bool:
            return (
                constituents_deadline - time.monotonic()
            ) <= _DEADLINE_MIN_REMAINING_SEC

        def _sync_constituent(code, name):
            _throttle_wait()
            stocks = [
                i["thscode"]
                for i in items(INDEX + "constituents/ths-stock-list", thscode=code)
                if i.get("thscode")
            ]
            if stocks:
                m.execute("delete from sector_constituents where sector_code=?", [code])
                m.execute(
                    "insert or replace into sector_constituents select ?,?,unnest(?::varchar[]),?",
                    [code, name, stocks, day],
                )

        failed_sectors: list[tuple[str, str, Exception]] = []
        for idx, sector in enumerate(ranks):
            code, name = sector["index_code"], sector["index_name"]
            if _constituents_budget_exceeded():
                constituents_budget_hit = True
                budget_exc = _budget_error("板块成分股同步达到时间预算上限")
                skipped_count = len(ranks) - idx
                for rem_sector in ranks[idx:]:
                    failed_sectors.append(
                        (rem_sector["index_code"], rem_sector["index_name"], budget_exc)
                    )
                _LOG.warning(
                    "[eod_sync:indexes] %s",
                    sanitize(
                        f"板块成分股首轮同步达到时间预算上限，跳过剩余板块并回退本地缓存 day={day} skipped={skipped_count} budget={float(CONSTITUENTS_SYNC_BUDGET_SEC):g}s",
                        extra_secrets=_ths_extra_secrets(),
                    ),
                )
                break
            try:
                with _request_deadline(constituents_deadline):
                    _sync_constituent(code, name)
            except Exception as exc:
                failed_sectors.append((code, name, exc))

        for cooldown in tuple(INDEX_RETRY_COOLDOWNS):
            if not failed_sectors:
                break
            if _constituents_budget_exceeded():
                constituents_budget_hit = True
                _LOG.warning(
                    "[eod_sync:indexes] %s",
                    sanitize(
                        f"板块成分股补拉达到时间预算上限，停止后续重试并回退本地缓存 day={day} remaining={len(failed_sectors)} budget={float(CONSTITUENTS_SYNC_BUDGET_SEC):g}s",
                        extra_secrets=_ths_extra_secrets(),
                    ),
                )
                break
            if cooldown > 0:
                remaining = constituents_deadline - time.monotonic()
                if remaining <= cooldown + _DEADLINE_MIN_REMAINING_SEC:
                    constituents_budget_hit = True
                    _LOG.warning(
                        "[eod_sync:indexes] %s",
                        sanitize(
                            f"板块成分股补拉剩余预算不足冷却等待，停止后续重试并回退本地缓存 day={day} remaining={len(failed_sectors)} budget={float(CONSTITUENTS_SYNC_BUDGET_SEC):g}s",
                            extra_secrets=_ths_extra_secrets(),
                        ),
                    )
                    break
                time.sleep(cooldown)
            still_failed: list[tuple[str, str, Exception]] = []
            for retry_idx, (code, name, _prev_exc) in enumerate(failed_sectors):
                if _constituents_budget_exceeded():
                    constituents_budget_hit = True
                    still_failed.extend(failed_sectors[retry_idx:])
                    _LOG.warning(
                        "[eod_sync:indexes] %s",
                        sanitize(
                            f"板块成分股补拉达到时间预算上限，中止本轮剩余重试 day={day} remaining={len(failed_sectors) - retry_idx} budget={float(CONSTITUENTS_SYNC_BUDGET_SEC):g}s",
                            extra_secrets=_ths_extra_secrets(),
                        ),
                    )
                    break
                try:
                    with (
                        _request_deadline(constituents_deadline),
                        _single_attempt_request(),
                    ):
                        _sync_constituent(code, name)
                except Exception as exc:
                    still_failed.append((code, name, exc))
            failed_sectors = still_failed

        if failed_sectors:
            for code, _name, exc in failed_sectors:
                _LOG.warning(
                    "[eod_sync:indexes] 板块成分股同步降级，回退本地缓存 code=%s err=%s",
                    code,
                    _sanitize_exc(exc),
                )
            _LOG.warning(
                "[eod_sync:indexes] %s",
                sanitize(
                    f"板块成分股补拉存在降级 day={day} total={len(ranks)} failed_count={len(failed_sectors)} budget_hit={constituents_budget_hit}",
                    extra_secrets=_ths_extra_secrets(),
                ),
            )

    weighted = []
    for sector in ranks:
        code, name = sector["index_code"], sector["index_name"]
        members = {
            r[0]
            for r in m.execute(
                "select thscode from sector_constituents where sector_code=?",
                [code],
            ).fetchall()
        }
        if members:
            weighted.append(
                (
                    sector["score"] + D(100) * len(hot & members) / len(members),
                    name,
                    members,
                )
            )
    result = {}
    for score, name, members in sorted(weighted, reverse=True)[:10]:
        for code in members:
            result.setdefault(code, (name, score))
    return result


def sync_dumps(day):
    try:
        calendar()
    except StageError:
        raise
    except Exception as exc:
        raise StageError("eod_sync:calendar", f"{type(exc).__name__}: {exc}") from None

    with market() as m:
        full = needs_full_daily_sync(m, day)

    try:
        download("daily-k" if full else "daily-k-10d")
    except StageError:
        raise
    except Exception as exc:
        raise StageError(
            "eod_sync:daily_bars", f"{type(exc).__name__}: {exc}"
        ) from None

    try:
        download("adjustment-factors")
    except StageError:
        raise
    except Exception as exc:
        raise StageError(
            "eod_sync:adjustment_factors", f"{type(exc).__name__}: {exc}"
        ) from None

    if download is not _DEFAULT_DOWNLOAD:
        with market() as m:
            backfill_calendar_from_bars(m)


def sync_extras(day):
    try:
        up = get(SPECIAL + "limit-up-pool", size=200, date_ms=ms(day)) or {}
        all_up = list(up.get("item") or [])
        pages = min(int((up.get("pagination") or {}).get("pages") or 1), 50)
        for page in range(2, pages + 1):
            all_up += items(
                SPECIAL + "limit-up-pool", size=200, page=page, date_ms=ms(day)
            )
        down_resp = get(SPECIAL + "limit-down-pool", date_ms=ms(day)) or {}
        down = int((down_resp.get("pagination") or {}).get("total") or 0)
        hot_items = items(SPECIAL + "hot-stock-list", period="day", limit=100)
        hot = {
            i["thscode"]
            for i in all_up + hot_items
            if isinstance(i, dict) and i.get("thscode")
        }
    except StageError:
        raise
    except Exception as exc:
        raise StageError(
            "eod_sync:limit_pools", f"{type(exc).__name__}: {exc}"
        ) from None

    try:
        with market() as m:
            indexes(m, day)
            main = leaders(m, day, hot, True)
    except StageError:
        raise
    except Exception as exc:
        raise StageError("eod_sync:indexes", f"{type(exc).__name__}: {exc}") from None

    return (
        main,
        {
            i["thscode"]
            for i in all_up
            if i.get("thscode") and int(i.get("continue_day_cnt") or 0) >= 2
        },
        (len(all_up), down),
    )


def sync_with_fallback(day, allow_fallback=False):
    sync_dumps(day)
    effective_day = day
    if allow_fallback:
        with market() as m:
            has_day = m.execute(
                "select count(*) from daily_bars where trade_date=?", [day]
            ).fetchone()[0]
            if not has_day:
                latest = m.execute(
                    "select max(trade_date) from daily_bars where trade_date<=?", [day]
                ).fetchone()[0]
                if latest is not None:
                    effective_day = str(latest)
                    _LOG.info(
                        "[eod_sync:daily_bars] 当日日K尚未就绪，回退交易日 %s -> %s",
                        day,
                        effective_day,
                    )
    main, streak, limits = sync_extras(effective_day)
    return effective_day, main, streak, limits


def sync(day):
    sync_dumps(day)
    return sync_extras(day)


_DEFAULT_SYNC = sync


def snapshot(codes):
    unique_codes = list(dict.fromkeys(c for c in codes if c))
    if not unique_codes:
        return {}
    result = {}
    for group in batched(unique_codes, 100):
        for i in items("a-share/prices/snapshot", thscodes=",".join(group)):
            thscode = i.get("thscode")
            last_price = i.get("last_price")
            if thscode and last_price is not None and D(str(last_price)) > 0:
                chg = i.get("price_change_ratio_pct")
                result[thscode] = (money(last_price), money(0 if chg is None else chg))
    return result


def eastmoney(codes):
    secids = ",".join(("1." if c.endswith(".SH") else "0.") + c[:6] for c in codes)
    r = (
        httpx.get(
            "https://push2.eastmoney.com/api/qt/ulist.np/get",
            params=dict(secids=secids, fields="f12,f2,f3", fltt=2),
            timeout=4,
        )
        .raise_for_status()
        .json()
    )
    mapping = {c[:6]: c for c in codes}
    return {
        mapping[i["f12"]]: (money(i["f2"]), money(i["f3"]))
        for i in r["data"]["diff"]
        if i["f2"] != "-" and D(str(i["f2"])) > 0
    }
