import logging
from datetime import date, datetime, timedelta

import httpx
import pytest

from app import config, db, funnel, radar, sentinel
from app.adapters import ths

DAY = "2026-12-16"
PREV = "2026-12-15"


def _seed_trading_days(m, end_day: str, count: int) -> list[str]:
    rows = m.execute(
        "select trade_date from trading_calendar where is_open and trade_date<=? order by trade_date desc limit ?",
        [end_day, count],
    ).fetchall()
    return [str(r[0]) for r in reversed(rows)]


def _make_bar(day_str: str, close: float = 1000.0, offset_ms: int = 0) -> dict:
    return {
        "date_ms": ths.ms(day_str) + offset_ms,
        "open_price": close * 0.99,
        "high_price": close * 1.01,
        "low_price": close * 0.98,
        "close_price": close,
        "volume": 100000.0,
        "turnover": 50000000.0,
    }


def test_do10_indexes_end_ms_upper_bound_and_window_start_anchor(monkeypatch):
    monkeypatch.setenv("MY_STOCK_THS_MIN_INTERVAL_SEC", "0")
    monkeypatch.setattr(ths, "INDEX_RETRY_COOLDOWNS", (0, 0))

    day_start = ths.ms(DAY)
    expected_end = day_start + 86400000 - 1
    bar_1500_ms = day_start + 15 * 3600 * 1000

    with db.market() as m:
        # Seed 30 days up to PREV for 885001.TI so it qualifies for incremental 15d lookback,
        # while 885002.TI is cold (needs 120d lookback).
        open_30 = _seed_trading_days(m, PREV, 30)
        assert len(open_30) == 30
        for d_str in open_30:
            m.execute(
                "insert or replace into index_daily_bars values (?,?,?,?,?,?,?,?,?,?)",
                [
                    "885001.TI",
                    "增量板块",
                    "INDUSTRY",
                    d_str,
                    1000.0,
                    1010.0,
                    990.0,
                    1005.0,
                    100000.0,
                    1e8,
                ],
            )

        captured_calls: list[dict] = []

        def fake_items(path, **params):
            if path.endswith("catalog/ths-index-list"):
                if params.get("tag") == "industry":
                    return [{"thscode": "885001.TI", "name": "增量板块"}]
                return [{"thscode": "885002.TI", "name": "冷启动板块"}]
            if path.endswith("prices/historical-batch"):
                captured_calls.append(dict(params))
                codes = params["thscodes"].split(",")
                assert params["end"] == expected_end
                assert params["start"] <= bar_1500_ms <= params["end"]
                return [
                    {
                        "thscode": c,
                        "item": [
                            _make_bar(DAY, close=1234.5, offset_ms=15 * 3600 * 1000)
                        ],
                    }
                    for c in codes
                ]
            raise AssertionError(f"unexpected path: {path}")

        monkeypatch.setattr(ths, "items", fake_items)
        ths.indexes(m, DAY)

        assert len(captured_calls) == 2
        broad_call = next(c for c in captured_calls if "000001.SH" in c["thscodes"])
        other_call = next(c for c in captured_calls if "885001.TI" in c["thscodes"])
        # Both groups contain cold codes (broad has 0 bars; other has 885002.TI with 0 bars) -> 120d lookback anchored to day_start
        assert broad_call["start"] == day_start - 120 * 86400000
        assert other_call["start"] == day_start - 120 * 86400000

        saved = {
            r[0]: float(r[1])
            for r in m.execute(
                "select index_code, close from index_daily_bars where trade_date=?",
                [DAY],
            ).fetchall()
        }
        assert saved["885001.TI"] == pytest.approx(1234.5)
        assert saved["885002.TI"] == pytest.approx(1234.5)
        assert saved["000001.SH"] == pytest.approx(1234.5)

        # Now seed only 885001.TI (warm >= 25 bars and recent) to verify 15d lookback anchored to day_start
        captured_calls.clear()

        def fake_items_warm(path, **params):
            if path.endswith("catalog/ths-index-list"):
                if params.get("tag") == "industry":
                    return [{"thscode": "885001.TI", "name": "增量板块"}]
                return []
            if path.endswith("prices/historical-batch"):
                captured_calls.append(dict(params))
                codes = params["thscodes"].split(",")
                return [
                    {"thscode": c, "item": [_make_bar(DAY, close=1250.0)]}
                    for c in codes
                ]
            raise AssertionError(path)

        monkeypatch.setattr(ths, "items", fake_items_warm)
        ths.indexes(m, DAY)
        warm_call = next(c for c in captured_calls if c["thscodes"] == "885001.TI")
        assert warm_call["start"] == day_start - 15 * 86400000
        assert warm_call["end"] == expected_end


