import io
import json
import sqlite3
import sys
import time
from datetime import date, timedelta

import httpx
import openpyxl
import pytest
from jsonschema import Draft202012Validator

from app import config, db, funnel, main, predict, radar, sentinel
from app.adapters import radar_sources

API = "/api/v1"
DAY = "2026-12-16"
PREV = "2026-12-15"


def _seed_stock(
    m,
    code: str,
    thscode: str,
    name: str,
    board: str = "MAIN",
    sector_code: str = "881124.TI",
    sector_name: str = "工业金属",
    closes: list[float] | None = None,
    turnover: float = 300_000_000.0,
    list_date: str = "2010-01-01",
    is_st: bool = False,
    net_profit: float = 500_000_000.0,
    has_loss: bool = False,
    has_reg: bool = False,
):
    m.execute(
        "insert or replace into dim_stocks values (?,?,?,?,?,?,?,?,now())",
        [thscode, code, name, code, board, list_date, is_st, False],
    )
    m.execute(
        "insert or replace into sector_constituents values (?,?,?,?)",
        [sector_code, sector_name, thscode, DAY],
    )
    m.execute(
        "insert or replace into stock_fundamental_risks values (?,?,?,?,?,?,?,?,?)",
        [thscode, 15.0, 1.5, 12.0, net_profit, has_loss, has_reg, "", DAY],
    )
    if closes is not None:
        open_days = [
            str(r[0])
            for r in m.execute(
                "select trade_date from trading_calendar where is_open and trade_date<=? order by trade_date desc limit ?",
                [DAY, len(closes)],
            ).fetchall()
        ][::-1]
        for d_str, cl in zip(open_days, closes, strict=False):
            m.execute(
                "insert or replace into daily_bars values (?,?,?,?,?,?,?,?)",
                [
                    thscode,
                    d_str,
                    cl * 0.99,
                    cl * 1.01,
                    cl * 0.98,
                    cl,
                    100000.0,
                    turnover,
                ],
            )


@pytest.fixture(autouse=True)
def _reset_sandbox():
    radar.reset_sandbox_lock()
    yield
    radar.reset_sandbox_lock()


# =============================================================================
# AC-18: Global Macro CNH Direction Guard & V1.0 Decoupling
# =============================================================================


def test_ac18_global_macro_cnh_direction_and_v1_decoupling(client):
    # Pre-seed V1.0 temperature snapshot to prove strict zero-mutation
    with db.db(True) as c:
        funnel.save_temp(
            c,
            db.settings(c),
            dict(
                trade_date=DAY,
                snapshot_phase="EOD",
                sh_close="3200.00",
                sh_ma20="3180.00",
                sh_change_pct="0.50",
                hs300_close="3900.00",
                hs300_ma20="3850.00",
                hs300_change_pct="0.60",
                up_count=2600,
                down_count=2400,
                up_ratio_pct="52.00",
                limit_up_count=45,
                limit_down_count=3,
                total_turnover="1000000000000",
                turnover_vs_5d_pct="95.00",
            ),
        )
        v1_before = db.rows(c, "select * from market_temperature_snapshots")

    symbols = ["^SOX", "NVDA", "AAPL", "TSLA", "MU", "TSM", "MSFT", "META", "AMZN"]

    # Case A: Tailwind (+4) — CNH=X falling 7.25 -> 7.19 (-0.83%) MUST be APPRECIATION (+1)
    cnh_chg_a = ((7.19 / 7.25) - 1.0) * 100.0  # -0.8276%
    snap_a = radar.compute_macro_snapshot(
        {
            "CNH=X": dict(latest_price=7.19, change_1d_pct=cnh_chg_a),
            "^TNX": dict(latest_price=4.18, change_bp=-7.0),
            "^HXC": dict(latest_price=6800.0, change_1d_pct=2.4),
            "^HSTECH": dict(latest_price=4500.0, change_1d_pct=1.8),
            "^SOX": dict(latest_price=5200.0, change_1d_pct=2.4),
            "NVDA": dict(latest_price=140.0, change_1d_pct=4.2),
        },
        symbols,
        trade_date=DAY,
    )
    assert snap_a["total_score"] == 4
    assert snap_a["regime"] == "TAILWIND"
    assert snap_a["cnh_direction"] == "APPRECIATION"

    # Case B: Headwind (-3) — CNH=X rising 7.20 -> 7.28 (+1.11%) MUST be DEPRECIATION (-1), China missing -> 0
    cnh_chg_b = ((7.28 / 7.20) - 1.0) * 100.0  # +1.1111%
    snap_b = radar.compute_macro_snapshot(
        {
            "CNH=X": dict(latest_price=7.28, change_1d_pct=cnh_chg_b),
            "^TNX": dict(latest_price=4.45, change_bp=10.0),
            "^SOX": dict(latest_price=4900.0, change_1d_pct=-2.0),
        },
        symbols,
        trade_date=DAY,
    )
    assert snap_b["total_score"] == -3
    assert snap_b["regime"] == "HEADWIND"
    assert snap_b["cnh_direction"] == "DEPRECIATION"
    assert "部分外盘因子暂缺" in snap_b["plain_summary"] or "暂缺" in " ".join(
        json.loads(snap_b["source_notes_json"])
    )

    with db.db(True) as c:
        dto_a = radar.save_macro_snapshot(c, snap_a)
        assert "人民币升值" in dto_a["cnhDirectionLabel"]
        dto_b = radar.save_macro_snapshot(c, snap_b)
        assert "人民币贬值" in dto_b["cnhDirectionLabel"]
        v1_after = db.rows(c, "select * from market_temperature_snapshots")

    # V1.0 market temperature snapshot is strictly untouched
    assert v1_after == v1_before

    # Dashboard exposes latest globalMacro non-invasively while keeping V1.0 temperature intact
    dash = client.get(API + "/dashboard").json()["data"]
    assert dash["temperature"]["level"] == "GREEN"
    assert dash["globalMacro"]["regime"] == "HEADWIND"
    assert dash["globalMacro"]["totalScore"] == -3
    assert dash["globalMacro"]["cnhDirection"] == "DEPRECIATION"


# =============================================================================
# AC-19: Commodity Strong Resonance, 600219 Binding & Reverse Stock Checkup
# =============================================================================


def test_ac19_commodity_resonance_holding_binding_and_checkup(client):
    with db.market() as m:
        _seed_stock(
            m,
            code="600219",
            thscode="600219.SH",
            name="南山铝业",
            board="MAIN",
            sector_code="881124.TI",
            sector_name="工业金属",
            closes=[4.0 + i * 0.01 for i in range(25)],
        )

    # Buy 600219 in V1.0 real portfolio
    res = client.post(
        API + "/portfolio/trades",
        json=dict(
            side="BUY",
            code="600219",
            tradeDate=PREV,
            price="4.10",
            shares=1000,
            stopLossPrice="3.80",
            targetProfitPrice="4.80",
        ),
    )
    assert res.status_code == 201, res.text

    # Evaluate SHFE Aluminum AL0 (+2.8%, receipt 200,000 -> 186,000 = -7.0%)
    rec_chg = ((186000 - 200000) / 200000) * 100.0
    with db.db(True) as c:
        cfg = radar.radar_settings_row(c)
        _, held_names, held_sectors, _ = radar._get_user_exposure(c)
        sig = radar.evaluate_commodity_signal(
            dict(
                trade_date=DAY,
                symbol="AL0",
                name="沪铝主连",
                market_source="THS_FUTURES",
                latest_price="21200.00",
                unit="元/吨",
                change_1d_pct="2.80",
                change_5d_pct="4.10",
                receipt_5d_change_pct=f"{rec_chg:.2f}",
                basis_value="150.00",
                basis_strengthened=True,
            ),
            cfg,
            held_sectors,
            held_names,
        )
        saved = radar.save_commodity_signals(c, [sig])[0]

    assert saved["resonanceLevel"] == "STRONG_RESONANCE"
    assert saved["holdingRelated"] is True
    assert "工业金属" in saved["benefitSectors"] and "铝" in saved["benefitSectors"]
    assert (
        "铝加工" in saved["pressureSectors"]
        and "汽车轻量化" in saved["pressureSectors"]
    )

    # Check calendar missing -> calendarSourceOk=False & gray badge, NEVER falsely green
    chk_missing = client.get(API + "/radar/stocks/600219/checkup").json()["data"]
    assert chk_missing["calendarSourceOk"] is False
    assert any(
        b["key"] == "CALENDAR_MISSING"
        and b["tone"] == "NEUTRAL"
        and "暂缺" in b["label"]
        for b in chk_missing["badges"]
    )
    assert len(chk_missing["upstreamCommodities"]) == 1
    assert chk_missing["upstreamCommodities"][0]["symbol"] == "AL0"

    # Now seed valid fresh calendar with 18d unlock 8.2% AND 4 trading days to earnings (no preannounce)
    unlock_day = (date.fromisoformat(DAY) + timedelta(days=18)).isoformat()
    with db.db(True) as c:
        c.execute(
            """insert or replace into radar_stock_calendars (
                code, thscode, unlock_date, unlock_ratio_pct, next_earnings_date,
                earnings_trading_days_left, has_positive_preannounce_30d,
                has_buyback_60d, has_reduction_30d, calendar_source_ok, fetched_at
            ) values (?,?,?,?,?,?,0,0,0,1,?)""",
            ("600219", "600219.SH", unlock_day, "8.2", "2026-12-22", 4, db.stamp()),
        )

    chk_ok = client.get(API + "/radar/stocks/600219/checkup").json()["data"]
    assert chk_ok["calendarSourceOk"] is True
    badge_keys = {b["key"]: b["tone"] for b in chk_ok["badges"]}
    assert badge_keys["UNLOCK_WARN"] == "DANGER"
    assert badge_keys["EARNINGS_BLINDBOX"] == "WARNING"

    # V1.0 Dashboard & Portfolio overview carry upstreamCommodityHint + radarBadges for 600219
    dash = client.get(API + "/dashboard").json()["data"]
    pos_600219 = next(p for p in dash["positions"] if p["code"] == "600219")
    assert (
        pos_600219["upstreamCommodityHint"]
        and "沪铝" in pos_600219["upstreamCommodityHint"]
    )
    assert {b["key"] for b in pos_600219["radarBadges"]} >= {
        "UNLOCK_WARN",
        "EARNINGS_BLINDBOX",
    }


# =============================================================================
# AC-20: Sector Crowding Percentiles, >=85% Noise Filter & Zero-Hallucination Guard
# =============================================================================


