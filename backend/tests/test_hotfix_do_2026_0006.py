import json
import logging
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import httpx
import psutil
import pytest
from test_core import API, CODE, DAY, PREV, TH, fixture_vendor, load_bars, temp

from app import backtest, db, funnel, main, sentinel
from app.adapters import ths


def _set_clock(monkeypatch, y, m, d, h=10, minute=0):
    monkeypatch.setattr(
        db, "now", lambda: db.datetime(y, m, d, h, minute, tzinfo=db.TZ)
    )
    monkeypatch.setattr(sentinel, "now", db.now)


def _wait_funnel(client, run_id, timeout_s=20):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        with db.db() as c:
            row = db.one(c, "select * from funnel_runs where id=?", run_id)
        if row and row["status"] != "RUNNING" and not funnel.lock.locked():
            return row
        time.sleep(0.02)
    pytest.fail("选股任务超时")


def test_parquet_nulls_schema_compat_and_temp_cleanup(storage, monkeypatch):
    daily_path = storage / "ths_daily_nulls.parquet"
    adj_path = storage / "ths_adj_nulls.parquet"
    alt_daily_path = storage / "alt_daily_schema.parquet"
    d1_ms = ths.ms("2026-12-15")
    d2_ms = ths.ms("2026-12-16")

    with db.market() as m:
        # Realistic THS daily-k Parquet with NULL OHLC suspended row, close=0,
        # NULL volume/turnover, and non-'none' adjusted row.
        m.execute(
            f"""copy (
                select * from (values
                    ('600519.SH', 'CNY', '1d', 'none',    {d1_ms}::bigint, 10.0::double, 11.0::double, 9.5::double, 10.5::double, 1000.0::double, 200000000.0::double),
                    ('600519.SH', 'CNY', '1d', 'none',    {d2_ms}::bigint, 10.5::double, 11.2::double, 10.1::double, 11.0::double, NULL::double,   NULL::double),
                    ('000001.SZ', 'CNY', '1d', 'none',    {d2_ms}::bigint, NULL::double, NULL::double, NULL::double, NULL::double, NULL::double,   NULL::double),
                    ('000002.SZ', 'CNY', '1d', 'none',    {d2_ms}::bigint, 5.0::double,  5.5::double,  4.8::double,  0.0::double,  500.0::double,  1000.0::double),
                    ('600519.SH', 'CNY', '1d', 'forward', {d2_ms}::bigint, 99.0::double, 99.0::double, 99.0::double, 99.0::double, 1.0::double,    1.0::double)
                ) as t(thscode, currency, interval, adjusted, date_ms, open_price, high_price, low_price, close_price, volume, turnover)
            ) to '{daily_path}' (format parquet)"""
        )
        ths.ingest(m, str(daily_path), action=False)
        rows_daily = m.execute(
            "select thscode, trade_date, open, close, volume, turnover from daily_bars order by thscode, trade_date"
        ).fetchall()
        assert rows_daily == [
            ("600519.SH", date(2026, 12, 15), 10.0, 10.5, 1000.0, 200000000.0),
            ("600519.SH", date(2026, 12, 16), 10.5, 11.0, 0.0, 0.0),
        ]

        # Test alternate schema with trade_date / open / close columns.
        m.execute(
            f"""copy (
                select '000858.SZ' as thscode, date '2026-12-16' as trade_date,
                       20.0 as open, 21.0 as high, 19.5 as low, 20.5 as close,
                       NULL::double as volume, 5000.0 as turnover
            ) to '{alt_daily_path}' (format parquet)"""
        )
        ths.ingest(m, str(alt_daily_path), action=False)
        alt_row = m.execute(
            "select close, volume, turnover from daily_bars where thscode='000858.SZ'"
        ).fetchone()
        assert alt_row == (20.5, 0.0, 5000.0)

        # Seed a stale adjustment row that must be atomically replaced by full snapshot.
        m.execute(
            "insert into adjustment_factors values ('999999.SH', '2020-01-01', 1, 0, 0, 0)"
        )
        m.execute(
            f"""copy (
                select * from (values
                    ('600519.SH', '600519', {d2_ms}::bigint, NULL::double, NULL::double, NULL::double, NULL::double, 'CNY'),
                    ('000858.SZ', '000858', {d1_ms}::bigint, 0.5::double,  NULL::double, 0.1::double,  NULL::double, 'CNY'),
                    (NULL::varchar, '000000', {d1_ms}::bigint, 1.0::double, 0.0::double, 0.0::double,  0.0::double,  'CNY'),
                    ('000001.SZ', '000001', NULL::bigint,    1.0::double,  0.0::double,  0.0::double,  0.0::double,  'CNY')
                ) as t(thscode, ticker, ex_date_ms, dividend_per_share, per_share_bonus, allotment_ratio, allotment_price, currency)
            ) to '{adj_path}' (format parquet)"""
        )
        ths.ingest(m, str(adj_path), action=True)
        rows_adj = m.execute(
            "select thscode, ex_date, dividend_per_share, per_share_bonus, allotment_ratio, allotment_price "
            "from adjustment_factors order by thscode, ex_date"
        ).fetchall()
        assert rows_adj == [
            ("000858.SZ", date(2026, 12, 15), 0.5, 0.0, 0.1, 0.0),
            ("600519.SH", date(2026, 12, 16), 0.0, 0.0, 0.0, 0.0),
        ]

    # Verify ths.download cleans up temp parquet file on both success and failure.
    created_tmp = []
    real_ntf = tempfile.NamedTemporaryFile

    def track_ntf(*args, **kwargs):
        f = real_ntf(*args, **kwargs)
        created_tmp.append(Path(f.name))
        return f

    monkeypatch.setattr(ths.tempfile, "NamedTemporaryFile", track_ntf)
    monkeypatch.setattr(
        ths,
        "get",
        lambda path, **kw: {
            "presigned_url": "https://oss.example.invalid/daily.parquet?sig=clean123"
        },
    )
    payload_bytes = daily_path.read_bytes()

    @contextmanager
    def ok_stream(method, url, timeout=None):
        class Resp:
            def raise_for_status(self):
                return self

            def iter_bytes(self):
                yield payload_bytes

        yield Resp()

    monkeypatch.setattr(ths.httpx, "stream", ok_stream)
    ths.download("daily-k")
    assert len(created_tmp) == 1 and not created_tmp[0].exists()

    @contextmanager
    def fail_stream(method, url, timeout=None):
        raise RuntimeError("stream broken")
        yield  # pragma: no cover

    monkeypatch.setattr(ths.httpx, "stream", fail_stream)
    with pytest.raises(db.StageError):
        ths.download("daily-k")
    assert len(created_tmp) == 2 and not created_tmp[1].exists()


