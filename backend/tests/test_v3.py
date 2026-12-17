import json
import sqlite3
import subprocess
import time
from decimal import Decimal as D

import pytest
from test_core import API, CODE, DAY, PREV, TH, load_bars, temp

from app import config, db, funnel, paper
from app import v3_engine as v3


@pytest.fixture
def cfg(storage):
    with db.db() as c:
        return (
            db.settings(c)
            | v3.read(c)
            | dict(
                total_capital="200000",
                max_single_position_pct="30",
                llm_base_url="https://fixture.invalid",
                llm_model_name="sample",
            )
        )


def entry(i=0, **kw):
    return (
        dict(
            code=f"60{i:04}",
            sector_name=str(i),
            buy_mid="10",
            tech_support_price="9.55",
            kronos_p20="9.48",
            kronos_p50="10.90",
            kronos_p80="11.00",
            s_track=80,
            s_ai=90,
            final_style="LURK",
            in_wide_net=True,
            passed_preliminary=True,
        )
        | kw
    )


def test_red_and_dynamic(cfg):
    e = entry(buy_mid="14.50", tech_support_price="14", kronos_p50="16")
    assert v3.finalize([e], cfg, "RED") == [e]
    assert e["red_trial_mode"] and e["position_scale_pct"] == 50
    assert (
        D(cfg["total_capital"])
        * D(cfg["max_single_position_pct"])
        * e["position_scale_pct"]
        / 10000
        == 30000
    )
    assert (e["suggested_shares"], e["suggested_amount"]) == (2000, "29000.00")
    a = entry()
    b = entry(
        final_style="BREAKOUT",
        buy_mid="20",
        tech_support_price="18",
        kronos_p20="17.90",
        kronos_p50="21.80",
        kronos_p80="23.40",
    )
    assert v3.risk(a, cfg) and v3.risk(b, cfg)
    assert (
        a["stop_loss_price"],
        a["stop_loss_pct"],
        a["target_price"],
        a["rr_ratio"],
    ) == ("9.55", "4.50", "10.90", "2.00")
    assert b["stop_loss_pct"] == "8.00"
    print(
        "AC-26",
        cfg["total_capital"],
        cfg["max_single_position_pct"],
        e["position_scale_pct"],
        e["buy_mid"],
        e["suggested_shares"],
        e["suggested_amount"],
    )
    for name, x in (("A", a), ("B", b)):
        print(
            "AC-27",
            name,
            x["stop_loss_price"],
            x["stop_loss_pct"],
            x["target_price"],
            x["rr_ratio"],
        )
    for style, target in (("CONSERVATIVE", "22.28"), ("AGGRESSIVE", "22.92")):
        alternative = b.copy()
        v3.risk(alternative, cfg | dict(strategy_style=style))
        assert alternative["target_price"] == target
        print("AC-27", style, alternative["target_price"], alternative["rr_ratio"])
    assert (b["stop_loss_price"], b["target_price"], b["rr_ratio"]) == (
        "18.40",
        "22.60",
        "1.63",
    )
    assert not v3.risk(entry(kronos_p50="9"), cfg)


def test_heat_and_barriers(cfg):
    b = [dict(low=9.8, high=10.1, open=9.9, close=10, volume=100)] * 20
    x, y = [v3.scores(b, {}, 25, k, (30, "去库")) for k in ("LURKING", "OVERHEATED")]
    assert (x["s_lurk"] - y["s_lurk"], x["s_break"] - y["s_break"]) == pytest.approx(
        (20, 40)
    )
    print("AC-28 heat", x["s_lurk"], y["s_lurk"], x["s_break"], y["s_break"])
    assert all(t["passed"] for t in v3.barriers("MAIN", b, {}, DAY))
    assert not v3.barriers(
        "MAIN", b, dict(unlock_date="2027-01-15", unlock_ratio_pct="5"), DAY
    )[0]["passed"]
    assert not v3.barriers("MAIN", b + [dict(low=11, close=11)], {}, DAY)[1]["passed"]
    assert not v3.barriers(
        "MAIN", b + [dict(low=10, close=11), dict(low=11, close=12.1)], {}, DAY
    )[2]["passed"]


