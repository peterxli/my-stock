import io
import shutil
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from decimal import Decimal as D
from pathlib import Path
from urllib.parse import unquote

import openpyxl
import pytest
from test_core import (
    API,
    CODE,
    DAY,
    PREV,
    TH,
    load_bars,
    pair,
    post,
    temp,
)

from app import backtest, backup_service, config, db, funnel, news, paper, sentinel
from app.adapters import ths


@pytest.fixture
def pick(storage):
    run = funnel.begin({"trade_date": DAY})
    funnel.lock.release()
    with db.db(True) as c:
        db.update(c, "funnel_runs", dict(status="SUCCESS"))
        w = dict(
            run_id=run["id"],
            trade_date=PREV,
            code=CODE,
            thscode=TH,
            name="样本",
            board="MAIN",
            source="SYSTEM",
            pattern_type="PULLBACK",
            tier="TOP_PICK",
            latest_close="10",
            buy_low="9.90",
            buy_mid="10",
            buy_high="10.10",
            stop_loss_price="9.30",
            target_price="12",
            rr_ratio="2.86",
        )
        db.insert(c, "funnel_candidates", w)
        s = db.settings(c)
        funnel.save_temp(c, s, temp())
        return w, s


def clock(monkeypatch, d, h=10, minute=0):
    monkeypatch.setattr(
        db, "now", lambda: db.datetime(2026, 12, d, h, minute, tzinfo=db.TZ)
    )
    monkeypatch.setattr(sentinel, "now", db.now)
    monkeypatch.setattr(backup_service, "now", db.now)


def test_paper_live(client, pick, monkeypatch):
    w, s = pick
    post(client)
    monkeypatch.setattr(sentinel, "intraday", lambda s: True)
    monkeypatch.setattr(news, "enqueue", lambda positions: None)
    monkeypatch.setattr(sentinel.router, "fetch", lambda *a: {TH: ("10", "0")})
    monkeypatch.setattr(sentinel.pool, "submit", lambda *a, **kw: None)
    sentinel.poll(True)
    paper.live(s, [w], {TH: ("9", "-10")}, True)
    p = client.get(API + "/paper/overview").json()["data"]
    assert p["cashBalance"] == "69992.20" and p["positions"][0]["totalShares"] == 3000
    assert not p["positions"][0]["pendingLimitDownSell"]
    clock(monkeypatch, 17)
    paper.live(s, [], {TH: ("9", "-10")}, True)
    paper.live(s, [], {TH: ("9.2", "-8")}, True)
    assert client.get(API + "/paper/overview").json()["data"]["positions"][0][
        "pendingLimitDownSell"
    ]
    clock(monkeypatch, 18)
    paper.live(s, [], {TH: ("9.1", "1.11")}, False)
    trades = client.get(API + "/paper/trades").json()["data"]["items"]
    assert [t["matchMode"] for t in trades] == ["LIMIT_DOWN_NEXT_OPEN", "INTRADAY_LIVE"]
    assert (
        trades[0]["totalFee"] == "20.75" and trades[0]["realizedNetPnl"] == "-2728.55"
    )
    assert len(client.get(API + "/portfolio/trades").json()["data"]["items"]) == 1


@pytest.mark.parametrize("gap", [True, False])
def test_heartbeat_reset(client, pick, monkeypatch, gap):
    load_bars()
    post(client, price="9")
    w, s = pick
    with db.market() as m:
        m.execute(
            "insert into index_daily_bars(index_code,index_name,index_type,trade_date,close) values ('000300.SH','基准','BROAD',?,4000)",
            [DAY],
        )
    with db.db(True) as c:
        for start in (570, 780):
            for minute in range(start, start + 121, 2):
                if gap and minute == 810:
                    continue
                clock(monkeypatch, 16, *divmod(minute, 60))
                paper.heartbeat(c, w, 120)
    clock(monkeypatch, 16, 15, 15)
    sentinel.tick()
    paper.close()
    trades = client.get(API + "/paper/trades").json()["data"]["items"]
    assert len(trades) == int(gap)
    if gap:
        assert trades[0]["matchMode"] == "EOD_BACKFILL"
    before = client.get(API + "/paper/overview").json()["data"]["navCurve"][0]
    assert before["realReturnPct"] > 0 and before["hs300ReturnPct"] == 0
    assert (
        client.post(API + "/paper/reset", json={"confirmed": False}).status_code == 400
    )
    reset = client.post(API + "/paper/reset", json={"confirmed": True}).json()["data"]
    assert reset["navCurve"] == [before | dict(paperReturnPct=0)]
    assert (
        reset["cashBalance"] == "100000.00"
        and reset["winRatePct"] is None
        and not reset["positions"]
    )
    with db.db() as c:
        assert db.one(c, "select reset_count from paper_account")["reset_count"] == 1
        assert not db.rows(c, "select * from paper_trades")
        assert db.rows(c, "select * from portfolio_trades")