def test_incomplete_db_auto_recovery(storage, monkeypatch):
    downloaded = []
    monkeypatch.setattr(ths, "calendar", lambda: None)
    monkeypatch.setattr(ths, "download", lambda kind: downloaded.append(kind))

    # Case 1: Residual corrupted DB stuck at 2017-06-13 (older than trading_calendar window).
    with db.market() as m:
        m.execute("delete from daily_bars")
        m.execute("delete from adjustment_factors")
        m.execute(
            "insert into daily_bars values ('600519.SH', '2017-06-13', 10, 11, 9, 10, 100, 1000)"
        )
        m.execute(
            "insert into adjustment_factors values ('600519.SH', '2017-06-13', 0.1, 0, 0, 0)"
        )
        assert ths.needs_full_daily_sync(m, DAY) is True
    ths.sync_dumps(DAY)
    assert downloaded == ["daily-k", "adjustment-factors"]

    # Case 2: daily_bars recent (1 day behind), but adjustment_factors is empty -> must full sync.
    downloaded.clear()
    with db.market() as m:
        m.execute("delete from daily_bars")
        m.execute("delete from adjustment_factors")
        m.execute(
            "insert into daily_bars values ('600519.SH', ?, 10, 11, 9, 10, 100, 1000)",
            [PREV],
        )
        assert ths.needs_full_daily_sync(m, DAY) is True
    ths.sync_dumps(DAY)
    assert downloaded == ["daily-k", "adjustment-factors"]

    # Case 3: daily_bars lags > 7 trading days -> must full sync.
    downloaded.clear()
    with db.market() as m:
        m.execute("delete from daily_bars")
        m.execute(
            "insert into daily_bars values ('600519.SH', '2026-12-01', 10, 11, 9, 10, 100, 1000)"
        )
        m.execute(
            "insert into adjustment_factors values ('600519.SH', '2026-12-01', 0.1, 0, 0, 0)"
        )
        assert ths.needs_full_daily_sync(m, DAY) is True
    ths.sync_dumps(DAY)
    assert downloaded == ["daily-k", "adjustment-factors"]

    # Case 4: daily_bars has >= 250 trading days, only 1 trading day behind AND adjustment_factors populated -> incremental 10d.
    downloaded.clear()
    with db.market() as m:
        m.execute("delete from daily_bars")
        m.execute(
            "insert into daily_bars select '600519.SH', trade_date, 10, 11, 9, 10, 100, 1000 "
            "from trading_calendar where is_open and trade_date <= ?",
            [PREV],
        )
        assert (
            m.execute("select count(distinct trade_date) from daily_bars").fetchone()[0]
            >= 250
        )
        assert ths.needs_full_daily_sync(m, DAY) is False
    ths.sync_dumps(DAY)
    assert downloaded == ["daily-k-10d", "adjustment-factors"]

    # Case 5 (m-01): daily_bars only has ~10 trading days (e.g. only daily-k-10d ever synced)
    # even with populated adjustment_factors -> must trigger full daily-k backfill.
    downloaded.clear()
    with db.market() as m:
        m.execute("delete from daily_bars")
        m.execute(
            "insert into daily_bars select '600519.SH', trade_date, 10, 11, 9, 10, 100, 1000 "
            "from (select trade_date from trading_calendar where is_open and trade_date <= ? "
            "order by trade_date desc limit 10)",
            [PREV],
        )
        assert (
            m.execute("select count(distinct trade_date) from daily_bars").fetchone()[0]
            == 10
        )
        assert ths.needs_full_daily_sync(m, DAY) is True
        # Even if latest date already equals DAY, < 250 distinct trading days still requires full sync.
        m.execute(
            "insert into daily_bars values ('600519.SH', ?, 10, 11, 9, 10, 100, 1000)",
            [DAY],
        )
        assert ths.needs_full_daily_sync(m, DAY) is True
    ths.sync_dumps(DAY)
    assert downloaded == ["daily-k", "adjustment-factors"]


def test_trade_date_resolution_midnight_premarket_weekend(client, monkeypatch):
    load_bars()
    monkeypatch.setattr(funnel.predict, "run", lambda *a: {})

    # 1. Thursday 2026-12-17 00:30 (midnight) -> resolves to 2026-12-16
    _set_clock(monkeypatch, 2026, 12, 17, 0, 30)
    res = client.post(API + "/screener/runs/trigger", json={"syncMarketData": False})
    assert res.status_code == 202
    assert res.json()["data"]["tradeDate"] == "2026-12-16"
    row = _wait_funnel(client, res.json()["data"]["id"])
    assert row["trade_date"] == "2026-12-16"

    # 2. Thursday 2026-12-17 14:00 (pre-close) -> resolves to 2026-12-16
    _set_clock(monkeypatch, 2026, 12, 17, 14, 0)
    res = client.post(API + "/screener/runs/trigger", json={"syncMarketData": False})
    assert res.status_code == 202
    assert res.json()["data"]["tradeDate"] == "2026-12-16"
    row = _wait_funnel(client, res.json()["data"]["id"])
    assert row["trade_date"] == "2026-12-16"

    # 3. Weekend Saturday 2026-12-19 10:00 (with Thu/Fri marked holiday closed) -> resolves to 2026-12-16
    with db.market() as m:
        m.execute(
            "update trading_calendar set is_open=false where trade_date in ('2026-12-17', '2026-12-18')"
        )
    _set_clock(monkeypatch, 2026, 12, 19, 10, 0)
    res = client.post(API + "/screener/runs/trigger", json={"syncMarketData": False})
    assert res.status_code == 202
    assert res.json()["data"]["tradeDate"] == "2026-12-16"
    row = _wait_funnel(client, res.json()["data"]["id"])
    assert row["trade_date"] == "2026-12-16"

    # Also test explicit datetime injection directly on resolve_trade_date.
    with db.market() as m:
        m.execute(
            "update trading_calendar set is_open=true where trade_date in ('2026-12-17', '2026-12-18')"
        )
    assert (
        funnel.resolve_trade_date(db.datetime(2026, 12, 19, 20, 0, tzinfo=db.TZ))
        == "2026-12-18"
    )
    assert (
        funnel.resolve_trade_date(db.datetime(2026, 12, 17, 15, 20, tzinfo=db.TZ))
        == "2026-12-17"
    )


def test_trade_date_secondary_fallback_when_bars_not_published(client, monkeypatch):
    # Seed daily_bars & index_daily_bars ONLY up to 2026-12-16 (12-17 not yet published).
    load_bars()
    with db.market() as m:
        for idx_code, idx_name, idx_type in [
            ("000001.SH", "上证指数", "BROAD"),
            ("000300.SH", "沪深300", "BROAD"),
            ("881101.TI", "食品", "INDUSTRY"),
        ]:
            m.execute(
                """insert into index_daily_bars(index_code,index_name,index_type,trade_date,close,turnover)
                select ?,?,?,trade_date,100+row_number() over(order by trade_date),200000000
                from trading_calendar where is_open and trade_date<=?""",
                [idx_code, idx_name, idx_type, DAY],
            )
        m.execute(
            "insert into sector_constituents values ('881101.TI','食品',?,?)", [TH, DAY]
        )
    assert client.post(API + "/watchlist", json={"code": CODE}).status_code == 201

    # Mock clock at 2026-12-17 15:30 (past 15:15, so Rule 1 initially selects 2026-12-17).
    _set_clock(monkeypatch, 2026, 12, 17, 15, 30)
    synced_days = []
    monkeypatch.setattr(ths, "sync_dumps", lambda d: None)

    def fake_extras(d):
        synced_days.append(d)
        with db.market() as m:
            return ths.leaders(m, d, {TH}, False), set(), (10, 2)

    monkeypatch.setattr(ths, "sync_extras", fake_extras)
    monkeypatch.setattr(ths, "fundamentals", lambda m, codes, d: None)
    monkeypatch.setattr(funnel.predict, "run", lambda *a: {})

    res = client.post(API + "/screener/runs/trigger", json={"syncMarketData": True})
    assert res.status_code == 202
    assert res.json()["data"]["tradeDate"] == "2026-12-17"
    row = _wait_funnel(client, res.json()["data"]["id"])

    # Secondary defense must fall back to 2026-12-16 everywhere.
    assert synced_days == ["2026-12-16"]
    assert row["trade_date"] == "2026-12-16"
    with db.db() as c:
        temp_row = db.one(
            c, "select * from market_temperature_snapshots order by id desc limit 1"
        )
        assert temp_row["trade_date"] == "2026-12-16"
        cand = db.one(c, "select * from funnel_candidates where run_id=?", row["id"])
        assert cand["trade_date"] == "2026-12-16"