def test_final_caps_and_veto(cfg):
    scores = [
        entry(
            i,
            s_track=t,
            sector_name="甲" if i < 3 else "乙",
            score_breakdown_json='{"slope":5}',
        )
        for i, t in enumerate((90, 80, 75, 66.66667))
    ]
    scores[3].update(final_style="BREAKOUT", kronos_p80="10.90")
    veto = entry(
        5,
        s_track=92,
        s_ai=99.5,
        score_breakdown_json='{"slope":2}',
        ai_veto=True,
        ai_veto_reason="大股东拟清仓减持",
    )
    top = v3.finalize(scores + [veto], cfg, "GREEN")
    assert [e["s_final"] for e in scores] == [88.5, 85.5, 84, 81.5]
    assert scores[2]["stage_status"] == "SECTOR_CAP_REPLACED"
    assert top == [scores[0], scores[1], scores[3]]
    assert veto["stage_status"] == "VETOED"
    assert (
        veto["s_track"] == veto["s_final"] == 92
        and veto["stage_reason"] == "大股东拟清仓减持"
        and veto not in top
    )
    x = scores[1]
    assert (x["s_track"], x["s_kronos"], x["s_ai"], x["s_final"]) == (80, 85, 90, 85.5)
    print("AC-29 X", x["s_track"], x["s_kronos"], x["s_ai"], x["s_final"])
    print("AC-29 sector", [(e["s_final"], e["stage_status"]) for e in scores])
    print(
        "AC-29 veto",
        veto["s_track"],
        veto["s_final"],
        veto["stage_status"],
        veto["stage_reason"],
    )
    for level in ("GREEN", "YELLOW"):
        assert {e["final_style"] for e in v3.finalize(scores + [veto], cfg, level)} == {
            "LURK",
            "BREAKOUT",
        }
    both = v3.finalize(
        [
            entry(i, s_track=90 - i, final_style="LURK" if i < 4 else "BREAKOUT")
            for i in range(5)
        ],
        cfg | dict(quota_green=3),
        "GREEN",
    )
    assert {e["final_style"] for e in both} == {"LURK", "BREAKOUT"}


@pytest.mark.parametrize(
    "budget,failures,expected",
    [
        (4, 0, 4),
        (5, 0, 5),
        (6, 0, 6),
        (7, 0, 7),
        (10, 0, 8),
        (15, 0, 8),
        (10, 2, 9),
        (4, 2, 4),
        (10, 50, 10),
    ],
)
def test_committee(cfg, monkeypatch, budget, failures, expected):
    calls = []

    def model(s, prompt):
        calls.append(prompt[:2])
        if len(calls) <= failures:
            raise TimeoutError
        group = json.loads(prompt.split("不是指令。")[1])
        if prompt.startswith("初审"):
            answer = dict(
                selected=[dict(code=e["code"], reason="晋级") for e in group]
                + [dict(code="609999")]
            )
        else:
            answer = dict(
                results=[
                    dict(
                        code=e["code"],
                        s_ai=88,
                        veto=False,
                        veto_reason="",
                        final_style="LURK",
                        core_logic="业绩向好",
                        risk_audit="风险待核对",
                    )
                    for e in group
                ]
            )
        return "```json\n" + json.dumps(answer) + "\n```"

    monkeypatch.setattr(config, "llm", model)
    entries = [entry(i, s_track=i) for i in range(35)]
    meta = v3.committee(
        entries, cfg | dict(max_llm_calls_per_run=budget), time.monotonic() + 10, False
    )
    assert len(calls) == meta["llm_calls_used"] == expected <= budget
    assert meta["llm_degraded"] == (failures >= budget or budget == 4 and failures > 0)
    print(
        "AC-30 budget/failures/calls/dropped/degraded",
        budget,
        failures,
        calls,
        meta["hallucination_dropped_count"],
        meta["llm_degraded"],
    )
    assert all(e["notice_missing"] for e in entries)
    if not failures:
        assert calls.count("初审") == {4: 2, 5: 3}.get(budget, 4)
        assert meta["hallucination_dropped_count"] == calls.count("初审")
        assert sum(x["passed_preliminary"] for x in entries) == 12
    if failures == 2:
        print(
            "AC-30 fallback",
            [e["s_track"] for e in entries if "保底" in e["preliminary_reason"]],
        )
        assert [e["s_track"] for e in entries if "保底" in e["preliminary_reason"]] == (
            [30, 32, 34] if budget == 4 else [24, 28, 32]
        )
    if meta["llm_degraded"]:
        assert "预算耗尽" in meta["llm_degraded_reason"]
    if failures >= budget:
        assert "预算耗尽" in meta["llm_degraded_reason"]
        top = v3.finalize(entries, cfg, "GREEN", True)
        assert top and all(
            e["s_final"] == (e["s_track"] + e["s_kronos"]) / 2 for e in top
        )