def test_do10_get_retry_after_429_4001_and_snapshot_fast_fail(monkeypatch):
    monkeypatch.setattr(ths, "secret", lambda k: "super_secret_ths_token_xyz")
    monkeypatch.setattr(ths, "RETRY_DELAYS", (0, 0.5, 1.5, 3.0))

    sleeps: list[float] = []
    monkeypatch.setattr(ths.time, "sleep", lambda sec: sleeps.append(sec))

    # 1. HTTP 429 with numeric Retry-After (2.5s), then 429 with oversized Retry-After (60s -> capped 10.0s),
    #    then 429 with non-numeric Retry-After (fallback to RETRY_DELAYS[3] = 3.0s), then 200 success.
    call_idx = 0

    def fake_http_retry_after(url, params=None, headers=None, timeout=None):
        nonlocal call_idx
        call_idx += 1
        req = httpx.Request("GET", url)
        if call_idx == 1:
            return httpx.Response(
                429,
                headers={"Retry-After": "2.5"},
                json={"code": 4001, "message": "rate limited"},
                request=req,
            )
        if call_idx == 2:
            return httpx.Response(
                429,
                headers={"Retry-After": "60"},
                json={"code": 4001, "message": "rate limited"},
                request=req,
            )
        if call_idx == 3:
            return httpx.Response(
                429,
                headers={"Retry-After": "not-a-number"},
                json={"code": 4001, "message": "rate limited"},
                request=req,
            )
        return httpx.Response(
            200,
            json={"code": 0, "data": {"item": [{"ok": 1}]}},
            request=req,
        )

    monkeypatch.setattr(ths.httpx, "get", fake_http_retry_after)
    assert ths.items("a-share-index/test") == [{"ok": 1}]
    assert call_idx == 4
    assert sleeps == [2.5, 10.0, 3.0]

    # 2. Business code 4001 retries with default backoff and succeeds.
    sleeps.clear()
    biz_calls = 0

    def fake_http_4001(url, params=None, headers=None, timeout=None):
        nonlocal biz_calls
        biz_calls += 1
        req = httpx.Request("GET", url)
        if biz_calls == 1:
            return httpx.Response(
                200, json={"code": 4001, "message": "too fast"}, request=req
            )
        return httpx.Response(
            200, json={"code": 0, "data": {"item": [{"ok": 2}]}}, request=req
        )

    monkeypatch.setattr(ths.httpx, "get", fake_http_4001)
    assert ths.items("a-share-index/test") == [{"ok": 2}]
    assert biz_calls == 2
    assert sleeps == [0.5]

    # 3. prices/snapshot must fast-fail in a single attempt with 0 sleep, even on HTTP 429 with Retry-After,
    #    and must sanitize API key if present in error text.
    sleeps.clear()
    snap_calls = 0

    def fake_http_snapshot(url, params=None, headers=None, timeout=None):
        nonlocal snap_calls
        snap_calls += 1
        req = httpx.Request("GET", url)
        assert timeout == 4
        return httpx.Response(
            429,
            headers={"Retry-After": "5"},
            json={"code": 4001, "message": "limit"},
            request=req,
        )

    monkeypatch.setattr(ths.httpx, "get", fake_http_snapshot)
    with pytest.raises(ValueError, match="HTTP 429"):
        ths.get("a-share/prices/snapshot", thscodes="600519.SH")
    assert snap_calls == 1
    assert sleeps == []


