import email.utils
import hashlib
import logging
import re
import threading
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

import httpx

from app import config
from app.db import (
    TZ,
    D,
    db,
    market,
    money,
    now,
    one,
    rows,
    sanitize,
    stamp,
    today,
    update,
)

_LOG = logging.getLogger("my_stock")

THS_BASE_URL = "https://fuyao.aicubes.cn/api/"
THS_RETRY_DELAYS = (0.5, 1.5, 3.0)
SEC_BACKOFF_DELAYS = (10.0, 30.0, 60.0)
SEC_FEED_URL = (
    "https://www.sec.gov/cgi-bin/browse-edgar"
    "?action=getcurrent&type=8-K&company=&dateb=&owner=include&start=0&count=40&output=atom"
)
YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
)
BROWSER_HEADERS = {
    "User-Agent": BROWSER_USER_AGENT,
}
YAHOO_HEADERS = {
    "User-Agent": BROWSER_USER_AGENT,
    "Accept": "application/json",
}
RSS_MAX_BYTES = 5 * 1024 * 1024
RSS_HEADERS = {
    "User-Agent": BROWSER_USER_AGENT,
    "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
}
EASTMONEY_DATACENTER_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
THS_FLASH_TAG_IDS = (
    (21103, "A股"),
    (33775, "期货"),
    (21111, "异动"),
    (21107, "美股"),
)

# Explicit blacklist of THS internal/client-only paths (STRICTLY FORBIDDEN)
THS_FORBIDDEN_EXACT = frozenset(
    {
        "news/events/search",
        "a-share-index/baseinfo/new-concepts",
        "futures/fundamentals/indicators-historical",
    }
)
THS_FORBIDDEN_PREFIXES = (
    "capital-flow/",
    "capital-flow",
    "news/events/search",
    "a-share-index/baseinfo/new-concepts",
    "futures/fundamentals/indicators-historical",
)

# Explicit whitelist of authorized THS public paths
THS_PUBLIC_WHITELIST = frozenset(
    {
        # Futures public domain
        "futures/contracts/main-continuous-list",
        "futures/prices/daily",
        "futures/prices/intraday",
        "futures/warehouse-receipts/historical",
        "futures/basis/main-continuous-latest",
        "futures/basis/historical",
        # News public domain
        "news/flash/list",
        "news/flash/refresh",
        "news/topic/hot-list",
        "news/anomaly/analysis",
        "news/stock/timeline-list",
        "news/notice/list",
        "news/notice/detail",
        "news/article/detail",
        # A-share institution & sector public domain
        "a-share/special-data/dragon-tiger-stock-institution",
        "a-share-index/catalog/ths-index-list",
        "a-share-index/constituents",
        "a-share-index/constituents/latest",
        "a-share-index/constituents/ths-stock-list",
        "a-share-index/prices/daily",
        "a-share-index/prices/historical",
        "a-share-index/prices/historical-batch",
        "a-share-index/prices/snapshot",
        "a-share/financials/income-statements-batch",
        "a-share/valuations/snapshot",
    }
)

# Core domestic futures varieties tracked via THS public API
CORE_THS_FUTURES = (
    ("AU0", "沪金主连", "元/克"),
    ("AG0", "沪银主连", "元/千克"),
    ("CU0", "沪铜主连", "元/吨"),
    ("AL0", "沪铝主连", "元/吨"),
    ("AO0", "氧化铝主连", "元/吨"),
    ("LC0", "碳酸锂主连", "元/吨"),
    ("SC0", "原油主连", "元/桶"),
    ("RB0", "螺纹钢主连", "元/吨"),
    ("FG0", "玻璃主连", "元/吨"),
    ("SA0", "纯碱主连", "元/吨"),
    ("RU0", "橡胶主连", "元/吨"),
    ("LH0", "生猪主连", "元/吨"),
    ("EC0", "集运欧线主连", "点"),
)

# Core global Yahoo symbols
YAHOO_COMMODITIES = (
    ("GC=F", "纽约黄金", "美元/盎司"),
    ("SI=F", "纽约白银", "美元/盎司"),
    ("HG=F", "美铜", "美元/磅"),
    ("ALI=F", "外盘铝", "美元/吨"),
    ("CL=F", "WTI原油", "美元/桶"),
    ("BZ=F", "布伦特原油", "美元/桶"),
    ("NG=F", "天然气", "美元/百万英热"),
)

YAHOO_MACRO_SYMBOLS = (
    "CNH=X",
    "DX-Y.NYB",
    "^TNX",
    "^HXC",
    "HSTECH.HK",
    "^SOX",
)

SOURCE_DISPLAY_NAMES = {
    "YAHOO": "Yahoo Finance（外盘/汇率/美股）",
    "SEC_EDGAR": "SEC EDGAR Form 8-K",
    "RSS": "全球权威财经与科技官网 RSS",
    "THS_FUTURES": "同花顺公开期货/资讯/机构",
    "AKSHARE": "AKShare 公开日历与现货",
}

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class ThsForbiddenPathError(ValueError):
    """Raised when code attempts to access a forbidden or non-whitelisted THS path."""


class ThsQuotaError(ValueError):
    """Raised on THS biz code 2004 (quota/auth exhausted) to abort immediately."""


def _normalize_ths_path(path: str) -> str:
    if not isinstance(path, str):
        raise ThsForbiddenPathError("同花顺接口路径必须为字符串")
    cleaned = path.strip().split("?", 1)[0].strip("/")
    if cleaned.startswith("https://") or cleaned.startswith("http://"):
        parts = cleaned.split("/api/", 1)
        cleaned = parts[1].strip("/") if len(parts) == 2 else cleaned
    if cleaned.startswith("api/"):
        cleaned = cleaned[4:].strip("/")
    return cleaned


def assert_public_ths_path(path: str) -> str:
    """Strictly block THS client-only endpoints and allow only whitelisted public paths."""
    normalized = _normalize_ths_path(path)
    if (
        normalized in THS_FORBIDDEN_EXACT
        or any(
            normalized == prefix or normalized.startswith(prefix)
            for prefix in THS_FORBIDDEN_PREFIXES
        )
        or normalized not in THS_PUBLIC_WHITELIST
    ):
        _LOG.warning(
            "[radar:ths_guard] 拦截受禁或未授权同花顺接口路径: %s", sanitize(normalized)
        )
        raise ThsForbiddenPathError(
            f"禁止调用同花顺端内专用或未授权公开白名单接口: {normalized}"
        )
    return normalized