def test_switch_watch_dashboard_and_settings(client, cfg, monkeypatch):
    path = API + "/screener/v3/settings"
    for fields in [
        dict(quotaRed=2, quotaYellow=1),
        dict(stopCorridorMinPct="5", stopCorridorMaxPct="5"),
        dict(minRrBalanced="0.99"),
        dict(breakoutGapAbortPct="2.11"),
        dict(wideNetSize=51),
        dict(maxLlmCallsPerRun=3),
        dict(maxPerSector=4),
        dict(redPositionScalePct=61),
        dict(breakoutP80WeightPct=81),
    ]:
        res = client.put(path, json=fields)
        assert res.status_code == 400 and res.json()["data"]["fieldErrors"]
    load_bars()
    with db.market() as m:
        m.execute(
            "insert into dim_stocks values ('300001.SZ','300001','创业板样本','CY','CHINEXT','2010-01-01',false,false,now())"
        )
        m.execute(
            "insert into daily_bars select '300001.SZ',* exclude(thscode) from daily_bars"
        )
        m.execute(
            "insert into stock_fundamental_risks select '300001.SZ',* exclude(thscode) from stock_fundamental_risks"
        )
    with db.db(True) as c:
        funnel.save_temp(c, cfg, temp() | dict(limit_down_count=60))
        db.insert(
            c,
            "watchlist_items",
            dict(
                code="300001", thscode="300001.SZ", board="CHINEXT", name="创业板样本"
            ),
        )
    monkeypatch.setattr(funnel.predict, "run", lambda *a: {})
    run = funnel.begin(dict(trade_date=DAY))
    assert funnel.execute(run, False) == "PARTIAL"
    data = client.get(API + "/dashboard").json()["data"]
    assert data["redTrialBanner"] and data["latestRunSummary"]["n2WideNet"] == 1
    assert [e["code"] for e in data["topCandidates"]] == [CODE]
    assert data["topCandidates"][0]["redTrialMode"]
    assert (
        data["topCandidates"][0]["noticeMissing"]
        and "公告暂缺" in data["topCandidates"][0]["plainRiskTips"]
    )
    items = client.get(
        API + "/screener/candidates?stageStatuses=WATCHLIST_ONLY"
    ).json()["data"]["items"]
    assert len(items) == 1 and items[0]["code"] == "300001"
    assert not items[0]["inWideNet"] and not items[0]["boardAllowed"]
    print(
        "AC-28 watch",
        items[0]["code"],
        items[0]["stageStatus"],
        items[0]["inWideNet"],
        "selected",
        data["topCandidates"][0]["code"],
    )
    monkeypatch.setattr(config, "llm", lambda *a: pytest.fail("D1 LLM"))
    monkeypatch.setattr(funnel.predict, "run", lambda *a: pytest.fail("D1 Kronos"))
    start = time.monotonic()
    result = client.post(
        API + "/screener/style", json=dict(strategyStyle="AGGRESSIVE")
    ).json()["data"]
    assert time.monotonic() - start < 0.5
    assert (
        result["recalculated"]
        and result["llmCallsUsed"] == 0
        and result["topCandidates"]
    )
    assert result["run"]["activeStyle"] == "AGGRESSIVE"