def test_kronos_future_calendar_extrapolation_no_skip(client, storage, monkeypatch):
    fixture_vendor(storage, monkeypatch)
    load_bars()
    assert client.post(API + "/watchlist", json={"code": CODE}).status_code == 201
    with db.db(True) as c:
        funnel.save_temp(c, db.settings(c), temp())

    # Simulate real THS calendar window [today-1y, today]: ZERO future rows > 2026-12-16!
    with db.market() as m:
        m.execute("delete from trading_calendar where trade_date > ?", [DAY])
        assert (
            m.execute(
                "select count(*) from trading_calendar where trade_date > ?", [DAY]
            ).fetchone()[0]
            == 0
        )

    run = funnel.begin({"trade_date": DAY})
    status = funnel.execute(run, False)
    assert status == "SUCCESS"
    latest_run = client.get(API + "/screener/runs/latest").json()["data"]
    assert latest_run["kronosDevice"] != "skipped"
    assert latest_run["n4FinalTop"] == 1
    detail = client.get(API + "/stocks/" + CODE + "/detail?bars=60").json()["data"]
    assert detail["kronosStatus"] == "OK"
    assert len(detail["kronosPoints"]) == 8
    pred_dates = [p["date"] for p in detail["kronosPoints"]]
    # Must be strictly increasing weekdays after 2026-12-16 (Thu 17, Fri 18, Mon 21..Fri 25, Mon 28).
    assert pred_dates == [
        "2026-12-17",
        "2026-12-18",
        "2026-12-21",
        "2026-12-22",
        "2026-12-23",
        "2026-12-24",
        "2026-12-25",
        "2026-12-28",
    ]

    # Known closed holiday in future must be skipped during extrapolation.
    with db.market() as m:
        m.execute("insert into trading_calendar values ('2026-12-21', false)")
        extrap = db.future_trading_days(m, DAY, 8)
        assert "2026-12-21" not in extrap
        assert len(extrap) == 8
        assert extrap == sorted(extrap)
        assert all(date.fromisoformat(d).weekday() < 5 for d in extrap)

    # Backtest forecasts must also work when trading_calendar has no future dates.
    with db.market() as m, db.db() as c:
        m.execute("delete from trading_calendar where trade_date > ?", [DAY])
        s = db.settings(c)
        b = funnel.bars(m, TH, DAY, 120, True)
        called_dates = []

        def fake_pred(stocks, tier):
            called_dates.extend(stocks[0]["dates"])
            return {
                CODE: dict(
                    status="OK",
                    device="cpu",
                    paths=10,
                    ms=5,
                    points=[dict(lowerBand=9)],
                    target="15.00",
                )
            }

        monkeypatch.setattr(backtest.predict, "run", fake_pred)
        # Use a different model tier so cache misses and triggers prediction.
        res = backtest.forecasts(
            m,
            DAY,
            s | dict(kronos_model_tier="mini"),
            [(dict(code=CODE, thscode=TH), b)],
        )
        assert CODE in res and len(called_dates) == s["kronos_pred_days"]


def test_historical_calendar_backfill_preserves_official_rows(storage, monkeypatch):
    # Official THS calendar only covers [2025-12-16, 2026-12-16]; mark 2026-06-01 explicitly closed.
    with db.market() as m:
        m.execute("delete from trading_calendar")
        m.execute(
            "insert into trading_calendar select d, dayofweek(d) between 1 and 5 "
            "from generate_series('2025-12-16'::date, '2026-12-16'::date, interval 1 day) t(d)"
        )
        m.execute(
            "update trading_calendar set is_open=false where trade_date='2026-06-01'"
        )

        # Construct 2 years of daily bars [2024-12-16, 2026-12-16] (weekdays only, plus 2026-06-01).
        parquet_path = storage / "two_year.parquet"
        m.execute(
            f"""copy (
                select '600519.SH' as thscode,
                       (epoch(cast(d as timestamp))::bigint - 28800) * 1000 as date_ms,
                       10.0 as open_price, 11.0 as high_price, 9.0 as low_price, 10.5 as close_price,
                       1000.0 as volume, 200000000.0 as turnover, 'none' as adjusted
                from generate_series('2024-12-16'::date, '2026-12-16'::date, interval 1 day) t(d)
                where dayofweek(d) between 1 and 5
            ) to '{parquet_path}' (format parquet)"""
        )
        ths.ingest(m, str(parquet_path), action=False)

        # Historical 2024-12-16..2025-12-15 must be backfilled cleanly:
        # 2024-12-16 (Monday) has bar -> is_open=True; 2024-12-21 (Saturday) has no bar -> is_open=False.
        assert (
            m.execute(
                "select is_open from trading_calendar where trade_date='2024-12-16'"
            ).fetchone()[0]
            is True
        )
        assert (
            m.execute(
                "select is_open from trading_calendar where trade_date='2024-12-21'"
            ).fetchone()[0]
            is False
        )
        # Official row 2026-06-01=False must NOT be overwritten by daily_bars backfill!
        assert (
            m.execute(
                "select is_open from trading_calendar where trade_date='2026-06-01'"
            ).fetchone()[0]
            is False
        )
        total_cal = m.execute(
            "select count(*) from trading_calendar where trade_date between '2024-12-16' and '2026-12-16'"
        ).fetchone()[0]
        assert total_cal == (date(2026, 12, 16) - date(2024, 12, 16)).days + 1

    # Subsequent ths.calendar() sync for [2025-12-16..2026-12-16] must NOT erase 2024-12-16 rows.
    def fake_get(path, **params):
        if path == "a-share/calendar/trading-days":
            return {"item": [{"date": "20261215"}, {"date": "20261216"}]}
        if path == "meta/tickers/list":
            return {"item": []}
        raise AssertionError(path)

    monkeypatch.setattr(ths, "get", fake_get)
    ths.calendar()
    with db.market() as m:
        assert (
            m.execute(
                "select is_open from trading_calendar where trade_date='2024-12-16'"
            ).fetchone()[0]
            is True
        )


def test_shortlist_fundamentals_anti_storm_and_cache(storage, monkeypatch):
    n_stocks = 520
    codes = [f"60{i:04d}" for i in range(1, n_stocks + 1)]
    thscodes = [c + ".SH" for c in codes]

    # Build 125 trading days up to DAY with clean PULLBACK pattern for all 520 stocks:
    # Steady upward trend (close rising gently) + shrinking last-3-day volume + close near ma5/ma10/ma20.
    with db.market() as m:
        m.execute("delete from dim_stocks")
        m.execute("delete from daily_bars")
        m.execute("delete from stock_fundamental_risks")
        open_days = [
            r[0]
            for r in m.execute(
                "select trade_date from trading_calendar where is_open and trade_date<=? order by 1 desc limit 125",
                [DAY],
            ).fetchall()
        ][::-1]
        assert len(open_days) == 125

        m.executemany(
            "insert into dim_stocks values (?,?,?,?,?,'2015-01-01',false,false,now())",
            [(f"{c}.SH", c, f"样本{c}", f"YB{i}", "MAIN") for i, c in enumerate(codes)],
        )
        # Vectorized SQL generation for 520 * 125 = 65,000 bars (fast!).
        m.execute(
            """with days as (
                select trade_date, row_number() over(order by trade_date) idx
                from trading_calendar
                where is_open and trade_date between ? and ?
            ),
            syms as (select thscode, row_number() over(order by thscode) sidx from dim_stocks)
            insert into daily_bars
            select
                s.thscode,
                d.trade_date,
                10.0 + 0.02 * d.idx as open,
                10.1 + 0.02 * d.idx as high,
                9.9 + 0.02 * d.idx as low,
                10.0 + 0.02 * d.idx as close,
                case when d.idx > 122 then 5000.0 else 10000.0 end as volume,
                200000000.0 + s.sidx * 1000.0 as turnover
            from syms s cross join days d""",
            [open_days[0], open_days[-1]],
        )
        m.execute(
            "insert into sector_constituents select '881101.TI', '主线科技', thscode, ? from dim_stocks",
            [DAY],
        )
        for idx_code, idx_name, idx_type in [
            ("000001.SH", "上证指数", "BROAD"),
            ("000300.SH", "沪深300", "BROAD"),
            ("881101.TI", "主线科技", "INDUSTRY"),
        ]:
            m.execute(
                """insert into index_daily_bars(index_code,index_name,index_type,trade_date,close,turnover)
                select ?,?,?,trade_date,100 + row_number() over(order by trade_date), 500000000
                from trading_calendar where is_open and trade_date between ? and ?""",
                [idx_code, idx_name, idx_type, open_days[0], open_days[-1]],
            )

    api_counts = {"valuations": 0, "income": 0, "notices": 0}

    def fake_get(path, **params):
        if path == "a-share/valuations/snapshot":
            api_counts["valuations"] += 1
            batch = params["thscodes"].split(",")
            assert len(batch) <= 100
            return {
                "item": [{"thscode": c, "pe_ttm": 18.0, "pb_mrq": 2.0} for c in batch]
            }
        if path == "a-share/financials/income-statements-batch":
            api_counts["income"] += 1
            batch = params["thscodes"].split(",")
            assert len(batch) <= 10
            return {
                "item": [
                    {
                        "thscode": c,
                        "item": [
                            {"report_date_ms": ths.ms(PREV), "net_profit": 100000.0}
                        ],
                    }
                    for c in batch
                ]
            }
        if path == "news/notice/list":
            api_counts["notices"] += 1
            return {"items": []}
        raise AssertionError(path)

    monkeypatch.setattr(ths, "get", fake_get)
    monkeypatch.setattr(
        ths,
        "sync",
        lambda d: ({th: ("主线科技", db.D("20")) for th in thscodes}, set(), (50, 2)),
    )
    monkeypatch.setattr(
        funnel.predict,
        "run",
        lambda stocks, tier: {
            item["code"]: dict(
                status="OK",
                device="cpu",
                paths=10,
                ms=5,
                points=[
                    dict(date=d, lowerBand=9, medianClose=16, upperBand=20)
                    for d in item["dates"]
                ],
                target="16.00",
            )
            for item in stocks
        },
    )

    # First run: must converge to shortlist <= 60 (NOT 520!).
    run1 = funnel.begin({"trade_date": DAY})
    try:
        report1 = funnel.screen(run1["id"], DAY, sync=True)
    finally:
        funnel.lock.release()

    assert report1["status"] == "SUCCESS", report1
    assert report1["n0_universe"] == n_stocks
    assert report1["n2_after_l2"] == 35
    assert api_counts["notices"] == funnel.SHORTLIST_LIMIT == 60
    assert api_counts["valuations"] == 1
    assert api_counts["income"] == 6

    # Second run on same day: must hit local stock_fundamental_risks cache -> 0 remote calls!
    api_counts = {"valuations": 0, "income": 0, "notices": 0}
    run2 = funnel.begin({"trade_date": DAY})
    try:
        report2 = funnel.screen(run2["id"], DAY, sync=True)
    finally:
        funnel.lock.release()
    assert report2["status"] == "SUCCESS"
    assert api_counts == {"valuations": 0, "income": 0, "notices": 0}


