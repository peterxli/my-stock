import logging
import sys
from datetime import date
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from app import config, db, funnel, ledger, main, sentinel
from app.adapters import ths, vendor_resolver
from app.adapters.quote_router import Router

CODE = "600519"
TH = CODE + ".SH"
DAY = "2026-12-16"
PREV = "2026-12-15"
API = "/api/v1"


@pytest.fixture(autouse=True)
def storage(tmp_path, monkeypatch):
    monkeypatch.setenv("MY_STOCK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MY_STOCK_MASTER_KEY_PATH", str(tmp_path / "master.key"))
    monkeypatch.setenv("MY_STOCK_SCHEDULER", "0")
    monkeypatch.setattr(db, "now", lambda: db.datetime(2026, 12, 16, 10, tzinfo=db.TZ))
    monkeypatch.setattr(sentinel, "now", db.now)
    monkeypatch.setattr(main, "probe", lambda: None)
    db.init()
    with db.market() as m:
        m.execute(
            "insert into dim_stocks values ('600519.SH','600519','贵州茅台','GZMT','MAIN','2001-01-01',false,false,now())"
        )
        m.execute(
            "insert into trading_calendar select d,dayofweek(d) between 1 and 5 from generate_series('2025-12-01'::date,'2027-01-15'::date,interval 1 day) t(d)"
        )
    yield tmp_path


@pytest.fixture
def client():
    with TestClient(main.app) as c:
        yield c


def trade(n=1000, day=PREV, side="BUY", price="10.00", **kw):
    return dict(code=CODE, side=side, price=price, shares=n, tradeDate=day, **kw)


def post(c, **kw):
    res = c.post(API + "/portfolio/trades", json=trade(**kw))
    assert res.status_code == 201, res.text
    return res.json()["data"]


def pair(c):
    post(c, n=2000, stopLossPrice="9.50")
    return post(c, day=DAY, price="9.80", stopLossPrice="8.80")


def load_bars():
    with db.market() as m:
        m.execute(
            "insert into daily_bars select '600519.SH',trade_date,10,11,9,10,10000,200000000 from trading_calendar where is_open and trade_date<=?",
            [DAY],
        )
        m.execute(
            "insert into stock_fundamental_risks values ('600519.SH',18,1,10,120000,false,false,'',?)",
            [DAY],
        )


def temp():
    return dict(
        trade_date=DAY,
        snapshot_phase="EOD",
        sh_close="10",
        sh_ma20="9",
        sh_change_pct="1",
        hs300_close="10",
        hs300_ma20="9",
        hs300_change_pct="1",
        up_count=51,
        down_count=49,
        up_ratio_pct="51",
        limit_up_count=3,
        limit_down_count=1,
        total_turnover="1000",
        turnover_vs_5d_pct="90",
    )


def test_ac01():
    load_bars()
    with db.market() as m, db.db() as c:
        s = db.settings(c)
        a = funnel.universe(m, DAY)[0]

        def allowed(**patch):
            return all(t["passed"] for t in funnel.checks(a | patch, s, DAY))

        assert allowed()
        for b in ("CHINEXT", "STAR", "BSE"):
            assert not allowed(board=b)
        assert not allowed(name="*ST风险")
        assert not allowed(liquidity=D("2999999999"))
        assert not allowed(list_date=date.fromisoformat(PREV))
        assert not allowed(has_loss_warning=True)
        assert not allowed(has_regulatory_risk=True)
        s["board_chinext_enabled"] = 1
        assert allowed(board="CHINEXT")
        m.execute("update dim_stocks set is_st=true")
    run = funnel.begin({})
    try:
        funnel.screen(run["id"], DAY, False)
    finally:
        funnel.lock.release()
    with db.db() as c:
        assert c.execute("select count(*) from funnel_l1_rejections").fetchone()[0] == 1
        assert not funnel.assess(c, CODE)["overallPassed"]


def test_ac02(client):
    with db.db(True) as c:
        s = db.settings(c)
        assert funnel.temperature(s, temp()) == ("GREEN", 70, 100)
        assert funnel.temperature(s, temp() | dict(up_ratio_pct="30"))[0] == "YELLOW"
        assert (
            funnel.temperature(
                s, temp() | dict(snapshot_phase="INTRADAY", sh_change_pct="-2")
            )[0]
            == "RED"
        )
        funnel.save_temp(
            c, s, temp() | dict(sh_close="8", hs300_close="8", limit_down_count=35)
        )
    d = client.get(API + "/dashboard").json()["data"]
    assert (
        d["temperature"]["suggestedPosMax"] == 20
        and d["candidateEmptyReason"] == "MARKET_RED"
        and not d["topCandidates"]
    )


def test_ac03():
    assert funnel.size(
        dict(total_capital="200000", max_single_position_pct="30"), "200000", D("14.80")
    ) == (4000, "59200.00")


def test_ac04():
    ratios = [funnel.rr(D(10), D("9.30"), D(v)) for v in ["11.60", "11.20", "10.00"]]
    assert ratios == ["2.29", "1.71", None]
    assert [v for v in ratios if v and D(v) >= 2] == ["2.29"]