def record_source_health(
    source_key: str,
    status: str,
    message: str,
    *,
    latency_ms: int | None = None,
    ok: bool | None = None,
    conn=None,
):
    """Update radar_source_health row safely and idempotently."""
    display_name = SOURCE_DISPLAY_NAMES.get(source_key, source_key)
    ts = stamp()
    msg = sanitize(message)

    def _apply(c):
        existing = one(
            c,
            "select * from radar_source_health where source_key=?",
            source_key,
        )
        if not existing:
            c.execute(
                """insert into radar_source_health
                (source_key, display_name, status, last_ok_at, last_error_at,
                 consecutive_failures, latency_ms, message, updated_at)
                values (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    source_key,
                    display_name,
                    status,
                    ts if ok is True else None,
                    ts if ok is False else None,
                    0
                    if ok is True or status == "PAUSED"
                    else (1 if ok is False else 0),
                    latency_ms,
                    msg,
                    ts,
                ),
            )
            return
        failures = existing["consecutive_failures"]
        last_ok = existing["last_ok_at"]
        last_err = existing["last_error_at"]
        if ok is True:
            failures = 0
            last_ok = ts
        elif ok is False:
            failures = int(failures or 0) + 1
            last_err = ts
        elif status == "PAUSED":
            failures = 0
        update(
            c,
            "radar_source_health",
            dict(
                display_name=display_name,
                status=status,
                last_ok_at=last_ok,
                last_error_at=last_err,
                consecutive_failures=failures,
                latency_ms=latency_ms
                if latency_ms is not None
                else existing["latency_ms"],
                message=msg,
                updated_at=ts,
            ),
            "source_key=?",
            source_key,
        )

    if conn is not None:
        _apply(conn)
    else:
        with db(True) as c:
            _apply(c)


def ths_public_get(
    path: str,
    params: dict | None = None,
    *,
    sleep_fn=time.sleep,
    http_get=None,
    timeout: float = 15.0,
    record_health: bool = True,
):
    """Call a THS public endpoint with path guard, 4001/5xxx exponential retry, and 2004 immediate abort."""
    safe_path = assert_public_ths_path(path)
    key = config.secret("ths_api_key")
    if not key:
        raise ValueError("同花顺未配置")
    getter = http_get or httpx.get
    last_reason = "同花顺公开接口暂不可用"
    start = time.monotonic()

    def _record(
        status: str,
        message: str,
        *,
        latency_ms: int | None = None,
        ok: bool | None = None,
    ):
        if record_health:
            record_source_health(
                "THS_FUTURES", status, message, latency_ms=latency_ms, ok=ok
            )

    for attempt in range(len(THS_RETRY_DELAYS) + 1):
        if attempt > 0:
            sleep_fn(THS_RETRY_DELAYS[attempt - 1])
        try:
            resp = getter(
                THS_BASE_URL + safe_path,
                params=params or {},
                headers={"X-api-key": key},
                timeout=timeout,
            )
            if resp.status_code in (429, 500, 502, 503, 504):
                last_reason = f"同花顺接口异常(HTTP {resp.status_code})"
                if attempt < len(THS_RETRY_DELAYS):
                    continue
                break
            resp.raise_for_status()
            payload = resp.json()
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            last_reason = f"同花顺网络异常({type(exc).__name__})"
            if attempt < len(THS_RETRY_DELAYS):
                continue
            break
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code if exc.response is not None else "unknown"
            msg = sanitize(f"同花顺HTTP错误({code})", extra_secrets=[key])
            _record("DEGRADED", msg, ok=False)
            raise ValueError(msg) from None
        except Exception as exc:
            msg = sanitize(
                f"同花顺响应解析失败({type(exc).__name__})", extra_secrets=[key]
            )
            _record("DEGRADED", msg, ok=False)
            raise ValueError(msg) from None

        biz_code = payload.get("code")
        if biz_code == 0:
            latency_ms = int((time.monotonic() - start) * 1000)
            _record("UP", "同花顺公开接口连通正常", latency_ms=latency_ms, ok=True)
            return payload.get("data")
        biz_msg = sanitize(payload.get("message", ""), extra_secrets=[key])
        if biz_code == 2004:
            msg = f"同花顺配额或权限不足(code=2004): {biz_msg or '已中止本轮采集'}"
            _record("DEGRADED", msg, ok=False)
            raise ThsQuotaError(msg)
        last_reason = f"同花顺接口错误(code={biz_code}): {biz_msg}"
        if biz_code == 4001 or (isinstance(biz_code, int) and 5000 <= biz_code < 6000):
            if attempt < len(THS_RETRY_DELAYS):
                continue
        break

    msg = sanitize(last_reason, extra_secrets=[key])
    _record("DEGRADED", msg, ok=False)
    raise ValueError(msg)


def _extract_list(data) -> list[dict]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for k in ("items", "item", "list", "records", "data"):
            val = data.get(k)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


def _to_float(val) -> float | None:
    if val is None or val == "":
        return None
    try:
        num = float(val)
        return num if num == num and abs(num) != float("inf") else None
    except (ValueError, TypeError):
        return None


def _to_date_str(val) -> str | None:
    if not val:
        return None
    if isinstance(val, date):
        return val.isoformat()
    s = str(val).strip()
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    try:
        ts = float(s)
        if ts > 1e12:
            ts /= 1000.0
        return datetime.fromtimestamp(ts, TZ).date().isoformat()
    except (ValueError, TypeError, OSError):
        return None


def fetch_ths_futures(
    trade_date: str | None = None,
    *,
    sleep_fn=time.sleep,
    http_get=None,
) -> list[dict]:
    """Fetch domestic futures main-continuous prices, 5d warehouse receipts, and basis via THS public API."""
    day = trade_date or today()
    if not config.secret("ths_api_key"):
        record_source_health(
            "THS_FUTURES", "PAUSED", "同花顺 API Key 未配置，跳过国内期货采集"
        )
        return []

    contracts_data = ths_public_get(
        "futures/contracts/main-continuous-list",
        sleep_fn=sleep_fn,
        http_get=http_get,
    )
    contract_items = _extract_list(contracts_data)
    core_map = {code: (name, unit) for code, name, unit in CORE_THS_FUTURES}
    matched_contracts = []
    matched_prefixes: set[str] = set()
    for item in contract_items:
        vcode = str(
            item.get("variety_code") or item.get("ticker") or item.get("code") or ""
        ).upper()
        thscode = str(item.get("thscode") or "").upper()
        for prefix in core_map:
            if prefix in matched_prefixes:
                continue
            base = prefix.rstrip("0")
            if (
                vcode in (prefix, base)
                or thscode.startswith(prefix)
                or thscode.startswith(base + ".")
                or thscode.startswith(base + "L")
            ):
                matched_prefixes.add(prefix)
                matched_contracts.append(
                    (
                        thscode or f"{prefix}.SHF",
                        prefix,
                        core_map[prefix][0],
                        core_map[prefix][1],
                    )
                )
                break

    if not matched_contracts:
        return []

    basis_map: dict[str, dict] = {}
    basis_by_ticker: dict[str, dict] = {}
    try:
        basis_data = ths_public_get(
            "futures/basis/main-continuous-latest",
            sleep_fn=sleep_fn,
            http_get=http_get,
        )
        for item in _extract_list(basis_data):
            th = str(item.get("thscode") or "").upper()
            tk = str(item.get("ticker") or item.get("variety_code") or "").upper()
            if th:
                basis_map[th] = item
            if tk:
                basis_by_ticker[tk] = item
    except ThsQuotaError:
        raise
    except Exception as exc:
        _LOG.warning("[radar:ths_futures] 基差查询降级: %s", sanitize(str(exc)))

    results = []
    duck_records = []
    start_day = (date.fromisoformat(day) - timedelta(days=120)).isoformat()

    for thscode, vcode, vname, unit in matched_contracts:
        try:
            daily_data = ths_public_get(
                "futures/prices/daily",
                {"thscode": thscode},
                sleep_fn=sleep_fn,
                http_get=http_get,
            )
            bars = _extract_list(daily_data)
        except ThsQuotaError:
            raise
        except Exception as exc:
            _LOG.warning(
                "[radar:ths_futures] 日K查询降级 %s: %s", thscode, sanitize(str(exc))
            )
            continue

        receipt_map = {}
        try:
            rec_data = ths_public_get(
                "futures/warehouse-receipts/historical",
                {
                    "thscode": thscode,
                    "start_date": start_day,
                    "end_date": day,
                },
                sleep_fn=sleep_fn,
                http_get=http_get,
            )
            for r in _extract_list(rec_data):
                d_str = _to_date_str(
                    r.get("date") or r.get("trade_date") or r.get("date_ms")
                )
                raw_qty = r.get("amount")
                if raw_qty is None:
                    raw_qty = r.get("warehouse_receipt")
                if raw_qty is None:
                    raw_qty = r.get("receipt")
                if raw_qty is None:
                    raw_qty = r.get("total")
                qty = _to_float(raw_qty)
                if d_str and qty is not None:
                    receipt_map[d_str] = qty
        except ThsQuotaError:
            raise
        except Exception as exc:
            _LOG.warning(
                "[radar:ths_futures] 仓单查询降级 %s: %s", vcode, sanitize(str(exc))
            )

        parsed_bars = []
        basis_item = basis_map.get(thscode) or basis_by_ticker.get(
            vcode.rstrip("0"), {}
        )
        raw_basis = basis_item.get("close_basis")
        if raw_basis is None:
            raw_basis = basis_item.get("settle_basis")
        if raw_basis is None:
            raw_basis = basis_item.get("basis")
        if raw_basis is None:
            raw_basis = basis_item.get("basis_value")
        latest_basis = _to_float(raw_basis)

        raw_prev_basis = basis_item.get("average_close_basis")
        if raw_prev_basis is None:
            raw_prev_basis = basis_item.get("average_settle_basis")
        if raw_prev_basis is None:
            raw_prev_basis = basis_item.get("prev_5d_basis")
        if raw_prev_basis is None:
            raw_prev_basis = basis_item.get("basis_5d_ago")
        prev_basis = _to_float(raw_prev_basis)

        for b in bars:
            d_str = _to_date_str(
                b.get("timestamp")
                or b.get("date")
                or b.get("trade_date")
                or b.get("date_ms")
            )
            close = _to_float(
                b.get("close_price")
                if b.get("close_price") is not None
                else b.get("close")
            )
            if not d_str or close is None or close <= 0:
                continue
            open_p = _to_float(
                b.get("open_price")
                if b.get("open_price") is not None
                else b.get("open")
            )
            high_p = _to_float(
                b.get("high_price")
                if b.get("high_price") is not None
                else b.get("high")
            )
            low_p = _to_float(
                b.get("low_price") if b.get("low_price") is not None else b.get("low")
            )
            parsed_bars.append(
                dict(
                    trade_date=d_str,
                    open=open_p or close,
                    high=high_p or close,
                    low=low_p or close,
                    close=close,
                    volume=_to_float(b.get("volume")) or 0.0,
                    open_interest=_to_float(b.get("open_interest")) or 0.0,
                    warehouse_receipt=receipt_map.get(d_str),
                    basis=latest_basis if d_str == day else None,
                )
            )
            duck_records.append(
                [
                    thscode,
                    vcode,
                    vname,
                    d_str,
                    parsed_bars[-1]["open"],
                    parsed_bars[-1]["high"],
                    parsed_bars[-1]["low"],
                    close,
                    parsed_bars[-1]["volume"],
                    parsed_bars[-1]["open_interest"],
                    receipt_map.get(d_str),
                    latest_basis if d_str == day else None,
                ]
            )

        if not parsed_bars:
            continue
        parsed_bars.sort(key=lambda x: x["trade_date"])
        latest = parsed_bars[-1]
        prev1 = parsed_bars[-2]["close"] if len(parsed_bars) >= 2 else None
        prev5 = (
            parsed_bars[-6]["close"]
            if len(parsed_bars) >= 6
            else (parsed_bars[0]["close"] if len(parsed_bars) >= 2 else None)
        )
        high60 = max(x["close"] for x in parsed_bars[-60:])
        chg_1d = ((latest["close"] / prev1) - 1.0) * 100.0 if prev1 else None
        chg_5d = ((latest["close"] / prev5) - 1.0) * 100.0 if prev5 else None

        receipt_dates = sorted(receipt_map)
        rec_5d_chg = None
        if len(receipt_dates) >= 2:
            cur_rec = receipt_map[receipt_dates[-1]]
            ref_idx = max(0, len(receipt_dates) - 6)
            ref_rec = receipt_map[receipt_dates[ref_idx]]
            if ref_rec and ref_rec > 0:
                rec_5d_chg = ((cur_rec - ref_rec) / ref_rec) * 100.0

        results.append(
            dict(
                trade_date=latest["trade_date"],
                symbol=vcode,
                thscode=thscode,
                name=vname,
                market_source="THS_FUTURES",
                latest_price=money(latest["close"]),
                unit=unit,
                change_1d_pct=money(chg_1d) if chg_1d is not None else None,
                change_5d_pct=money(chg_5d) if chg_5d is not None else None,
                is_60d_high=latest["close"] >= high60 and len(parsed_bars) >= 5,
                receipt_5d_change_pct=money(rec_5d_chg)
                if rec_5d_chg is not None
                else None,
                basis_value=money(latest_basis) if latest_basis is not None else None,
                basis_strengthened=(
                    latest_basis is not None
                    and latest_basis > 0
                    and (prev_basis is None or latest_basis >= prev_basis)
                ),
                data_delayed=False,
            )
        )

    if duck_records:
        try:
            with market() as m:
                m.executemany(
                    """insert or replace into futures_daily_bars
                    (thscode, variety_code, variety_name, trade_date, open, high, low, close,
                     volume, open_interest, warehouse_receipt, basis)
                    values (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    duck_records,
                )
        except Exception as exc:
            _LOG.warning(
                "[radar:ths_futures] 写入 futures_daily_bars 失败: %s",
                sanitize(str(exc)),
            )

    return results


def _normalize_ths_pub_time(raw) -> str:
    if raw is None or raw == "":
        return stamp()
    if isinstance(raw, (int, float)):
        ts = float(raw)
        if ts > 1e12:
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts, TZ).isoformat(timespec="seconds")
        except (ValueError, OSError, OverflowError):
            return stamp()
    s = str(raw).strip()
    if not s:
        return stamp()
    if s.isdigit():
        return _normalize_ths_pub_time(int(s))
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ)
        return dt.astimezone(TZ).isoformat(timespec="seconds")
    except ValueError:
        return stamp()