def test_ths_contract_empty_financials_null_notices_and_4001_backoff(monkeypatch):
    # 1. Test ths.get() backoff retry on business code 4001 and HTTP 429.
    monkeypatch.setattr(ths, "RETRY_DELAYS", (0, 0.001, 0.001, 0.001))
    monkeypatch.setattr(ths, "secret", lambda k: "test_api_key_fixture")
    attempts = []

    def fake_http_get(url, params=None, headers=None, timeout=None):
        attempts.append(len(attempts) + 1)
        req = httpx.Request("GET", url)
        if len(attempts) == 1:
            return httpx.Response(
                429, json={"code": 4001, "message": "too many requests"}, request=req
            )
        if len(attempts) == 2:
            return httpx.Response(
                200, json={"code": 4001, "message": "rate limit"}, request=req
            )
        return httpx.Response(
            200, json={"code": 0, "data": {"item": [{"ok": True}]}}, request=req
        )

    monkeypatch.setattr(ths.httpx, "get", fake_http_get)
    assert ths.items("a-share/test") == [{"ok": True}]
    assert len(attempts) == 3

    # 2. Test ths.fundamentals() resilience against empty financials, null notice date,
    #    negative PE, and per-stock notice timeout/4001 failure.
    a_ok = "600001.SH"
    b_empty_fin = "600002.SH"
    c_reg_risk = "600003.SH"
    d_timeout = "600004.SH"

    def fake_get_fund(path, **params):
        if path == "a-share/valuations/snapshot":
            return {
                "item": [
                    {"thscode": a_ok, "pe_ttm": 15.0, "pb_mrq": 1.8},
                    {"thscode": b_empty_fin, "pe_ttm": -12.5, "pb_mrq": None},
                ]
            }
        if path == "a-share/financials/income-statements-batch":
            return {
                "item": [
                    {
                        "thscode": a_ok,
                        "item": [
                            {"report_date_ms": ths.ms(PREV), "net_profit": 5000.0}
                        ],
                    },
                    {"thscode": b_empty_fin, "item": []},
                    {
                        "thscode": c_reg_risk,
                        "item": [
                            {"report_date_ms": ths.ms(PREV), "net_profit": 8000.0}
                        ],
                    },
                    {
                        "thscode": d_timeout,
                        "item": [
                            {"report_date_ms": ths.ms(PREV), "net_profit": 9000.0}
                        ],
                    },
                ]
            }
        if path == "news/notice/list":
            code = params["thscode"]
            if code == d_timeout:
                raise ValueError("同花顺接口错误(code=4001): rate limit")
            if code == c_reg_risk:
                return {
                    "items": [
                        {
                            "seq": "1",
                            "date": None,
                            "time": str(ths.ms(PREV) / 1000.0),
                            "title": "关于收到证监会立案调查通知书的公告",
                        }
                    ]
                }
            return {"items": []}
        raise AssertionError(path)

    monkeypatch.setattr(ths, "get", fake_get_fund)
    with db.market() as m:
        ths.fundamentals(m, [a_ok, b_empty_fin, c_reg_risk, d_timeout], DAY)
        stored = {
            r["thscode"]: r for r in db.rows(m, "select * from stock_fundamental_risks")
        }
        assert stored[a_ok]["latest_net_profit"] == 5000.0
        assert stored[a_ok]["has_regulatory_risk"] is False
        assert stored[b_empty_fin]["latest_net_profit"] is None
        assert stored[b_empty_fin]["pe_ttm"] == -12.5
        assert stored[b_empty_fin]["has_regulatory_risk"] is False
        assert stored[c_reg_risk]["has_regulatory_risk"] is True
        # Stock D failed notice check: must NOT be falsely marked safe in cache, and A/B/C unaffected.
        assert d_timeout not in stored


def test_error_observability_and_secret_redaction(client, monkeypatch, caplog):
    caplog.set_level(logging.ERROR)
    leaked_key = "ths_live_" + "secret_12345"
    leaked_sig = "deadbeef" + "123456"
    leaked_cred = "AKIA" + "TESTCRED00001234"
    leaked_url = (
        "https://oss.example.com/daily-k.parquet"
        f"?X-Amz-Signature={leaked_sig}&X-Amz-Credential={leaked_cred}"
    )

    # Direct sanitize() coverage for key/auth/bearer/presigned URL patterns.
    raw = (
        f"GET {leaked_url} failed with X-api-key={leaked_key} "
        f"Authorization: Bearer sk-demo-token-99999 api_key={leaked_key}"
    )
    cleaned = db.sanitize(raw)
    for secret_val in (
        leaked_key,
        leaked_sig,
        leaked_cred,
        "X-Amz-Signature",
        "X-Amz-Credential",
        "sk-demo-token-99999",
    ):
        assert secret_val not in cleaned
    assert "https://oss.example.com/daily-k.parquet?[REDACTED]" in cleaned

    # End-to-end funnel failure via ths.download raising sensitive error text.
    monkeypatch.setattr(ths, "calendar", lambda: None)

    def boom_download(kind):
        raise RuntimeError(f"download failed X-api-key={leaked_key} url={leaked_url}")

    monkeypatch.setattr(ths, "download", boom_download)

    res = client.post(
        API + "/screener/runs/trigger",
        json={"syncMarketData": True, "tradeDate": DAY},
    )
    assert res.status_code == 202
    row = _wait_funnel(client, res.json()["data"]["id"])
    assert row["status"] == "FAILED"
    assert "[eod_sync:daily_bars]" in row["error_message"]
    assert "[eod_sync:daily_bars]" in caplog.text
    combined = row["error_message"] + "\n" + caplog.text
    for secret_val in (
        leaked_key,
        leaked_sig,
        leaked_cred,
        "X-Amz-Signature",
        "X-Amz-Credential",
    ):
        assert secret_val not in combined