def fixture_vendor(tmp_path, monkeypatch):
    vendor = tmp_path / "Kronos"
    vendor.mkdir()
    (vendor / "model.py").write_text("""
import pandas as pd
class Kronos:
 @classmethod
 def from_pretrained(cls,name):return cls()
KronosTokenizer=Kronos
class KronosPredictor:
 def __init__(self,model,tokenizer,device,max_context):self.device=device
 def predict_batch(self,frames,x,y,n,sample_count,T,top_p,verbose):
  assert sample_count==1 and T==1 and top_p==.9 and len(frames)==len(x)==len(y)==10
  return [pd.DataFrame({'close':[12+j]*n}) for j in range(len(frames))]
""")
    monkeypatch.setenv("MY_STOCK_VENDOR_ROOT", str(tmp_path))
    return vendor


def test_ac05(client, storage, monkeypatch):
    fixture_vendor(storage, monkeypatch)
    load_bars()
    assert client.post(API + "/watchlist", json={"code": CODE}).status_code == 201
    with db.db(True) as c:
        funnel.save_temp(c, db.settings(c), temp())
        config.save(c, dict(llm_base_url="http://invalid.local", llm_model_name="demo"))
    calls = []

    def timeout(*args, **kwargs):
        calls.append(kwargs["timeout"])
        raise TimeoutError

    monkeypatch.setattr(config.httpx, "post", timeout)
    run = funnel.begin({"trade_date": DAY})
    funnel.execute(run, False)
    result = client.get(API + "/screener/runs/latest").json()["data"]
    assert result["status"] == "SUCCESS", result
    assert result["n4FinalTop"] == 1
    assert calls == [20, 20, 20]
    assert result["llmCallsUsed"] == 3 and result["llmDegraded"]
    detail = client.get(API + "/stocks/" + CODE + "/detail?bars=60").json()["data"]
    assert len(detail["bars"]) == 60 and detail["bars"][0]["ma60"] == 10
    assert len(detail["l1Checks"]) == 9 and detail["summarySource"] == "RULE_TEMPLATE"
    assert len(detail["kronosPoints"]) == 8
    point = detail["kronosPoints"][0]
    assert (
        point["lowerBand"],
        point["medianClose"],
        point["upperBand"],
    ) == pytest.approx((13.8, 16.5, 19.2))
    assert detail["targetPrice"] == "16.50"
    assert "torch" not in sys.modules
    assert client.get(API + "/stocks/search?q=gzm").json()["data"][0]["code"] == CODE


def test_ac06(monkeypatch):
    r = Router()
    alerts = []

    def fail(codes):
        raise TimeoutError

    def ok(codes):
        return {TH: ("10", "0")}

    def fetch(t):
        return r.fetch([TH], lambda: alerts.append(1), lambda: t)

    monkeypatch.setattr(ths, "snapshot", fail)
    monkeypatch.setattr(ths, "eastmoney", ok)
    assert not fetch(0) and r.state == "PRIMARY_THS"
    assert fetch(1) and r.state == "FALLBACK_AKSHARE"
    monkeypatch.setattr(ths, "snapshot", ok)
    assert fetch(600) and r.state == "FALLBACK_AKSHARE"
    assert fetch(601) and r.state == "PRIMARY_THS"
    monkeypatch.setattr(ths, "snapshot", fail)
    monkeypatch.setattr(ths, "eastmoney", fail)
    for t in [602, 603, 723, 843, 904, 965]:
        assert not fetch(t)
    assert r.state == "BOTH_DOWN" and alerts == [1]


def signals(price):
    with db.db(True) as c:
        return list(
            sentinel.signals(c, ledger.position(c, CODE), price, "0", db.settings(c))
        )


def test_ac07(client):
    pair(client)
    a = signals("9.45")[0]
    assert (
        a["level"] == "RED"
        and "今日可卖 2000 股，另有 1000 股受 T+1 限制明日开盘处置" in a["text"]
    )
    sentinel.emit(**a)
    assert (
        client.get(API + "/alerts").json()["data"]["items"][0]["pushStatus"]
        == "SKIPPED_NO_WEBHOOK"
    )


def test_ac08(client):
    post(client, totalFeeOverride="0")
    assert [a["signal"] for a in signals("11.50")] == ["TARGET_PROFIT"]
    a = signals("11.15")[0]
    assert (a["signal"], a["level"], D(a["reference_price"])) == (
        "TRAILING_STOP",
        "ORANGE",
        D("11.155"),
    )


def test_ac09(client, monkeypatch):
    sent = []
    monkeypatch.setattr(config, "ding", lambda *args: sent.append(args) or True)
    with db.db(True) as c:
        config.save(c, dict(dingtalk_webhook_url="https://example.invalid/send"))

    def send(signal="STOP_LOSS"):
        i = sentinel.emit(signal, "标题", "内容", code=CODE)
        with db.db() as c:
            return db.one(c, "select * from alert_logs where id=?", i)["push_status"]

    assert send() == "DELIVERED" and send() == "SUPPRESSED"
    assert send("TARGET_PROFIT") == "DELIVERED"
    client.put(API + "/alerts/mutes/" + CODE, json={"muted": True})
    assert send() == "MUTED"
    monkeypatch.setattr(sentinel, "today", lambda: "2026-12-17")
    assert send() == "DELIVERED" and len(sent) == 3