def test_paper_action_and_trailing(client, pick, monkeypatch):
    w, s = pick
    paper.live(s, [w], {TH: ("10", "0")}, True)
    clock(monkeypatch, 17)
    with db.market() as m:
        m.execute(
            "insert into adjustment_factors values (?, '2026-12-17',0.5,0.2,0,0)", [TH]
        )
    monkeypatch.setattr(sentinel.pool, "submit", lambda fn, *a, **kw: fn(*a, **kw))
    sentinel.actions()
    sentinel.actions()
    with db.db() as c:
        assert (
            len(
                db.rows(
                    c,
                    "select * from alert_logs where signal_type='EX_DIVIDEND' and plain_advice like '模拟仓%'",
                )
            )
            == 1
        )
    with db.db() as c:
        assert db.rows(c, "select account_type from corporate_action_adjustments") == [
            dict(account_type="PAPER")
        ]
        p = db.one(c, "select * from paper_positions")
        assert p["total_shares"] == 3600 and p["stop_loss_price"] == "7.33"
        assert paper.balance(c) == D("71492.20")
    paper.live(s, [], {TH: ("9", "4")}, False)
    assert (
        client.get(API + "/paper/overview").json()["data"]["positions"][0][
            "trailingStopPrice"
        ]
        == "8.730"
    )
    paper.live(s, [], {TH: ("8.72", "1")}, False)
    assert (
        client.get(API + "/paper/trades").json()["data"]["items"][0]["triggerReason"]
        == "TRAILING_STOP"
    )


def history():
    with db.market() as m:
        m.execute("""insert into daily_bars
        select '600519.SH',trade_date,p,p+0.01,p-0.30,p,100000-i,250000000 from
        (select trade_date,row_number() over(order by trade_date) i,10+0.01*i p from trading_calendar where is_open and trade_date<='2026-12-15')""")
        m.execute("update dim_stocks set updated_at='2025-01-01'")
        m.execute(
            "insert into stock_fundamental_risks values (?,1,1,1,1000,false,false,'','2025-12-01')",
            [TH],
        )
        m.execute(
            "insert into sector_constituents values ('A','板块',?,'2025-12-01')", [TH]
        )
        for code in ("000001.SH", "000300.SH", "A"):
            m.execute(
                "insert into index_daily_bars(index_code,index_name,index_type,trade_date,close,turnover) select ?,?,?,trade_date,close*100,turnover from daily_bars",
                [code, code, "INDUSTRY" if code == "A" else "BROAD"],
            )


def wait(client, i):
    start = time.monotonic()
    while time.monotonic() - start < 60:
        r = client.get(API + f"/backtests/{i}").json()["data"]
        if r["status"] in ("FAILED", "SUCCESS") and not funnel.lock.locked():
            return r
        time.sleep(0.05)
    pytest.fail("回测超时")


def test_year(client, monkeypatch):
    monkeypatch.setattr(config, "llm", lambda *a: pytest.fail("FAST模式禁止外部LLM"))
    history()
    body = dict(mode="FAST_DISCIPLINE", startDate="2025-12-16", endDate="2026-12-15")
    i = client.post(API + "/backtests", json=body).json()["data"]["id"]
    conflict = client.post(API + "/backtests", json=body)
    assert conflict.status_code == 409 and conflict.json()["code"] == "TASK_CONFLICT"
    with pytest.raises(db.Error) as err:
        funnel.begin({})
    assert err.value.status == 409
    result = wait(client, i)
    assert result["status"] == "SUCCESS" and result["totalTrades"] == 25
    assert result["progressPct"] == 100 and result["estimatedRemainSec"] == 0
    assert result["winRatePct"] == "100.0" and result["profitLossRatio"] is None
    assert (
        result["totalReturnPct"] == "9.41"
        and result["annualReturnPct"] == result["totalReturnPct"]
    )
    assert (
        len(result["equityCurve"]) == 261 and result["equityCurve"][0]["hs300Nav"] == 1
    )
    assert D(result["maxDrawdownPct"]) >= 0
    path = API + f"/backtests/{i}/trades"
    detail = client.get(path + "?pnlFilter=PROFIT&pageSize=200").json()["data"]
    assert detail["total"] == result["totalTrades"]
    print(
        "AC-31 FAST",
        result["totalTrades"],
        result["totalReturnPct"],
        result["styleStats"],
    )
    assert result["styleStats"]["lurk"]["closedTrades"] == 25
    assert result["styleStats"]["breakout"]["closedTrades"] == 0
    assert detail["items"][0]["stopLossPrice"] == "9.85"
    assert detail["items"][0]["pickStyle"] == "LURK"
    assert detail["items"][0]["totalFee"] == "30.36"
    assert detail["items"][0]["netPnl"] == "404.64"
    assert all(
        t["buyDate"] < t["sellDate"] and D(t["totalFee"]) > 0 for t in detail["items"]
    )
    assert not client.get(path + "?pnlFilter=LOSS").json()["data"]["total"]
    assert client.get(path + "?pageSize=10").status_code == 400
    assert "torch" not in sys.modules