def test_m01_sanitize_userinfo_auth_schemes_and_url_secrets():
    user_part = "oss" + "user"
    pass_part = "SecretOss" + "Pass99"
    sig_part = "sig" + "123"
    url_with_creds = (
        "http://"
        + user_part
        + ":"
        + pass_part
        + "@127.0.0.1:18688/oss/daily-k.parquet?X-Amz-Signature="
        + sig_part
    )
    cleaned_url = db.sanitize(f"GET {url_with_creds} failed")
    assert (
        "http://[REDACTED]@127.0.0.1:18688/oss/daily-k.parquet?[REDACTED]"
        in cleaned_url
    )
    for secret_val in (user_part, pass_part, sig_part, "X-Amz-Signature"):
        assert secret_val not in cleaned_url

    basic_val = "dXNlcjpw" + "YXNzMTIzNDU2"
    apikey_val = "secret_" + "777"
    token_val = "tok_" + "888"
    digest_resp = "9988" + "7766"
    bearer_val = "br_" + "999"

    cases = [
        (f"Authorization: Basic {basic_val} status=401", [basic_val], "status=401"),
        (f"Authorization=Basic {basic_val}", [basic_val], None),
        (f"{{'Authorization': 'Basic {basic_val}'}}", [basic_val], None),
        (f"Authorization: ApiKey {apikey_val}", [apikey_val], None),
        (f"Authorization: Api-Key {apikey_val}", [apikey_val], None),
        (f'{{"Authorization": "ApiKey {apikey_val}"}}', [apikey_val], None),
        (f"Authorization: Token {token_val}", [token_val], None),
        (
            f'Authorization: Digest username="admin", response="{digest_resp}"',
            ["admin", digest_resp],
            None,
        ),
        (
            f'Authorization: Digest username="admin", nonce="n_abc", response="{digest_resp}" err',
            ["admin", "n_abc", digest_resp],
            "err",
        ),
        (
            '{"Authorization": "Digest username=\\"admin\\", response=\\"'
            + digest_resp
            + '\\""}',
            ["admin", digest_resp],
            None,
        ),
        (f"Authorization: Bearer {bearer_val}", [bearer_val], None),
        (f"Bearer {bearer_val} failed", [bearer_val], "failed"),
    ]
    for raw, must_hide, must_keep in cases:
        cleaned = db.sanitize(raw)
        for hidden in must_hide:
            assert hidden not in cleaned, (raw, cleaned)
        assert "[REDACTED]" in cleaned, (raw, cleaned)
        if must_keep:
            assert must_keep in cleaned, (raw, cleaned)

    extracted = ths._extract_url_secrets(url_with_creds)
    assert user_part in extracted
    assert pass_part in extracted
    assert sig_part in extracted

    encoded_user = "u%3A" + "name"
    encoded_pass = "p%40ss" + "word"
    encoded_url = (
        "https://"
        + encoded_user
        + ":"
        + encoded_pass
        + "@example.invalid/data.parquet?sig="
        + sig_part
    )
    extracted_enc = ths._extract_url_secrets(encoded_url)
    for expected in (encoded_user, "u:name", encoded_pass, "p@ssword", sig_part):
        assert expected in extracted_enc


def test_m02_ingest_filters_nonpositive_ohlc_bars(storage):
    dirty_path = storage / "dirty_ohlc.parquet"
    d1_ms = ths.ms("2026-12-15")
    d2_ms = ths.ms("2026-12-16")

    with db.market() as m:
        m.execute("delete from daily_bars")
        m.execute(
            f"""copy (
                select * from (values
                    ('600519.SH', 'none', {d1_ms}::bigint, 10.0::double, 11.0::double, 9.5::double, 10.5::double, 1000.0::double, 200000000.0::double),
                    ('000001.SZ', 'none', {d2_ms}::bigint, 0.0::double, 0.0::double, 0.0::double, 10.5::double, 500.0::double, 5000.0::double),
                    ('000002.SZ', 'none', {d2_ms}::bigint, -1.0::double, 11.0::double, -2.0::double, 10.5::double, 500.0::double, 5000.0::double),
                    ('000003.SZ', 'none', {d2_ms}::bigint, 10.0::double, 0.0::double, 9.5::double, 10.5::double, 500.0::double, 5000.0::double),
                    ('000004.SZ', 'none', {d2_ms}::bigint, 10.0::double, 11.0::double, 0.0::double, 10.5::double, 500.0::double, 5000.0::double),
                    ('000005.SZ', 'none', {d2_ms}::bigint, 'NaN'::double, 11.0::double, 9.5::double, 10.5::double, 500.0::double, 5000.0::double),
                    ('000006.SZ', 'none', {d2_ms}::bigint, 10.0::double, 'Infinity'::double, 9.5::double, 10.5::double, 500.0::double, 5000.0::double)
                ) as t(thscode, adjusted, date_ms, open_price, high_price, low_price, close_price, volume, turnover)
            ) to '{dirty_path}' (format parquet)"""
        )
        ths.ingest(m, str(dirty_path), action=False)
        rows_daily = m.execute(
            "select thscode, trade_date, open, high, low, close from daily_bars order by thscode, trade_date"
        ).fetchall()
        assert rows_daily == [
            ("600519.SH", date(2026, 12, 15), 10.0, 11.0, 9.5, 10.5),
        ]


def test_m03_valid_empty_financials_success_and_batch_error_recovery(
    storage, monkeypatch
):
    n_stocks = 12
    codes = [f"60{i:04d}" for i in range(1, n_stocks + 1)]
    thscodes = [c + ".SH" for c in codes]
    empty_fin_th = thscodes[0]
    batch2_th = set(thscodes[10:])

    with db.market() as m:
        m.execute("delete from dim_stocks")
        m.execute("delete from daily_bars")
        m.execute("delete from stock_fundamental_risks")
        open_days = [
            r[0]
            for r in m.execute(
                "select trade_date from trading_calendar where is_open and trade_date<=? order by 1 desc limit 125",
                [DAY],
            ).fetchall()
        ][::-1]
        m.executemany(
            "insert into dim_stocks values (?,?,?,?,?,'2015-01-01',false,false,now())",
            [(f"{c}.SH", c, f"样本{c}", f"YB{i}", "MAIN") for i, c in enumerate(codes)],
        )
        m.execute(
            """with days as (
                select trade_date, row_number() over(order by trade_date) idx
                from trading_calendar
                where is_open and trade_date between ? and ?
            ),
            syms as (select thscode, row_number() over(order by thscode) sidx from dim_stocks)
            insert into daily_bars
            select
                s.thscode,
                d.trade_date,
                10.0 + 0.02 * d.idx as open,
                10.1 + 0.02 * d.idx as high,
                9.9 + 0.02 * d.idx as low,
                10.0 + 0.02 * d.idx as close,
                case when d.idx > 122 then 5000.0 else 10000.0 end as volume,
                200000000.0 + s.sidx * 1000.0 as turnover
            from syms s cross join days d""",
            [open_days[0], open_days[-1]],
        )
        m.execute(
            "insert into sector_constituents select '881101.TI', '主线科技', thscode, ? from dim_stocks",
            [DAY],
        )
        for idx_code, idx_name, idx_type in [
            ("000001.SH", "上证指数", "BROAD"),
            ("000300.SH", "沪深300", "BROAD"),
            ("881101.TI", "主线科技", "INDUSTRY"),
        ]:
            m.execute(
                """insert into index_daily_bars(index_code,index_name,index_type,trade_date,close,turnover)
                select ?,?,?,trade_date,100 + row_number() over(order by trade_date), 500000000
                from trading_calendar where is_open and trade_date between ? and ?""",
                [idx_code, idx_name, idx_type, open_days[0], open_days[-1]],
            )

    state = {"fail_batch2": False, "income_calls": []}

    def fake_get(path, **params):
        if path == "a-share/valuations/snapshot":
            batch = params["thscodes"].split(",")
            return {
                "item": [{"thscode": c, "pe_ttm": 18.0, "pb_mrq": 2.0} for c in batch]
            }
        if path == "a-share/financials/income-statements-batch":
            batch = params["thscodes"].split(",")
            state["income_calls"].append(batch)
            if state["fail_batch2"] and any(c in batch2_th for c in batch):
                raise ValueError("同花顺接口错误(code=5001): upstream busy")
            return {
                "item": [
                    {
                        "thscode": c,
                        "item": []
                        if c == empty_fin_th
                        else [{"report_date_ms": ths.ms(PREV), "net_profit": 100000.0}],
                    }
                    for c in batch
                ]
            }
        if path == "news/notice/list":
            return {"items": []}
        raise AssertionError(path)

    monkeypatch.setattr(ths, "get", fake_get)
    monkeypatch.setattr(
        ths,
        "sync",
        lambda d: ({th: ("主线科技", db.D("20")) for th in thscodes}, set(), (50, 2)),
    )
    monkeypatch.setattr(
        funnel.predict,
        "run",
        lambda stocks, tier: {
            item["code"]: dict(
                status="OK",
                device="cpu",
                paths=10,
                ms=5,
                points=[
                    dict(date=d, lowerBand=9, medianClose=16, upperBand=20)
                    for d in item["dates"]
                ],
                target="16.00",
            )
            for item in stocks
        },
    )

    # Scenario 1: 1 stock returns valid empty financials (item: []); all remote calls succeed.
    run1 = funnel.begin({"trade_date": DAY})
    try:
        report1 = funnel.screen(run1["id"], DAY, sync=True)
    finally:
        funnel.lock.release()
    assert report1["status"] == "SUCCESS", report1
    assert report1["error_message"] is None
    with db.db() as c:
        rej = db.one(
            c,
            "select * from funnel_l1_rejections where run_id=? and code=?",
            run1["id"],
            codes[0],
        )
        assert rej
        assert not db.one(
            c,
            "select * from funnel_candidates where run_id=? and code=?",
            run1["id"],
            codes[0],
        )
    with db.market() as m:
        cached = db.one(
            m,
            "select * from stock_fundamental_risks where thscode=?",
            empty_fin_th,
        )
        assert str(cached["updated_at"]) == DAY
        assert cached["latest_net_profit"] is None
        assert cached["has_regulatory_risk"] is False

    # Scenario 2: Batch 2 income fetch raises exception -> NOT cached for day, run is PARTIAL;
    # same-day retry after recovery automatically fetches only the failed batch -> SUCCESS.
    with db.market() as m:
        m.execute("delete from stock_fundamental_risks")
    state["fail_batch2"] = True
    state["income_calls"].clear()
    run2 = funnel.begin({"trade_date": DAY})
    try:
        report2 = funnel.screen(run2["id"], DAY, sync=True)
    finally:
        funnel.lock.release()
    assert report2["status"] == "PARTIAL", report2
    assert "财报或风险公告" in (report2["error_message"] or "")
    with db.market() as m:
        cached_codes = {
            r[0]
            for r in m.execute(
                "select thscode from stock_fundamental_risks where updated_at=?", [DAY]
            ).fetchall()
        }
        assert cached_codes == set(thscodes[:10])
        assert not (cached_codes & batch2_th)

    # API recovers -> same-day retry auto-backfills batch 2 only and turns SUCCESS.
    state["fail_batch2"] = False
    state["income_calls"].clear()
    run3 = funnel.begin({"trade_date": DAY})
    try:
        report3 = funnel.screen(run3["id"], DAY, sync=True)
    finally:
        funnel.lock.release()
    assert report3["status"] == "SUCCESS", report3
    assert report3["error_message"] is None
    assert state["income_calls"] == [thscodes[10:]]
    with db.market() as m:
        cached_codes = {
            r[0]
            for r in m.execute(
                "select thscode from stock_fundamental_risks where updated_at=?", [DAY]
            ).fetchall()
        }
        assert cached_codes == set(thscodes)