def test_ac10(client):
    t = post(client)["trade"]
    assert t["totalFee"] == "5.10"
    r = post(client, side="SELL", day=DAY, price="11")
    assert (
        r["trade"]["totalFee"] == "10.61" and r["trade"]["realizedNetPnl"] == "984.29"
    )
    assert r["overview"]["availableCash"] == "100984.29"
    assert client.delete(API + "/portfolio/trades/" + str(t["id"])).status_code == 400
    assert (
        client.delete(API + "/portfolio/trades/" + str(r["trade"]["id"])).json()[
            "data"
        ]["positions"][0]["totalShares"]
        == 1000
    )


def test_ac11(client):
    a = pair(client)
    assert a["overview"]["positions"][0]["stopLossPrice"] == "9.50"
    r = client.post(API + "/portfolio/trades", json=trade(n=2500, day=DAY, side="SELL"))
    assert (
        r.status_code == 400
        and r.json()["code"] == "T1_INSUFFICIENT"
        and "2000" in r.text
        and "1000" in r.text
    )
    assert (
        post(client, n=2000, day=DAY, side="SELL")["overview"]["positions"][0][
            "frozenShares"
        ]
        == 1000
    )
    assert (
        post(client, day=DAY, allowLowerStopLoss=True, stopLossPrice="8.80")[
            "overview"
        ]["positions"][0]["stopLossPrice"]
        == "8.80"
    )


def test_ac12(client):
    post(
        client,
        price="20",
        stopLossPrice="18.60",
        targetProfitPrice="23",
        totalFeeOverride="0",
    )
    signals("22")
    with db.db(True) as c:
        assert ledger.adjust(c, CODE, DAY, "0.20", "1.0")
        assert not ledger.adjust(c, CODE, DAY, "0.20", "1.0")
        p = ledger.position(c, CODE)
        assert [
            p[k]
            for k in (
                "total_shares",
                "avg_cost_incl_fee",
                "stop_loss_price",
                "target_profit_price",
                "trailing_high_price",
            )
        ] == [2000, "9.90", "9.20", "11.40", "10.90"]
        assert ledger.view(c, p)["sellableShares"] == 2000
        assert (
            c.execute("select count(*) from corporate_action_adjustments").fetchone()[0]
            == 1
        )


def test_settings(client, storage, caplog):
    caplog.set_level(logging.DEBUG)

    def put(**r):
        return client.put(API + "/settings", json=r)

    for patch in [
        dict(boardMainEnabled=False),
        dict(llmBaseUrl="not-a-url"),
        dict(nasBackupDir="/nonexistent-path"),
        dict(totalCapital="-1"),
        dict(briefCloseEnabled=True),
        dict(kronosPredDays=20),
        dict(dingtalkWebhookUrl="http://invalid.local"),
    ]:
        res = put(**patch)
        assert res.status_code == 400 and res.json()["data"]["fieldErrors"]
    key = "abcd" + storage.name + "9876"
    r = put(
        thsApiKeyPlain=key,
        llmApiKeyPlain=key,
        llmBaseUrl="http://localhost",
        dingtalkSecretPlain=key,
        totalCapital="200000",
        boardStarEnabled=True,
        tempMaPeriod=10,
        dingtalkWebhookUrl="https://example.invalid",
        briefPlanEnabled=True,
    )
    assert r.status_code == 200 and key not in r.text and key not in caplog.text
    assert (storage / "master.key").stat().st_mode & 0o777 == 0o600
    with db.db() as c:
        assert len(db.rows(c, "select * from encrypted_secrets")) == 3
        assert key not in str(db.rows(c, "select * from encrypted_secrets"))
    assert put(dingtalkWebhookUrl="").status_code == 400
    assert (
        put(thsApiKeyPlain="").json()["data"]["thsApiKey"]["maskedPreview"]
        == "abcd****9876"
    )
    r = client.post(API + "/settings/reset-thresholds").json()["data"]
    assert (
        r["totalCapital"] == "200000"
        and r["boardStarEnabled"]
        and r["briefPlanEnabled"]
        and r["tempMaPeriod"] == 20
        and r["thsApiKey"]["configured"]
    )
    assert (
        put(
            dingtalkWebhookUrl="", briefPlanEnabled=False, thsApiKeyPlain="__CLEAR__"
        ).json()["data"]["thsApiKey"]["configured"]
        is False
    )


def test_contract(client):
    assert main.contract["info"]["version"] == "3.0.0"
    paths = {
        (r.path, r.operation_id) for r in main.app.routes if r.path.startswith(API)
    }
    assert (
        len(main.schemas) == 148
        and len(main.contract["paths"]) == 66
        and len(paths) == 75
    )
    for path, ops in main.contract["paths"].items():
        for method, op in ops.items():
            assert (API + path, op["operationId"]) in paths
            if method == "get" and "{" not in path and not path.endswith("export"):
                res = client.get(API + path, params={"q": "6"})
                assert res.status_code == 200, (path, res.text)
                body = res.json()
                assert body["code"] == "OK"
                if path == "/dashboard":
                    assert (
                        body["data"]["temperature"] is None
                        and body["data"]["candidateEmptyReason"] == "NOT_RUN_YET"
                    )
                if path == "/screener/runs/latest":
                    assert body["data"] is None
    assert not any(k == "torch" or k.startswith("model.kronos") for k in sys.modules)
    assert client.get("/api/missing").status_code == 404