def fetch_ths_news(
    mode: str = "FULL",
    *,
    topic_limit: int = 10,
    trade_date: str | None = None,
    sleep_fn=time.sleep,
    http_get=None,
) -> list[dict]:
    """Fetch public THS flash/topic/anomaly news items strictly aligned with Financial-API docs."""
    if not config.secret("ths_api_key"):
        return []
    end_day = trade_date or today()
    begin_day = (date.fromisoformat(end_day) - timedelta(days=2)).isoformat()
    safe_topic_limit = min(max(int(topic_limit), 1), 10)

    endpoints: list[tuple[str, str, str, dict]] = [
        (
            "news/flash/list",
            "THS_FLASH",
            f"同花顺快讯({tag_label})",
            {"tag_id": tag_id, "seq": "0"},
        )
        for tag_id, tag_label in THS_FLASH_TAG_IDS
    ]
    if mode != "INTRADAY":
        endpoints.extend(
            [
                (
                    "news/topic/hot-list",
                    "THS_TOPIC",
                    "同花顺热门专题",
                    {"limit": safe_topic_limit},
                ),
                (
                    "news/anomaly/analysis",
                    "THS_ANOMALY",
                    "同花顺异动解读",
                    {"begin_date": begin_day, "end_date": end_day},
                ),
            ]
        )

    items_out: list[dict] = []
    seen_ext_ids: set[str] = set()
    for path, src_type, src_name, params in endpoints:
        try:
            data = ths_public_get(path, params, sleep_fn=sleep_fn, http_get=http_get)
        except ThsQuotaError:
            raise
        except Exception as exc:
            _LOG.warning("[radar:ths_news] 拉取 %s 降级: %s", path, sanitize(str(exc)))
            continue
        for raw in _extract_list(data):
            if src_type == "THS_ANOMALY":
                kw_list = [
                    str(k).strip()
                    for k in (raw.get("key_word_list") or [])
                    if str(k).strip()
                ]
                tag_name = str(raw.get("tag_name") or "").strip()
                content = str(
                    raw.get("analysis_content")
                    or raw.get("summary")
                    or raw.get("content")
                    or ""
                ).strip()
                title = str(raw.get("title") or "").strip()
                if not title:
                    if kw_list:
                        prefix = f"【{tag_name}】" if tag_name else ""
                        title = f"{prefix}{' / '.join(kw_list[:3])}"
                    elif content:
                        title = content[:60]
                snippet = content or title
                pub = _normalize_ths_pub_time(
                    raw.get("first_publish_time")
                    or raw.get("create_time")
                    or raw.get("last_anomaly_time")
                    or raw.get("published_at")
                )
                raw_id = raw.get("analysis_id") or raw.get("id")
                src_url = raw.get("link_url") or raw.get("url") or raw.get("link")
            elif src_type == "THS_TOPIC":
                title = str(raw.get("title") or raw.get("topic_name") or "").strip()
                chain = str(raw.get("propagation_chain") or "").strip()
                snippet = str(
                    raw.get("summary") or raw.get("content") or chain or title
                ).strip()
                pub = _normalize_ths_pub_time(
                    raw.get("source_updated_at")
                    or raw.get("source_created_at")
                    or raw.get("published_at")
                )
                raw_id = raw.get("id")
                src_url = raw.get("url") or raw.get("link")
            else:
                title = str(raw.get("title") or "").strip()
                snippet = str(
                    raw.get("summary")
                    or raw.get("content")
                    or raw.get("digest")
                    or title
                ).strip()
                pub = _normalize_ths_pub_time(
                    raw.get("create_time_ms")
                    or raw.get("update_time_ms")
                    or raw.get("published_at")
                    or raw.get("publish_time")
                )
                raw_id = raw.get("id") or raw.get("seq")
                src_url = raw.get("encoded_url") or raw.get("url") or raw.get("link")

            if not title:
                continue
            ext_id = str(
                raw_id
                or hashlib.sha256(f"{src_type}:{title}:{pub}".encode()).hexdigest()[:24]
            )
            full_ext_id = f"{src_type}:{ext_id}"
            if full_ext_id in seen_ext_ids:
                continue
            seen_ext_ids.add(full_ext_id)
            items_out.append(
                dict(
                    external_id=full_ext_id,
                    source_type=src_type,
                    source_name=src_name,
                    published_at=pub,
                    original_title=title,
                    original_snippet=snippet[:1200],
                    source_url=src_url or None,
                )
            )
    return items_out