def test_m02_funnel_begin_releases_sqlite_write_lock_during_resolve_trade_date(
    storage, monkeypatch
):
    import sqlite3

    concurrent_write_ok = False

    def slow_resolve():
        nonlocal concurrent_write_ok
        conn = sqlite3.connect(db.data() / "app.sqlite", timeout=0.05)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                "INSERT INTO system_job_logs(job_name, trade_date, status, summary, created_at) "
                "VALUES ('internal:lock_probe', ?, 'SUCCESS', 'ok', ?)",
                (DAY, db.stamp()),
            )
            conn.commit()
            concurrent_write_ok = True
        finally:
            conn.close()
        return DAY

    monkeypatch.setattr(funnel, "resolve_trade_date", slow_resolve)
    run = funnel.begin({})
    try:
        assert concurrent_write_ok is True
        assert run["tradeDate"] == DAY
    finally:
        funnel.lock.release()


def test_m03_ingest_timestamptz_converts_to_shanghai_date(storage):
    tz_date_path = storage / "tz_date.parquet"
    tz_trade_date_path = storage / "tz_trade_date.parquet"
    tz_adj_path = storage / "tz_adj.parquet"

    with db.market() as m:
        m.execute("delete from daily_bars")
        m.execute("delete from adjustment_factors")
        # Force DuckDB session timezone to UTC to prove SQL explicitly converts to Asia/Shanghai.
        m.execute("SET TimeZone = 'UTC'")

        # UTC 2026-12-15 16:00:00+00:00 == Asia/Shanghai 2026-12-16 00:00:00+08:00.
        m.execute(
            f"""copy (
                select '600519.SH' as thscode,
                       timestamptz '2026-12-15 16:00:00+00:00' as date,
                       10.0::double as open, 11.0::double as high,
                       9.5::double as low, 10.5::double as close,
                       1000.0::double as volume, 200000000.0::double as turnover
            ) to '{tz_date_path}' (format parquet)"""
        )
        ths.ingest(m, str(tz_date_path), action=False)

        m.execute(
            f"""copy (
                select '000858.SZ' as thscode,
                       timestamptz '2026-12-15 16:00:00+00:00' as trade_date,
                       20.0::double as open, 21.0::double as high,
                       19.5::double as low, 20.5::double as close,
                       1000.0::double as volume, 50000000.0::double as turnover
            ) to '{tz_trade_date_path}' (format parquet)"""
        )
        ths.ingest(m, str(tz_trade_date_path), action=False)

        rows_daily = m.execute(
            "select thscode, trade_date from daily_bars order by thscode"
        ).fetchall()
        assert rows_daily == [
            ("000858.SZ", date(2026, 12, 16)),
            ("600519.SH", date(2026, 12, 16)),
        ]

        m.execute(
            f"""copy (
                select '600519.SH' as thscode,
                       timestamptz '2026-12-15 16:00:00+00:00' as ex_date,
                       0.5::double as dividend_per_share,
                       0.0::double as per_share_bonus,
                       0.0::double as allotment_ratio,
                       0.0::double as allotment_price
            ) to '{tz_adj_path}' (format parquet)"""
        )
        ths.ingest(m, str(tz_adj_path), action=True)
        adj_row = m.execute(
            "select thscode, ex_date from adjustment_factors"
        ).fetchone()
        assert adj_row == ("600519.SH", date(2026, 12, 16))