def test_ai_cache_asof(client, monkeypatch):
    history()
    body = dict(mode="FULL_KRONOS_AI", startDate="2026-11-16", endDate="2026-12-15")
    assert (
        client.post(
            API + "/backtests", json=body | dict(startDate="2026-09-10")
        ).status_code
        == 400
    )
    calls = []

    def model(stocks, tier):
        first = stocks[0]
        calls.append(first["bars"][-1]["date"])
        assert max(b["date"] for b in first["bars"]) < min(first["dates"])
        return {
            CODE: dict(
                status="OK",
                target="18.12345",
                ms=10,
                paths=10,
                points=[dict(lowerBand=10)],
                device="cpu",
            )
        }

    monkeypatch.setattr(backtest.predict, "run", model)
    for _ in range(2):
        r = wait(
            client, client.post(API + "/backtests", json=body).json()["data"]["id"]
        )
        assert r["status"] == "SUCCESS" and r["totalTrades"] > 0
        assert calls and len(calls) == len(set(calls))
        path = API + f"/backtests/{r['id']}/trades"
        records = client.get(path).json()["data"]["items"]
        assert len(records) == r["totalTrades"] and all(
            t["stopLossPrice"] for t in records
        )
        export = client.get(path + "/export")
        assert export.status_code == 200
        book = openpyxl.load_workbook(io.BytesIO(export.content), read_only=True)
        try:
            header, *rows = book.active.values
            assert header[-3:] == ("风格", "入场温度", "止损价")
            assert len(rows) == len(records) and [x[-1] for x in rows] == [
                t["stopLossPrice"] for t in records
            ]
            print("AC-31 FULL", r["totalTrades"], "Excel", len(rows), rows[0][-3:])
        finally:
            book.close()
    with db.market() as m, db.db() as c:
        day = calls[0]
        s = db.settings(c)
        assert (
            db.one(c, "select median_target_price from kronos_predictions")[
                "median_target_price"
            ]
            == "18.12345"
        )
        baseline = backtest.signals(m, day, s, True, {})
        assert baseline
        m.execute("update daily_bars set close=10000 where trade_date>?", [day])
        m.execute(
            "insert into adjustment_factors values (?, '2026-12-15',5,2,0,0)", [TH]
        )
        assert backtest.signals(m, day, s, True, {}) == baseline
        m.execute("update stock_fundamental_risks set updated_at='2026-12-15'")
        # A future-only snapshot cannot establish eligibility as of the signal date.
        assert not backtest.signals(m, day, s, True, {})
        # A retained as-of safety snapshot restores exactly the original signal.
        m.execute(
            "update stock_fundamental_risks set risk_summary=?",
            ['{"history":{"2025-12-01":[1000,false,false]}}'],
        )
        assert backtest.signals(m, day, s, True, {}) == baseline
    r = client.post(
        API + "/backtests",
        json=body | dict(startDate="2020-01-01", endDate="2020-04-04"),
    )
    assert r.status_code == 202
    failed = wait(client, r.json()["data"]["id"])
    assert (
        failed["status"] == "FAILED"
        and failed["errorMessage"]
        and not funnel.lock.locked()
    )


def test_online_backup(client, storage, monkeypatch):
    post(client)
    nas = storage / "nas"
    nas.mkdir()
    old = storage / "backups/20261101"
    old.mkdir(parents=True)
    (old / "app_20261101_000000.sqlite").touch()
    (old / "unrelated.sqlite").touch()
    with db.db(True) as c:
        db.update(
            c, "system_settings", dict(nas_backup_dir=str(nas), backup_retention_days=7)
        )
    with db.db(True) as c:
        c.execute("update system_settings set total_capital='50000.00'")
        backup_service.publish(storage / "online.sqlite")
        with closing(sqlite3.connect(storage / "online.sqlite")) as restored:
            assert (
                restored.execute(
                    "select total_capital from system_settings"
                ).fetchone()[0]
                == "100000.00"
            )
    clock(monkeypatch, 16, 17)
    with ThreadPoolExecutor(2) as workers:
        schedule = workers.submit(sentinel.tick)
        manual = client.post(API + "/system/backups/trigger").json()["data"]
        schedule.result()
    assert manual["localOk"] and manual["nasStatus"] == "SUCCESS"
    assert list(old.iterdir()) == [old / "unrelated.sqlite"]
    path = Path(manual["localPath"])
    assert path.name == "app_20261216_170000.sqlite"
    assert (nas / path.name).read_bytes() == path.read_bytes()
    dest = storage / "independent"
    dest.mkdir()
    shutil.copy(path, dest / "app.sqlite")
    with monkeypatch.context() as isolated:
        isolated.setenv("MY_STOCK_DATA_DIR", str(dest))
        with db.db() as c:
            assert c.execute("pragma integrity_check").fetchone()[0] == "ok"
            assert db.settings(c)["total_capital"] == "50000.00"
            assert (
                db.one(c, "select * from portfolio_positions")["total_shares"] == 1000
            )
    nas.rename(storage / "offline")
    for _ in range(2):
        result = backup_service.run()
        assert result["localOk"] and result["nasStatus"] == "FAILED"
    with db.db() as c:
        assert (
            len(
                db.rows(
                    c,
                    "select * from alert_logs where signal_type='OPS_NAS_BACKUP_FAILED'",
                )
            )
            == 1
        )
        assert (
            db.one(
                c, "select * from system_job_logs where job_name='job_daily_backup'"
            )["nas_status"]
            == "SUCCESS"
        )
    assert client.get(API + "/system/jobs").status_code == 200