def test_ac20_crowding_noise_filter_and_zero_hallucination(monkeypatch):
    with db.db(True) as c, db.market() as m:
        open_days = [
            str(r[0])
            for r in m.execute(
                "select trade_date from trading_calendar where is_open and trade_date<=? order by trade_date desc limit 120",
                [DAY],
            ).fetchall()
        ][::-1]

        # Sector 1: 119 prior days where 107 days have share <= 9.00% and 12 days have share > 9.00%
        # On DAY (120th day), turnover=1260 / 14000 = 9.00% => rank 108/120 = 90.00% => OVERHEATED
        for idx, d_str in enumerate(open_days[:-1]):
            sh = 1.0 + (idx % 107) * 0.05 if idx < 107 else 10.0 + (idx - 107) * 0.2
            m.execute(
                "insert into sector_turnover_history values (?,?,?,?,?,?,?,?)",
                ["881101.TI", "算力", d_str, 1000.0, 0.5, 500.0, 14000.0, sh],
            )
        c1 = radar.compute_sector_crowding(
            c,
            m,
            trade_date=DAY,
            sector_code="881101.TI",
            sector_name="算力",
            sector_turnover=1260.0,
            market_total_turnover=14000.0,
            close=1050.0,
            change_1d_pct=3.2,
            catalyst_count=5,
        )
        assert c1["turnoverSharePct"] == "9.00"
        assert float(c1["percentile120d"]) == pytest.approx(90.0, abs=0.5)
        assert c1["crowdingStage"] == "OVERHEATED"

        # Sector 1b: percentile ~78% + upper shadow pullback 2.5% => OVERHEATED
        for idx, d_str in enumerate(open_days[:-1]):
            sh = 1.0 + idx * 0.03 if idx < 92 else 9.0 + (idx - 92) * 0.1
            m.execute(
                "insert into sector_turnover_history values (?,?,?,?,?,?,?,?)",
                ["881102.TI", "光模块", d_str, 1000.0, 0.5, 400.0, 14000.0, sh],
            )
        c1b = radar.compute_sector_crowding(
            c,
            m,
            trade_date=DAY,
            sector_code="881102.TI",
            sector_name="光模块",
            sector_turnover=600.0,
            market_total_turnover=14000.0,
            upper_shadow_pullback_pct=2.5,
        )
        assert 75.0 <= float(c1b["percentile120d"]) < 85.0
        assert c1b["crowdingStage"] == "OVERHEATED"

        # Sector 2: share=1.80%, percentile=35%, 5d/20d volume ratio=1.25 => LURKING
        for idx, d_str in enumerate(open_days[:-1]):
            sh = 1.0 if idx < 41 else 4.0
            # Make last 4 prior days + today = 5d avg 125 vs 20d avg 100 (ratio = 1.25)
            turn = 125.0 if idx >= len(open_days) - 5 else 91.67
            m.execute(
                "insert into sector_turnover_history values (?,?,?,?,?,?,?,?)",
                ["881103.TI", "工业金属", d_str, 1000.0, 0.2, turn, 14000.0, sh],
            )
        c2 = radar.compute_sector_crowding(
            c,
            m,
            trade_date=DAY,
            sector_code="881103.TI",
            sector_name="工业金属",
            sector_turnover=252.0,
            market_total_turnover=14000.0,
        )
        assert c2["turnoverSharePct"] == "1.80"
        assert float(c2["percentile120d"]) == pytest.approx(35.0, abs=0.5)
        assert float(c2["volumeRatio5To20"]) >= 1.15
        assert c2["crowdingStage"] == "LURKING"

        # Sector 3: < 30 trading days => NEW_CONCEPT
        c3 = radar.compute_sector_crowding(
            c,
            m,
            trade_date=DAY,
            sector_code="881199.TI",
            sector_name="新概念题材",
            sector_turnover=100.0,
            market_total_turnover=14000.0,
        )
        assert c3["crowdingStage"] == "NEW_CONCEPT"
        assert c3["percentile120d"] is None

    # Local noise filter >= 85% reduction & holding exemption iron rule
    raw_news = [
        dict(
            external_id=f"noise-{i}",
            source_type="THS_FLASH",
            source_name="同花顺快讯",
            original_title=f"早盘播报：市场综述与午评第{i}条闲聊",
            original_snippet="无关口水内容",
        )
        for i in range(95)
    ] + [
        dict(
            external_id="dup-1",
            source_type="THS_FLASH",
            source_name="同花顺快讯",
            original_title="氧化铝供给偏紧现货持续涨价",
            original_snippet="铝土矿开工率低位",
        ),
        dict(
            external_id="dup-2",
            source_type="THS_FLASH",
            source_name="同花顺快讯",
            original_title="氧化铝供给偏紧现货持续涨价！",
            original_snippet="重复快讯",
        ),
        dict(
            external_id="held-1",
            source_type="THS_FLASH",
            source_name="同花顺快讯",
            original_title="午评闲聊：南山铝业 600219 今日交易动态",
            original_snippet="哪怕标题含黑名单词，持仓股也永不过滤",
        ),
    ]
    kept, stats = radar.filter_raw_news(
        raw_news,
        held_codes={"600219"},
        held_names={"南山铝业"},
        held_sectors={"工业金属"},
        held_commodity_keywords={"铝"},
    )
    assert float(stats["noise_reduction_pct"]) >= 85.0
    kept_ids = {x["external_id"] for x in kept}
    assert "held-1" in kept_ids
    assert "dup-1" in kept_ids and "dup-2" not in kept_ids

    # Zero-hallucination Stage 1 + Stage 2: LLM injects fake stock 609999 & fake sector 太空无限算力概念
    with db.db(True) as c, db.market() as m:
        _seed_stock(
            m,
            code="600219",
            thscode="600219.SH",
            name="南山铝业",
            sector_name="工业金属",
            closes=[4.0] * 25,
        )
        config.save(c, dict(llm_base_url="http://mock.llm", llm_model_name="qwen"))
        fake_llm_json = json.dumps(
            {
                "zh_title": "铝业涨价催化 推荐609999",
                "tier": "S",
                "plain_essence": "建议关注609999及上游铝业",
                "stocks": ["609999"],
                "affected_sectors": ["工业金属", "太空无限算力概念"],
                "benefit_chain": [
                    {
                        "segment": "上游铝矿609999",
                        "logic": "涨价受益",
                        "sectors": ["工业金属", "太空无限算力概念"],
                    }
                ],
                "pressure_chain": [],
            },
            ensure_ascii=False,
        )
        monkeypatch.setattr(config, "llm", lambda s, prompt: fake_llm_json)
        s1 = radar.analyze_catalyst_stage1(c, m, "氧化铝涨价")
        assert "609999" not in s1["zh_title"]
        assert "609999" not in s1["plain_essence"]
        assert s1["anchored_sectors"] == ["工业金属"]
        assert "太空无限算力概念" not in s1["anchored_sectors"]
        benchmarks, core, folded = radar.score_sector_candidates(
            c, m, s1["anchored_sectors"], trade_date=DAY
        )
        all_codes = {x["code"] for x in benchmarks + core + folded}
        assert "609999" not in all_codes
        assert all_codes == {"600219"}


# =============================================================================
# AC-21: 6-Dim Scoring, Risk Folding, Benchmark Leaders & Dual-Button Quick-Add Kronos
# =============================================================================


def test_ac21_bidirectional_scoring_folding_benchmark_and_quick_add_kronos(
    client, monkeypatch
):
    with db.market() as m:
        # Stock A (MAIN): R10 = +32% (HIGH_SPECULATION -> folded)
        closes_a = [10.0] * 15 + [10.0 + i * 0.355 for i in range(1, 10)] + [13.2]
        _seed_stock(
            m,
            "600101",
            "600101.SH",
            "高位铝业A",
            "MAIN",
            closes=closes_a,
            turnover=500_000_000,
        )

        # Stock B (MAIN): low pos, but 15d unlock 9.5% -> folded
        closes_b = [10.0] * 25
        _seed_stock(
            m,
            "600102",
            "600102.SH",
            "解禁铝业B",
            "MAIN",
            closes=closes_b,
            turnover=450_000_000,
        )

        # Stock C (MAIN): R10=+4.2%, strong RS, quarterly accel +65% (prev +15%), 60d buyback, org net buy
        closes_c = [9.5] * 10 + [10.0] * 5 + [10.0 + i * 0.042 for i in range(1, 11)]
        _seed_stock(
            m,
            "600103",
            "600103.SH",
            "低位中军C",
            "MAIN",
            closes=closes_c,
            turnover=600_000_000,
        )

        # Stock D (CHINEXT unallowed): highest RS & liquidity healthy leader -> benchmarkLeaders
        closes_d = [9.0] * 10 + [10.0] * 5 + [10.0 + i * 0.06 for i in range(1, 11)]
        _seed_stock(
            m,
            "300888",
            "300888.SZ",
            "创业龙头D",
            "CHINEXT",
            closes=closes_d,
            turnover=900_000_000,
        )

    unlock_b = (date.fromisoformat(DAY) + timedelta(days=15)).isoformat()
    with db.db(True) as c:
        c.execute(
            """insert into radar_stock_calendars (
                code, thscode, unlock_date, unlock_ratio_pct, calendar_source_ok, fetched_at
            ) values (?,?,?,?,1,?)""",
            ("600102", "600102.SH", unlock_b, "9.5", db.stamp()),
        )
        c.execute(
            """insert into radar_stock_calendars (
                code, thscode, has_buyback_60d, latest_q_net_profit,
                latest_q_yoy_pct, prev_q_yoy_pct, org_net_buy_5d, calendar_source_ok, fetched_at
            ) values (?,?,1,'800000000','65.0','15.0','35000000.00',1,?)""",
            ("600103", "600103.SH", db.stamp()),
        )
        c.execute(
            """insert into radar_stock_calendars (
                code, thscode, has_buyback_60d, latest_q_net_profit,
                latest_q_yoy_pct, prev_q_yoy_pct, org_net_buy_5d, calendar_source_ok, fetched_at
            ) values (?,?,1,'900000000','70.0','20.0','50000000.00',1,?)""",
            ("300888", "300888.SZ", db.stamp()),
        )

    with db.db(True) as c, db.market() as m:
        s1 = radar.analyze_catalyst_stage1(
            c, m, "氧化铝涨价供需偏紧", force_local_fallback=True
        )
        assert s1["benefit_chain"] and s1["pressure_chain"]
        benchmarks, core, folded = radar.score_sector_candidates(
            c, m, s1["anchored_sectors"], trade_date=DAY
        )

        ev_id = db.insert(
            c,
            "radar_catalyst_events",
            dict(
                trade_date=DAY,
                published_at=db.stamp(),
                tier="S",
                source_type="COMMODITY",
                source_name="商品涨价链",
                external_id="ac21-alumina",
                original_title="氧化铝持续涨价",
                zh_title=s1["zh_title"],
                original_snippet="氧化铝现货大涨",
                plain_essence=s1["plain_essence"],
                benefit_chain_json=db.dumps(s1["benefit_chain"]),
                pressure_chain_json=db.dumps(s1["pressure_chain"]),
                anchored_sectors_json=db.dumps(s1["anchored_sectors"]),
                crowding_stage="LURKING",
                candidates_json=db.dumps(core),
                benchmark_leaders_json=db.dumps(benchmarks),
                risk_folded_json=db.dumps(folded),
                risk_folded_count=len(folded),
                llm_used=0,
                llm_degraded=1,
            ),
        )

    detail = client.get(f"{API}/radar/events/{ev_id}").json()["data"]
    folded_codes = {x["code"] for x in detail["riskFoldedCandidates"]}
    assert folded_codes == {"600101", "600102"}
    assert all(x["foldReasons"] for x in detail["riskFoldedCandidates"])
    assert [x["code"] for x in detail["coreCandidates"]] == ["600103"]
    c_badges = {b["key"] for b in detail["coreCandidates"][0]["badges"]}
    assert {"LOW_LURK", "QUARTERLY_ACCEL", "INSIDER_BUY", "ORG_NET_BUY"} <= c_badges
    assert len(detail["benchmarkLeaders"]) == 1
    assert detail["benchmarkLeaders"][0]["code"] == "300888"
    assert detail["benchmarkLeaders"][0]["isBenchmarkLeader"] is True
    assert detail["benchmarkLeaders"][0]["benchmarkNote"] == "行业风向标 · 未开权限"

    # Toggle hideUnallowedBoards=true hides 300888 completely
    detail_hidden = client.get(
        f"{API}/radar/events/{ev_id}?hideUnallowedBoards=true"
    ).json()["data"]
    assert detail_hidden["benchmarkLeaders"] == []

    # Quick-add unallowed board 300888 without confirm -> requiresBoardConfirm=True
    r1 = client.post(
        API + "/radar/watchlist/quick-add", json={"code": "300888"}
    ).json()["data"]
    assert r1["requiresBoardConfirm"] is True and r1["added"] is False

    # Confirm unallowed board -> added=True
    r2 = client.post(
        API + "/radar/watchlist/quick-add",
        json={"code": "300888", "confirmUnallowedBoard": True},
    ).json()["data"]
    assert r2["requiresBoardConfirm"] is False and r2["added"] is True

    # Quick-add allowed stock C (600103) without Kronos, then repeat -> alreadyExists=True
    r3 = client.post(
        API + "/radar/watchlist/quick-add", json={"code": "600103"}
    ).json()["data"]
    assert r3["added"] is True and r3["alreadyExists"] is False and r3["taskId"] is None
    r4 = client.post(
        API + "/radar/watchlist/quick-add", json={"code": "600103"}
    ).json()["data"]
    assert r4["added"] is False and r4["alreadyExists"] is True

    # Quick-add with runKronosNow=True -> async task runs mocked predict.run -> SUCCESS
    mock_points = [
        dict(
            date=f"2026-12-{17 + i:02d}",
            medianClose=11.5 + i * 0.2,
            upperBand=12.5,
            lowerBand=10.5,
        )
        for i in range(8)
    ]
    monkeypatch.setattr(
        predict,
        "run",
        lambda stocks, tier, paths=None: {
            s["code"]: dict(
                status="OK",
                device="mps",
                target=12.90,
                floor=10.20,
                ms=120,
                points=mock_points,
            )
            for s in stocks
        },
    )
    r5 = client.post(
        API + "/radar/watchlist/quick-add",
        json={"code": "600103", "runKronosNow": True},
    ).json()["data"]
    assert r5["taskId"] is not None
    task_data = None
    for _ in range(100):
        task_data = client.get(f"{API}/radar/kronos-tasks/{r5['taskId']}").json()[
            "data"
        ]
        if task_data["status"] in ("SUCCESS", "FAILED"):
            break
        time.sleep(0.02)
    assert task_data["status"] == "SUCCESS"
    assert task_data["result"]["deviceUsed"] == "mps"
    assert task_data["result"]["targetPrice"] == "12.90"
    assert task_data["result"]["rrRatio"] is not None
    assert len(task_data["result"]["points"]) == 8
    with db.db() as c:
        assert db.one(c, "select * from kronos_predictions where code='600103'")