def fetch_ths_index_constituents(
    index_code: str,
    *,
    sleep_fn=time.sleep,
    http_get=None,
    timeout: float = 8.0,
    record_health: bool = False,
) -> list[dict]:
    """Fetch current constituent stocks for a single THS sector/concept index."""
    if not index_code or (not config.secret("ths_api_key") and http_get is None):
        return []
    data = ths_public_get(
        "a-share-index/constituents/ths-stock-list",
        {"thscode": index_code.strip().upper()},
        sleep_fn=sleep_fn,
        http_get=http_get,
        timeout=timeout,
        record_health=record_health,
    )
    out = []
    for item in _extract_list(data):
        th = str(item.get("thscode") or "").strip().upper()
        ticker = str(item.get("ticker") or (th[:6] if th else "")).strip()
        if th:
            out.append(
                dict(
                    thscode=th,
                    code=ticker,
                    name=str(item.get("name") or "").strip(),
                )
            )
    return out


def fetch_ths_institution_net_buy(
    thscodes: list[str],
    trade_date: str | None = None,
    *,
    sleep_fn=time.sleep,
    http_get=None,
) -> dict[str, str]:
    """Fetch 5-day dragon-tiger institution net buy via THS public endpoint."""
    if not thscodes or not config.secret("ths_api_key"):
        return {}
    day = trade_date or today()
    start_day = (date.fromisoformat(day) - timedelta(days=10)).isoformat()
    totals: dict[str, D] = {}
    try:
        data = ths_public_get(
            "a-share/special-data/dragon-tiger-stock-institution",
            {"start_date": start_day, "end_date": day},
            sleep_fn=sleep_fn,
            http_get=http_get,
        )
        wanted = set(thscodes)
        for row in _extract_list(data):
            th = str(row.get("thscode") or "").upper()
            if th not in wanted:
                continue
            net = _to_float(row.get("institution_net_buy") or row.get("net_buy_amount"))
            if net is not None:
                totals[th] = totals.get(th, D("0")) + D(str(net))
    except ThsQuotaError:
        raise
    except Exception as exc:
        _LOG.warning("[radar:ths_inst] 龙虎榜机构查询降级: %s", sanitize(str(exc)))
    return {k: money(v) for k, v in totals.items()}


# =============================================================================
# Yahoo Finance Free Keyless Adapter
# =============================================================================


def fetch_yahoo_symbol(
    symbol: str,
    *,
    http_get=None,
    sleep_fn=time.sleep,
    timeout: float = 10.0,
) -> dict | None:
    """Fetch single Yahoo Finance symbol via v8 chart API (10s timeout, 1 retry)."""
    getter = http_get or httpx.get
    url = YAHOO_CHART_URL.format(symbol=symbol)
    for attempt in range(2):
        if attempt > 0:
            sleep_fn(0.5)
        try:
            resp = getter(
                url,
                params={"range": "3mo", "interval": "1d"},
                headers=YAHOO_HEADERS,
                timeout=timeout,
            )
            resp.raise_for_status()
            payload = resp.json()
            chart = (payload.get("chart") or {}).get("result") or []
            if not chart:
                continue
            res0 = chart[0]
            meta = res0.get("meta") or {}
            quote = ((res0.get("indicators") or {}).get("quote") or [{}])[0]
            raw_closes = quote.get("close") or []
            closes = [
                c for c in (_to_float(v) for v in raw_closes) if c is not None and c > 0
            ]
            latest = _to_float(meta.get("regularMarketPrice")) or (
                closes[-1] if closes else None
            )
            if latest is None:
                continue
            prev1 = _to_float(meta.get("chartPreviousClose"))
            if len(closes) >= 2:
                prev1 = closes[-2]
            prev5 = (
                closes[-6]
                if len(closes) >= 6
                else (closes[0] if len(closes) >= 2 else None)
            )
            high60 = max(closes[-60:]) if closes else latest
            chg_1d = ((latest / prev1) - 1.0) * 100.0 if prev1 and prev1 > 0 else None
            chg_5d = ((latest / prev5) - 1.0) * 100.0 if prev5 and prev5 > 0 else None
            chg_bp = (latest - prev1) * 100.0 if prev1 is not None else None
            return dict(
                symbol=symbol,
                latest_price=latest,
                prev_close=prev1,
                change_1d_pct=chg_1d,
                change_5d_pct=chg_5d,
                change_bp=chg_bp,
                is_60d_high=bool(closes and len(closes) >= 5 and latest >= high60),
                updated_at=stamp(),
                data_delayed=False,
            )
        except Exception as exc:
            _LOG.warning(
                "[radar:yahoo] 拉取 %s 失败(attempt=%s): %s",
                symbol,
                attempt + 1,
                sanitize(str(exc)),
            )
    return None


def fetch_yahoo_bundle(
    symbols: list[str],
    *,
    http_get=None,
    sleep_fn=time.sleep,
) -> dict[str, dict]:
    """Fetch multiple Yahoo symbols with single-symbol isolation and health tracking."""
    start = time.monotonic()
    out: dict[str, dict] = {}
    failed = []
    for sym in dict.fromkeys(symbols):
        item = fetch_yahoo_symbol(sym, http_get=http_get, sleep_fn=sleep_fn)
        if item is not None:
            out[sym] = item
        else:
            failed.append(sym)
    latency_ms = int((time.monotonic() - start) * 1000)
    if out and not failed:
        record_source_health(
            "YAHOO",
            "UP",
            f"Yahoo Finance 正常，成功采集 {len(out)} 个品种",
            latency_ms=latency_ms,
            ok=True,
        )
    elif out and failed:
        record_source_health(
            "YAHOO",
            "DEGRADED",
            f"Yahoo Finance 部分超时/暂缺（失败 {len(failed)}/{len(symbols)}：{','.join(failed[:3])}）",
            latency_ms=latency_ms,
            ok=False,
        )
    else:
        record_source_health(
            "YAHOO",
            "DEGRADED",
            "Yahoo Finance 暂不可用，已降级保留上次缓存并标数据延迟",
            latency_ms=latency_ms,
            ok=False,
        )
    return out