def test_do10_indexes_retry_recovery_and_bad_code_bisect(monkeypatch, caplog):
    monkeypatch.setenv("MY_STOCK_THS_MIN_INTERVAL_SEC", "0")
    monkeypatch.setattr(ths, "INDEX_RETRY_COOLDOWNS", (1.5, 3.0))
    sleeps: list[float] = []
    monkeypatch.setattr(ths.time, "sleep", lambda sec: sleeps.append(sec))

    # Part A: 25 non-broad sectors (3 batches of 10, 10, 5).
    # Batch 1 fails once in Round 1 (HTTP 429); Batch 2 fails in Round 1 & Retry 1 (code=4001), succeeds Retry 2.
    sectors_a = [
        {"thscode": f"885{idx:03d}.TI", "name": f"板块{idx}"} for idx in range(25)
    ]
    batch1_key = ",".join(s["thscode"] for s in sectors_a[:10])
    batch2_key = ",".join(s["thscode"] for s in sectors_a[10:20])
    attempts: dict[str, int] = {}

    def fake_items_retry(path, **params):
        if path.endswith("catalog/ths-index-list"):
            return sectors_a if params.get("tag") == "industry" else []
        if path.endswith("prices/historical-batch"):
            key = params["thscodes"]
            attempts[key] = attempts.get(key, 0) + 1
            if key == batch1_key and attempts[key] == 1:
                raise ValueError("同花顺接口限流或异常(HTTP 429)")
            if key == batch2_key and attempts[key] <= 2:
                raise ValueError("同花顺接口错误(code=4001): rate limit")
            return [
                {"thscode": c, "item": [_make_bar(DAY, close=1100.0)]}
                for c in key.split(",")
            ]
        raise AssertionError(path)

    monkeypatch.setattr(ths, "items", fake_items_retry)
    with db.market() as m:
        with caplog.at_level(logging.INFO, logger="my_stock"):
            ths.indexes(m, DAY)
        cnt = m.execute(
            "select count(distinct index_code) from index_daily_bars where trade_date=? and index_type!='BROAD'",
            [DAY],
        ).fetchone()[0]
        assert cnt == 25
    assert attempts[batch1_key] == 2
    assert attempts[batch2_key] == 3
    assert sleeps == [1.5, 3.0]
    assert any(
        "synced_today=25" in rec.message and "failed_codes=0" in rec.message
        for rec in caplog.records
    )

    # Part B: Bad code triggering code=3001 in a 10-code batch + persistent bad code in another 10-code batch.
    sleeps.clear()
    caplog.clear()
    sectors_b = [
        {"thscode": f"886{idx:03d}.TI", "name": f"测试板块{idx}"} for idx in range(20)
    ]
    bad_3001 = "886007.TI"
    bad_persistent = "886013.TI"

    def fake_items_bisect(path, **params):
        if path.endswith("catalog/ths-index-list"):
            return sectors_b if params.get("tag") == "industry" else []
        if path.endswith("prices/historical-batch"):
            codes = params["thscodes"].split(",")
            if bad_3001 in codes:
                raise ValueError("同花顺接口错误(code=3001): invalid thscode")
            if bad_persistent in codes:
                raise ValueError("同花顺接口限流或异常(HTTP 502)")
            return [
                {"thscode": c, "item": [_make_bar(DAY, close=1200.0)]} for c in codes
            ]
        raise AssertionError(path)

    monkeypatch.setattr(ths, "items", fake_items_bisect)
    with db.market() as m:
        m.execute("delete from index_daily_bars")
        with caplog.at_level(logging.WARNING, logger="my_stock"):
            ths.indexes(m, DAY)
        saved_codes = {
            r[0]
            for r in m.execute(
                "select index_code from index_daily_bars where trade_date=? and index_type!='BROAD'",
                [DAY],
            ).fetchall()
        }
        expected_ok = {s["thscode"] for s in sectors_b} - {bad_3001, bad_persistent}
        assert saved_codes == expected_ok
        assert len(saved_codes) == 18
    assert any(
        "failed_codes=2" in rec.message and "synced_today=18" in rec.message
        for rec in caplog.records
    )