def test_db(storage):
    with db.db() as c:
        assert [
            c.execute("pragma " + p).fetchone()[0]
            for p in ["journal_mode", "foreign_keys", "synchronous", "busy_timeout"]
        ] == ["wal", 1, 2, 5000]
        assert (
            c.execute(
                "select count(*) from sqlite_master where type='table' and name not like 'sqlite_%'"
            ).fetchone()[0]
            == 36
        )
    with db.market() as m:
        assert len(m.execute("show tables").fetchall()) == 9
        path = str(storage / "dump.parquet")
        m.execute(
            "copy (select '600519.SH' thscode, ?::bigint date_ms,10 open_price,11 high_price,9 low_price,10 close_price,100 volume,1000 turnover) to '"
            + path
            + "' (format parquet)",
            [ths.ms(DAY)],
        )
        for _ in range(2):
            ths.ingest(m, path)
        assert m.execute("select trade_date from daily_bars").fetchall() == [
            (date.fromisoformat(DAY),)
        ]
    assert vendor_resolver.resolve("Financial-API").is_dir()


def test_every_operation(runtime_contract, monkeypatch, storage):
    import time

    def call(op, body=None, query=None):
        return runtime_contract(
            op, body, query, code=CODE, candidateId=1, runId=1, tradeId=1, alertId=1
        )

    monkeypatch.setattr(ths, "eastmoney", lambda _: {})
    monkeypatch.setattr(ths, "snapshot", lambda _: {})
    load_bars()
    call("getSettings")
    call("updateSettings", {"nasBackupDir": str(storage)})
    call("resetThresholdDefaults")
    call("checkNasPath", {"nasBackupDir": str(storage)})
    for op in [
        "testLlm",
        "testDingtalk",
        "testDatasource",
        "getHealth",
        "listSystemJobs",
        "getDashboard",
        "getLatestFunnelRun",
        "getSentinelStatus",
        "triggerBackupNow",
        "getPaperOverview",
        "listPaperTrades",
    ]:
        call(op)
    call("resetPaperAccount", {"confirmed": True})
    call(
        "createBacktest", {"mode": "FAST_DISCIPLINE", "startDate": PREV, "endDate": DAY}
    )
    for _ in range(200):
        if (
            call("getBacktestDetail")["status"] != "RUNNING"
            and not funnel.lock.locked()
        ):
            break
        time.sleep(0.05)
    assert call("getBacktestDetail")["status"] == "SUCCESS"
    with db.db(True) as c:
        db.insert(
            c,
            "backtest_trades",
            dict(
                run_id=1,
                code=CODE,
                name="样本",
                buy_date=PREV,
                buy_price="10",
                sell_date=DAY,
                sell_price="11",
                shares=100,
                sell_reason="TARGET_PROFIT",
                total_fee="10.57",
                net_pnl="89.43",
                return_pct="8.90",
                stop_loss_price="9.55",
            ),
        )
        db.insert(
            c,
            "paper_trades",
            dict(
                code=CODE,
                thscode=TH,
                name="样本",
                side="BUY",
                match_mode="INTRADAY_LIVE",
                trigger_reason="BREAKOUT_BUY",
                trade_date=DAY,
                price="10",
                shares=100,
                gross_amount="1000.00",
                total_fee="5.01",
                pick_style="BREAKOUT",
                entry_temp_level="RED",
                stop_loss_price="9.55",
            ),
        )
    assert call("listPaperTrades", query={"pickStyle": "BREAKOUT"})["total"] == 1
    assert call("getPaperOverview")["styleStats"]["breakout"]["totalTrades"] == 1
    for op in [
        "listBacktests",
        "listBacktestTrades",
        "exportBacktestTrades",
    ]:
        call(op)
    call("searchStocks", query={"q": "贵州"})
    call("addWatchlistItem", {"code": CODE})
    call("updateWatchlistItem", {"notes": "测试"})
    call("listWatchlist")
    monkeypatch.setattr(funnel.predict, "run", lambda *a: {})
    call("triggerFunnelRun", {"syncMarketData": False, "tradeDate": DAY})
    for _ in range(200):
        if call("getLatestFunnelRun")["status"] != "RUNNING":
            break
        time.sleep(0.05)
    assert call("getLatestFunnelRun")["status"] in ("PARTIAL", "SUCCESS")
    call("getDashboard")
    call("toggleCandidateWatch", {"intradayWatchEnabled": False})
    for op in [
        "listScreenerCandidates",
        "exportScreenerCandidates",
        "getStockL1Check",
        "getStockDetail",
        "deleteWatchlistItem",
    ]:
        call(op)
    call("previewTradeFee", dict(side="BUY", price="10", shares=100))
    call("createPortfolioTrade", trade())
    call("updatePositionDiscipline", {"trailingEnabled": False})
    for op in [
        "getPortfolioOverview",
        "listPortfolioTrades",
        "exportPortfolioTrades",
        "refreshQuotesNow",
        "deletePortfolioTrade",
    ]:
        call(op)
    call("controlSentinel", dict(action="RESUME"))
    sentinel.emit("OPS_TEST", "告知", "测试")
    call("setDailyMute", dict(muted=True))
    for op in ["resendAlert", "listAlerts", "exportAlerts"]:
        call(op)
    call("getV3Settings")
    call("updateV3Settings", {"quotaGreen": 6})
    call("resetV3Settings", {"confirmed": True})
    call("switchStrategyStyle", {"strategyStyle": "BALANCED"})
    call("exportPaperTrades", query={"pickStyle": "BREAKOUT"})
    runtime_contract.verify("core")