# =============================================================================
# SEC EDGAR Form 8-K Official Adapter (<= 5 req/s Token Bucket + Compliance UA)
# =============================================================================


def is_valid_sec_user_agent(ua: str | None) -> bool:
    """Validate SEC compliant User-Agent containing descriptive app name + valid email."""
    if not isinstance(ua, str):
        return False
    text = ua.strip()
    if not text:
        return False
    match = _EMAIL_RE.search(text)
    if not match:
        return False
    remainder = (text[: match.start()] + text[match.end() :]).strip(" ()<>[]-_,;")
    return bool(remainder)


class TokenBucketLimiter:
    """Thread-safe strict rate limiter enforcing <= rate_per_sec requests."""

    def __init__(
        self, rate_per_sec: float = 5.0, clock_fn=time.monotonic, sleep_fn=time.sleep
    ):
        self.min_interval = 1.0 / float(rate_per_sec)
        self._clock = clock_fn
        self._sleep = sleep_fn
        self._lock = threading.Lock()
        self._next_allowed = None

    def acquire(self):
        with self._lock:
            now_t = self._clock()
            if self._next_allowed is None:
                self._next_allowed = now_t + self.min_interval
                return 0.0
            wait = self._next_allowed - now_t
            if wait > 0:
                self._sleep(wait)
                now_t = self._clock()
                # When using mocked clocks that don't advance during sleep, anchor from scheduled time
                base = max(now_t, self._next_allowed)
            else:
                base = now_t
            self._next_allowed = base + self.min_interval
            return max(0.0, wait)


_DEFAULT_SEC_LIMITER = TokenBucketLimiter(rate_per_sec=5.0)


def fetch_sec_8k(
    sec_enabled: bool,
    sec_user_agent: str,
    *,
    http_get=None,
    sleep_fn=time.sleep,
    limiter: TokenBucketLimiter | None = None,
    feed_url: str = SEC_FEED_URL,
    timeout: float = 15.0,
) -> list[dict]:
    """Fetch SEC EDGAR Form 8-K Atom feed with compliance User-Agent, <=5 req/s limit & 429/503 backoff."""
    if not sec_enabled or not is_valid_sec_user_agent(sec_user_agent):
        msg = (
            "SEC EDGAR 采集已关闭（不影响其他源）"
            if not sec_enabled
            else "未配置包含联系邮箱的合规 User-Agent，已静默暂停（请在配置中心填写如 GuanLanRadar/2.0 (you@example.com)）"
        )
        record_source_health("SEC_EDGAR", "PAUSED", msg)
        return []

    getter = http_get or httpx.get
    bucket = limiter or _DEFAULT_SEC_LIMITER
    headers = {
        "User-Agent": sec_user_agent.strip(),
        "Accept": "application/atom+xml,application/xml,text/xml",
    }
    start = time.monotonic()

    for attempt in range(len(SEC_BACKOFF_DELAYS) + 1):
        bucket.acquire()
        try:
            resp = getter(feed_url, headers=headers, timeout=timeout)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            if attempt < len(SEC_BACKOFF_DELAYS):
                sleep_fn(SEC_BACKOFF_DELAYS[attempt])
                continue
            record_source_health(
                "SEC_EDGAR",
                "DEGRADED",
                f"SEC EDGAR 连接超时或网络异常({type(exc).__name__})",
                ok=False,
            )
            return []

        if resp.status_code == 403:
            record_source_health(
                "SEC_EDGAR",
                "DEGRADED",
                "SEC EDGAR 返回 403，请检查配置中心合规 User-Agent（需包含应用名与真实联系邮箱）",
                ok=False,
            )
            return []
        if resp.status_code in (429, 503):
            if attempt < len(SEC_BACKOFF_DELAYS):
                sleep_fn(SEC_BACKOFF_DELAYS[attempt])
                continue
            record_source_health(
                "SEC_EDGAR",
                "DEGRADED",
                f"SEC EDGAR 返回 HTTP {resp.status_code} 限流，退避后已安全跳过本轮抓取",
                ok=False,
            )
            return []
        if resp.status_code >= 400:
            record_source_health(
                "SEC_EDGAR",
                "DEGRADED",
                f"SEC EDGAR 请求失败(HTTP {resp.status_code})",
                ok=False,
            )
            return []

        try:
            entries = parse_rss_or_atom(
                resp.text, source_name="SEC EDGAR 8-K", source_type="SEC_8K"
            )
        except Exception as exc:
            record_source_health(
                "SEC_EDGAR",
                "DEGRADED",
                f"SEC EDGAR XML 解析失败({type(exc).__name__})",
                ok=False,
            )
            return []

        latency_ms = int((time.monotonic() - start) * 1000)
        record_source_health(
            "SEC_EDGAR",
            "UP",
            f"SEC EDGAR 8-K 连通正常，获取 {len(entries)} 条公告",
            latency_ms=latency_ms,
            ok=True,
        )
        return entries

    return []


# =============================================================================
# Global Authoritative Finance & Tech RSS Adapter (stdlib xml.etree.ElementTree)
# =============================================================================


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _child_text(elem: ET.Element, *names: str) -> str:
    for child in elem:
        if _strip_ns(child.tag) in names:
            txt = (child.text or "".join(child.itertext())).strip()
            if txt:
                return txt
    return ""


def _child_link(elem: ET.Element) -> str | None:
    fallback = None
    for child in elem:
        if _strip_ns(child.tag) == "link":
            href = (child.attrib.get("href") or "").strip()
            rel = (child.attrib.get("rel") or "").strip().lower()
            if href:
                if not rel or rel == "alternate":
                    return href
                if fallback is None:
                    fallback = href
            if child.text and child.text.strip():
                return child.text.strip()
    return fallback


def _normalize_pub_time(raw: str) -> str:
    if not raw:
        return stamp()
    text = raw.strip()
    try:
        dt = email.utils.parsedate_to_datetime(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ)
        return dt.astimezone(TZ).isoformat(timespec="seconds")
    except Exception:
        pass
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ)
        return dt.astimezone(TZ).isoformat(timespec="seconds")
    except Exception:
        return stamp()


def parse_rss_or_atom(
    xml_input: str | bytes,
    *,
    source_name: str,
    source_type: str = "GLOBAL_RSS",
) -> list[dict]:
    """Parse RSS 2.0, RSS 1.0 (RDF), or Atom XML using stdlib ElementTree (BOM & namespace safe)."""
    if isinstance(xml_input, (bytes, bytearray)):
        raw_bytes = bytes(xml_input)
        if raw_bytes.startswith(b"\xef\xbb\xbf"):
            raw_bytes = raw_bytes[3:]
        xml_text = raw_bytes.decode("utf-8", errors="replace")
    else:
        xml_text = str(xml_input or "")
    xml_text = xml_text.lstrip("\ufeff").strip()
    if not xml_text:
        raise ValueError("空 XML 内容")
    root = ET.fromstring(xml_text)
    root_tag = _strip_ns(root.tag).lower()
    items_out = []

    if root_tag == "feed":
        nodes = [child for child in root if _strip_ns(child.tag) == "entry"]
    else:
        nodes = [elem for elem in root.iter() if _strip_ns(elem.tag) == "item"]

    for node in nodes:
        title = re.sub(r"<[^>]+>", "", _child_text(node, "title")).strip()
        if not title:
            continue
        snippet = re.sub(
            r"<[^>]+>",
            " ",
            _child_text(node, "description", "summary", "content", "encoded"),
        )
        snippet = re.sub(r"\s+", " ", snippet).strip() or title
        link = _child_link(node)
        pub_raw = _child_text(node, "pubDate", "updated", "published", "date")
        pub_iso = _normalize_pub_time(pub_raw)
        guid = _child_text(node, "guid", "id") or link or f"{title}:{pub_iso}"
        ext_hash = hashlib.sha256(
            f"{source_type}:{source_name}:{guid}".encode()
        ).hexdigest()[:24]
        items_out.append(
            dict(
                external_id=f"{source_type}:{ext_hash}",
                source_type=source_type,
                source_name=source_name,
                published_at=pub_iso,
                original_title=title,
                original_snippet=snippet[:1200],
                source_url=link,
            )
        )
    return items_out