def test_backup_invalid(storage, monkeypatch):
    def corrupt(source, target):
        Path(target).write_bytes(b"corrupt database")

    monkeypatch.setattr(shutil, "copyfile", corrupt)
    with pytest.raises(sqlite3.DatabaseError):
        backup_service.publish(storage / "invalid.sqlite", storage / "source")
    assert not (storage / "invalid.sqlite").exists()


def test_news(client, monkeypatch):
    pair(client)
    calls = []
    delivered = []

    def fixture(path, **kw):
        calls.append(path)
        if path == "news/notice/list":
            return dict(items=[dict(id="1", date=DAY, title="重大事项")] * 2)
        assert path == "news/stock/timeline-list"
        return dict(items=[dict(seq="2", date=DAY, title="公司回购")])

    def model(s, prompt):
        if "回购" in prompt:
            raise TimeoutError
        return '{"sentiment":"NEGATIVE","plainInterpretation":"经营可能承压。"}'

    monkeypatch.setattr(ths, "get", fixture)
    monkeypatch.setattr(config, "llm", model)
    monkeypatch.setattr(config, "ding", lambda s, t, b: delivered.append(b) or True)
    with db.db(True) as c:
        db.update(c, "system_settings", dict(dingtalk_webhook_url="fixture"))
        positions = db.rows(c, "select * from portfolio_positions")
    news.scan(positions)
    news.scan(positions)
    result = client.get(API + f"/stocks/{CODE}/detail").json()["data"]["newsList"]
    assert len(result) == 2 and result[0]["plainInterpretation"] == "经营可能承压。"
    assert set(calls) == {"news/notice/list", "news/stock/timeline-list"}
    assert len(delivered) == 2
    with db.db() as c:
        a, b = db.rows(c, "select * from alert_logs order by id")
        assert a["level"] == "RED" and a["signal_type"] == "NEGATIVE_NEWS"
        assert a["t1_sellable_shares"] == 2000 and a["t1_frozen_shares"] == 1000
        assert b["level"] == "ORANGE" and b["signal_type"] == "POSITIVE_NEWS"