# =============================================================================
# AC-22: Interactive Sandbox, 15s Lock, Fallback & 1/3/5/10d Return Backfill
# =============================================================================


def test_ac22_sandbox_analyze_lock_fallback_and_return_backfill(client, monkeypatch):
    with db.market() as m:
        _seed_stock(
            m,
            code="603019",
            thscode="603019.SH",
            name="中科曙光",
            board="MAIN",
            sector_code="881201.TI",
            sector_name="算力",
            closes=[50.0] * 25,
        )

    # Validation: too short (< 10) and too long (> 3000)
    assert (
        client.post(
            API + "/radar/sandbox/analyze", json={"inputText": "short"}
        ).status_code
        == 400
    )
    assert (
        client.post(
            API + "/radar/sandbox/analyze", json={"inputText": "   short   "}
        ).status_code
        == 400
    )
    assert (
        client.post(
            API + "/radar/sandbox/analyze", json={"inputText": "a" * 3001}
        ).status_code
        == 400
    )

    clock_val = [100.0]
    monkeypatch.setattr(radar, "_sandbox_clock", lambda: clock_val[0])

    # English SEC 8-K AI data center CapEx announcement with forceLocalFallback=True
    sec_text = (
        "Form 8-K: Tech Giant announces $20B AI data center capital expenditure "
        "expansion for next-generation GPU computing clusters."
    )
    res1 = client.post(
        API + "/radar/sandbox/analyze",
        json={"inputText": sec_text, "forceLocalFallback": True},
    )
    assert res1.status_code == 200, res1.text
    rec = res1.json()["data"]
    assert rec["llmDegraded"] is True
    assert rec["anchoredSectors"] == ["算力"]
    assert rec["coreCandidates"][0]["code"] == "603019"
    assert rec["ret1dSector"] is None and rec["ret1dTop3"] is None

    # Immediate duplicate within 15s -> 409 TASK_CONFLICT
    clock_val[0] = 105.0
    res_conflict = client.post(
        API + "/radar/sandbox/analyze", json={"inputText": sec_text}
    )
    assert res_conflict.status_code == 409
    assert res_conflict.json()["code"] == "TASK_CONFLICT"

    # After 16s -> allowed again, and LLM timeout degrades gracefully
    clock_val[0] = 116.0
    with db.db(True) as c:
        config.save(c, dict(llm_base_url="http://dead.local", llm_model_name="qwen"))
    monkeypatch.setattr(
        config, "llm", lambda *a: (_ for _ in ()).throw(TimeoutError("timeout"))
    )
    res2 = client.post(API + "/radar/sandbox/analyze", json={"inputText": sec_text})
    assert res2.status_code == 200 and res2.json()["data"]["llmDegraded"] is True

    # Backfill T+1 and T+3 real returns while keeping T+5 and T+10 strictly NULL
    with db.market() as m:
        future_days = [
            str(r[0])
            for r in m.execute(
                "select trade_date from trading_calendar where is_open and trade_date>? order by trade_date asc limit 4",
                [DAY],
            ).fetchall()
        ]
        # Base close on DAY is 50.0; T+1=52.5 (+5.00%), T+2=53.0, T+3=55.0 (+10.00%)
        for d_str, cl in zip(future_days[:3], [52.5, 53.0, 55.0], strict=False):
            m.execute(
                "insert or replace into daily_bars values (?,?,?,?,?,?,?,?)",
                ["603019.SH", d_str, cl, cl, cl, cl, 100000.0, 300_000_000.0],
            )
            m.execute(
                "insert or replace into index_daily_bars values ('881201.TI','算力','CONCEPT',?,100,105,99,?,1000,1000)",
                [d_str, 100.0 * (cl / 50.0)],
            )
        m.execute(
            "insert or replace into index_daily_bars values ('881201.TI','算力','CONCEPT',?,100,100,100,100.0,1000,1000)",
            [DAY],
        )

    updated = radar.backfill_sandbox_returns(as_of_date=future_days[2])
    assert updated >= 1
    detail = client.get(f"{API}/radar/sandbox/history/{rec['id']}").json()["data"]
    assert detail["ret1dSector"] == "5.00" and detail["ret1dTop3"] == "5.00"
    assert detail["ret3dSector"] == "10.00" and detail["ret3dTop3"] == "10.00"
    assert detail["ret5dSector"] is None and detail["ret5dTop3"] is None
    assert detail["ret10dSector"] is None and detail["ret10dTop3"] is None

    # History pagination & deletion
    hist = client.get(API + "/radar/sandbox/history").json()["data"]
    assert hist["total"] == 2
    assert client.delete(f"{API}/radar/sandbox/history/{rec['id']}").status_code == 200
    assert client.get(API + "/radar/sandbox/history").json()["data"]["total"] == 1


# =============================================================================
# AC-23: Restrained Intraday Push, S-Tier Daily Limit & Holding Exemption
# =============================================================================


def test_ac23_intraday_restrained_push_daily_limit_and_brief_fusion(
    client, monkeypatch
):
    sent_msgs = []
    with db.db(True) as c:
        db.update(
            c,
            "system_settings",
            dict(
                dingtalk_webhook_url="https://oapi.dingtalk.com/robot/send?access_token=mock"
            ),
        )
    monkeypatch.setattr(
        config, "ding", lambda s, title, text: sent_msgs.append((title, text)) or True
    )

    # Create 5 distinct non-overheated S-tier events + 1 overheated S-tier event
    s_events = []
    with db.db(True) as c:
        for idx, (sec, stage) in enumerate(
            [
                ("工业金属", "LURKING"),
                ("半导体", "MAIN_DIVERGENCE"),
                ("存储芯片", "LURKING"),
                ("油气开采", "LURKING"),
                ("航运港口", "MAIN_DIVERGENCE"),
                ("算力过热", "OVERHEATED"),
            ],
            1,
        ):
            ev_id = db.insert(
                c,
                "radar_catalyst_events",
                dict(
                    trade_date=DAY,
                    published_at=db.stamp(),
                    tier="S",
                    source_type="SEC_8K",
                    source_name="SEC EDGAR",
                    external_id=f"s-ev-{idx}",
                    original_title=f"Event {idx}",
                    zh_title=f"重磅催化{idx}-{sec}",
                    anchored_sectors_json=db.dumps([sec]),
                    crowding_stage=stage,
                ),
            )
            s_events.append(
                dict(
                    id=ev_id,
                    tier="S",
                    crowding_stage=stage,
                    anchored_sectors=[sec],
                    zh_title=f"重磅催化{idx}-{sec}",
                    plain_essence=f"{sec}产业链迎来重大利好",
                )
            )

    holding_alerts = [
        dict(
            code="600219",
            name="南山铝业",
            subtype="UNLOCK",
            level="RED",
            advice="18天后解禁8.2%",
        ),
        # Same stock + same subtype duplicate -> MUST be suppressed
        dict(
            code="600219",
            name="南山铝业",
            subtype="UNLOCK",
            level="RED",
            advice="重复解禁提醒",
        ),
    ]
    res = radar.dispatch_intraday_radar_alerts(holding_alerts, s_events, trade_date=DAY)
    assert res["sentHolding"] == 1
    assert res["suppressedHolding"] == 1
    assert res["sentSTier"] == 3
    assert res["skippedDailyLimit"] == 2
    assert len(sent_msgs) == 4  # 1 holding + 3 S-tier

    # Verify 4th & 5th S-tier events marked SKIPPED_DAILY_LIMIT
    with db.db() as c:
        p4 = db.one(
            c,
            "select push_status from radar_catalyst_events where external_id='s-ev-4'",
        )["push_status"]
        p5 = db.one(
            c,
            "select push_status from radar_catalyst_events where external_id='s-ev-5'",
        )["push_status"]
        p6 = db.one(
            c,
            "select push_status from radar_catalyst_events where external_id='s-ev-6'",
        )["push_status"]
    assert (
        p4 == "SKIPPED_DAILY_LIMIT"
        and p5 == "SKIPPED_DAILY_LIMIT"
        and p6 == "NOT_PUSHED"
    )

    # Another holding alert AFTER S-tier daily limit reached -> MUST STILL BE DELIVERED!
    res2 = radar.dispatch_intraday_radar_alerts(
        [
            dict(
                code="600519",
                name="贵州茅台",
                subtype="COMMODITY",
                level="ORANGE",
                advice="上游异动",
            )
        ],
        [],
        trade_date=DAY,
    )
    assert res2["sentHolding"] == 1
    assert len(sent_msgs) == 5

    # Verify GET /api/v1/alerts?queueTypes=RADAR & export filter accurately
    alerts_page = client.get(API + "/alerts?queueTypes=RADAR").json()["data"]
    assert alerts_page["total"] >= 5
    assert all(x["queueType"] == "RADAR" for x in alerts_page["items"])
    exp = client.get(API + "/alerts/export?queueTypes=RADAR")
    assert exp.status_code == 200 and exp.content.startswith(b"PK")

    # Verify 09:10 & 16:30 briefs work both without and with V2.0 snapshots
    sentinel.brief("premarket", "今日盘前作战速览")
    sentinel.brief("plan", "明日作战清单")
    # Now add V2.0 macro & crowding snapshot and re-check appendix
    with db.db(True) as c:
        snap = radar.compute_macro_snapshot(
            {
                "CNH=X": dict(latest_price=7.18, change_1d_pct=-0.5),
                "^TNX": dict(latest_price=4.1, change_bp=-6.0),
            },
            ["^SOX"],
            trade_date=DAY,
        )
        radar.save_macro_snapshot(c, snap)
        appendix = radar.brief_radar_appendix(c, "premarket")
        assert "全球隔夜风向" in appendix and "外围顺风" in appendix