def _fetch_rss_bytes(
    url: str,
    *,
    http_get=None,
    timeout: float = 12.0,
    max_bytes: int = RSS_MAX_BYTES,
) -> bytes:
    """Fetch RSS/Atom payload with standard browser headers, redirect following, and hard 5MB cap."""
    if http_get is not None:
        resp = http_get(
            url,
            headers=RSS_HEADERS,
            follow_redirects=True,
            timeout=timeout,
        )
        resp.raise_for_status()
        resp_headers = getattr(resp, "headers", None) or {}
        cl_raw = resp_headers.get("content-length") or resp_headers.get(
            "Content-Length"
        )
        if cl_raw is not None:
            try:
                if int(cl_raw) > max_bytes:
                    raise ValueError(
                        f"RSS 响应体超过 {max_bytes // (1024 * 1024)}MB 上限"
                    )
            except (TypeError, ValueError) as exc:
                if "上限" in str(exc):
                    raise
        raw_content = getattr(resp, "content", None)
        if isinstance(raw_content, (bytes, bytearray)):
            data = bytes(raw_content)
        else:
            data = (getattr(resp, "text", "") or "").encode("utf-8")
        if len(data) > max_bytes:
            raise ValueError(f"RSS 响应体超过 {max_bytes // (1024 * 1024)}MB 上限")
        return data

    with (
        httpx.Client(
            headers=RSS_HEADERS,
            follow_redirects=True,
            timeout=timeout,
        ) as client,
        client.stream("GET", url) as resp,
    ):
        resp.raise_for_status()
        cl_raw = resp.headers.get("content-length")
        if cl_raw is not None:
            try:
                if int(cl_raw) > max_bytes:
                    raise ValueError(
                        f"RSS 响应体超过 {max_bytes // (1024 * 1024)}MB 上限"
                    )
            except ValueError as exc:
                if "上限" in str(exc):
                    raise
        buf = bytearray()
        for chunk in resp.iter_bytes(chunk_size=65536):
            buf.extend(chunk)
            if len(buf) > max_bytes:
                raise ValueError(f"RSS 响应体超过 {max_bytes // (1024 * 1024)}MB 上限")
        return bytes(buf)


def fetch_rss_sources(
    rss_enabled: bool = True,
    *,
    http_get=None,
    timeout: float = 12.0,
) -> list[dict]:
    """Fetch all enabled RSS sources with per-source error isolation, 5MB cap & failure counters."""
    if not rss_enabled:
        record_source_health("RSS", "PAUSED", "全球 RSS 采集已关闭")
        return []
    with db() as c:
        sources = rows(
            c, "select * from radar_rss_sources where enabled=1 order by id asc"
        )
    if not sources:
        record_source_health("RSS", "PAUSED", "当前无启用的 RSS 源")
        return []

    start = time.monotonic()
    all_items: list[dict] = []
    ok_count = 0
    fail_count = 0
    warn_sources = []

    for src in sources:
        try:
            raw_bytes = _fetch_rss_bytes(
                src["url"],
                http_get=http_get,
                timeout=timeout,
            )
            parsed = parse_rss_or_atom(raw_bytes, source_name=src["name"])
            all_items.extend(parsed)
            ok_count += 1
            with db(True) as c:
                update(
                    c,
                    "radar_rss_sources",
                    dict(
                        consecutive_failures=0,
                        last_ok_at=stamp(),
                        last_error_msg=None,
                        updated_at=stamp(),
                    ),
                    "id=?",
                    src["id"],
                )
        except Exception as exc:
            fail_count += 1
            new_fail = int(src["consecutive_failures"] or 0) + 1
            err_msg = sanitize(f"{type(exc).__name__}: {exc}")
            if new_fail >= 3:
                warn_sources.append(src["name"])
            with db(True) as c:
                update(
                    c,
                    "radar_rss_sources",
                    dict(
                        consecutive_failures=new_fail,
                        last_error_at=stamp(),
                        last_error_msg=err_msg,
                        updated_at=stamp(),
                    ),
                    "id=?",
                    src["id"],
                )

    latency_ms = int((time.monotonic() - start) * 1000)
    if ok_count > 0 and fail_count == 0:
        record_source_health(
            "RSS",
            "UP",
            f"全部 {ok_count} 个 RSS 源采集正常，获取 {len(all_items)} 条资讯",
            latency_ms=latency_ms,
            ok=True,
        )
    elif ok_count > 0:
        extra = f"（连续失败≥3次：{','.join(warn_sources)}）" if warn_sources else ""
        record_source_health(
            "RSS",
            "DEGRADED",
            f"RSS 部分源异常（成功 {ok_count} / 失败 {fail_count}）{extra}",
            latency_ms=latency_ms,
            ok=False,
        )
    else:
        record_source_health(
            "RSS",
            "DEGRADED",
            f"全部 {fail_count} 个启用的 RSS 源采集失败",
            latency_ms=latency_ms,
            ok=False,
        )
    return all_items


# =============================================================================
# Domestic Free Calendar Supplement (Zero-Dependency Eastmoney Public API + 3d Cache)
# =============================================================================


def _is_cache_fresh(fetched_at: str | None, max_days: int = 3) -> bool:
    if not fetched_at:
        return False
    try:
        dt = datetime.fromisoformat(fetched_at.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ)
        return (now() - dt.astimezone(TZ)) <= timedelta(days=max_days)
    except Exception:
        return False


def _parse_eastmoney_datacenter(payload: dict) -> list[dict]:
    """Parse Eastmoney datacenter-web JSON envelope, treating code=9201 as normal empty result."""
    if not isinstance(payload, dict):
        raise ValueError("东财数据中心返回非法响应格式")
    code = payload.get("code")
    if code == 9201:
        return []
    if payload.get("success") is True or code == 0:
        result = payload.get("result")
        if not isinstance(result, dict):
            return []
        data = result.get("data")
        return (
            [x for x in data if isinstance(x, dict)] if isinstance(data, list) else []
        )
    msg = sanitize(payload.get("message") or f"code={code}")
    raise ValueError(f"东财数据中心返回异常({code}): {msg}")


def _normalize_unlock_ratio_pct(free_ratio, total_ratio=None) -> str | None:
    """Normalize Eastmoney FREE_RATIO/TOTAL_RATIO (decimal ratio <=1.0 or percentage) to 0..100 pct string."""
    val = _to_float(free_ratio)
    if val is None:
        val = _to_float(total_ratio)
    if val is None or val < 0:
        return None
    if 0.0 < val <= 1.0:
        val *= 100.0
    return money(val)


def _trading_days_between(start_day: str, end_day: str) -> int | None:
    """Count open trading days strictly after start_day up to end_day."""
    try:
        d0 = date.fromisoformat(start_day)
        d1 = date.fromisoformat(end_day)
    except ValueError:
        return None
    if d1 < d0:
        return None
    if d1 == d0:
        return 0
    try:
        with market() as m:
            max_cal = m.execute(
                "select max(trade_date) from trading_calendar"
            ).fetchone()
            if max_cal and max_cal[0] and str(max_cal[0]) >= end_day:
                cnt = m.execute(
                    "select count(*) from trading_calendar where is_open and trade_date>? and trade_date<=?",
                    [start_day, end_day],
                ).fetchone()
                if cnt is not None:
                    return int(cnt[0])
    except Exception:
        pass
    # Fallback weekday count
    days = 0
    cur = d0 + timedelta(days=1)
    while cur <= d1:
        if cur.weekday() < 5:
            days += 1
        cur += timedelta(days=1)
    return days