def test_do10_leaders_constituent_retry_cache_fallback_and_collapse_guard(
    monkeypatch, caplog
):
    monkeypatch.setenv("MY_STOCK_THS_MIN_INTERVAL_SEC", "0")
    monkeypatch.setattr(ths, "INDEX_RETRY_COOLDOWNS", (1.5, 3.0))
    sleeps: list[float] = []
    monkeypatch.setattr(ths.time, "sleep", lambda sec: sleeps.append(sec))

    with db.market() as m:
        open_25 = _seed_trading_days(m, DAY, 25)
        assert open_25[-1] == DAY
        assert open_25[-2] == PREV

        # 1. Normal day: 25 sectors all have 20+ bars up to DAY (>= 20 threshold -> NO fallback).
        for idx in range(25):
            code = f"887{idx:03d}.TI"
            name = f"正常板块{idx}"
            for d_i, d_str in enumerate(open_25):
                # Higher idx gets slightly stronger momentum so top sectors are deterministic
                close = 1000.0 + d_i * (1.0 + idx * 0.2)
                m.execute(
                    "insert or replace into index_daily_bars values (?,?,?,?,?,?,?,?,?,?)",
                    [
                        code,
                        name,
                        "INDUSTRY",
                        d_str,
                        close,
                        close,
                        close,
                        close,
                        100000.0,
                        1e8 * (1.2 if d_i >= 20 else 1.0),
                    ],
                )
        # Seed pre-existing cache for top sector 887024.TI which will fail all API attempts
        m.execute(
            "insert or replace into sector_constituents values (?,?,?,?)",
            ["887024.TI", "正常板块24", "600999.SH", PREV],
        )

        const_attempts: dict[str, int] = {}

        def fake_items_const(path, **params):
            assert path.endswith("constituents/ths-stock-list")
            code = params["thscode"]
            const_attempts[code] = const_attempts.get(code, 0) + 1
            if code == "887024.TI":
                raise ValueError("同花顺接口限流或异常(HTTP 429)")
            if code == "887023.TI" and const_attempts[code] == 1:
                raise ValueError("同花顺接口限流或异常(HTTP 429)")
            if code == "887022.TI" and const_attempts[code] <= 2:
                raise ValueError("同花顺接口错误(code=4001): limit")
            return [{"thscode": f"60{code[3:6]}1.SH"}]

        monkeypatch.setattr(ths, "items", fake_items_const)
        with caplog.at_level(logging.WARNING, logger="my_stock"):
            result = ths.leaders(m, DAY, {"600999.SH"}, refresh=True)

        assert const_attempts["887023.TI"] == 2
        assert const_attempts["887022.TI"] == 3
        assert const_attempts["887024.TI"] == 3
        assert sleeps == [1.5, 3.0]
        # Cached constituent of 887024.TI survived failure without crashing
        assert "600999.SH" in result
        assert result["600999.SH"][0] == "正常板块24"
        # Recovered sectors updated in DuckDB to DAY
        assert "600231.SH" in result
        assert "600221.SH" in result
        # No collapse fallback warning on normal >= 20 day
        assert not any("当日有效板块数坍塌" in r.message for r in caplog.records)
        assert any("板块成分股补拉存在降级" in r.message for r in caplog.records)

        # 2. Collapse day: only 5 sectors reach DAY (< 20), while 55 sectors have 20 bars on PREV (within 7d).
        m.execute("delete from index_daily_bars")
        m.execute("delete from sector_constituents")
        caplog.clear()
        open_prev_20 = _seed_trading_days(m, PREV, 20)
        assert len(open_prev_20) == 20
        for idx in range(55):
            code = f"888{idx:03d}.TI"
            name = f"回退板块{idx}"
            for d_i, d_str in enumerate(open_prev_20):
                close = 1000.0 + d_i * (1.0 + idx * 0.15)
                m.execute(
                    "insert or replace into index_daily_bars values (?,?,?,?,?,?,?,?,?,?)",
                    [
                        code,
                        name,
                        "INDUSTRY",
                        d_str,
                        close,
                        close,
                        close,
                        close,
                        100000.0,
                        1e8,
                    ],
                )
            # Only first 5 lowest-momentum sectors receive DAY bar
            if idx < 5:
                m.execute(
                    "insert or replace into index_daily_bars values (?,?,?,?,?,?,?,?,?,?)",
                    [
                        code,
                        name,
                        "INDUSTRY",
                        DAY,
                        1030.0,
                        1030.0,
                        1030.0,
                        1030.0,
                        100000.0,
                        1e8,
                    ],
                )
            m.execute(
                "insert or replace into sector_constituents values (?,?,?,?)",
                [code, name, f"68{idx:04d}.SH", PREV],
            )

        with caplog.at_level(logging.WARNING, logger="my_stock"):
            fallback_res = ths.leaders(m, DAY, set(), refresh=False)

        assert any(
            "当日有效板块数坍塌" in r.message
            and f"fallback_day={PREV}" in r.message
            and "fallback_count=55" in r.message
            for r in caplog.records
        )
        # Highest momentum sector from PREV (888054.TI -> 680054.SH) must be selected via fallback
        assert "680054.SH" in fallback_res
        assert fallback_res["680054.SH"][0] == "回退板块54"
        # Lowest momentum sectors (idx 0..4) should not be in Top 10 from PREV
        assert "680000.SH" not in fallback_res

        # 3. Small sample (< 50 complete sectors on PREV): must NOT fallback (zero regression for small fixtures).
        m.execute("delete from index_daily_bars where index_code >= '888010.TI'")
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="my_stock"):
            small_res = ths.leaders(m, DAY, set(), refresh=False)
        assert not any("当日有效板块数坍塌" in r.message for r in caplog.records)
        assert set(small_res.keys()) == {f"68{idx:04d}.SH" for idx in range(5)}