# =============================================================================
# AC-24: Outage Degradation, THS Path Guard, SEC Limiter, Lossless Migration, A.3 & 70 Ops
# =============================================================================


def test_ac24_ths_guard_and_retry_abort(monkeypatch):
    # All 4 forbidden client-only THS paths MUST be blocked
    for bad in (
        "news/events/search",
        "/api/news/events/search",
        "capital-flow/northbound",
        "capital-flow/stock",
        "a-share-index/baseinfo/new-concepts",
        "futures/fundamentals/indicators-historical",
        "unknown/unlisted/endpoint",
    ):
        with pytest.raises(radar_sources.ThsForbiddenPathError):
            radar_sources.assert_public_ths_path(bad)

    # Whitelisted paths pass
    assert (
        radar_sources.assert_public_ths_path("futures/prices/daily")
        == "futures/prices/daily"
    )
    assert (
        radar_sources.assert_public_ths_path(
            "/api/a-share/special-data/dragon-tiger-stock-institution"
        )
        == "a-share/special-data/dragon-tiger-stock-institution"
    )

    monkeypatch.setattr(config, "secret", lambda k: "fake-ths-key")

    # 4001 / 5001 exponential backoff up to 3 retries
    sleeps = []

    class DummyResp:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload

        def raise_for_status(self):
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("err", request=None, response=self)

        def json(self):
            return self._payload

    attempts = [0]

    def flaky_get(url, **kw):
        attempts[0] += 1
        if attempts[0] <= 2:
            return DummyResp(200, {"code": 4001, "message": "rate limit"})
        return DummyResp(200, {"code": 0, "data": {"items": [{"ok": 1}]}})

    data = radar_sources.ths_public_get(
        "news/flash/list",
        sleep_fn=lambda d: sleeps.append(d),
        http_get=flaky_get,
    )
    assert data == {"items": [{"ok": 1}]}
    assert sleeps == [0.5, 1.5]

    # 2004 quota exhausted MUST abort immediately with 0 retries
    sleeps_2004 = []
    calls_2004 = [0]

    def quota_get(url, **kw):
        calls_2004[0] += 1
        return DummyResp(200, {"code": 2004, "message": "quota exceeded"})

    with pytest.raises(radar_sources.ThsQuotaError):
        radar_sources.ths_public_get(
            "news/flash/list",
            sleep_fn=lambda d: sleeps_2004.append(d),
            http_get=quota_get,
        )
    assert calls_2004[0] == 1 and sleeps_2004 == []


def test_ac24_sec_compliance_token_bucket_and_backoff():
    # Empty or no-email UA silently pauses without raising
    assert radar_sources.fetch_sec_8k(True, "") == []
    assert radar_sources.fetch_sec_8k(True, "GuanLanRadar/2.0") == []
    with db.db() as c:
        h = db.one(c, "select * from radar_source_health where source_key='SEC_EDGAR'")
    assert h["status"] == "PAUSED"

    # Strict <= 5 req/s TokenBucketLimiter verification
    fake_now = [0.0]
    waits = []

    def fake_sleep(sec):
        waits.append(sec)
        fake_now[0] += sec

    limiter = radar_sources.TokenBucketLimiter(
        rate_per_sec=5.0, clock_fn=lambda: fake_now[0], sleep_fn=fake_sleep
    )
    for _ in range(6):
        limiter.acquire()
    # 6 requests at max 5 req/s => at least 5 * 0.2s = 1.0s elapsed
    assert fake_now[0] >= 1.0 - 1e-6
    assert all(w >= 0.2 - 1e-6 for w in waits)

    # 429/503 backoff (10, 30, 60) and clean abort (no infinite loop)
    class Resp:
        def __init__(self, status_code, text=""):
            self.status_code = status_code
            self.text = text

    seen_headers = []
    backoff_sleeps = []

    def get_429(url, headers=None, **kw):
        seen_headers.append(headers)
        return Resp(429)

    out = radar_sources.fetch_sec_8k(
        True,
        "GuanLanRadar/2.0 (owner@example.com)",
        http_get=get_429,
        sleep_fn=lambda s: backoff_sleeps.append(s),
        limiter=radar_sources.TokenBucketLimiter(
            5.0, clock_fn=lambda: 0.0, sleep_fn=lambda _: None
        ),
    )
    assert out == []
    assert backoff_sleeps == [10.0, 30.0, 60.0]
    assert all(
        h["User-Agent"] == "GuanLanRadar/2.0 (owner@example.com)" for h in seen_headers
    )

    # 403 immediately aborts with User-Agent hint
    calls_403 = [0]

    def get_403(url, headers=None, **kw):
        calls_403[0] += 1
        return Resp(403)

    assert (
        radar_sources.fetch_sec_8k(
            True,
            "GuanLanRadar/2.0 (owner@example.com)",
            http_get=get_403,
            limiter=radar_sources.TokenBucketLimiter(
                5.0, clock_fn=lambda: 0.0, sleep_fn=lambda _: None
            ),
        )
        == []
    )
    assert calls_403[0] == 1
    with db.db() as c:
        h403 = db.one(
            c, "select * from radar_source_health where source_key='SEC_EDGAR'"
        )
    assert h403["status"] == "DEGRADED" and "User-Agent" in h403["message"]


def test_ac24_total_outage_degradation(client, monkeypatch):
    # Break Yahoo, SEC, RSS, THS, AKShare, LLM simultaneously
    monkeypatch.setattr(
        radar_sources,
        "fetch_yahoo_bundle",
        lambda syms, **kw: (
            radar_sources.record_source_health(
                "YAHOO", "DEGRADED", "Yahoo 全断", ok=False
            )
            or {}
        ),
    )
    monkeypatch.setattr(radar_sources, "fetch_sec_8k", lambda *a, **kw: [])
    monkeypatch.setattr(
        radar_sources,
        "fetch_rss_sources",
        lambda *a, **kw: (
            radar_sources.record_source_health("RSS", "DEGRADED", "RSS 全断", ok=False)
            or []
        ),
    )
    monkeypatch.setattr(
        radar_sources,
        "fetch_ths_futures",
        lambda *a, **kw: (_ for _ in ()).throw(TimeoutError("ths down")),
    )
    monkeypatch.setattr(
        radar_sources,
        "fetch_ths_news",
        lambda *a, **kw: (_ for _ in ()).throw(TimeoutError("ths down")),
    )
    monkeypatch.setattr(
        radar_sources, "fetch_akshare_calendars", lambda *a, **kw: (False, 0)
    )

    run = radar.begin_radar_run("FULL")
    finished = radar.execute_radar_run(run["id"], mode="FULL", use_external=True)
    assert finished["status"] == "PARTIAL"

    # All core V2.0 & V1.0 endpoints still return 200 OK cleanly (never 500)
    assert client.get(API + "/radar/overview").status_code == 200
    assert client.get(API + "/dashboard").status_code == 200
    assert client.get(API + "/portfolio/overview").status_code == 200

    # V2.0 scheduler fault isolation: crashing radar inside schedule_radar never breaks V1.0
    monkeypatch.setattr(
        radar,
        "radar_settings_row",
        lambda *a: (_ for _ in ()).throw(RuntimeError("v2 boom")),
    )
    sentinel.schedule_radar(day=DAY, t="08:45", jobs={})  # must not raise


def test_ac24_lossless_sqlite_alert_logs_migration(tmp_path, monkeypatch):
    # Build a legacy V1.0 SQLite DB where alert_logs CHECK constraint DOES NOT include 'RADAR'
    mig_dir = tmp_path / "legacy_v1"
    mig_dir.mkdir()
    monkeypatch.setenv("MY_STOCK_DATA_DIR", str(mig_dir))
    legacy_db = mig_dir / "app.sqlite"
    con = sqlite3.connect(legacy_db)
    con.executescript(
        """
        CREATE TABLE alert_logs (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            trade_date          TEXT    NOT NULL,
            triggered_at        TEXT    NOT NULL,
            level               TEXT    NOT NULL CHECK (level IN ('RED', 'ORANGE', 'GREEN', 'BLUE')),
            queue_type          TEXT    NOT NULL CHECK (queue_type IN ('PORTFOLIO', 'WATCHLIST', 'MARKET', 'BRIEF', 'SYSTEM')),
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
        );
        INSERT INTO alert_logs (
            id, trade_date, triggered_at, level, queue_type, code, name, signal_type,
            dedup_key, title, plain_advice, markdown_payload, push_status
        ) VALUES
            (42, '2026-12-10', '2026-12-10T10:00:00+08:00', 'RED', 'PORTFOLIO', '600219', '南山铝业',
             'STOP_LOSS', '2026-12-10:600219:STOP_LOSS', '旧告警1', '旧建议1', 'md1', 'DELIVERED'),
            (99, '2026-12-11', '2026-12-11T14:00:00+08:00', 'GREEN', 'WATCHLIST', '600519', '贵州茅台',
             'LOW_BUY', '2026-12-11:600519:LOW_BUY', '旧告警2', '旧建议2', 'md2', 'SUPPRESSED');
        """
    )
    con.commit()
    con.close()

    # Run db.init() twice (must be lossless AND idempotent)
    db.init()
    db.init()

    with db.db(True) as c:
        ddl = db.one(
            c, "SELECT sql FROM sqlite_master WHERE type='table' AND name='alert_logs'"
        )["sql"]
        assert "'RADAR'" in ddl
        old_rows = db.rows(
            c,
            "SELECT id, queue_type, code, title, push_status FROM alert_logs ORDER BY id",
        )
        assert old_rows == [
            dict(
                id=42,
                queue_type="PORTFOLIO",
                code="600219",
                title="旧告警1",
                push_status="DELIVERED",
            ),
            dict(
                id=99,
                queue_type="WATCHLIST",
                code="600519",
                title="旧告警2",
                push_status="SUPPRESSED",
            ),
        ]
        # Verify inserting a new 'RADAR' row now succeeds cleanly
        new_id = db.insert(
            c,
            "alert_logs",
            dict(
                trade_date=DAY,
                triggered_at=db.stamp(),
                level="ORANGE",
                queue_type="RADAR",
                code="600219",
                name="南山铝业",
                signal_type="RADAR_S_TIER",
                dedup_key=f"{DAY}:600219:RADAR_S_TIER",
                title="新雷达告警",
                plain_advice="测试",
                markdown_payload="md",
                push_status="DELIVERED",
            ),
        )
        assert new_id > 99