def _fetch_eastmoney_calendars(
    codes: list[str] | None = None,
    *,
    http_get=None,
    timeout: float = 10.0,
) -> list[dict]:
    """Fetch 30d unlock (RPT_LIFT_STAGE) and earnings appointment (RPT_PUBLIC_BS_APPOIN) via httpx."""
    getter = http_get or httpx.get
    day_str = today()
    end_35d = (date.fromisoformat(day_str) + timedelta(days=35)).isoformat()
    end_60d = (date.fromisoformat(day_str) + timedelta(days=60)).isoformat()
    clean_codes = [
        str(c).zfill(6) for c in (codes or []) if re.fullmatch(r"[0-9]{1,6}", str(c))
    ]
    code_set = set(clean_codes)

    # 1. Restricted share unlock calendar (35-day window)
    unlock_params = {
        "reportName": "RPT_LIFT_STAGE",
        "columns": "SECURITY_CODE,SECURITY_NAME_ABBR,FREE_DATE,FREE_SHARES,FREE_RATIO,TOTAL_RATIO",
        "pageNumber": 1,
        "pageSize": 500,
        "sortColumns": "FREE_DATE",
        "sortTypes": 1,
        "filter": f"(FREE_DATE>='{day_str}')(FREE_DATE<='{end_35d}')",
    }
    resp_unlock = getter(
        EASTMONEY_DATACENTER_URL,
        params=unlock_params,
        headers=BROWSER_HEADERS,
        timeout=timeout,
    )
    resp_unlock.raise_for_status()
    unlock_rows = _parse_eastmoney_datacenter(resp_unlock.json())

    # 2. Scheduled periodic earnings disclosure calendar
    if clean_codes and len(clean_codes) <= 50:
        code_csv = ",".join(f'"{c}"' for c in clean_codes)
        earn_filter = (
            f"(SECURITY_CODE in ({code_csv}))(FIRST_APPOINT_DATE>='{day_str}')"
        )
    else:
        earn_filter = (
            f"(FIRST_APPOINT_DATE>='{day_str}')(FIRST_APPOINT_DATE<='{end_60d}')"
        )
    earn_params = {
        "reportName": "RPT_PUBLIC_BS_APPOIN",
        "columns": "SECURITY_CODE,SECURITY_NAME_ABBR,REPORT_DATE,FIRST_APPOINT_DATE,ACTUAL_PUBLISH_DATE",
        "pageNumber": 1,
        "pageSize": 500,
        "sortColumns": "FIRST_APPOINT_DATE",
        "sortTypes": 1,
        "filter": earn_filter,
    }
    resp_earn = getter(
        EASTMONEY_DATACENTER_URL,
        params=earn_params,
        headers=BROWSER_HEADERS,
        timeout=timeout,
    )
    resp_earn.raise_for_status()
    earn_rows = _parse_eastmoney_datacenter(resp_earn.json())

    merged_by_code: dict[str, dict] = {}
    # Seed target codes with clean no-event defaults so empty 9201 still marks calendar_source_ok=1
    for c_code in clean_codes:
        merged_by_code[c_code] = dict(
            code=c_code,
            unlock_date=None,
            unlock_ratio_pct=None,
            next_earnings_date=None,
            earnings_trading_days_left=None,
        )

    for row in unlock_rows:
        code = str(row.get("SECURITY_CODE") or "").strip().zfill(6)
        if not re.fullmatch(r"[0-9]{6}", code):
            continue
        if code_set and code not in code_set:
            continue
        free_date = _to_date_str(row.get("FREE_DATE"))
        ratio_pct = _normalize_unlock_ratio_pct(
            row.get("FREE_RATIO"), row.get("TOTAL_RATIO")
        )
        cur = merged_by_code.setdefault(code, dict(code=code))
        prev_date = cur.get("unlock_date")
        if free_date and (prev_date is None or free_date < prev_date):
            cur["unlock_date"] = free_date
            cur["unlock_ratio_pct"] = ratio_pct
        elif free_date and prev_date == free_date and ratio_pct is not None:
            prev_r = _to_float(cur.get("unlock_ratio_pct")) or 0.0
            if float(ratio_pct) > prev_r:
                cur["unlock_ratio_pct"] = ratio_pct

    for row in earn_rows:
        code = str(row.get("SECURITY_CODE") or "").strip().zfill(6)
        if not re.fullmatch(r"[0-9]{6}", code):
            continue
        if code_set and code not in code_set:
            continue
        if row.get("ACTUAL_PUBLISH_DATE"):
            continue
        appoint_date = _to_date_str(row.get("FIRST_APPOINT_DATE"))
        if not appoint_date or appoint_date < day_str:
            continue
        cur = merged_by_code.setdefault(code, dict(code=code))
        prev_earn = cur.get("next_earnings_date")
        if prev_earn is None or appoint_date < prev_earn:
            cur["next_earnings_date"] = appoint_date
            cur["earnings_trading_days_left"] = _trading_days_between(
                day_str, appoint_date
            )

    return list(merged_by_code.values())