def test_worker_fallback(storage, monkeypatch):
    import json
    import subprocess

    vendor = fixture_vendor(storage, monkeypatch)
    request = dict(
        stocks=[dict(code=CODE, bars=[dict(date=DAY, close=10)], dates=["2026-12-17"])],
        tier="small",
        paths=10,
        vendor=str(vendor),
    )

    def run():
        p = subprocess.run(
            [sys.executable, "-B", "-m", "app.workers.kronos_runner"],
            input=json.dumps(request),
            capture_output=True,
            text=True,
            timeout=40,
            check=True,
        )
        output = json.loads(p.stdout)
        assert output["peakBytes"] < 1500000000
        print("fixture subprocess", output)
        return output["results"][CODE]

    model = vendor / "model.py"
    model.write_text(
        model.read_text().replace(
            "assert sample_count", 'assert self.device=="cpu"\n  assert sample_count'
        )
    )
    assert run()["device"] == "cpu"
    model.write_text("raise RuntimeError")
    assert run()["status"] == "UNAVAILABLE"


def test_dump_privacy(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    token = "temporary-fixture-signature"
    monkeypatch.setattr(
        ths,
        "get",
        lambda path: dict(presigned_url="https://example.invalid/?sig=" + token),
    )

    def unavailable(*args, **kwargs):
        raise ValueError(token)

    monkeypatch.setattr(ths.httpx, "stream", unavailable)
    with pytest.raises(ValueError) as caught:
        ths.download("daily-k")
    assert token not in str(caught.value) + caplog.text


def test_ding_signature(monkeypatch):
    import base64
    import hmac
    from urllib.parse import parse_qs, urlsplit

    def capture(url, json, timeout):
        params = parse_qs(urlsplit(url).query)
        ts = params["timestamp"][0]
        assert (
            params["sign"][0]
            == base64.b64encode(
                hmac.digest(b"demo", f"{ts}\ndemo".encode(), "sha256")
            ).decode()
        )
        assert "http://home/stock/600519" in json["markdown"]["text"]
        return config.httpx.Response(
            200, json={"errcode": 0}, request=config.httpx.Request("POST", url)
        )

    monkeypatch.setattr(config.httpx, "post", capture)
    with db.db(True) as c:
        config.save(
            c,
            dict(
                dingtalk_webhook_url="https://example.invalid/?access_token=fixture",
                dingtalk_secret_plain="demo",
                intranet_base_url="http://home",
            ),
        )
    i = sentinel.emit("LOW_BUY", "标题", "内容", code=CODE)
    with db.db() as c:
        assert (
            db.one(c, "select push_status from alert_logs where id=?", i)["push_status"]
            == "DELIVERED"
        )


def test_eod_public_inputs_and_rr(storage, monkeypatch):
    from datetime import timedelta

    days = [date.fromisoformat(DAY) - timedelta(days=i) for i in range(240, -15, -1)]
    days = [d for d in days if d.weekday() < 5]

    def fake_get(path, **params):
        if path == "a-share/calendar/trading-days":
            return {"item": [dict(date=d.strftime("%Y%m%d")) for d in days]}
        if path == "meta/tickers/list":
            return {
                "item": [
                    dict(
                        ticker=CODE, thscode=TH, name="贵州茅台", list_date="2001-01-01"
                    )
                ]
            }
        if path.endswith("limit-up-pool") or path.endswith("limit-down-pool"):
            return dict(item=[], pagination=dict(total=0, pages=1))
        if path.endswith("hot-stock-list"):
            return dict(item=[dict(thscode=TH)])
        if path.endswith("ths-index-list"):
            return dict(item=[dict(thscode="881101.TI", name="食品")])
        if path.endswith("ths-stock-list"):
            return dict(item=[dict(thscode=TH)])
        if path.endswith("historical-batch"):
            return dict(
                item=[
                    dict(
                        thscode=th,
                        item=[
                            dict(
                                date_ms=ths.ms(str(d)),
                                close_price=100 + i,
                                turnover=10000,
                            )
                            for i, d in enumerate(days)
                            if str(d) <= DAY
                        ][-30:],
                    )
                    for th in params["thscodes"].split(",")
                ]
            )
        if path.endswith("valuations/snapshot"):
            return dict(item=[dict(thscode=TH, pe_ttm=20)])
        if path.endswith("income-statements-batch"):
            return dict(
                item=[
                    dict(
                        thscode=TH,
                        item=[dict(report_date_ms=ths.ms(PREV), net_profit=10000)],
                    )
                ]
            )
        if path == "news/notice/list":
            return dict(items=[])
        raise AssertionError(path)

    monkeypatch.setattr(ths, "get", fake_get)

    def dump(kind):
        if kind == "adjustment-factors":
            with db.market() as m:
                path = str(storage / "action.parquet")
                m.execute(
                    "copy (select '600519.SH' thscode, ?::bigint ex_date_ms,0.2 dividend_per_share,1 per_share_bonus,0 allotment_ratio,0 allotment_price) to '"
                    + path
                    + "' (format parquet)",
                    [ths.ms("2025-01-01")],
                )
                ths.ingest(m, path, True)
        else:
            with db.market() as m:
                m.execute(
                    "insert into daily_bars select '600519.SH',trade_date,10,10.2,9,if(trade_date=?::date,10,9.8),100,200000000 from trading_calendar where is_open and trade_date<=?",
                    [DAY, DAY],
                )

    monkeypatch.setattr(ths, "download", dump)
    with db.db(True) as c:
        main.views.save_watch(
            c,
            dict(
                code=CODE,
                custom_buy_low="10.00",
                custom_buy_high="10.00",
                custom_stop_loss="9.30",
            ),
        )
    for target, tier in [
        ("11.60", "TOP_PICK"),
        ("11.20", "TOP_PICK"),
        ("11.39664", "TOP_PICK"),
    ]:

        def predict(stocks, model, target=target):
            return {
                CODE: dict(
                    status="OK",
                    device="cpu",
                    paths=10,
                    ms=20,
                    points=[
                        dict(
                            date=d, lowerBand=9, medianClose=float(target), upperBand=15
                        )
                        for d in stocks[0]["dates"]
                    ],
                    target=target,
                )
            }

        monkeypatch.setattr(funnel.predict, "run", predict)
        run = funnel.begin({})
        try:
            report = funnel.screen(run["id"], DAY, target == "11.60")
        finally:
            funnel.lock.release()
        with db.db() as c:
            assert report["temperature_level"] == "GREEN"
            result = db.one(
                c, "select * from funnel_candidates where run_id=?", run["id"]
            )
            assert result["sector_name"] == "食品" and result["tier"] == tier, result
            print(
                "EOD",
                target,
                result["buy_mid"],
                result["stop_loss_price"],
                result["target_price"],
                result["rr_ratio"],
            )
            assert (
                tuple(
                    result[k]
                    for k in ("buy_mid", "stop_loss_price", "target_price", "rr_ratio")
                )
                == {
                    "11.60": ("10.05", "9.71", "13.30", "9.56"),
                    "11.20": ("9.95", "9.65", "11.20", "4.17"),
                    "11.39664": ("9.95", "9.65", "11.40", "4.83"),
                }[target]
            )
            if target == "11.39664":
                assert funnel.rr(D(10), D("9.30"), D(target)) == "2.00"
                assert funnel.raw_rr(D(10), D("9.30"), D(target)) == D("1.9952")
                assert (
                    D(result["rr_ratio"]) >= D("1.20")
                    and report["n3_after_kronos"] == 1
                )
            assert report["n4_final_top"] == int(tier == "TOP_PICK")


def test_odd_lot_fifo(client):
    post(client, price="10.01")
    with db.db(True) as c:
        ledger.adjust(c, CODE, DAY, "0", "0.05")
    for n in [50, 1000]:
        r = client.post(API + "/portfolio/trades", json=trade(n, DAY, "SELL"))
        assert r.status_code == 400 and r.json()["code"] == "LOT_SIZE_INVALID"
    assert not post(client, n=1050, day=DAY, side="SELL")["overview"]["positions"]


def test_retry_and_manual_resend(monkeypatch):
    delays = []

    class Timer:
        def __init__(self, delay, fn, args):
            self.fn = fn
            self.args = args
            delays.append(delay)

        def start(self):
            self.fn(*self.args)

    monkeypatch.setattr(sentinel.threading, "Timer", Timer)
    monkeypatch.setattr(config, "ding", lambda *args: False)
    with db.db(True) as c:
        config.save(c, dict(dingtalk_webhook_url="https://example.invalid"))
    i = sentinel.emit("OPS_TEST", "标题", "测试")
    assert delays == [5, 30, 120]
    monkeypatch.setattr(config, "ding", lambda *args: True)
    assert sentinel.deliver(i)["pushStatus"] == "DELIVERED"


def test_spa_isolation(client, storage, monkeypatch):
    monkeypatch.setattr(main, "ROOT", storage)
    dist = storage / "frontend/dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<html>fixture</html>")
    (dist / "chunk.js").write_text("export default 1")
    assert client.get("/stock/600519").text == "<html>fixture</html>"
    assert client.get("/chunk.js").text == "export default 1"
    assert client.get("/api/unknown").status_code == 404