def test_ac24_a3_form_validations_rss_isolation_and_xlsx_exports(client):
    # A.3 Settings form validations
    bad_payloads = [
        {"secEnabled": True, "secUserAgent": ""},
        {"secEnabled": True, "secUserAgent": "NoEmailApp/2.0"},
        {"secEnabled": False, "sTierDailyLimit": 0},
        {"secEnabled": False, "sTierDailyLimit": 11},
        {"secEnabled": False, "crowdingOverheatPct": 69},
        {"secEnabled": False, "crowdingOverheatPct": 96},
        {"secEnabled": False, "unlockRatioThresholdPct": "0.5"},
        {"secEnabled": False, "unlockRatioThresholdPct": "20.1"},
        {"secEnabled": False, "unlockRatioThresholdPct": "5.25"},  # > 1 decimal
        {"secEnabled": False, "highPos10dPct": 9},
        {"secEnabled": False, "highPos10dPct": 41},
        {"secEnabled": False, "highPos10dPct": 35, "highPos20dPct": 35},  # 10d >= 20d
    ]
    for payload in bad_payloads:
        res = client.put(API + "/radar/settings", json=payload)
        assert res.status_code == 400, (payload, res.text)

    # Valid update succeeds
    ok_res = client.put(
        API + "/radar/settings",
        json={
            "secEnabled": True,
            "secUserAgent": "GuanLanRadar/2.0 (owner@example.com)",
            "sTierDailyLimit": 4,
            "crowdingOverheatPct": 88,
            "unlockRatioThresholdPct": "6.5",
            "highPos10dPct": 18,
            "highPos20dPct": 32,
        },
    )
    assert ok_res.status_code == 200, ok_res.text
    assert ok_res.json()["data"]["sTierDailyLimit"] == 4

    # Reset defaults restores thresholds
    rst = client.post(API + "/radar/settings/reset-defaults").json()["data"]
    assert rst["sTierDailyLimit"] == 3 and rst["crowdingOverheatPct"] == 85

    # RSS CRUD + invalid URL + duplicate 409 + single-source failure isolation
    assert (
        client.post(
            API + "/radar/rss", json={"name": "坏地址", "url": "ftp://bad.example/feed"}
        ).status_code
        == 400
    )
    r_add = client.post(
        API + "/radar/rss",
        json={"name": "测试科技源", "url": "https://example.invalid/feed.xml"},
    )
    assert r_add.status_code == 201
    rss_id = r_add.json()["data"]["id"]
    assert (
        client.post(
            API + "/radar/rss",
            json={"name": "重复源", "url": "https://EXAMPLE.INVALID/feed.xml/"},
        ).status_code
        == 409
    )

    # Disable preset sources, add 1 healthy + 1 broken RSS, run fetch_rss_sources 3 times
    with db.db(True) as c:
        c.execute("update radar_rss_sources set enabled=0 where is_preset=1")
    r_bad = client.post(
        API + "/radar/rss",
        json={"name": "坏源", "url": "https://broken.invalid/rss.xml"},
    ).json()["data"]

    good_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Good</title>
      <item><title>NVIDIA launches new AI GPU</title><link>https://example.invalid/1</link><description>AI CapEx</description></item>
    </channel></rss>"""

    class FakeResp:
        def __init__(self, text):
            self.text = text

        def raise_for_status(self):
            pass

    def mock_rss_get(url, **kw):
        if "broken.invalid" in url:
            raise httpx.ConnectError("down")
        return FakeResp(good_rss)

    for _ in range(3):
        items = radar_sources.fetch_rss_sources(True, http_get=mock_rss_get)
        assert len(items) == 1 and "NVIDIA" in items[0]["original_title"]

    with db.db() as c:
        bad_row = db.one(c, "select * from radar_rss_sources where id=?", r_bad["id"])
        good_row = db.one(c, "select * from radar_rss_sources where id=?", rss_id)
    assert bad_row["consecutive_failures"] == 3 and bad_row["last_error_msg"]
    assert good_row["consecutive_failures"] == 0 and good_row["last_ok_at"]

    # Seed 1 row in commodities / events / sandbox and verify all 3 .xlsx exports parse via openpyxl
    with db.db(True) as c:
        radar.save_commodity_signals(
            c,
            [
                radar.evaluate_commodity_signal(
                    dict(
                        trade_date=DAY,
                        symbol="AL0",
                        name="沪铝主连",
                        latest_price="21000.00",
                        change_1d_pct="3.0",
                    ),
                    radar.radar_settings_row(c),
                    set(),
                    set(),
                )
            ],
        )
        db.insert(
            c,
            "radar_catalyst_events",
            dict(
                trade_date=DAY,
                published_at=db.stamp(),
                tier="S",
                source_type="GLOBAL_RSS",
                source_name="CNBC",
                external_id="xlsx-ev-1",
                original_title="Alumina rally",
                zh_title="氧化铝大涨",
                anchored_sectors_json='["工业金属"]',
                crowding_stage="LURKING",
            ),
        )
        db.insert(
            c,
            "radar_sandbox_runs",
            dict(
                created_trade_date=DAY,
                input_text="氧化铝涨价利好哪些主板核心标的？",
                zh_title="氧化铝涨价推演",
                plain_essence="上游受益",
                anchored_sectors_json='["工业金属"]',
                crowding_stage="LURKING",
                top3_codes_json='["600219 南山铝业"]',
                created_at=db.stamp(),
            ),
        )

    for path, expected_sheet in (
        ("/radar/commodities/export", "商品涨价与去库雷达"),
        ("/radar/events/export", "产业催化事件流"),
        ("/radar/sandbox/history/export", "投研推演沙盘复盘台账"),
    ):
        resp = client.get(API + path)
        assert resp.status_code == 200
        assert "spreadsheetml.sheet" in resp.headers["content-type"]
        assert "filename*=UTF-8''" in resp.headers["content-disposition"]
        wb = openpyxl.load_workbook(io.BytesIO(resp.content))
        assert wb.sheetnames == [expected_sheet]
        ws = wb.active
        rows_xlsx = list(ws.iter_rows(values_only=True))
        assert len(rows_xlsx) >= 2  # Header + >=1 data row


def test_openapi_v2_all_70_routes_and_25_radar_schema_validation(client, monkeypatch):
    # 1. Verify ALL 62 paths / 70 operations in openapi.yaml are registered on FastAPI app.routes
    registered = {
        (r.path, next(iter(r.methods - {"HEAD", "OPTIONS"})).lower(), r.operation_id)
        for r in main.app.routes
        if r.path.startswith(API)
    }
    expected = {
        (API + path, method.lower(), op["operationId"])
        for path, ops in main.contract["paths"].items()
        for method, op in ops.items()
    }
    assert len(main.contract["paths"]) == 66
    assert len(expected) == 75
    assert expected == registered

    # 2. Schema-validate EVERY ONE of the 25 new V2.0 Radar operations against openapi.yaml
    def nullable(obj):
        if isinstance(obj, dict):
            obj = {k: nullable(v) for k, v in obj.items()}
            return {"anyOf": [obj, {"type": "null"}]} if obj.get("nullable") else obj
        if isinstance(obj, list):
            return [nullable(v) for v in obj]
        return obj

    parts = nullable(main.contract["components"])

    def call_and_validate(op_id, body=None, query=None, **path_vars):
        path, method, d = next(
            (p, m, o)
            for p, v in main.contract["paths"].items()
            for m, o in v.items()
            if o["operationId"] == op_id
        )
        res = client.request(
            method,
            API + path.format(**path_vars),
            params=query,
            json=body,
        )
        expected_status = int(next(iter(d["responses"])))
        assert res.status_code == expected_status, (op_id, res.status_code, res.text)
        content = d["responses"][str(expected_status)]["content"]
        if "application/json" not in content:
            assert res.content.startswith(b"PK")
            return None
        schema = content["application/json"]["schema"]
        Draft202012Validator(schema | dict(components=parts)).validate(res.json())
        return res.json()["data"]

    with db.market() as m:
        _seed_stock(m, "600219", "600219.SH", "南山铝业", "MAIN", closes=[4.0] * 25)
    with db.db(True) as c:
        ev_id = db.insert(
            c,
            "radar_catalyst_events",
            dict(
                trade_date=DAY,
                published_at=db.stamp(),
                tier="A",
                source_type="THS_FLASH",
                source_name="同花顺快讯",
                external_id="schema-ev-1",
                original_title="铝业供需改善",
                zh_title="铝业供需改善",
                anchored_sectors_json='["工业金属"]',
                crowding_stage="LURKING",
            ),
        )

    monkeypatch.setattr(
        radar_sources,
        "fetch_yahoo_symbol",
        lambda sym, **kw: dict(
            latest_price=5000.0, change_1d_pct=1.0, updated_at=db.stamp()
        ),
    )
    monkeypatch.setattr(predict, "run", lambda stocks, tier, paths=None: {})

    call_and_validate("getRadarOverview")
    run = call_and_validate(
        "triggerRadarRun", body={"mode": "PREMARKET", "useExternal": False}
    )
    for _ in range(50):
        latest = call_and_validate("getLatestRadarRun")
        if latest and latest["id"] == run["id"] and latest["status"] != "RUNNING":
            break
        time.sleep(0.02)
    call_and_validate("listRadarCommodities")
    call_and_validate("exportRadarCommodities")
    call_and_validate("listRadarSectorCrowding", query={"windowDays": 120})
    call_and_validate("listRadarEvents")
    call_and_validate("exportRadarEvents")
    call_and_validate("getRadarEventDetail", eventId=ev_id)
    call_and_validate(
        "toggleRadarEventBookmark", body={"bookmarked": True}, eventId=ev_id
    )
    sb = call_and_validate(
        "analyzeRadarSandbox",
        body={
            "inputText": "氧化铝价格大幅上涨带动上游工业金属板块盈利改善",
            "forceLocalFallback": True,
        },
    )
    call_and_validate("listRadarSandboxHistory")
    call_and_validate("exportRadarSandboxHistory")
    call_and_validate("getRadarSandboxDetail", runId=sb["id"])
    call_and_validate("deleteRadarSandboxRun", runId=sb["id"])
    qa = call_and_validate(
        "quickAddWatchlistFromRadar",
        body={"code": "600219", "runKronosNow": True},
    )
    for _ in range(50):
        tk = call_and_validate("getRadarKronosTask", taskId=qa["taskId"])
        if tk["status"] in ("SUCCESS", "FAILED"):
            break
        time.sleep(0.02)
    call_and_validate("getStockRadarCheckup", code="600219")
    call_and_validate("getRadarSettings")
    call_and_validate(
        "updateRadarSettings", body={"secEnabled": False, "sTierDailyLimit": 3}
    )
    call_and_validate("resetRadarSettings")
    call_and_validate("testRadarSource", body={"source": "YAHOO"})
    rss = call_and_validate(
        "createRadarRssSource",
        body={"name": "契约测试源", "url": "https://schema-test.invalid/rss.xml"},
    )
    call_and_validate("updateRadarRssSource", body={"enabled": False}, rssId=rss["id"])
    call_and_validate("deleteRadarRssSource", rssId=rss["id"])

    # Zero torch in main process
    assert "torch" not in sys.modules


# =============================================================================
# Self-Heal R1 Regression Tests (Fixes 1–6)
# =============================================================================


def test_r1_sentinel_no_partial_loop_and_failed_cooldown_and_cap(monkeypatch):
    monkeypatch.setenv("MY_STOCK_RADAR_SCHEDULER", "1")
    calls: list[str] = []

    def fake_batch(mode="FULL", use_external=True, *, _lock_acquired=False):
        calls.append(mode)
        if mode == "PREMARKET":
            return dict(status="PARTIAL")
        return dict(status="FAILED")

    monkeypatch.setattr(radar, "run_radar_batch", fake_batch)
    monkeypatch.setattr(sentinel, "actions", lambda: None)

    # 1. Premarket returns PARTIAL -> logged as WARN -> 5 more ticks MUST NEVER re-run premarket
    for minute in (45, 46, 47, 50, 55, 59):
        dt = db.datetime(2026, 12, 16, 8, minute, tzinfo=db.TZ)
        sentinel.tick(now=dt)
        assert sentinel.wait_radar_jobs(timeout=5.0)
    assert calls == ["PREMARKET"]
    with db.db() as c:
        pre_logs = db.rows(
            c,
            "select status from system_job_logs where job_name='job_radar_premarket' and trade_date=? order by id",
            DAY,
        )
    assert [r["status"] for r in pre_logs] == ["WARN"]

    # 2. Postmarket returns FAILED -> 30-min cooldown + daily max 2 attempts
    monkeypatch.setattr(sentinel, "settle_paper_close", lambda *a, **kw: None)
    calls.clear()
    # 15:45 -> attempt 1 (FAILED)
    sentinel.tick(now=db.datetime(2026, 12, 16, 15, 45, tzinfo=db.TZ))
    assert sentinel.wait_radar_jobs(timeout=5.0)
    assert calls == ["POSTMARKET"]

    # 16:00 (+15m) & 16:14 (+29m) -> inside 30-min cooldown, MUST NOT retry
    for h, m in ((16, 0), (16, 14)):
        sentinel.tick(now=db.datetime(2026, 12, 16, h, m, tzinfo=db.TZ))
        assert sentinel.wait_radar_jobs(timeout=5.0)
    assert len(calls) == 1

    # 16:15 (+30m) -> attempt 2 (FAILED)
    sentinel.tick(now=db.datetime(2026, 12, 16, 16, 15, tzinfo=db.TZ))
    assert sentinel.wait_radar_jobs(timeout=5.0)
    assert len(calls) == 2

    # 16:50 (+35m) & 17:30 (+75m) -> daily cap (2) reached, MUST NOT retry again
    for h, m in ((16, 50), (17, 30)):
        sentinel.tick(now=db.datetime(2026, 12, 16, h, m, tzinfo=db.TZ))
        assert sentinel.wait_radar_jobs(timeout=5.0)
    assert len(calls) == 2


def test_r1_sentinel_async_nonblocking_and_intraday_interval(monkeypatch):
    import threading

    monkeypatch.setenv("MY_STOCK_RADAR_SCHEDULER", "1")
    monkeypatch.setattr(sentinel, "actions", lambda: None)
    started = threading.Event()
    release = threading.Event()
    calls: list[str] = []

    def slow_batch(mode="FULL", use_external=True, *, _lock_acquired=False):
        calls.append(mode)
        started.set()
        release.wait(timeout=5.0)
        return dict(status="SUCCESS")

    monkeypatch.setattr(radar, "run_radar_batch", slow_batch)

    # First tick dispatches premarket asynchronously in < 50ms
    t0 = time.monotonic()
    sentinel.tick(now=db.datetime(2026, 12, 16, 8, 45, tzinfo=db.TZ))
    elapsed_1 = time.monotonic() - t0
    assert elapsed_1 < 0.05
    assert started.wait(timeout=2.0)
    assert radar.is_run_locked()

    # Second tick while batch is running must skip immediately (< 50ms) and NOT spawn a second run
    t1 = time.monotonic()
    sentinel.tick(now=db.datetime(2026, 12, 16, 8, 46, tzinfo=db.TZ))
    elapsed_2 = time.monotonic() - t1
    assert elapsed_2 < 0.05
    assert calls == ["PREMARKET"]

    release.set()
    assert sentinel.wait_radar_jobs(timeout=5.0)
    assert not radar.is_run_locked()

    # Intraday interval enforcement (default 15 minutes during TRADING session only)
    intraday_calls: list[str] = []

    def fast_batch(mode="FULL", use_external=True, *, _lock_acquired=False):
        intraday_calls.append(mode)
        return dict(status="SUCCESS")

    monkeypatch.setattr(radar, "run_radar_batch", fast_batch)

    for h, m in (
        (10, 0),  # runs #1
        (10, 5),  # skipped (<15m)
        (10, 14),  # skipped (<15m)
        (10, 15),  # runs #2
        (10, 20),  # skipped (<15m)
        (12, 0),  # closed lunch break -> skipped
        (13, 0),  # runs #3
    ):
        sentinel.tick(now=db.datetime(2026, 12, 16, h, m, tzinfo=db.TZ))
        assert sentinel.wait_radar_jobs(timeout=5.0)
    assert intraday_calls == ["INTRADAY", "INTRADAY", "INTRADAY"]


def test_r1_single_flight_lock_409_exception_release_and_lifespan_recovery(
    client, monkeypatch
):
    from fastapi.testclient import TestClient

    # 1. Holding _RUN_LOCK -> POST /api/v1/radar/runs/trigger returns 409 TASK_CONFLICT with 0 zombie rows
    assert radar.try_acquire_run_lock()
    try:
        resp = client.post(
            API + "/radar/runs/trigger", json={"mode": "FULL", "useExternal": False}
        )
        assert resp.status_code == 409
        assert resp.json()["code"] == "TASK_CONFLICT"
        with db.db() as c:
            assert db.rows(c, "select * from radar_runs") == []
    finally:
        radar.release_run_lock()
    assert not radar.is_run_locked()

    # 2. Exception inside run_radar_batch marks radar_runs FAILED with finished_at and releases _RUN_LOCK
    monkeypatch.setattr(
        radar,
        "_get_user_exposure",
        lambda c: (_ for _ in ()).throw(RuntimeError("internal crash")),
    )
    failed = radar.run_radar_batch(mode="FULL", use_external=False)
    assert failed["status"] == "FAILED"
    assert failed["finishedAt"] is not None
    assert "RuntimeError" in (failed["errorMessage"] or "")
    assert not radar.is_run_locked()
    # Lock can be acquired cleanly again
    assert radar.try_acquire_run_lock()
    radar.release_run_lock()

    # 3. Lifespan startup cleanup recovers zombie radar_runs & radar_kronos_tasks
    with db.db(True) as c:
        zombie_run_id = db.insert(
            c,
            "radar_runs",
            dict(mode="FULL", status="RUNNING", started_at=db.stamp()),
        )
        db.insert(
            c,
            "radar_kronos_tasks",
            dict(
                task_id="zombie-pending",
                code="600519",
                status="PENDING",
                created_at=db.stamp(),
            ),
        )
        db.insert(
            c,
            "radar_kronos_tasks",
            dict(
                task_id="zombie-running",
                code="600519",
                status="RUNNING",
                created_at=db.stamp(),
            ),
        )

    with TestClient(main.app):
        pass

    with db.db() as c:
        z_run = db.one(c, "select * from radar_runs where id=?", zombie_run_id)
        t_pend = db.one(
            c, "select * from radar_kronos_tasks where task_id='zombie-pending'"
        )
        t_run = db.one(
            c, "select * from radar_kronos_tasks where task_id='zombie-running'"
        )
    assert (
        z_run["status"] == "FAILED"
        and z_run["error_message"] == "服务重启"
        and z_run["finished_at"] is not None
    )
    assert (
        t_pend["status"] == "FAILED"
        and t_pend["error_message"] == "服务重启"
        and t_pend["finished_at"] is not None
    )
    assert (
        t_run["status"] == "FAILED"
        and t_run["error_message"] == "服务重启"
        and t_run["finished_at"] is not None
    )


def test_r1_ths_public_news_and_futures_param_contracts(monkeypatch):
    monkeypatch.setattr(config, "secret", lambda k: "fake-ths-key")
    recorded: list[tuple[str, dict]] = []

    class MockResp:
        def __init__(self, payload):
            self.status_code = 200
            self._payload = payload

        def raise_for_status(self):
            pass

        def json(self):
            return self._payload

    def mock_ths_get(url, params=None, **kw):
        path = url.split("/api/", 1)[1]
        recorded.append((path, dict(params or {})))
        if path == "news/flash/list":
            tag = (params or {}).get("tag_id")
            return MockResp(
                {
                    "code": 0,
                    "data": {
                        "items": [
                            {
                                "id": f"fl-{tag}",
                                "seq": "682579071",
                                "title": f"栏目{tag}氧化铝涨价快讯",
                                "summary": "现货偏紧",
                                "encoded_url": "https://news.10jqka.com.cn/20261216/abc.shtml",
                                "create_time_ms": 1796471231000,
                            }
                        ]
                    },
                }
            )
        if path == "news/topic/hot-list":
            return MockResp(
                {
                    "code": 0,
                    "data": {
                        "items": [
                            {
                                "id": "5093",
                                "title": "AI算力需求拉动存储链",
                                "propagation_chain": "显存瓶颈->存储扩容",
                                "url": "https://news.10jqka.com.cn/deep-topic/1",
                                "source_updated_at": "2026-12-16 10:45:09",
                            }
                        ]
                    },
                }
            )
        if path == "news/anomaly/analysis":
            return MockResp(
                {
                    "code": 0,
                    "data": {
                        "items": [
                            {
                                "analysis_id": "22017513",
                                "tag_name": "大涨",
                                "key_word_list": ["AI算力需求预期", "低库存"],
                                "analysis_content": "金属低库存叠加算力需求预期推升行情",
                                "link_url": "https://flow.10jqka.com.cn/app/anomaly_analysis/",
                                "first_publish_time": 1796222223390,
                            }
                        ]
                    },
                }
            )
        if path == "futures/contracts/main-continuous-list":
            return MockResp(
                {
                    "code": 0,
                    "data": {
                        "item": [
                            {
                                "thscode": "AL.L8",
                                "ticker": "AL",
                                "variety_code": "AL",
                                "name": "沪铝主连",
                            }
                        ]
                    },
                }
            )
        if path == "futures/basis/main-continuous-latest":
            return MockResp(
                {
                    "code": 0,
                    "data": {
                        "item": [
                            {
                                "thscode": "AL.L8",
                                "ticker": "AL",
                                "close_basis": 180.0,
                                "average_close_basis": 120.0,
                            }
                        ]
                    },
                }
            )
        if path == "futures/prices/daily":
            return MockResp(
                {
                    "code": 0,
                    "data": {
                        "item": [
                            {
                                "timestamp": 1797292800000,
                                "open_price": 20500,
                                "high_price": 20800,
                                "low_price": 20400,
                                "close_price": 20700,
                                "volume": 100000,
                            },
                            {
                                "timestamp": 1797379200000,
                                "open_price": 20700,
                                "high_price": 21300,
                                "low_price": 20650,
                                "close_price": 21250,
                                "volume": 120000,
                            },
                        ]
                    },
                }
            )
        if path == "futures/warehouse-receipts/historical":
            return MockResp(
                {
                    "code": 0,
                    "data": {
                        "item": [
                            {"date": "2026-12-10", "amount": 200000},
                            {"date": "2026-12-16", "amount": 185000},
                        ]
                    },
                }
            )
        raise AssertionError(f"Unexpected THS path: {path}")

    # Pass topic_limit=25 to verify strict clamping to 1..10
    news_items = radar_sources.fetch_ths_news(
        mode="FULL", topic_limit=25, trade_date=DAY, http_get=mock_ths_get
    )
    flash_calls = [p for path, p in recorded if path == "news/flash/list"]
    assert len(flash_calls) == 4
    assert {p["tag_id"] for p in flash_calls} == {21103, 33775, 21111, 21107}
    assert all(p == {"tag_id": p["tag_id"], "seq": "0"} for p in flash_calls)

    topic_calls = [p for path, p in recorded if path == "news/topic/hot-list"]
    assert topic_calls == [{"limit": 10}]

    anomaly_calls = [p for path, p in recorded if path == "news/anomaly/analysis"]
    assert len(anomaly_calls) == 1
    assert set(anomaly_calls[0].keys()) == {"begin_date", "end_date"}
    assert anomaly_calls[0]["begin_date"] == "2026-12-14"
    assert anomaly_calls[0]["end_date"] == DAY

    src_types = {x["source_type"] for x in news_items}
    assert src_types == {"THS_FLASH", "THS_TOPIC", "THS_ANOMALY"}
    assert any("AI算力需求预期" in x["original_title"] for x in news_items)

    # Verify futures param contracts
    recorded.clear()
    fut_items = radar_sources.fetch_ths_futures(trade_date=DAY, http_get=mock_ths_get)
    assert len(fut_items) == 1
    assert fut_items[0]["symbol"] == "AL0"
    assert fut_items[0]["basis_value"] == "180.00"
    assert float(fut_items[0]["receipt_5d_change_pct"]) < -5.0
    call_map = dict(recorded)
    assert call_map["futures/contracts/main-continuous-list"] == {}
    assert call_map["futures/basis/main-continuous-latest"] == {}
    assert call_map["futures/prices/daily"] == {"thscode": "AL.L8"}
    assert set(call_map["futures/warehouse-receipts/historical"].keys()) == {
        "thscode",
        "start_date",
        "end_date",
    }
    assert call_map["futures/warehouse-receipts/historical"]["thscode"] == "AL.L8"

    # Constituents public paths allowed by guard
    assert (
        radar_sources.assert_public_ths_path("a-share-index/constituents")
        == "a-share-index/constituents"
    )
    assert (
        radar_sources.assert_public_ths_path(
            "a-share-index/constituents/ths-stock-list"
        )
        == "a-share-index/constituents/ths-stock-list"
    )


def test_r1_eastmoney_calendar_hstech_and_rss_hardening(client):
    # 1. Zero-dependency Eastmoney calendar (RPT_LIFT_STAGE + RPT_PUBLIC_BS_APPOIN including code=9201)
    em_calls: list[dict] = []

    class EmResp:
        def __init__(self, payload):
            self.status_code = 200
            self._payload = payload

        def raise_for_status(self):
            pass

        def json(self):
            return self._payload

    def mock_em_get(url, params=None, headers=None, **kw):
        assert "datacenter-web.eastmoney.com" in url
        assert headers and "Mozilla/5.0" in headers.get("User-Agent", "")
        em_calls.append(dict(params or {}))
        rn = (params or {}).get("reportName")
        if rn == "RPT_LIFT_STAGE":
            return EmResp(
                {
                    "success": True,
                    "code": 0,
                    "result": {
                        "data": [
                            {
                                "SECURITY_CODE": "600219",
                                "SECURITY_NAME_ABBR": "南山铝业",
                                "FREE_DATE": "2026-12-30 00:00:00",
                                "FREE_SHARES": 50000,
                                "FREE_RATIO": 0.0823,
                                "TOTAL_RATIO": 0.0512,
                            },
                            {
                                "SECURITY_CODE": "600519",
                                "SECURITY_NAME_ABBR": "贵州茅台",
                                "FREE_DATE": "2027-01-05 00:00:00",
                                "FREE_SHARES": 1000,
                                "FREE_RATIO": 0.015,
                                "TOTAL_RATIO": 0.012,
                            },
                        ]
                    },
                }
            )
        if rn == "RPT_PUBLIC_BS_APPOIN":
            # Eastmoney empty-result envelope code=9201 MUST be treated as normal UP!
            return EmResp(
                {
                    "version": None,
                    "result": None,
                    "success": False,
                    "message": "返回数据为空",
                    "code": 9201,
                }
            )
        raise AssertionError(f"Unexpected reportName: {rn}")

    ok, updated = radar_sources.fetch_akshare_calendars(
        ["600219", "600519"], http_get=mock_em_get
    )
    assert ok is True and updated == 2
    assert "akshare" not in sys.modules
    with db.db() as c:
        health = db.one(
            c, "select * from radar_source_health where source_key='AKSHARE'"
        )
        cal_219, ok_219 = radar_sources.get_cached_calendar(c, "600219")
        cal_519, ok_519 = radar_sources.get_cached_calendar(c, "600519")
    assert health["status"] == "UP"
    assert ok_219 is True and cal_219["unlock_ratio_pct"] == "8.23"
    assert cal_219["unlock_date"] == "2026-12-30"
    assert ok_519 is True and cal_519["unlock_ratio_pct"] == "1.50"

    # Case B: empty RPT_LIFT_STAGE (9201) + upcoming earnings appointment in RPT_PUBLIC_BS_APPOIN
    def mock_em_earnings(url, params=None, headers=None, **kw):
        rn = (params or {}).get("reportName")
        if rn == "RPT_LIFT_STAGE":
            return EmResp(
                {
                    "result": None,
                    "success": False,
                    "message": "返回数据为空",
                    "code": 9201,
                }
            )
        return EmResp(
            {
                "success": True,
                "code": 0,
                "result": {
                    "data": [
                        {
                            "SECURITY_CODE": "600519",
                            "SECURITY_NAME_ABBR": "贵州茅台",
                            "REPORT_DATE": "2026-12-31 00:00:00",
                            "FIRST_APPOINT_DATE": "2026-12-22 00:00:00",
                            "ACTUAL_PUBLISH_DATE": None,
                        }
                    ]
                },
            }
        )

    ok2, _ = radar_sources.fetch_akshare_calendars(
        ["600519"], http_get=mock_em_earnings
    )
    assert ok2 is True
    with db.db() as c:
        cal_519_b, ok_519_b = radar_sources.get_cached_calendar(c, "600519")
    assert ok_519_b is True
    assert cal_519_b["next_earnings_date"] == "2026-12-22"
    assert cal_519_b["earnings_trading_days_left"] == 4

    # 2. Yahoo HSTECH.HK default symbol + legacy ^HSTECH compatibility
    assert "HSTECH.HK" in radar_sources.YAHOO_MACRO_SYMBOLS
    assert "^HSTECH" not in radar_sources.YAHOO_MACRO_SYMBOLS
    snap_new = radar.compute_macro_snapshot(
        {"HSTECH.HK": dict(latest_price=4800.0, change_1d_pct=2.2)},
        ["^SOX"],
        trade_date=DAY,
    )
    assert snap_new["hstech_change_pct"] == "2.20"
    snap_legacy = radar.compute_macro_snapshot(
        {"^HSTECH": dict(latest_price=4500.0, change_1d_pct=1.7)},
        ["^SOX"],
        trade_date=DAY,
    )
    assert snap_legacy["hstech_change_pct"] == "1.70"

    # 3. AMD RSS headers, follow_redirects, UTF-8 BOM + namespaces, and 5MB cap isolation
    with db.db(True) as c:
        c.execute("update radar_rss_sources set enabled=0")
        c.execute(
            "update radar_rss_sources set enabled=1 where url like '%ir.amd.com%'"
        )
        big_id = db.insert(
            c,
            "radar_rss_sources",
            dict(
                name="超大响应测试源",
                url="https://oversized.invalid/feed.xml",
                category="CUSTOM",
                is_preset=0,
                enabled=1,
            ),
        )

    amd_bom_xml = (
        b"\xef\xbb\xbf"
        b'<?xml version="1.0" encoding="UTF-8" ?>'
        b"<!-- Generated on Thu, 17 Dec 2026 06:02:15 -0500 -->"
        b'<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:content="http://purl.org/rss/1.0/modules/content/">'
        b"<channel><title>AMD Press Releases</title>"
        b"<item>"
        b"<title>AMD Unveils Next-Gen Instinct AI Accelerators</title>"
        b"<link>https://ir.amd.com/news-releases/1</link>"
        b"<description>Data center GPU expansion</description>"
        b"<dc:date>2026-12-16T10:00:00Z</dc:date>"
        b"</item></channel></rss>"
    )
    seen_rss_kw: list[dict] = []

    class RssResp:
        def __init__(self, content: bytes):
            self.content = content
            self.headers = {"content-length": str(len(content))}

        def raise_for_status(self):
            pass

    def mock_rss_get(url, **kw):
        seen_rss_kw.append(kw)
        if "oversized.invalid" in url:
            return RssResp(b"x" * (radar_sources.RSS_MAX_BYTES + 128))
        return RssResp(amd_bom_xml)

    rss_items = radar_sources.fetch_rss_sources(True, http_get=mock_rss_get)
    assert len(rss_items) == 1
    assert (
        "AMD Unveils Next-Gen Instinct AI Accelerators"
        in rss_items[0]["original_title"]
    )
    assert all(
        kw.get("follow_redirects") is True
        and "Mozilla/5.0" in (kw.get("headers") or {}).get("User-Agent", "")
        for kw in seen_rss_kw
    )
    with db.db() as c:
        big_row = db.one(c, "select * from radar_rss_sources where id=?", big_id)
    assert big_row["consecutive_failures"] == 1
    assert "5MB" in (big_row["last_error_msg"] or "")


def test_r1_duckdb_82d_crowding_sync_600219_checkup_and_llm_12_cap(monkeypatch):
    # 1. Seed 82 trading days (< 120d!) in DuckDB index_daily_bars + daily_bars
    real_sector_defs = [
        ("881168.TI", "工业金属", "INDUSTRY", 300_000_000.0),
        ("881114.TI", "有色金属", "INDUSTRY", 280_000_000.0),
        ("881121.TI", "半导体", "INDUSTRY", 450_000_000.0),
        ("881169.TI", "贵金属", "INDUSTRY", 220_000_000.0),
        ("881107.TI", "油气开采及服务", "INDUSTRY", 260_000_000.0),
        ("885728.TI", "人工智能", "CONCEPT", 520_000_000.0),
    ]
    with db.market() as m:
        open_82 = [
            str(r[0])
            for r in m.execute(
                "select trade_date from trading_calendar where is_open and trade_date<=? order by trade_date desc limit 82",
                [DAY],
            ).fetchall()
        ][::-1]
        assert len(open_82) == 82

        # Seed 600219 in dim_stocks WITHOUT seeding sector_constituents
        m.execute(
            "insert or replace into dim_stocks values ('600219.SH','600219','南山铝业','NSLY','MAIN','1999-12-23',false,false,now())"
        )
        for idx, d_str in enumerate(open_82):
            m.execute(
                "insert or replace into daily_bars values ('600219.SH',?,4.0,4.1,3.9,4.05,100000,10000000000.0)",
                [d_str],
            )
            for scode, sname, stype, base_turn in real_sector_defs:
                # Ramp up last 5 days for 工业金属 so volume_ratio_5_20 > 1.15
                turn = (
                    base_turn * (1.4 if idx >= 77 else 0.95 + (idx % 10) * 0.02)
                    if sname == "工业金属"
                    else base_turn * (0.9 + (idx / 82.0) * 0.3)
                )
                close = 1000.0 + idx * 1.5
                m.execute(
                    "insert or replace into index_daily_bars values (?,?,?,?,?,?,?,?,?,?)",
                    [
                        scode,
                        sname,
                        stype,
                        d_str,
                        close * 0.99,
                        close * 1.005,
                        close * 0.985,
                        close,
                        1000000.0,
                        turn,
                    ],
                )

        # Verify vectorized crowding sync handles 82d (< 120d) cleanly
        with db.db(True) as c:
            synced_cnt = radar.sync_sector_crowding_from_duckdb(c, m, trade_date=DAY)
            assert synced_cnt == len(real_sector_defs)
            hist_cnt = m.execute(
                "select count(*) from sector_turnover_history"
            ).fetchone()[0]
            assert hist_cnt == len(real_sector_defs) * 82
            overview = radar.get_overview(c)
            top = overview["topCrowdingSectors"]
            assert len(top) == len(real_sector_defs)
            ind_metal = next(x for x in top if x["sectorName"] == "工业金属")
            assert ind_metal["historyDays"] == 82
            assert ind_metal["percentile120d"] is not None
            assert float(ind_metal["turnoverSharePct"]) > 0
            assert ind_metal["volumeRatio5To20"] is not None
            assert ind_metal["crowdingStage"] != "NEW_CONCEPT"

        # 2. Full real local catalog from index_daily_bars + synonym table + zero hallucination
        real_catalog = radar._get_real_local_sectors(m)
        assert set(real_catalog.keys()) >= {s[1] for s in real_sector_defs}
        assert radar.resolve_real_sectors(["氧化铝"], real_catalog) == [
            "工业金属",
            "有色金属",
        ]
        assert radar.resolve_real_sectors(["原油"], real_catalog) == ["油气开采及服务"]
        assert radar.resolve_real_sectors(["量子无限永动机概念"], real_catalog) == []

    # 3. 600219 checkup anchoring (both offline fallback AND on-demand THS constituent sync)
    with db.db(True) as c:
        cfg = radar.radar_settings_row(c)
        radar.save_commodity_signals(
            c,
            [
                radar.evaluate_commodity_signal(
                    dict(
                        trade_date=DAY,
                        symbol=sym,
                        latest_price="21000.00",
                        change_1d_pct="3.2",
                    ),
                    cfg,
                    {"工业金属"},
                    {"南山铝业"},
                )
                for sym in ("ALI=F", "AL0", "AO0")
            ],
        )

    # Offline (no THS API key): 600219 still anchors 工业金属 + crowding + aluminum signals + 5 items
    monkeypatch.setattr(config, "secret", lambda k: "")
    chk_offline = radar.get_stock_checkup("600219")
    assert "工业金属" in chk_offline["sectors"]
    assert chk_offline["sectorCrowding"] is not None
    assert chk_offline["sectorCrowding"]["sectorName"] == "工业金属"
    assert {x["symbol"] for x in chk_offline["upstreamCommodities"]} >= {
        "ALI=F",
        "AL0",
        "AO0",
    }
    assert len(chk_offline["checkupItems"]) == 5

    # On-demand THS a-share-index/constituents/ths-stock-list sync populates sector_constituents
    monkeypatch.setattr(config, "secret", lambda k: "fake-ths-key")
    const_calls: list[tuple[str, dict]] = []

    class ConstResp:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {
                "code": 0,
                "data": {
                    "item": [
                        {"thscode": "600219.SH", "ticker": "600219", "name": "南山铝业"}
                    ]
                },
            }

    def mock_const_get(url, params=None, **kw):
        const_calls.append((url, dict(params or {})))
        return ConstResp()

    chk_online = radar.get_stock_checkup("600219", http_get=mock_const_get)
    assert "工业金属" in chk_online["sectors"]
    assert any(
        "a-share-index/constituents/ths-stock-list" in u
        and p.get("thscode") == "881168.TI"
        for u, p in const_calls
    )
    with db.market() as m:
        sc = db.rows(m, "select * from sector_constituents where thscode='600219.SH'")
    assert any(r["sector_name"] == "工业金属" for r in sc)

    # 4. LLM call cap <= 12 per batch (with holding-related events prioritized first)
    monkeypatch.setattr(config, "secret", lambda k: "")
    with db.db(True) as c:
        config.save(c, dict(llm_base_url="http://mock.llm", llm_model_name="qwen"))
        db.insert(
            c,
            "watchlist_items",
            dict(
                code="600219",
                thscode="600219.SH",
                name="南山铝业",
                board="MAIN",
            ),
        )

    llm_prompts: list[str] = []

    def fake_llm(s, prompt):
        llm_prompts.append(prompt)
        return json.dumps(
            {
                "zh_title": "产业催化分析",
                "tier": "A",
                "plain_essence": "供需改善",
                "affected_sectors": ["工业金属"],
                "benefit_chain": [
                    {"segment": "上游", "logic": "受益", "sectors": ["工业金属"]}
                ],
                "pressure_chain": [],
            },
            ensure_ascii=False,
        )

    monkeypatch.setattr(config, "llm", fake_llm)
    monkeypatch.setattr(radar_sources, "fetch_yahoo_bundle", lambda *a, **kw: {})
    monkeypatch.setattr(radar_sources, "fetch_ths_futures", lambda *a, **kw: [])
    monkeypatch.setattr(radar_sources, "fetch_sec_8k", lambda *a, **kw: [])
    monkeypatch.setattr(radar_sources, "fetch_rss_sources", lambda *a, **kw: [])
    monkeypatch.setattr(
        radar_sources, "fetch_akshare_calendars", lambda *a, **kw: (True, 0)
    )
    # Generate 18 distinct non-duplicate high-value news items (> 12 LLM cap)
    distinct_topics = [
        ("半导体设备国产替代扩产订单大增", "芯片产业链"),
        ("储能锂电池碳酸锂供给缺口扩大", "新能源"),
        ("国际油价大涨油气开采景气回升", "原油"),
        ("人工智能算力数据中心招标启动", "算力"),
        ("黄金避险需求推动贵金属走强", "金价"),
        ("集运航运运价连续上调创新高", "航运"),
        ("人形机器人减速器量产加速落地", "机器人"),
        ("固态电池电解质技术突破扩产", "电池"),
        ("光模块高速互联产品持续提价", "光通信"),
        ("光伏组件海外扩产提价订单增长", "新能源"),
        ("存储芯片合约价上涨周期开启", "存储"),
        ("政策补贴细则出台利好装备龙头", "政策"),
        ("汽车关税调整影响出口供应链", "关税"),
        ("科技巨头并购重组拓展算力版图", "并购"),
        ("消费电子龙头回购增持稳定预期", "回购"),
        ("工业母机高端数控业绩超预期", "业绩"),
    ]
    fake_news = [
        dict(
            external_id=f"cap-other-{i}",
            source_type="THS_FLASH",
            source_name="同花顺快讯",
            published_at=f"{DAY}T10:{i:02d}:00+08:00",
            original_title=title,
            original_snippet=snip,
        )
        for i, (title, snip) in enumerate(distinct_topics)
    ] + [
        dict(
            external_id="cap-held-1",
            source_type="THS_FLASH",
            source_name="同花顺快讯",
            published_at=f"{DAY}T09:00:00+08:00",
            original_title="南山铝业 600219 氧化铝项目扩产进展",
            original_snippet="铝土矿配套提升",
        ),
        dict(
            external_id="cap-held-2",
            source_type="THS_FLASH",
            source_name="同花顺快讯",
            published_at=f"{DAY}T09:01:00+08:00",
            original_title="600219 南山铝业签署电解铝长期供货协议",
            original_snippet="盈利能力增强",
        ),
    ]
    monkeypatch.setattr(radar_sources, "fetch_ths_news", lambda *a, **kw: fake_news)

    batch_res = radar.run_radar_batch(mode="POSTMARKET", use_external=True)
    assert len(llm_prompts) == 12
    assert batch_res["llmCallsCount"] == 12
    assert batch_res["eventsCreatedCount"] == 18
    # Holding-related items MUST be prioritized into the very first LLM calls
    assert "南山铝业" in llm_prompts[0] and "南山铝业" in llm_prompts[1]