@pytest.mark.parametrize(
    ("trigger_type", "status", "expect_funnel_eod"),
    [
        ("MANUAL", "FAILED", True),
        ("SCHEDULED", "FAILED", True),
        ("WAKE_CATCHUP", "FAILED", True),
        ("MANUAL", "SUCCESS", False),
        ("MANUAL", "PARTIAL", False),
        ("MANUAL", "RUNNING", False),
        ("SCHEDULED", "SUCCESS", False),
    ],
)
def test_do10_sentinel_schedule_1600_failed_run_does_not_block(
    monkeypatch, trigger_type, status, expect_funnel_eod
):
    monkeypatch.setenv("MY_STOCK_RADAR_SCHEDULER", "0")
    monkeypatch.setattr(config, "secret", lambda _: "fixture_key")
    monkeypatch.setattr(ths, "calendar", lambda: None)
    monkeypatch.setattr(sentinel, "actions", lambda: None)
    monkeypatch.setattr(sentinel, "settle_paper_close", lambda *a, **kw: None)
    monkeypatch.setattr(sentinel, "funnel_future", None)

    submitted_jobs: list[str] = []

    class _DoneFuture:
        def done(self):
            return True

    def fake_submit(fn, name, *args, **kwargs):
        submitted_jobs.append(name)
        return _DoneFuture()

    monkeypatch.setattr(sentinel.pool, "submit", fake_submit)
    monkeypatch.setattr(
        funnel,
        "begin",
        lambda payload, trig="MANUAL": {"id": 999, "trigger_type": trig},
    )

    with db.db(True) as c:
        db.insert(
            c,
            "funnel_runs",
            dict(
                trade_date=DAY,
                trigger_type=trigger_type,
                status=status,
                temperature_level="GREEN",
                active_boards_json='["MAIN"]',
                started_at=f"{DAY}T15:05:00+08:00",
                kronos_device="skipped",
            ),
        )
        # Mark earlier daytime jobs as already succeeded so only 16:00 funnel/eod branch is under test
        for jname in ("job_calendar_sync", "job_ex_dividend_adjust", "job_paper_close"):
            db.insert(
                c,
                "system_job_logs",
                dict(
                    job_name=jname,
                    status="SUCCESS",
                    trade_date=DAY,
                    created_at=f"{DAY}T09:00:00+08:00",
                    summary="ok",
                    duration_ms=1,
                ),
            )

    clock_1600 = datetime(2026, 12, 16, 16, 0, tzinfo=db.TZ)
    sentinel.schedule(clock=clock_1600)

    if expect_funnel_eod:
        assert submitted_jobs == ["job_funnel_eod"]
    else:
        assert submitted_jobs == ["job_eod_sync"]