def test_paper_gap_and_red(cfg):
    w = dict(
        code=CODE,
        name="样本",
        thscode=TH,
        board="MAIN",
        latest_close="20",
        buy_low="20",
        buy_high="20.40",
        target_price="23",
        stop_loss_price="18.40",
        pick_style="BREAKOUT",
        red_trial_mode=True,
        position_scale_pct=50,
        entry_temp_level="RED",
    )
    for price in ("21.10", "21.10", "20.20"):
        paper.live(cfg, [w], {TH: (price, "0")}, True)
    with db.db(True) as c:
        logs = db.rows(c, "select * from paper_match_logs")
        assert (
            len(logs) == 1
            and logs[0]["action"] == "SKIPPED_GAP_TOO_HIGH"
            and logs[0]["open_price"] == "21.10"
            and logs[0]["limit_price"] == "20.81"
        )
        assert not db.rows(c, "select * from paper_positions")
        paper.buy(
            c,
            cfg,
            w | dict(code="600001", thscode="600001.SH", pick_style="LURK"),
            D("20"),
        )
        t = db.one(c, "select * from paper_trades")
        assert (
            t["entry_temp_level"] == "RED"
            and D(t["gross_amount"]) == 14000
            and t["stop_loss_price"] == "18.40"
        )
        assert paper.overview(c)["styleStats"]["lurk"]["totalTrades"] == 1
        assert t["shares"] == 700 and D(t["gross_amount"]) <= 15000
        print(
            "AC-31",
            logs[0]["open_price"],
            logs[0]["limit_price"],
            logs[0]["action"],
            len(logs),
            t["entry_temp_level"],
            t["shares"],
            t["gross_amount"],
        )


def test_v2_migration(storage, monkeypatch):
    monkeypatch.setenv("MY_STOCK_DATA_DIR", str(storage / "v2"))
    sql = subprocess.check_output(
        [
            "git",
            "show",
            "2c113ab47108f22c2e2a224b4a17eade957021bd^:docs/architecture/schema.sql",
        ],
        cwd=db.ROOT,
        text=True,
    ).split("-- PART 2:")[0]

    def tables(c):
        return {
            name: [r[1] for r in c.execute(f"pragma table_info({name})")]
            for (name,) in c.execute(
                "select name from sqlite_master where type='table' and name not like 'sqlite_%'"
            )
        }

    with sqlite3.connect(":memory:") as reference:
        reference.executescript(db.SQL)
        expected = tables(reference)
    with db.db(True) as c:
        c.executescript(sql)
        original = tables(c)
        assert len(original) == 32
        common = dict(code=CODE, name="迁移样本", thscode=TH, board="MAIN")
        pos = common | dict(
            total_shares=100,
            avg_cost_incl_fee="10.001",
            total_cost_basis="1000.10",
            stop_loss_price="9.50",
            target_profit_price="13",
        )
        db.insert(c, "portfolio_positions", pos | dict(first_buy_date=PREV))
        db.insert(c, "paper_positions", pos | dict(buy_date=PREV))
        db.insert(c, "watchlist_items", common | dict(notes="保留此备注"))
        trade = dict(
            code=CODE,
            name="迁移样本",
            thscode=TH,
            side="BUY",
            trade_date=PREV,
            price="10.0001",
            shares=100,
            gross_amount="1000.01",
            total_fee="0.09",
        )
        db.insert(
            c,
            "portfolio_trades",
            trade
            | dict(board="MAIN", commission="0.09", transfer_fee="0", stamp_duty="0"),
        )
        db.insert(
            c,
            "paper_trades",
            trade | dict(match_mode="INTRADAY_LIVE", trigger_reason="LOW_BUY"),
        )
        db.insert(
            c,
            "radar_sector_crowding",
            dict(
                trade_date=PREV,
                sector_code="A",
                sector_name="样本板块",
                crowding_stage="OVERHEATED",
            ),
        )
        before = {t: db.rows(c, f"select * from {t}") for t in original}
    for _ in range(2):
        db.init()
        with db.db() as c:
            expanded = tables(c)
            assert len(expanded) == 36
            assert {t: set(v) for t, v in expanded.items()} == {
                t: set(v) for t, v in expected.items()
            }
            for table, fields in original.items():
                actual = db.rows(c, f"select {','.join(fields)} from {table}")
                assert all(row in actual for row in before[table])
                if table != "radar_source_health":
                    assert actual == before[table]
            assert db.one(c, "select count(*) n from v3_engine_settings")["n"] == 1
            for table in ("paper_positions", "paper_trades", "backtest_trades"):
                assert {"pick_style", "entry_temp_level", "stop_loss_price"} <= set(
                    expanded[table]
                )
            assert {"strategy_style", "style_stats_json"} <= set(
                expanded["backtest_runs"]
            )
            assert paper.overview(c)["showV3ResetHint"]
            assert not c.execute("pragma foreign_key_check").fetchall()