def test_r2_multi_year_chunked_ingest_and_idempotent_overwrite(storage):
    multi_year_path = storage / "ten_year_daily.parquet"
    empty_path = storage / "empty_daily.parquet"

    with db.market() as m:
        m.execute("delete from daily_bars")
        m.execute("delete from trading_calendar")
        # Seed a stale/truncated historical row that must be overwritten idempotently.
        m.execute(
            "insert into daily_bars values ('600519.SH', '2017-06-15', 1.0, 1.0, 1.0, 1.0, 1.0, 1.0)"
        )
        # Build synthetic 10-year (2017..2026) Parquet mixing valid rows with NULL/NaN/negative/zero/adjusted rows.
        m.execute(
            f"""copy (
                with yrs as (select unnest(range(2017, 2027)) as yr),
                valid_rows as (
                    select
                        '600519.SH' as thscode,
                        'none' as adjusted,
                        (epoch(cast(make_date(yr, 6, 15) as timestamp))::bigint - 28800) * 1000 as date_ms,
                        (100.0 + yr - 2017)::double as open_price,
                        (105.0 + yr - 2017)::double as high_price,
                        (98.0 + yr - 2017)::double as low_price,
                        (102.0 + yr - 2017)::double as close_price,
                        10000.0::double as volume,
                        200000000.0::double as turnover
                    from yrs
                    union all
                    select
                        '000858.SZ' as thscode,
                        NULL::varchar as adjusted,
                        (epoch(cast(make_date(yr, 11, 20) as timestamp))::bigint - 28800) * 1000 as date_ms,
                        50.0::double, 52.0::double, 49.0::double, 51.0::double,
                        NULL::double, 80000000.0::double
                    from yrs
                ),
                dirty_rows as (
                    select * from (values
                        ('000001.SZ', 'none',    (epoch(timestamp '2018-03-10 00:00:00')::bigint - 28800) * 1000, NULL::double, 11.0::double, 9.0::double, 10.0::double, 100.0::double, 1000.0::double),
                        ('000002.SZ', 'none',    (epoch(timestamp '2020-04-10 00:00:00')::bigint - 28800) * 1000, 'NaN'::double, 11.0::double, 9.0::double, 10.0::double, 100.0::double, 1000.0::double),
                        ('000003.SZ', 'none',    (epoch(timestamp '2022-05-10 00:00:00')::bigint - 28800) * 1000, -5.0::double, 11.0::double, 9.0::double, 10.0::double, 100.0::double, 1000.0::double),
                        ('000004.SZ', 'none',    (epoch(timestamp '2024-06-10 00:00:00')::bigint - 28800) * 1000, 10.0::double, 11.0::double, 0.0::double, 10.0::double, 100.0::double, 1000.0::double),
                        ('600519.SH', 'forward', (epoch(timestamp '2025-06-15 00:00:00')::bigint - 28800) * 1000, 999.0::double, 999.0::double, 999.0::double, 999.0::double, 100.0::double, 1000.0::double)
                    ) as d(thscode, adjusted, date_ms, open_price, high_price, low_price, close_price, volume, turnover)
                )
                select * from valid_rows
                union all
                select * from dirty_rows
            ) to '{multi_year_path}' (format parquet)"""
        )

        # Spy wrapper to verify per-year chunked inserts and CHECKPOINT execution.
        executed_sql = []

        class SpyConn:
            def __init__(self, inner):
                self._inner = inner

            def execute(self, sql, params=None):
                executed_sql.append((sql, params))
                if params is None:
                    return self._inner.execute(sql)
                return self._inner.execute(sql, params)

        rows_ingested = ths.ingest(SpyConn(m), str(multi_year_path), action=False)
        assert rows_ingested == 20

        yearly_inserts = [
            (sql, params)
            for sql, params in executed_sql
            if "insert or replace into daily_bars" in sql.lower()
            and "make_date(?, 1, 1)" in sql.lower()
        ]
        assert len(yearly_inserts) == 10
        assert [p[1] for _, p in yearly_inserts] == list(range(2017, 2027))
        checkpoints = [
            sql for sql, _ in executed_sql if sql.strip().upper() == "CHECKPOINT"
        ]
        assert len(checkpoints) >= 11

        # Verify all 20 valid rows landed, all 5 dirty rows excluded, and stale 2017 row overwritten.
        total_cnt, min_d, max_d = m.execute(
            "select count(*), min(trade_date), max(trade_date) from daily_bars"
        ).fetchone()
        assert total_cnt == 20
        assert min_d == date(2017, 6, 15)
        assert max_d == date(2026, 11, 20)
        assert m.execute(
            "select close from daily_bars where thscode='600519.SH' and trade_date='2017-06-15'"
        ).fetchone() == (102.0,)
        assert m.execute(
            "select volume from daily_bars where thscode='000858.SZ' and trade_date='2026-11-20'"
        ).fetchone() == (0.0,)
        assert (
            m.execute(
                "select count(*) from daily_bars where thscode in ('000001.SZ','000002.SZ','000003.SZ','000004.SZ')"
            ).fetchone()[0]
            == 0
        )
        # Trading calendar must be backfilled across the full 2017..2026 range.
        assert m.execute(
            "select is_open from trading_calendar where trade_date='2017-06-15'"
        ).fetchone() == (True,)
        assert m.execute(
            "select is_open from trading_calendar where trade_date='2017-06-16'"
        ).fetchone() == (False,)
        assert m.execute(
            "select is_open from trading_calendar where trade_date='2026-11-20'"
        ).fetchone() == (True,)

        # Empty Parquet must succeed without error.
        m.execute(
            f"""copy (
                select '600519.SH'::varchar as thscode,
                       0::bigint as date_ms,
                       10.0::double as open_price, 11.0::double as high_price,
                       9.0::double as low_price, 10.5::double as close_price,
                       100.0::double as volume, 1000.0::double as turnover
                where false
            ) to '{empty_path}' (format parquet)"""
        )
        assert ths.ingest(m, str(empty_path), action=False) == 0


def test_r2_subprocess_isolated_parquet_ingest_daily_and_adj(storage, monkeypatch):
    daily_path = storage / "subproc_daily.parquet"
    adj_path = storage / "subproc_adj.parquet"
    d1_ms = ths.ms("2020-01-15")
    d2_ms = ths.ms("2026-12-16")

    with db.market() as m:
        m.execute("delete from daily_bars")
        m.execute("delete from adjustment_factors")
        m.execute("delete from trading_calendar")
        m.execute(
            f"""copy (
                select * from (values
                    ('600519.SH', 'none', {d1_ms}::bigint, 100.0::double, 102.0::double, 99.0::double, 101.0::double, 1000.0::double, 1000000.0::double),
                    ('600519.SH', 'none', {d2_ms}::bigint, 200.0::double, 205.0::double, 198.0::double, 203.0::double, 2000.0::double, 2000000.0::double),
                    ('000001.SZ', 'none', {d2_ms}::bigint, 0.0::double,   10.0::double,  9.0::double,  10.0::double,  100.0::double,  1000.0::double)
                ) as t(thscode, adjusted, date_ms, open_price, high_price, low_price, close_price, volume, turnover)
            ) to '{daily_path}' (format parquet)"""
        )
        m.execute(
            f"""copy (
                select * from (values
                    ('600519.SH', {d2_ms}::bigint, 25.0::double, 0.0::double, 0.0::double, 0.0::double),
                    ('000858.SZ', {d1_ms}::bigint, 2.5::double,  0.1::double, NULL::double, NULL::double)
                ) as t(thscode, ex_date_ms, dividend_per_share, per_share_bonus, allotment_ratio, allotment_price)
            ) to '{adj_path}' (format parquet)"""
        )

    # 1. Direct subprocess call against a brand-new empty DB path (tests idempotent DDL init).
    fresh_db = storage / "fresh_isolated" / "market.duckdb"
    fresh_tmp = storage / "fresh_isolated" / ".duckdb_tmp"
    backend_dir = Path(__file__).resolve().parents[1]
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "app.workers.parquet_ingest_runner"],
        cwd=str(backend_dir),
        input=json.dumps(
            {
                "db_path": str(fresh_db),
                "parquet_path": str(daily_path),
                "action": False,
                "temp_dir": str(fresh_tmp),
            }
        ),
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    stats = json.loads(proc.stdout.strip().splitlines()[-1])
    assert stats["ok"] is True
    assert stats["rows_ingested"] == 2
    assert stats["peak_bytes"] > 0

    # 2. End-to-end ths.download() with default db.market (unpatched) -> uses isolated subprocess.
    assert db.market is db._DEFAULT_MARKET
    assert ths.market is db._DEFAULT_MARKET
    monkeypatch.setenv("MY_STOCK_DUCKDB_MEMORY_LIMIT", "180MB")

    # Plant a stale spill fragment inside .duckdb_tmp to confirm post-subprocess cleanup.
    tmp_spill_dir = storage / ".duckdb_tmp"
    tmp_spill_dir.mkdir(parents=True, exist_ok=True)
    stale_spill = tmp_spill_dir / "duckdb_temp_storage-0.tmp"
    stale_spill.write_bytes(b"spill-fragment")

    created_tmp = []
    real_ntf = tempfile.NamedTemporaryFile

    def track_ntf(*args, **kwargs):
        f = real_ntf(*args, **kwargs)
        created_tmp.append(Path(f.name))
        return f

    monkeypatch.setattr(ths.tempfile, "NamedTemporaryFile", track_ntf)
    seen_chunk_sizes = []
    payload_map = {
        "daily-k": daily_path.read_bytes(),
        "adjustment-factors": adj_path.read_bytes(),
    }

    monkeypatch.setattr(
        ths,
        "get",
        lambda path, **kw: {
            "presigned_url": f"https://oss.example.invalid/{path.split('/')[-2]}.parquet?X-Amz-Signature=oksig999"
        },
    )

    @contextmanager
    def stream_payload(method, url, timeout=None):
        kind_key = "adjustment-factors" if "adjustment-factors" in url else "daily-k"
        data_bytes = payload_map[kind_key]

        class Resp:
            def raise_for_status(self):
                return self

            def iter_bytes(self, chunk_size=None):
                seen_chunk_sizes.append(chunk_size)
                yield data_bytes

        yield Resp()

    monkeypatch.setattr(ths.httpx, "stream", stream_payload)

    ths.download("daily-k")
    ths.download("adjustment-factors")

    assert seen_chunk_sizes == [1024 * 1024, 1024 * 1024]
    assert len(created_tmp) == 2
    assert all(not p.exists() for p in created_tmp)
    assert tmp_spill_dir.is_dir()
    assert list(tmp_spill_dir.iterdir()) == []
    assert db.is_market_ingesting() is False

    # Parent must immediately be able to read and write DuckDB with no residual file lock.
    with db.market() as m:
        assert m.execute(
            "select count(*), min(trade_date), max(trade_date) from daily_bars"
        ).fetchone() == (2, date(2020, 1, 15), date(2026, 12, 16))
        assert m.execute(
            "select thscode, ex_date, dividend_per_share, per_share_bonus "
            "from adjustment_factors order by thscode"
        ).fetchall() == [
            ("000858.SZ", date(2020, 1, 15), 2.5, 0.1),
            ("600519.SH", date(2026, 12, 16), 25.0, 0.0),
        ]
        assert m.execute(
            "select is_open from trading_calendar where trade_date='2020-01-15'"
        ).fetchone() == (True,)
        m.execute(
            "insert or replace into trading_calendar values ('2027-01-01', false)"
        )

    assert "torch" not in sys.modules
    rss_mb = psutil.Process().memory_info().rss / 1048576
    assert rss_mb < 300