def fetch_akshare_calendars(
    codes: list[str] | None = None,
    *,
    ak_fetcher=None,
    http_get=None,
    timeout: float = 10.0,
) -> tuple[bool, int]:
    """Fetch 30-day unlock & earnings calendar via zero-dependency Eastmoney HTTP API + 3d cache."""
    start = time.monotonic()
    try:
        if ak_fetcher is not None:
            records = ak_fetcher(codes)
        else:
            records = _fetch_eastmoney_calendars(
                codes, http_get=http_get, timeout=timeout
            )
        updated = 0
        ts = stamp()
        with db(True) as c:
            for rec in records or []:
                code = str(rec.get("code") or "").zfill(6)
                if not re.fullmatch(r"[0-9]{6}", code):
                    continue
                thscode = rec.get("thscode") or (
                    f"{code}.SH"
                    if code.startswith(("6", "9"))
                    else f"{code}.BJ"
                    if code.startswith(("4", "8"))
                    else f"{code}.SZ"
                )
                existing = one(
                    c, "select * from radar_stock_calendars where code=?", code
                )
                merged = {
                    "code": code,
                    "thscode": thscode,
                    "unlock_date": rec["unlock_date"]
                    if "unlock_date" in rec
                    else existing.get("unlock_date"),
                    "unlock_ratio_pct": rec["unlock_ratio_pct"]
                    if "unlock_ratio_pct" in rec
                    else existing.get("unlock_ratio_pct"),
                    "next_earnings_date": rec["next_earnings_date"]
                    if "next_earnings_date" in rec
                    else existing.get("next_earnings_date"),
                    "earnings_trading_days_left": rec["earnings_trading_days_left"]
                    if "earnings_trading_days_left" in rec
                    else existing.get("earnings_trading_days_left"),
                    "has_positive_preannounce_30d": int(
                        rec.get(
                            "has_positive_preannounce_30d",
                            existing.get("has_positive_preannounce_30d", 0),
                        )
                    ),
                    "has_buyback_60d": int(
                        rec.get("has_buyback_60d", existing.get("has_buyback_60d", 0))
                    ),
                    "has_reduction_30d": int(
                        rec.get(
                            "has_reduction_30d", existing.get("has_reduction_30d", 0)
                        )
                    ),
                    "reduction_ratio_pct": rec.get(
                        "reduction_ratio_pct", existing.get("reduction_ratio_pct")
                    ),
                    "latest_q_net_profit": rec.get(
                        "latest_q_net_profit", existing.get("latest_q_net_profit")
                    ),
                    "latest_q_yoy_pct": rec.get(
                        "latest_q_yoy_pct", existing.get("latest_q_yoy_pct")
                    ),
                    "prev_q_yoy_pct": rec.get(
                        "prev_q_yoy_pct", existing.get("prev_q_yoy_pct")
                    ),
                    "org_net_buy_5d": rec.get(
                        "org_net_buy_5d", existing.get("org_net_buy_5d")
                    ),
                    "calendar_source_ok": 1,
                    "fetched_at": ts,
                }
                c.execute(
                    """insert or replace into radar_stock_calendars (
                        code, thscode, unlock_date, unlock_ratio_pct, next_earnings_date,
                        earnings_trading_days_left, has_positive_preannounce_30d,
                        has_buyback_60d, has_reduction_30d, reduction_ratio_pct,
                        latest_q_net_profit, latest_q_yoy_pct, prev_q_yoy_pct,
                        org_net_buy_5d, calendar_source_ok, fetched_at
                    ) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    tuple(merged.values()),
                )
                updated += 1
        latency_ms = int((time.monotonic() - start) * 1000)
        record_source_health(
            "AKSHARE",
            "UP",
            f"东方财富公开日历正常，刷新 {updated} 条缓存",
            latency_ms=latency_ms,
            ok=True,
        )
        return True, updated
    except Exception as exc:
        latency_ms = int((time.monotonic() - start) * 1000)
        record_source_health(
            "AKSHARE",
            "DEGRADED",
            f"东方财富公开日历暂不可用({type(exc).__name__})，优先回退3日本地缓存",
            latency_ms=latency_ms,
            ok=False,
        )
        return False, 0


def get_cached_calendar(c, code: str) -> tuple[dict, bool]:
    """Return (calendar_row, calendar_source_ok) honoring 3-day cache TTL."""
    row = one(c, "select * from radar_stock_calendars where code=?", code)
    if not row:
        return {}, False
    if row.get("calendar_source_ok") and _is_cache_fresh(
        row.get("fetched_at"), max_days=3
    ):
        return row, True
    return row, False


def test_source_connectivity(
    source_key: str,
    *,
    rss_id: int | None = None,
    sec_user_agent: str | None = None,
    http_get=None,
) -> dict:
    """Test connectivity for a single V2.0 radar data source without holding DB locks across I/O."""
    start = time.monotonic()
    with db() as c:
        cfg = one(c, "select * from radar_settings where id=1")

    if source_key == "YAHOO":
        item = fetch_yahoo_symbol("^SOX", http_get=http_get)
        latency = int((time.monotonic() - start) * 1000)
        if item:
            record_source_health(
                "YAHOO", "UP", "Yahoo Finance 连通体检通过", latency_ms=latency, ok=True
            )
            return dict(
                ok=True,
                latencyMs=latency,
                message=f"连通正常！Yahoo Finance 响应耗时 {latency / 1000:.2f} 秒",
                sampleCount=1,
            )
        record_source_health(
            "YAHOO", "DEGRADED", "Yahoo Finance 体检失败", latency_ms=latency, ok=False
        )
        return dict(
            ok=False,
            latencyMs=latency,
            message="连接异常：Yahoo Finance 暂不可达（不影响 V1.0 核心选股与实盘盯盘）",
            sampleCount=0,
        )

    if source_key == "SEC_EDGAR":
        ua = (
            sec_user_agent
            if sec_user_agent is not None
            else (cfg.get("sec_user_agent") or "")
        )
        if not is_valid_sec_user_agent(ua):
            record_source_health(
                "SEC_EDGAR", "PAUSED", "未配置包含联系邮箱的合规 User-Agent，已静默暂停"
            )
            return dict(
                ok=False,
                latencyMs=0,
                message="请先填写包含应用名与联系邮箱的合规 User-Agent（如 GuanLanRadar/2.0 (you@example.com)）",
                sampleCount=0,
            )
        items = fetch_sec_8k(True, ua, http_get=http_get, sleep_fn=lambda _: None)
        latency = int((time.monotonic() - start) * 1000)
        if items:
            return dict(
                ok=True,
                latencyMs=latency,
                message=f"连通正常！SEC EDGAR 8-K 响应耗时 {latency / 1000:.2f} 秒",
                sampleCount=len(items),
            )
        return dict(
            ok=False,
            latencyMs=latency,
            message="连接异常：SEC EDGAR 暂未返回有效 8-K 数据，请检查网络或 User-Agent（不影响 V1.0 核心选股与实盘盯盘）",
            sampleCount=0,
        )

    if source_key == "RSS":
        with db() as c:
            if rss_id is not None:
                target = one(c, "select * from radar_rss_sources where id=?", rss_id)
                targets = [target] if target else []
            else:
                targets = rows(
                    c,
                    "select * from radar_rss_sources where enabled=1 order by id asc limit 1",
                )
        if rss_id is not None and not targets:
            return dict(
                ok=False, latencyMs=0, message="指定的 RSS 源不存在", sampleCount=0
            )
        if not targets:
            return dict(
                ok=False,
                latencyMs=0,
                message="暂无启用的 RSS 源可供体检",
                sampleCount=0,
            )
        t = targets[0]
        try:
            raw_bytes = _fetch_rss_bytes(t["url"], http_get=http_get, timeout=12.0)
            parsed = parse_rss_or_atom(raw_bytes, source_name=t["name"])
            latency = int((time.monotonic() - start) * 1000)
            with db(True) as c:
                update(
                    c,
                    "radar_rss_sources",
                    dict(
                        consecutive_failures=0,
                        last_ok_at=stamp(),
                        last_error_msg=None,
                        updated_at=stamp(),
                    ),
                    "id=?",
                    t["id"],
                )
                record_source_health(
                    "RSS",
                    "UP",
                    f"RSS 源「{t['name']}」体检通过",
                    latency_ms=latency,
                    ok=True,
                    conn=c,
                )
            return dict(
                ok=True,
                latencyMs=latency,
                message=f"连通正常！{t['name']} 响应耗时 {latency / 1000:.2f} 秒",
                sampleCount=len(parsed),
            )
        except Exception as exc:
            latency = int((time.monotonic() - start) * 1000)
            err = sanitize(f"{type(exc).__name__}: {exc}")
            with db(True) as c:
                update(
                    c,
                    "radar_rss_sources",
                    dict(
                        consecutive_failures=int(t["consecutive_failures"] or 0) + 1,
                        last_error_at=stamp(),
                        last_error_msg=err,
                        updated_at=stamp(),
                    ),
                    "id=?",
                    t["id"],
                )
                record_source_health(
                    "RSS",
                    "DEGRADED",
                    f"RSS 源「{t['name']}」体检失败: {err}",
                    latency_ms=latency,
                    ok=False,
                    conn=c,
                )
            return dict(
                ok=False,
                latencyMs=latency,
                message=f"连接异常：{err}（不影响 V1.0 核心选股与实盘盯盘）",
                sampleCount=0,
            )

    if source_key == "THS_FUTURES":
        try:
            data = ths_public_get(
                "futures/contracts/main-continuous-list",
                http_get=http_get,
                sleep_fn=lambda _: None,
            )
            items = _extract_list(data)
            latency = int((time.monotonic() - start) * 1000)
            return dict(
                ok=True,
                latencyMs=latency,
                message=f"连通正常！同花顺公开期货接口响应耗时 {latency / 1000:.2f} 秒",
                sampleCount=len(items),
            )
        except Exception as exc:
            latency = int((time.monotonic() - start) * 1000)
            return dict(
                ok=False,
                latencyMs=latency,
                message=f"连接异常：{sanitize(str(exc))}（不影响 V1.0 核心选股与实盘盯盘）",
                sampleCount=0,
            )

    if source_key == "AKSHARE":
        ok, count = fetch_akshare_calendars([], http_get=http_get)
        latency = int((time.monotonic() - start) * 1000)
        if ok:
            return dict(
                ok=True,
                latencyMs=latency,
                message=f"连通正常！东方财富公开日历响应耗时 {latency / 1000:.2f} 秒",
                sampleCount=count,
            )
        return dict(
            ok=False,
            latencyMs=latency,
            message="连接异常：东方财富公开日历暂不可达，将自动使用3日本地缓存兜底（不影响 V1.0 核心选股与实盘盯盘）",
            sampleCount=0,
        )

    return dict(ok=False, latencyMs=0, message="未知数据源", sampleCount=0)