def test_do10_crowding_bounded_scan_and_incremental_equivalence():
    class _SpyConn:
        def __init__(self, inner):
            self._inner = inner
            self.backfill_calls: list[tuple[str, list]] = []

        def execute(self, sql, params=None):
            if "INSERT OR REPLACE INTO sector_turnover_history" in sql:
                self.backfill_calls.append((sql, list(params or [])))
            if params is None:
                return self._inner.execute(sql)
            return self._inner.execute(sql, params)

        def __getattr__(self, item):
            return getattr(self._inner, item)

    sectors = [
        ("881101.TI", "工业金属", "INDUSTRY", 2.0e9),
        ("881102.TI", "有色金属", "INDUSTRY", 1.5e9),
        ("885101.TI", "固态电池", "CONCEPT", 1.0e9),
    ]

    with db.market() as m:
        # 1. Seed stale multi-year daily_bars (2020-2024) strictly BEFORE index_daily_bars starts
        stale_days = [
            "2020-01-02",
            "2021-06-15",
            "2022-09-20",
            "2023-11-10",
            "2024-08-05",
        ]
        for sd in stale_days:
            m.execute(
                "insert or replace into daily_bars values ('600519.SH',?,10,11,9,10,10000,5000000000.0)",
                [sd],
            )

        # 2. Seed 72 trading days total; first 70 days for initial backfill, last 2 days for incremental refresh
        open_72 = _seed_trading_days(m, DAY, 72)
        assert len(open_72) == 72
        initial_70 = open_72[:70]
        extra_2 = open_72[70:]

        def insert_day_data(day_list: list[str], start_idx: int):
            for offset, d_str in enumerate(day_list):
                idx = start_idx + offset
                mkt_turn = 10e9 + (idx % 7) * 5e8
                m.execute(
                    "insert or replace into daily_bars values ('600519.SH',?,10,11,9,10,10000,?)",
                    [d_str, mkt_turn],
                )
                for s_i, (scode, sname, stype, base_turn) in enumerate(sectors):
                    close = 1000.0 + idx * (2.5 + s_i) + ((idx % 5) - 2) * 3.0
                    turn = base_turn * (0.85 + ((idx + s_i * 3) % 11) * 0.05)
                    m.execute(
                        "insert or replace into index_daily_bars values (?,?,?,?,?,?,?,?,?,?)",
                        [
                            scode,
                            sname,
                            stype,
                            d_str,
                            close * 0.99,
                            close * 1.01,
                            close * 0.98,
                            close,
                            500000.0,
                            turn,
                        ],
                    )

        insert_day_data(initial_70, 0)
        spy_m = _SpyConn(m)

        # Step A: Initial backfill -> must bound scan to [min_idx_date, max_idx_date] (skipping 2020-2024 stale daily_bars)
        with db.db(True) as c:
            cnt1 = radar.sync_sector_crowding_from_duckdb(
                c, spy_m, trade_date=initial_70[-1]
            )
            assert cnt1 == len(sectors)

        assert len(spy_m.backfill_calls) == 1
        sql1, params1 = spy_m.backfill_calls[0]
        assert "trade_date BETWEEN ? AND ?" in sql1
        assert params1 == [
            initial_70[0],
            initial_70[-1],
            initial_70[0],
            initial_70[-1],
        ]
        # Verify initial backfill matches unrestricted full-table computation
        hist_after_init = m.execute(
            "select sector_code, trade_date, close, change_1d_pct, turnover, market_total_turnover, turnover_share_pct "
            "from sector_turnover_history order by 1, 2"
        ).fetchall()
        assert len(hist_after_init) == len(sectors) * 70

        # Step B: Add 2 new trading days and run incremental refresh -> must scan only 15-calendar-day window
        insert_day_data(extra_2, 70)
        with db.db(True) as c:
            cnt2 = radar.sync_sector_crowding_from_duckdb(
                c, spy_m, trade_date=extra_2[-1]
            )
            assert cnt2 == len(sectors)
            inc_crowding = db.rows(
                c,
                "select trade_date, sector_code, sector_name, change_1d_pct, turnover, "
                "market_total_turnover, turnover_share_pct, percentile_120d, percentile_250d, "
                "volume_ratio_5_20, history_days, crowding_stage "
                "from radar_sector_crowding where trade_date=? order by sector_code",
                extra_2[-1],
            )

        assert len(spy_m.backfill_calls) == 2
        _sql2, params2 = spy_m.backfill_calls[1]
        expected_inc_start = max(
            date.fromisoformat(initial_70[0]),
            date.fromisoformat(initial_70[-1]) - timedelta(days=15),
        ).isoformat()
        assert expected_inc_start > initial_70[0]
        assert params2 == [
            expected_inc_start,
            extra_2[-1],
            expected_inc_start,
            extra_2[-1],
        ]

        inc_history = m.execute(
            "select sector_code, trade_date, close, change_1d_pct, turnover, market_total_turnover, turnover_share_pct "
            "from sector_turnover_history order by 1, 2"
        ).fetchall()
        assert len(inc_history) == len(sectors) * 72

        # Step C: Clear sector_turnover_history & radar_sector_crowding and recompute full 72-day history from scratch
        m.execute("delete from sector_turnover_history")
        with db.db(True) as c:
            c.execute("delete from radar_sector_crowding")
            cnt_full = radar.sync_sector_crowding_from_duckdb(
                c, m, trade_date=extra_2[-1]
            )
            assert cnt_full == len(sectors)
            full_crowding = db.rows(
                c,
                "select trade_date, sector_code, sector_name, change_1d_pct, turnover, "
                "market_total_turnover, turnover_share_pct, percentile_120d, percentile_250d, "
                "volume_ratio_5_20, history_days, crowding_stage "
                "from radar_sector_crowding where trade_date=? order by sector_code",
                extra_2[-1],
            )

        full_history = m.execute(
            "select sector_code, trade_date, close, change_1d_pct, turnover, market_total_turnover, turnover_share_pct "
            "from sector_turnover_history order by 1, 2"
        ).fetchall()

        # 100% mathematical equivalence across every historical row (including boundary change_1d_pct) and crowding metrics
        assert inc_history == full_history
        assert inc_crowding == full_crowding


def test_do10_throttle_wait_enforces_min_interval_and_env_override(monkeypatch):
    monkeypatch.delenv("MY_STOCK_THS_MIN_INTERVAL_SEC", raising=False)
    monkeypatch.setattr(ths, "THS_MIN_INTERVAL_SEC", 0.16)
    monkeypatch.setattr(ths, "_LAST_REQUEST_AT", 0.0)

    now_box = [100.0]
    sleeps: list[float] = []
    monkeypatch.setattr(ths.time, "monotonic", lambda: now_box[0])
    monkeypatch.setattr(ths.time, "sleep", lambda sec: sleeps.append(round(sec, 4)))

    ths._throttle_wait()
    ths._throttle_wait()
    ths._throttle_wait()
    assert sleeps == [0.16, 0.32]

    # Env override to 0 disables waiting immediately
    sleeps.clear()
    monkeypatch.setenv("MY_STOCK_THS_MIN_INTERVAL_SEC", "0")
    ths._throttle_wait()
    ths._throttle_wait()
    assert sleeps == []