def test_workbooks(client, pick):
    w, _ = pick
    post(client)
    with db.db(True) as c:
        i = db.insert(
            c,
            "backtest_runs",
            dict(
                mode="FAST_DISCIPLINE",
                status="SUCCESS",
                start_date=PREV,
                end_date=DAY,
                params_json="{}",
                started_at=db.stamp(),
            ),
        )
        for n in range(53):
            code = str(600000 + n)
            db.insert(
                c,
                "funnel_candidates",
                w
                | dict(
                    code=code,
                    thscode=code + ".SH",
                    source="SYSTEM" if n < 52 else "WATCHLIST",
                ),
            )
            db.insert(
                c,
                "backtest_trades",
                dict(
                    run_id=i,
                    code=code,
                    name="样本",
                    buy_date=PREV,
                    buy_price="10",
                    sell_date=DAY,
                    sell_price="11",
                    shares=100,
                    sell_reason="TRAILING_STOP",
                    total_fee="10",
                    net_pnl="90" if n < 52 else "-1",
                    return_pct="9",
                ),
            )
            db.insert(
                c,
                "portfolio_trades",
                dict(
                    code=CODE,
                    thscode=TH,
                    board="MAIN",
                    name="样本",
                    trade_date=DAY,
                    side="SELL",
                    price="11",
                    shares=100,
                    gross_amount="1100",
                    commission="5",
                    transfer_fee="0.01",
                    stamp_duty="0.55",
                    total_fee="5.56",
                    realized_net_pnl="90" if n < 52 else "-1",
                ),
            )
    for n in range(53):
        sentinel.emit("NEGATIVE_NEWS", "样本", "消息", "RED" if n < 52 else "ORANGE")
    for path, name, label, count in [
        ("/screener/candidates/export?sources=SYSTEM", "选股候选池", "缩量回踩", 53),
        ("/alerts/export?levels=RED", "盯盘警报流水", "利空消息", 52),
        ("/portfolio/trades/export?pnlFilter=PROFIT", "实盘交割单", "卖出", 52),
        (
            f"/backtests/{i}/trades/export?pnlFilter=PROFIT",
            "历史回测明细",
            "移动止盈",
            52,
        ),
    ]:
        res = client.get(API + path)
        assert (
            res.headers["content-type"]
            == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        assert unquote(res.headers["content-disposition"]).endswith(
            name + "_20261216.xlsx"
        )
        book = openpyxl.load_workbook(io.BytesIO(res.content), read_only=True)
        data = list(book.active.values)
        assert len(data) == count + 1 and "代码" in data[0] and label in data[-1]
        book.close()


@pytest.mark.parametrize(
    "board,down,up",
    [("MAIN", 9, 11), ("CHINEXT", 8, 12), ("STAR", 8, 12), ("BSE", 7, 13)],
)
def test_price_limits_and_red(pick, board, down, up):
    assert paper.limits(board, D(10)) == (down, up)
    w, s = pick
    w.update(board=board, buy_high=str(up))
    paper.live(s, [w], {TH: (str(up), "10")}, True)
    with db.db(True) as c:
        assert not db.rows(c, "select * from paper_positions")
        funnel.save_temp(c, s, temp() | dict(limit_down_count=50))
    paper.live(s, [w], {TH: ("10", "0")}, True)
    with db.db() as c, db.market() as m:
        assert not db.rows(c, "select * from paper_trades")
        assert backtest.gate(m, DAY, s) == 0


def test_asof_cache_key_and_rr(storage, monkeypatch):
    history()
    day = "2026-11-16"
    with db.market() as m, db.db() as c:
        s = db.settings(c)
        order = backtest.signals(m, day, s, False, {})[0]
        boundary = D(order["buy_price"]) + (
            D(order["buy_price"]) - D(order["stop_loss_price"])
        ) * D("1.20")
        assert funnel.raw_rr(
            D(order["buy_price"]), D(order["stop_loss_price"]), boundary - D(".0001")
        ) < D("1.20")
        calls = []

        def model(stocks, tier):
            calls.append((tier, len(stocks[0]["dates"])))
            return {
                CODE: dict(
                    status="OK",
                    device="cpu",
                    paths=10,
                    ms=1,
                    points=[dict(lowerBand=1)],
                    target=boundary - D(".01"),
                )
            }

        monkeypatch.setattr(backtest.predict, "run", model)
        for tier, n in [("small", 8), ("mini", 8), ("small", 5), ("small", 8)]:
            assert not backtest.signals(
                m, day, s | dict(kronos_model_tier=tier, kronos_pred_days=n), True, {}
            )
        assert calls == [("small", 8), ("mini", 8), ("small", 5)]
        m.execute("update dim_stocks set updated_at='2026-11-17'")
        assert backtest.signals(m, day, s, False, {})
        m.execute("update sector_constituents set updated_at='2026-11-17'")
        assert backtest.signals(m, day, s, False, {})
        m.execute("update dim_stocks set list_date='2026-11-17'")
        assert not backtest.signals(m, day, s, False, {})


def test_replay_exits(storage):
    with db.db() as c:
        s = db.settings(c)
    p = dict(
        days=1, avg_cost_incl_fee="10", stop_loss_price="9.30", target_profit_price="12"
    )
    locked = dict(open=9, high=9, low=9, close=9)
    assert not backtest.exit_fill(p, s, locked, D(9))
    assert p["pending"]
    assert backtest.exit_fill(p, s, locked, D("8.10")) == ("LIMIT_DOWN_NEXT_OPEN", D(9))
    p.update(pending=False, days=9)
    assert backtest.exit_fill(p, s, dict(open=10, high=10, low=10, close=10), D(9)) == (
        "TIME_STOP",
        D(10),
    )
    assert backtest.exit_fill(
        p, s, dict(open=11, high=11.5, low=11, close=11.15), D(9)
    ) == ("TRAILING_STOP", D("11.15"))
    assert p["trailing_stop_price"] == "11.155"
    assert paper.statistics([D(10), D(20), D(-5)]) == dict(
        win_rate_pct="66.7", profit_loss_ratio="3.00"
    )
    assert max(paper.drawdowns([D("1.2"), D("0.9"), D(1)])) == 25


def test_d01_snapshot_refresh_backtest_and_red_gate(client, monkeypatch):
    history()
    red_day = "2026-11-10"
    limit_down_codes = [f"6001{i:02d}" for i in range(35)]
    future_code = "600999"
    all_tickers = [
        dict(ticker=CODE, thscode=TH, name="贵州茅台", list_date="2001-01-01"),
        dict(
            ticker=future_code,
            thscode=future_code + ".SH",
            name="次新股",
            list_date="2026-12-01",
        ),
        *[
            dict(
                ticker=c,
                thscode=c + ".SH",
                name=f"跌停样本{idx}",
                list_date="2020-01-01",
            )
            for idx, c in enumerate(limit_down_codes)
        ],
    ]

    with db.market() as m:
        for c in limit_down_codes:
            m.execute(
                """insert into daily_bars values
                (?, '2026-11-09', 10, 10, 10, 10, 10000, 10000000),
                (?, ?, 9, 9, 9, 9, 10000, 10000000)""",
                [c + ".SH", c + ".SH", red_day],
            )
        m.execute(
            """insert into daily_bars
            select ?, trade_date, open, high, low, close, volume, turnover
            from daily_bars where thscode=?""",
            [future_code + ".SH", TH],
        )
        m.execute(
            """insert into index_daily_bars(index_code,index_name,index_type,trade_date,close,turnover)
            values ('000001.SH','000001.SH','BROAD',?,1200,250000000),
                   ('000300.SH','000300.SH','BROAD',?,1200,250000000),
                   ('A','A','INDUSTRY',?,1200,250000000)""",
            [DAY, DAY, DAY],
        )

    def fake_get(path, **params):
        if path == "a-share/calendar/trading-days":
            with db.market() as m:
                days = [
                    str(r[0])
                    for r in m.execute(
                        "select trade_date from trading_calendar where is_open order by 1"
                    ).fetchall()
                ]
            return {"item": [dict(date=d) for d in days]}
        if path == "meta/tickers/list":
            return {"item": all_tickers}
        if path.endswith("valuations/snapshot"):
            return {
                "item": [
                    dict(thscode=t["thscode"], pe_ttm=15, pb_mrq=2) for t in all_tickers
                ]
            }
        if path.endswith("income-statements-batch"):
            return {
                "item": [
                    dict(
                        thscode=t["thscode"],
                        item=[dict(report_date_ms=ths.ms(PREV), net_profit=5000)],
                    )
                    for t in all_tickers
                ]
            }
        if path == "news/notice/list":
            return {"items": []}
        if path.endswith("ths-stock-list"):
            return {"item": [dict(thscode=TH), dict(thscode=future_code + ".SH")]}
        raise AssertionError(path)

    monkeypatch.setattr(ths, "get", fake_get)

    # Refresh all three single-row snapshot tables to today (2026-12-16).
    ths.calendar()
    with db.market() as m:
        ths.fundamentals(m, [TH, future_code + ".SH"], DAY)
        ths.leaders(m, DAY, set(), refresh=True)
        assert (
            str(
                m.execute(
                    "select updated_at::date from dim_stocks where thscode=?", [TH]
                ).fetchone()[0]
            )
            >= DAY
        )
        assert (
            str(
                m.execute(
                    "select updated_at from stock_fundamental_risks where thscode=?",
                    [TH],
                ).fetchone()[0]
            )
            == DAY
        )
        assert (
            str(
                m.execute(
                    "select updated_at from sector_constituents where thscode=?", [TH]
                ).fetchone()[0]
            )
            == DAY
        )

    # 1-year FAST_DISCIPLINE backtest must remain non-zero after snapshot refresh.
    fast_res = client.post(
        API + "/backtests",
        json=dict(mode="FAST_DISCIPLINE", startDate="2025-12-16", endDate="2026-12-15"),
    )
    assert fast_res.status_code == 202
    fast = wait(client, fast_res.json()["data"]["id"])
    assert fast["status"] == "SUCCESS" and fast["totalTrades"] > 0

    # 30-day FULL_KRONOS_AI backtest must remain non-zero after snapshot refresh.
    def fake_model(stocks, tier):
        return {
            item["code"]: dict(
                status="OK",
                target="18.50",
                ms=5,
                paths=10,
                points=[dict(lowerBand=10)],
                device="cpu",
            )
            for item in stocks
        }

    monkeypatch.setattr(backtest.predict, "run", fake_model)
    ai_res = client.post(
        API + "/backtests",
        json=dict(mode="FULL_KRONOS_AI", startDate="2026-11-16", endDate="2026-12-15"),
    )
    assert ai_res.status_code == 202
    ai = wait(client, ai_res.json()["data"]["id"])
    assert ai["status"] == "SUCCESS" and ai["totalTrades"] > 0

    # Historical day with 35 limit-down stocks must still trigger RED gate (0) after refresh,
    # and stocks listed after the historical signal date must be excluded.
    with db.market() as m, db.db() as c:
        s = db.settings(c)
        assert backtest.gate(m, red_day, s) == 0
        sigs = backtest.signals(m, "2026-11-16", s, False, {})
        assert [o["code"] for o in sigs] == [CODE]


def test_d02_system_jobs_filters_internal_and_chinese_summary(
    client, pick, monkeypatch
):
    w, s = pick
    paper.live(s, [w], {TH: ("10", "0")}, True)
    with db.db(True) as c:
        paper.heartbeat(c, w, s["watchlist_poll_interval_sec"])
        db.insert(
            c,
            "system_job_logs",
            dict(
                job_name="internal:state_probe",
                trade_date=DAY,
                status="SUCCESS",
                summary="内部探针",
                created_at=db.stamp(),
            ),
        )
        db.insert(
            c,
            "system_job_logs",
            dict(
                job_name="job_eod_sync",
                trade_date=DAY,
                status="SUCCESS",
                summary="收盘行情同步完成",
                created_at=db.stamp(),
            ),
        )
    clock(monkeypatch, 17)
    paper.live(s, [], {TH: ("9", "-10")}, True)

    with db.db() as c:
        pending_row = db.one(
            c,
            "select * from system_job_logs where job_name=? order by id desc limit 1",
            "paper_pending_" + CODE,
        )
        assert pending_row and "STOP_LOSS" not in pending_row["summary"]

    res = client.get(API + "/system/jobs?days=7")
    assert res.status_code == 200
    jobs = res.json()["data"]["jobs"]
    assert jobs and any(j["jobName"] == "job_eod_sync" for j in jobs)
    forbidden_prefixes = ("paper_pending_", "sentinel_heartbeat_", "internal:")
    forbidden_tokens = (
        "STOP_LOSS",
        "TRAILING_STOP",
        "TIME_STOP",
        "TARGET_PROFIT",
        "LOW_BUY",
    )
    for item in jobs:
        assert not item["jobName"].startswith(forbidden_prefixes)
        for token in forbidden_tokens:
            assert token not in item["jobName"]
            assert token not in item["summary"]

    # Next trading day open out of limit-down must still restore STOP_LOSS reason and sell.
    clock(monkeypatch, 18)
    paper.live(s, [], {TH: ("9.1", "1.11")}, False)
    trades = client.get(API + "/paper/trades").json()["data"]["items"]
    assert trades[0]["matchMode"] == "LIMIT_DOWN_NEXT_OPEN"
    assert trades[0]["triggerReason"] == "STOP_LOSS"

    # Backward compatibility: legacy raw enum in paper_pending_* still decodes cleanly.
    clock(monkeypatch, 21)
    paper.live(s, [w], {TH: ("10", "0")}, True)
    with db.db(True) as c:
        db.update(
            c,
            "paper_positions",
            dict(
                buy_date="2026-12-18",
                pending_limit_down_sell=1,
                updated_at="2026-12-21T10:00:00+08:00",
            ),
            "code=?",
            CODE,
        )
        db.insert(
            c,
            "system_job_logs",
            dict(
                job_name="paper_pending_" + CODE,
                trade_date="2026-12-21",
                summary="TRAILING_STOP",
                status="WARN",
                created_at="2026-12-21T10:00:00+08:00",
            ),
        )
    clock(monkeypatch, 22)
    paper.live(s, [], {TH: ("9.5", "2.0")}, False)
    trades = client.get(API + "/paper/trades").json()["data"]["items"]
    assert trades[0]["matchMode"] == "LIMIT_DOWN_NEXT_OPEN"
    assert trades[0]["triggerReason"] == "TRAILING_STOP"


@pytest.mark.parametrize("with_ths_sync", [False, True])
def test_d03_paper_close_retry_after_manual_and_late_bars(
    client, pick, monkeypatch, with_ths_sync
):
    w, s = pick
    # Seed previous day's HS300 baseline so hs300_return_pct is verifiable.
    with db.db(True) as c:
        c.execute(
            "insert into daily_nav_snapshots(trade_date,real_total_assets,real_return_pct,paper_total_assets,paper_return_pct,hs300_close,hs300_return_pct) values(?,?,?,?,?,?,?)",
            (PREV, "100000.00", "0.00", "100000.00", "0.00", "3900.00", "0.00"),
        )
        db.update(
            c, "system_settings", dict(dingtalk_webhook_url="https://example.invalid")
        )
        # Simulate intraday disconnect: only a 09:30 heartbeat, leaving a gap.
        clock(monkeypatch, 16, 9, 30)
        paper.heartbeat(c, w, s["watchlist_poll_interval_sec"])

    # Daytime MANUAL funnel run happened (pick already created a MANUAL SUCCESS run for DAY).
    with db.db() as c:
        assert db.one(
            c,
            "select id from funnel_runs where trade_date=? and trigger_type='MANUAL'",
            DAY,
        )

    def insert_eod_bars():
        with db.market() as m:
            m.execute(
                "insert or replace into daily_bars values (?, ?, 10.1, 10.2, 9.5, 10.0, 10000, 200000000)",
                [TH, DAY],
            )
            m.execute(
                "insert or replace into index_daily_bars(index_code,index_name,index_type,trade_date,close) values ('000300.SH','沪深300','BROAD',?,4095.0)",
                [DAY],
            )

    if with_ths_sync:
        monkeypatch.setattr(config, "secret", lambda _: "fixture")
        monkeypatch.setattr(ths, "calendar", lambda: None)
        monkeypatch.setattr(ths, "download", lambda _: None)
        monkeypatch.setattr(sentinel.pool, "submit", lambda fn, *a, **kw: fn(*a, **kw))
        monkeypatch.setattr(
            ths, "sync", lambda d: insert_eod_bars() or ({}, set(), (0, 0))
        )

    # 15:15: EOD bars & HS300 have NOT arrived yet -> job_paper_close logs WARN.
    clock(monkeypatch, 16, 15, 15)
    sentinel.tick()
    with db.db() as c:
        statuses = [
            r["status"]
            for r in db.rows(
                c,
                "select status from system_job_logs where job_name='job_paper_close' and trade_date=? order by id",
                DAY,
            )
        ]
        assert statuses == ["WARN"]
        snap = db.one(c, "select * from daily_nav_snapshots where trade_date=?", DAY)
        assert snap["hs300_close"] is None

    # Multiple ticks between 15:16 and 15:55 must NOT exhaust retry budget or fire OPS_JOB_FAILED.
    for h, minute in [(15, 16), (15, 21), (15, 36), (15, 55)]:
        clock(monkeypatch, 16, h, minute)
        sentinel.tick()
    with db.db() as c:
        assert not db.rows(
            c, "select * from alert_logs where signal_type='OPS_JOB_FAILED'"
        )
        assert not db.rows(c, "select * from paper_trades")

    # 16:00: EOD bars & HS300 arrive (via DuckDB sync or independent job_eod_sync).
    if not with_ths_sync:
        insert_eod_bars()
    clock(monkeypatch, 16, 16, 0)
    sentinel.tick()

    with db.db() as c:
        statuses = [
            r["status"]
            for r in db.rows(
                c,
                "select status from system_job_logs where job_name='job_paper_close' and trade_date=? order by id",
                DAY,
            )
        ]
        assert statuses == ["WARN", "SUCCESS"]
        trades = db.rows(c, "select * from paper_trades where trade_date=?", DAY)
        assert len(trades) == 1 and trades[0]["match_mode"] == "EOD_BACKFILL"
        snap = db.one(c, "select * from daily_nav_snapshots where trade_date=?", DAY)
        assert snap["hs300_close"] == "4095.00" and snap["hs300_return_pct"] == "5.00"
        cash_after = paper.balance(c)

    # Repeat ticks and direct paper.close() must remain strictly idempotent.
    clock(monkeypatch, 16, 16, 5)
    sentinel.tick()
    assert paper.close() == "SUCCESS"
    with db.db() as c:
        trades = db.rows(c, "select * from paper_trades where trade_date=?", DAY)
        assert len(trades) == 1
        assert paper.balance(c) == cash_after
        success_logs = db.rows(
            c,
            "select * from system_job_logs where job_name='job_paper_close' and trade_date=? and status='SUCCESS'",
            DAY,
        )
        assert len(success_logs) == 1


def test_d04_ai_backtest_95_inclusive_days_boundary(client, monkeypatch):
    history()
    monkeypatch.setattr(
        backtest.predict,
        "run",
        lambda stocks, tier: {
            item["code"]: dict(
                status="OK",
                target="18.00",
                ms=5,
                paths=10,
                points=[dict(lowerBand=10)],
                device="cpu",
            )
            for item in stocks
        },
    )
    # 2026-09-11 ~ 2026-12-15 = 96 inclusive calendar days -> 400 VALIDATION_ERROR.
    over = client.post(
        API + "/backtests",
        json=dict(mode="FULL_KRONOS_AI", startDate="2026-09-11", endDate="2026-12-15"),
    )
    assert over.status_code == 400 and over.json()["code"] == "VALIDATION_ERROR"

    # 2026-09-12 ~ 2026-12-15 = 95 inclusive calendar days -> 202 accepted.
    exact = client.post(
        API + "/backtests",
        json=dict(mode="FULL_KRONOS_AI", startDate="2026-09-12", endDate="2026-12-15"),
    )
    assert exact.status_code == 202
    done = wait(client, exact.json()["data"]["id"])
    assert done["status"] == "SUCCESS"