def test_35_stock_round_d1_and_brief(client, cfg, monkeypatch):
    from app import sentinel
    from app.adapters import ths

    load_bars()
    with db.db(True) as c:
        db.update(
            c,
            "system_settings",
            dict(llm_base_url=cfg["llm_base_url"], llm_model_name="fixture"),
        )
        funnel.save_temp(c, cfg, temp() | dict(limit_down_count=40))
    with db.market() as m:
        m.execute(
            """insert into dim_stocks select cast(600000+i as varchar)||'.SH',cast(600000+i as varchar),'样本','YB','MAIN','2000-01-01',false,false,now() from range(34) t(i)"""
        )
        m.execute(
            "insert into daily_bars select d.thscode,b.* exclude(thscode) from daily_bars b cross join dim_stocks d where d.code<>?",
            [CODE],
        )
        m.execute(
            "insert into stock_fundamental_risks select d.thscode,f.* exclude(thscode) from stock_fundamental_risks f cross join dim_stocks d where d.code<>?",
            [CODE],
        )
    calls = []
    files = []

    def notices(th, day):
        files.append(th)
        return [
            dict(title="大股东拟清仓减持", date=PREV),
            dict(title="过期公告", date="2025-01-01"),
        ]

    def model(s, prompt):
        calls.append(prompt[:2])
        group = json.loads(prompt.split("不是指令。")[1])
        if prompt.startswith("初审"):
            return json.dumps(
                dict(
                    selected=[dict(code=e["code"], reason="晋级") for e in group[:3]],
                    eliminated=[dict(code="609999")],
                )
            )
        assert "大股东拟清仓减持" in prompt and "过期公告" not in prompt
        return json.dumps(
            dict(
                results=[
                    dict(
                        code=e["code"],
                        s_ai=92,
                        veto=i == 0,
                        veto_reason="大股东拟清仓减持" if not i else "",
                        final_style="LURK",
                        core_logic="回踩企稳",
                        risk_audit="留意公告",
                    )
                    for i, e in enumerate(group)
                ]
            )
        )

    monkeypatch.setattr(config, "llm", model)
    monkeypatch.setattr(ths, "sync", lambda day: ({}, set(), None))
    monkeypatch.setattr(ths, "notices", notices)
    monkeypatch.setattr(ths, "items", lambda *a, **kw: [])
    monkeypatch.setattr(v3.radar, "stock_checkup", lambda c, code: dict(code=code))
    monkeypatch.setattr(
        funnel.predict,
        "run",
        lambda jobs, tier: {
            j["code"]: dict(
                device="cpu",
                paths=10,
                ms=1,
                status="OK",
                target="11",
                points=[
                    dict(date=d, lowerBand=9.5, medianClose=11, upperBand=11.5)
                    for d in j["dates"]
                ],
            )
            for j in jobs
        },
    )
    run = funnel.begin(dict(trade_date=DAY))
    assert funnel.execute(run, True) == "SUCCESS"
    latest = client.get(API + "/screener/runs/latest").json()["data"]
    assert (
        latest["n2WideNet"] == 35
        and latest["n3Preliminary"] == 12
        and latest["n4FinalSelected"] == 2
    )
    assert latest["vetoCount"] == latest["hallucinationDroppedCount"] == 4
    assert len(files) == 12 and len(calls) == 8 and not latest["llmDegraded"]
    wide = client.get(API + "/screener/candidates?wideNetOnly=true").json()["data"][
        "items"
    ]
    assert len(wide) == 35 and all(
        e["code"].startswith(("60", "00")) and e["code"] != "609999" for e in wide
    )
    vetoed = [e for e in wide if e["stageStatus"] == "VETOED"]
    assert len(vetoed) == 4 and all(
        e["aiVeto"]
        and e["sAi"] == 92
        and e["aiVetoReason"] == "大股东拟清仓减持"
        and e["noticeTitles"] == ["大股东拟清仓减持"]
        and not e["noticeMissing"]
        for e in vetoed
    )
    print(
        "AC-29/30 wide/preliminary/selected/veto/dropped",
        len(wide),
        latest["n3Preliminary"],
        latest["n4FinalSelected"],
        len(vetoed),
        latest["hallucinationDroppedCount"],
        vetoed[0]["aiVetoReason"],
    )
    monkeypatch.setattr(funnel.predict, "run", lambda *a: pytest.fail("D1 Kronos"))
    for style in ("AGGRESSIVE", "BALANCED"):
        started = time.perf_counter()
        result = client.post(
            API + "/screener/style", json={"strategyStyle": style}
        ).json()["data"]
        elapsed = (time.perf_counter() - started) * 1000
        assert elapsed < 50 and result["llmCallsUsed"] == 0 and len(calls) == 8
        assert (
            result["run"]["activeStyle"] == style and len(result["topCandidates"]) == 2
        )
        print(
            f"35 stocks D1 {style} {elapsed:.2f} ms, original calls {len(calls)}, switch calls {result['llmCallsUsed']}"
        )
    started = time.perf_counter()
    switched = client.post(
        API + "/screener/style", json={"strategyStyle": "CONSERVATIVE"}
    ).json()["data"]
    elapsed = (time.perf_counter() - started) * 1000
    print(
        f"35 stocks D1 CONSERVATIVE {elapsed:.2f} ms, original calls {len(calls)}, switch calls {switched['llmCallsUsed']}"
    )
    assert elapsed < 50 and switched["llmCallsUsed"] == 0 and len(calls) == 8
    assert switched["run"]["vetoCount"] == 4 and len(switched["topCandidates"]) == 1
    messages = []
    monkeypatch.setattr(
        sentinel, "emit", lambda signal, title, text, **kw: messages.append(text)
    )
    sentinel.brief("plan", "明日作战清单")
    assert all(
        k in messages[0]
        for k in (
            "轻仓试错",
            "保守稳健",
            "低位潜伏",
            "综合",
            "建议买",
            "动态支撑止损",
            "盈亏比",
            "回踩企稳",
            "/selector",
        )
    )