def test_r2_health_reports_up_during_market_ingest_without_locking(
    client, storage, monkeypatch
):
    assert (storage / "market.duckdb").exists()

    def forbid_market_open():
        raise AssertionError("health() must not open market() while ingesting")

    monkeypatch.setattr(main, "market", forbid_market_open)
    with db.market_ingest_guard():
        assert db.is_market_ingesting() is True
        res = client.get(API + "/health")
        assert res.status_code == 200
        body = res.json()["data"]
        assert body["duckdbStatus"] == "UP"
        assert body["sqliteStatus"] == "UP"
        assert body["status"] == "UP"
    assert db.is_market_ingesting() is False

    # Guard resets cleanly even if an exception occurs inside.
    with pytest.raises(RuntimeError, match="boom"), db.market_ingest_guard():
        assert db.is_market_ingesting() is True
        raise RuntimeError("boom")
    assert db.is_market_ingesting() is False

    # Verify connect_duckdb retries transient lock IOException and re-raises non-lock IOException.
    attempts = {"count": 0}
    real_connect = db.duckdb.connect

    def flaky_connect(path, config=None):
        attempts["count"] += 1
        if attempts["count"] <= 2:
            raise db.duckdb.IOException(
                "IO Error: Could not set lock on file: Conflicting lock is held"
            )
        return real_connect(path, config=config)

    monkeypatch.setattr(db.duckdb, "connect", flaky_connect)
    con = db.connect_duckdb(storage / "market.duckdb", config={}, retries=5, delay=0.01)
    con.close()
    assert attempts["count"] == 3

    non_lock_attempts = {"count": 0}

    def non_lock_error(path, config=None):
        non_lock_attempts["count"] += 1
        raise db.duckdb.IOException("IO Error: Permission denied")

    monkeypatch.setattr(db.duckdb, "connect", non_lock_error)
    with pytest.raises(db.duckdb.IOException, match="Permission denied"):
        db.connect_duckdb(storage / "market.duckdb", config={}, retries=5, delay=0.01)
    assert non_lock_attempts["count"] == 1


def test_r2_subprocess_failure_sanitizes_secrets_and_cleans_temp(
    storage, monkeypatch, caplog
):
    caplog.set_level(logging.ERROR)
    sig_val = "r2_secret_sig_" + "987654321"
    cred_val = "AKIA" + "R2TESTCRED998877"
    secret_url = (
        "https://oss.example.invalid/dump/daily-k.parquet"
        f"?X-Amz-Signature={sig_val}&X-Amz-Credential={cred_val}"
    )

    created_tmp = []
    real_ntf = tempfile.NamedTemporaryFile

    def track_ntf(*args, **kwargs):
        f = real_ntf(*args, **kwargs)
        created_tmp.append(Path(f.name))
        return f

    monkeypatch.setattr(ths.tempfile, "NamedTemporaryFile", track_ntf)
    monkeypatch.setattr(ths, "get", lambda path, **kw: {"presigned_url": secret_url})

    @contextmanager
    def corrupt_stream(method, url, timeout=None):
        class Resp:
            def raise_for_status(self):
                return self

            def iter_bytes(self, chunk_size=None):
                yield b"corrupted-not-a-valid-parquet-file"

        yield Resp()

    monkeypatch.setattr(ths.httpx, "stream", corrupt_stream)

    with pytest.raises(db.StageError) as exc_daily:
        ths.download("daily-k")
    assert exc_daily.value.stage == "eod_sync:daily_bars"

    with pytest.raises(db.StageError) as exc_adj:
        ths.download("adjustment-factors")
    assert exc_adj.value.stage == "eod_sync:adjustment_factors"

    assert len(created_tmp) == 2
    assert all(not p.exists() for p in created_tmp)
    assert db.is_market_ingesting() is False

    combined = (
        str(exc_daily.value)
        + "\n"
        + exc_daily.value.detail
        + "\n"
        + str(exc_adj.value)
        + "\n"
        + caplog.text
    )
    for secret_val in (
        secret_url,
        sig_val,
        cred_val,
        "X-Amz-Signature",
        "X-Amz-Credential",
    ):
        assert secret_val not in combined


def test_r2_closing_bounded_30d_window_and_sparse_fallback(storage):
    with db.market() as m, db.db() as c:
        s = db.settings(c)
        m.execute("delete from daily_bars")
        m.execute("delete from index_daily_bars")

        # Seed broad index bars (20+ trading days ending at DAY).
        for idx_code, idx_name in [("000001.SH", "上证指数"), ("000300.SH", "沪深300")]:
            m.execute(
                """insert into index_daily_bars(index_code,index_name,index_type,trade_date,close,turnover)
                select ?,?,'BROAD',trade_date,3000.0 + row_number() over(order by trade_date),500000000
                from trading_calendar where is_open and trade_date<=?""",
                [idx_code, idx_name, DAY],
            )

        # Case A: 10-year history + >= 6 recent trading days within 30 calendar days -> hits bounded query only.
        m.execute(
            """insert into daily_bars
            select '600519.SH', make_date(yr, 6, 15), 10, 11, 9, 10, 1000, 1000000
            from (select unnest(range(2017, 2026)) as yr)"""
        )
        m.execute(
            """insert into daily_bars
            select '600519.SH', trade_date, 10, 11, 9, 10.5, 1000, 200000000
            from trading_calendar
            where is_open and trade_date between ?::date - 25 and ?""",
            [DAY, DAY],
        )

        queries = []

        class SpyConn:
            def __init__(self, inner):
                self._inner = inner

            def execute(self, sql, params=None):
                queries.append(sql)
                return self._inner.execute(sql, params)

        res_bounded = funnel.closing(SpyConn(m), s, DAY, (20, 2))
        assert res_bounded is not None
        assert res_bounded["total_turnover"] == "200000000.00"
        assert res_bounded["turnover_vs_5d_pct"] == "100.00"
        turnover_queries = [
            q for q in queries if "sum(turnover::decimal(23,2))" in q.lower()
        ]
        assert len(turnover_queries) == 1
        assert "between ?::date - 30 and ?" in turnover_queries[0].lower()

        # Case B: Sparse fixture (< 6 trading days in last 30 days, older bars > 30 days ago) -> falls back seamlessly.
        m.execute("delete from daily_bars")
        sparse_dates = [
            "2026-10-12",
            "2026-10-13",
            "2026-10-14",
            "2026-10-15",
            "2026-12-15",
            "2026-12-16",
        ]
        m.executemany(
            "insert into daily_bars values ('600519.SH', ?, 10.0, 11.0, 9.5, 10.5, 1000.0, ?)",
            [(d, 200000000.0 if d == DAY else 100000000.0) for d in sparse_dates],
        )
        queries.clear()
        res_sparse = funnel.closing(SpyConn(m), s, DAY, (15, 1))
        assert res_sparse is not None
        assert res_sparse["total_turnover"] == "200000000.00"
        assert res_sparse["turnover_vs_5d_pct"] == "200.00"
        turnover_queries = [
            q for q in queries if "sum(turnover::decimal(23,2))" in q.lower()
        ]
        assert len(turnover_queries) == 2
        assert "between ?::date - 30 and ?" in turnover_queries[0].lower()
        assert "where trade_date<=?" in turnover_queries[1].lower()