def test_wake_single_catchup(monkeypatch):
    monkeypatch.setattr(
        sentinel, "now", lambda: db.datetime(2026, 12, 16, 17, tzinfo=db.TZ)
    )
    monkeypatch.setattr(config, "secret", lambda _: "fixture")
    monkeypatch.setattr(ths, "calendar", lambda: None)
    monkeypatch.setattr(ths, "download", lambda _: None)
    monkeypatch.setattr(sentinel.pool, "submit", lambda fn, *args: fn(*args))
    monkeypatch.setattr(funnel, "screen", lambda *args: dict(status="PARTIAL"))
    sentinel.tick()
    sentinel.tick()
    with db.db() as c:
        assert db.rows(c, "select trigger_type from funnel_runs") == [
            dict(trigger_type="WAKE_CATCHUP")
        ]
    assert sentinel.session() == "CLOSED_OFF_HOURS"


def test_poll_no_temperature(client, monkeypatch):
    pair(client)
    monkeypatch.setattr(sentinel, "router", Router())
    monkeypatch.setattr(ths, "snapshot", lambda codes: {TH: ("9.45", "-5.50")})
    monkeypatch.setattr(
        sentinel.pool, "submit", lambda fn, *args, **kw: fn(*args, **kw)
    )
    assert sentinel.poll(True) == 1
    with db.db() as c:
        assert db.rows(
            c, "select signal_type,t1_sellable_shares,t1_frozen_shares from alert_logs"
        ) == [
            dict(
                signal_type="STOP_LOSS", t1_sellable_shares=2000, t1_frozen_shares=1000
            )
        ]