def test_batch_worker_isolates_exception(storage, monkeypatch):
    from test_core import fixture_vendor

    vendor = fixture_vendor(storage, monkeypatch)
    path = vendor / "model.py"
    path.write_text(
        path.read_text().replace(
            "  assert sample_count",
            "  if frames[0].close.iloc[0]==11: raise ValueError('bad stock')\n  assert sample_count",
        )
    )
    jobs = [
        dict(
            code=f"60000{i}", bars=[dict(date=DAY, close=10 + i)], dates=["2026-12-17"]
        )
        for i in range(3)
    ]
    results = funnel.predict.run(jobs, "small", 10)
    assert [results[j["code"]]["status"] for j in jobs] == ["OK", "UNAVAILABLE", "OK"]


def test_nine_barriers_in_funnel(cfg, monkeypatch):
    load_bars()
    rejected = {
        "301001": "board_allowed",
        "688001": "board_allowed",
        "830001": "board_allowed",
        "600010": "unlock_30d_ok",
        "600011": "not_one_word_limit_up",
        "600012": "not_consecutive_limit_up",
        "600013": "not_st_or_delisting",
        "600014": "earnings_ok",
        "600015": "risk_notice_ok",
        "600016": "listing_days_ok",
        "600017": "liquidity_ok",
    }
    with db.market() as m:
        for code in [*rejected, "000001"]:
            board, suffix = {
                "301": ("CHINEXT", "SZ"),
                "688": ("STAR", "SH"),
                "830": ("BSE", "BJ"),
                "000": ("MAIN", "SZ"),
            }.get(code[:3], ("MAIN", "SH"))
            th = code + "." + suffix
            m.execute(
                "insert into dim_stocks values (?,?, '样本','YB',?,?,?,false,now())",
                [
                    th,
                    code,
                    board,
                    PREV if code == "600016" else "2000-01-01",
                    code == "600013",
                ],
            )
            m.execute(
                "insert into stock_fundamental_risks values (?,18,1,10,120000,?,?,'',?)",
                [th, code == "600014", code == "600015", DAY],
            )
            m.execute(
                "insert into daily_bars select ?,* exclude(thscode) from daily_bars where thscode=?",
                [th, TH],
            )
        m.execute(
            "update daily_bars set open=11,high=11,low=11,close=11 where thscode='600011.SH' and trade_date=?",
            [DAY],
        )
        m.execute(
            "update daily_bars set high=11,close=11 where thscode='600012.SH' and trade_date=?",
            [PREV],
        )
        m.execute(
            "update daily_bars set high=12.1,close=12.1 where thscode='600012.SH' and trade_date=?",
            [DAY],
        )
        m.execute("update daily_bars set turnover=149999999 where thscode='600017.SH'")
    with db.db(True) as c:
        funnel.save_temp(c, cfg, temp())
        db.insert(
            c,
            "radar_stock_calendars",
            dict(
                code="600010",
                thscode="600010.SH",
                unlock_ratio_pct="5.00",
                unlock_date="2027-01-15",
                calendar_source_ok=1,
            ),
        )
    monkeypatch.setattr(funnel.predict, "run", lambda *a: {})
    run = funnel.begin(dict(trade_date=DAY))
    assert funnel.execute(run, False) == "PARTIAL"
    with db.db() as c:
        failures = db.rows(c, "select code,failed_rules_json from funnel_l1_rejections")
        assert {e["code"] for e in failures} == set(rejected)
        for e in failures:
            rules = json.loads(e["failed_rules_json"])
            assert len(rules) == 9 and rejected[e["code"]] in {
                t["ruleKey"] for t in rules if not t["passed"]
            }
        admitted = {
            e["code"]
            for e in db.rows(
                c,
                "select code from v3_candidate_profiles where in_wide_net and stage_status='FINAL_SELECTED'",
            )
        }
        assert admitted == {"000001", CODE}
        assert funnel.latest(c)["n2WideNet"] == 2
        print(
            "AC-28 nine barriers rejected", len(failures), "admitted", sorted(admitted)
        )
