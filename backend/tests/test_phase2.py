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
    run = funnel.begin({})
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


def test_year(client):
    history()
    body = dict(mode="FAST_DISCIPLINE", startDate="2025-12-16", endDate="2026-12-15")
    i = client.post(API + "/backtests", json=body).json()["data"]["id"]
    conflict = client.post(API + "/backtests", json=body)
    assert conflict.status_code == 409 and conflict.json()["code"] == "TASK_CONFLICT"
    with pytest.raises(db.Error) as err:
        funnel.begin({})
    assert err.value.status == 409
    result = wait(client, i)
    assert result["status"] == "SUCCESS" and result["totalTrades"] == 21
    assert result["progressPct"] == 100 and result["estimatedRemainSec"] == 0
    assert result["winRatePct"] == "100.0" and result["profitLossRatio"] is None
    assert (
        result["totalReturnPct"] == "11.20"
        and result["annualReturnPct"] == result["totalReturnPct"]
    )
    assert (
        len(result["equityCurve"]) == 261 and result["equityCurve"][0]["hs300Nav"] == 1
    )
    assert D(result["maxDrawdownPct"]) >= 0
    path = API + f"/backtests/{i}/trades"
    detail = client.get(path + "?pnlFilter=PROFIT&pageSize=200").json()["data"]
    assert detail["total"] == result["totalTrades"]
    assert detail["items"][0]["totalFee"] == "30.41"
    assert detail["items"][0]["netPnl"] == "529.59"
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
        assert not backtest.signals(m, day, s, True, {})
    r = client.post(
        API + "/backtests",
        json=body | dict(startDate="2020-01-01", endDate="2020-04-05"),
    )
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
        boundary = D(order["target_profit_price"])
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
                    target=boundary - D(".0001"),
                )
            }

        monkeypatch.setattr(backtest.predict, "run", model)
        for tier, n in [("small", 8), ("mini", 8), ("small", 5), ("small", 8)]:
            assert not backtest.signals(
                m, day, s | dict(kronos_model_tier=tier, kronos_pred_days=n), True, {}
            )
        assert calls == [("small", 8), ("mini", 8), ("small", 5)]
        m.execute("update dim_stocks set updated_at='2026-11-17'")
        assert not backtest.signals(m, day, s, False, {})
        m.execute("update dim_stocks set updated_at='2026-11-16'")
        m.execute("update sector_constituents set updated_at='2026-11-17'")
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