def test_cold_overview(client):
    post(client, n=3000)

    def overview():
        return client.get(API + "/portfolio/overview").json()["data"]

    data = overview()
    assert data["positions"] and D(data["positionRatioPct"]) > 20
    assert data["suggestedPosMaxPct"] is None and data["overPositionWarning"] is False
    with db.db(True) as c:
        funnel.save_temp(c, db.settings(c), temp() | dict(limit_down_count=35))
    data = overview()
    assert data["suggestedPosMaxPct"] == 20 and data["overPositionWarning"] is True


def test_stop_unfrozen(client):
    post(client, stopLossPrice="9.50")
    card = signals("9.45")[0]
    assert card["t1_frozen_shares"] == 0 and "今日可卖 1000 股。" in card["text"]
    assert "另有" not in card["text"] and "T+1" not in card["text"]


def test_undo_buy_rollback(client):
    buy = post(client)["trade"]
    post(client, side="SELL", day=DAY, n=500)

    def snapshot():
        with db.db() as c:
            return [
                db.rows(c, "select * from " + table + " order by rowid")
                for table in (
                    "portfolio_trades",
                    "portfolio_positions",
                    "portfolio_lots",
                )
            ]

    before = snapshot()
    response = client.delete(API + "/portfolio/trades/" + str(buy["id"]))
    assert response.status_code == 400 and response.json()["code"] == "VALIDATION_ERROR"
    assert (
        response.json()["message"]
        == "撤销该笔买入将导致后续历史卖出出现负持仓，请先撤销关联卖出记录"
    )
    assert snapshot() == before


@pytest.mark.parametrize("spa", [False, True])
def test_api_not_found(client, storage, monkeypatch, spa):
    monkeypatch.setattr(main, "ROOT", storage)
    if spa:
        dist = storage / "frontend/dist"
        dist.mkdir(parents=True)
        (dist / "index.html").write_text("spa")
    for response in (client.get("/api/unknown"), client.post(API + "/unknown")):
        body = response.json()
        assert response.status_code == 404 and body["requestId"] and body["message"]
        assert body == dict(
            code="NOT_FOUND",
            message=body["message"],
            requestId=body["requestId"],
            data=None,
        )


def test_background_failure(client, monkeypatch, caplog):
    import time

    marker = "sensitive-" + DAY

    def crash(*args):
        raise RuntimeError(marker)

    monkeypatch.setattr(funnel, "screen", crash)
    res = client.post(
        API + "/screener/runs/trigger", json=dict(syncMarketData=False, tradeDate=DAY)
    )
    run = res.json()["data"]["id"]
    for _ in range(200):
        with db.db() as c:
            row = db.one(c, "select * from funnel_runs where id=?", run)
        if row["status"] != "RUNNING":
            break
        time.sleep(0.01)
    assert row["status"] == "FAILED" and row["error_message"] and row["finished_at"]
    assert "RuntimeError" in caplog.text and f"run_id={run}" in caplog.text
    assert marker not in caplog.text + str(row)


@pytest.fixture
def morning(monkeypatch):
    start = db.datetime(2026, 12, 16, 8, 50, tzinfo=db.TZ)
    monkeypatch.setattr(config, "secret", lambda _: "fixture")
    monkeypatch.setattr(ths, "calendar", lambda: None)
    monkeypatch.setattr(
        sentinel.pool, "submit", lambda fn, *args, **kwargs: fn(*args, **kwargs)
    )

    def tick(seconds):
        clock = start + sentinel.timedelta(seconds=seconds)
        monkeypatch.setattr(db, "now", lambda: clock)
        monkeypatch.setattr(sentinel, "now", db.now)
        sentinel.tick()
        with db.db() as c:
            return [
                r[0]
                for r in c.execute(
                    "select status from system_job_logs where job_name='job_ex_dividend_adjust' and trade_date=? order by id",
                    (db.today(),),
                )
            ]

    return tick


def test_adjust_retry(client, morning, monkeypatch):
    post(client)
    calls = []

    def download(dataset):
        calls.append(dataset)
        if len(calls) == 1:
            raise ValueError
        with db.market() as m:
            m.execute(
                "insert into adjustment_factors values (?,?,0.2,1,0,0)", [TH, DAY]
            )

    monkeypatch.setattr(ths, "download", download)
    assert morning(0) == morning(59) == ["WARN"]
    assert morning(60) == morning(1800) == ["WARN", "SUCCESS"]
    assert calls == ["adjustment-factors"] * 2
    with db.db() as c:
        assert ledger.position(c, CODE)["total_shares"] == 2000
        assert len(db.rows(c, "select * from corporate_action_adjustments")) == 1


def test_retry_budget_and_ops(morning, monkeypatch):
    sent = []
    with db.db(True) as c:
        db.update(
            c, "system_settings", dict(dingtalk_webhook_url="https://example.invalid")
        )
    monkeypatch.setattr(config, "ding", lambda *args: sent.append(args) or True)

    def unavailable(dataset):
        if db.now().minute == 51:
            raise RuntimeError
        raise ValueError

    monkeypatch.setattr(ths, "download", unavailable)
    assert morning(0) == morning(59) == ["WARN"]
    assert morning(60) == morning(359) == ["WARN", "FAILED"]
    assert not sent
    assert morning(360) == morning(1259) == ["WARN", "FAILED", "WARN"]
    assert len(sent) == 1 and "job_ex_dividend_adjust" in sent[0][-1]
    assert morning(1260) == morning(3600) == ["WARN", "FAILED", "WARN", "WARN"]
    assert morning(86400) == ["WARN"]
    with db.db() as c:
        assert db.rows(c, "select signal_type,push_status from alert_logs") == [
            dict(signal_type="OPS_JOB_FAILED", push_status="DELIVERED")
        ]
    assert len(sent) == 1


@pytest.mark.parametrize("tier", ["TOP_PICK", "NEAR_MISS"])
def test_red_dashboard_and_poll(client, monkeypatch, tier):
    run = funnel.begin({})
    funnel.lock.release()
    with db.db(True) as c:
        db.update(c, "funnel_runs", dict(status="SUCCESS"), "id=?", run["id"])
        db.insert(
            c,
            "funnel_candidates",
            dict(
                run_id=run["id"],
                trade_date=DAY,
                code=CODE,
                thscode=TH,
                name="贵州茅台",
                board="MAIN",
                source="SYSTEM",
                pattern_type="PULLBACK",
                tier=tier,
                latest_close="10",
                buy_low="9",
                buy_high="11",
                rr_ratio="2.30",
            ),
        )
        funnel.save_temp(c, db.settings(c), temp() | dict(limit_down_count=35))
        assert bool(sentinel.watch(c)) == (tier == "TOP_PICK")
    data = client.get(API + "/dashboard").json()["data"]
    assert (
        data["candidateEmptyReason"] == "MARKET_RED"
        and data["topCandidates"][0]["tier"] == tier
    )
    monkeypatch.setattr(sentinel, "router", Router())
    monkeypatch.setattr(ths, "snapshot", lambda codes: {TH: ("10", "0")})
    monkeypatch.setattr(
        ths,
        "items",
        lambda *a, **kw: [
            dict(thscode=i, last_price=10, price_change_ratio_pct=0) for i in ths.BROAD
        ],
    )
    monkeypatch.setattr(ths, "get", lambda *args: dict(pagination=dict(total=35)))
    monkeypatch.setattr(
        sentinel.pool, "submit", lambda fn, *args, **kwargs: fn(*args, **kwargs)
    )
    assert sentinel.poll(True) == int(tier == "TOP_PICK")
    with db.db() as c:
        assert funnel.snapshot(c)["snapshot_phase"] == "INTRADAY"
        assert not db.rows(c, "select * from alert_logs where signal_type='LOW_BUY'")


def test_restart_with_persisted_failures(morning, monkeypatch):
    sent = []
    with db.db(True) as c:
        db.update(
            c, "system_settings", dict(dingtalk_webhook_url="https://example.invalid")
        )
        for minute in ("40", "41", "46"):
            db.insert(
                c,
                "system_job_logs",
                dict(
                    job_name="job_ex_dividend_adjust",
                    trade_date=DAY,
                    status="FAILED",
                    created_at=f"{DAY}T00:{minute}:00Z",
                ),
            )
    monkeypatch.setattr(config, "ding", lambda *args: sent.append(args) or True)
    monkeypatch.setattr(ths, "download", lambda _: None)
    assert morning(0) == morning(659) == ["FAILED"] * 3
    assert len(sent) == 1
    assert morning(660) == morning(1800) == ["FAILED"] * 3 + ["SUCCESS"]
    assert len(sent) == 1
