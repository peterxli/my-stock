"""End-of-day signals are immutable until the following session's fill."""

import json
import threading
import time
from collections import defaultdict
from datetime import date
from itertools import batched

from . import funnel, ledger, paper, predict
from . import v3_engine as v3
from .adapters import ths
from .db import (
    D,
    Error,
    amount,
    db,
    dto,
    dumps,
    future_trading_days,
    insert,
    market,
    money,
    one,
    rows,
    settings,
    stamp,
    update,
)


def view(r):
    result = dto(r)
    result["estimatedRemainSec"] = result.pop("estimatedRemainS")
    return result | dict(
        styleStats=json.loads(r["style_stats_json"]) or paper.style_stats([]),
        equityCurve=json.loads(r["equity_curve_json"]),
    )


def start(r):
    span = (
        date.fromisoformat(r["end_date"]) - date.fromisoformat(r["start_date"])
    ).days + 1
    if span < 1 or r["mode"] == "FULL_KRONOS_AI" and span > 95:
        raise Error("endDate", "日期范围无效，AI 模式最多支持 95 个自然日（含首尾）")
    amount(r.get("initial_capital", "100000.00"), "initial_capital")
    for k in (
        "max_single_position_pct",
        "stop_loss_pct",
        "trailing_activate_pct",
        "trailing_drawdown_pct",
    ):
        if k in r and amount(r[k], k) > (100 if k == "max_single_position_pct" else 99):
            raise Error(k, "比例超出范围")
    if r.get("time_stop_trading_days", 10) < 1:
        raise Error("timeStopTradingDays", "交易天数必须为正数")
    if not funnel.lock.acquire(False):
        raise Error("run", "已有选股或回测任务运行中", "TASK_CONFLICT", 409)
    i = None
    try:
        with db(True) as c:
            s = settings(c) | v3.read(c)
            s.update(
                {
                    k: r[k]
                    for k in (
                        "strategy_style",
                        "stop_corridor_min_pct",
                        "stop_corridor_max_pct",
                    )
                    if k in r
                }
            )
            v3.validate(s)
            s["kronos_pred_days"] = 8
            s.update(
                total_capital=r.get("initial_capital", "100000.00"),
                default_stop_loss_pct=r.get("stop_loss_pct", "7.00"),
                max_single_position_pct=r.get("max_single_position_pct", "30.00"),
                trailing_activate_pct=r.get("trailing_activate_pct", "8.00"),
                trailing_drawdown_pct=r.get("trailing_drawdown_pct", "3.00"),
                time_stop_trading_days=r.get("time_stop_trading_days", 10),
            )
            if "boards" in r:
                for k in s:
                    if k.startswith("board_"):
                        s[k] = k.split("_")[1].upper() in r["boards"]
            i = insert(
                c,
                "backtest_runs",
                dict(
                    mode=r["mode"],
                    strategy_style=s["strategy_style"],
                    start_date=r["start_date"],
                    end_date=r["end_date"],
                    status="RUNNING",
                    started_at=stamp(),
                    params_json=dumps(r),
                ),
            )
            result = view(one(c, "select * from backtest_runs where id=?", i))
        threading.Thread(target=execute, args=(i, r, s), daemon=True).start()
        return result
    except Exception:
        funnel.lock.release()
        if i:
            with db(True) as c:
                update(
                    c,
                    "backtest_runs",
                    dict(
                        status="FAILED",
                        error_message="回测线程启动失败",
                        finished_at=stamp(),
                    ),
                    "id=?",
                    i,
                )
        raise


def execute(i, r, s):
    try:
        with market() as m:
            result, trades = replay(m, i, r, s)
        with db(True) as c:
            for trade in trades:
                insert(c, "backtest_trades", trade | dict(run_id=i))
            update(
                c,
                "backtest_runs",
                result
                | dict(
                    status="SUCCESS",
                    progress_pct=100,
                    estimated_remain_s=0,
                    finished_at=stamp(),
                ),
                "id=?",
                i,
            )
    except Exception as exc:
        with db(True) as c:
            update(
                c,
                "backtest_runs",
                dict(
                    status="FAILED",
                    finished_at=stamp(),
                    estimated_remain_s=None,
                    error_message="回测失败，请检查历史行情及模型可用性（"
                    + type(exc).__name__
                    + "）",
                ),
                "id=?",
                i,
            )
    finally:
        funnel.lock.release()


def forecasts(m, day, s, signals):
    tier, n = s["kronos_model_tier"], s["kronos_pred_days"]
    targets = {}
    missing = []
    with db() as c:
        for e, b in signals:
            row = one(
                c,
                "select points_json,median_target_price from kronos_predictions where code=? and as_of_date=? and model_tier=? and pred_days=?",
                e["code"],
                day,
                tier,
                n,
            )
            if row:
                targets[e["code"]] = dict(
                    points=json.loads(row["points_json"]),
                    target=row["median_target_price"],
                )
            elif len(b) >= 120:
                missing.append((e, b))
    if missing:
        # The exchange calendar supplies only timestamp labels, never future quotes.
        dates = future_trading_days(m, day, n)
        if len(dates) != n:
            raise ValueError("缺少预测日历")
        predicted = predict.run(
            [
                dict(
                    code=e["code"],
                    bars=[
                        {k: float(v) if isinstance(v, D) else v for k, v in row.items()}
                        for row in b
                    ],
                    dates=dates,
                )
                for e, b in missing
            ],
            tier,
        )
        for e, _ in missing:
            pred = predicted.get(e["code"], {})
            if pred.get("status") != "OK":
                continue
            funnel.cache_prediction(e, day, s, pred)
            targets[e["code"]] = pred
    return targets


def candidates(m, day, s, sectors, held, ai):
    # Time-series isolation applies to bars, index bars, ex_date, and list_date;
    # dim_stocks, stock_fundamental_risks, and sector_constituents are single-row snapshots.
    universe = rows(
        m,
        """select d.*, f.* exclude(thscode),f.updated_at as risk_date
        from dim_stocks d join stock_fundamental_risks f using(thscode)
        where (d.list_date is null or d.list_date<=?)
        order by code""",
        day,
    )
    for e in universe:
        if str(e["risk_date"]) > day:
            history = ths.risk_history(e)
            previous = max((d for d in history if d <= day), default=None)
            e["latest_net_profit"], e["has_loss_warning"], e["has_regulatory_risk"] = (
                history.get(previous, [None, True, True])
            )
    universe.sort(key=lambda e: sectors.get(e["thscode"], ("", 0))[1], reverse=True)
    eligible = [
        e
        for e in universe
        if e["thscode"] not in held
        and all(
            t["passed"]
            for t in funnel.checks(e | dict(cnt=None), s, day)
            if t["ruleKey"] != "liquidity_ok"
        )
    ]
    for batch in batched(eligible, 64):
        codes = [e["thscode"] for e in batch]
        history = defaultdict(list)
        actions = defaultdict(list)
        for b in rows(
            m,
            """select thscode,trade_date as date,open,high,low,close,volume,turnover
            from daily_bars where trade_date between ?::date - 540 and ?
              and thscode in (select unnest(?::varchar[]))
            qualify row_number() over(partition by thscode order by trade_date desc)<=?
            order by thscode,trade_date""",
            day,
            day,
            codes,
            120 if ai else 60,
        ):
            history[b.pop("thscode")].append(b)
        for action in rows(
            m,
            "select * from adjustment_factors where ex_date<=? and thscode in (select unnest(?::varchar[])) order by ex_date",
            day,
            codes,
        ):
            actions[action["thscode"]].append(action)
        for e in batch:
            th = e["thscode"]
            bars = history[th]
            if len(bars) < 20 or str(bars[-1]["date"]) != day or bars[-1]["close"] <= 0:
                continue
            e.update(
                cnt=len(bars),
                liquidity=sum(D(str(b["turnover"])) for b in bars[-20:]),
                latest=bars[-1]["close"],
            )
            if not all(t["passed"] for t in funnel.checks(e, s, day)):
                continue
            bars = funnel.indicators(bars, actions[th], True)
            yield e, bars


def signals(m, day, s, ai, held):
    with db() as c:
        s = v3.read(c) | s
        calendars, crowd, catalysts = v3.context(c, day, True)
    sectors = {}
    leaders = ths.leaders(m, day, set())
    for th, sec in m.execute(
        "select thscode,sector_name from sector_constituents where updated_at<=? order by sector_name",
        [day],
    ).fetchall():
        sectors.setdefault(th, (sec, 0))
        if th in leaders and leaders[th][0] == sec:
            sectors[th] = leaders[th]
    rs = v3.benchmark_return(m, day)
    selected = []
    for e, b in candidates(m, day, s, sectors, held, ai):
        cal = calendars.get(e["code"], {})
        if not all(t["passed"] for t in v3.barriers(e["board"], b, cal, day)):
            continue
        sector, momentum = sectors.get(e["thscode"], ("", 0))
        e.update(
            v3.scores(
                b,
                cal,
                momentum,
                crowd.get(sector, "NEW_CONCEPT"),
                catalysts.get(sector, (0, "")),
                rs,
            )
        )
        e.update(
            sector_name=sector,
            latest_close=money(e["latest"]),
            history=b,
            in_wide_net=True,
            passed_preliminary=True,
        )
        selected.append(e)
        # Bound retained bar histories to the leaders on both tracks.
        if len(selected) >= 4 * s["wide_net_size"]:
            leaders_by_code = {
                x["code"]: x
                for key in ("s_lurk", "s_break")
                for x in sorted(selected, key=lambda row: (-row[key], row["code"]))[
                    : s["wide_net_size"]
                ]
            }
            selected = list(leaders_by_code.values())
    selected = v3.wide(selected, s)
    predictions = (
        forecasts(m, day, s, [(e, e["history"]) for e in selected]) if ai else {}
    )
    for e in selected:
        v3.price(e, e.pop("history"), predictions.get(e["code"], {}), s)
    level = s.get("entry_temp_level", "GREEN")
    top = v3.finalize(selected, s, level, True)
    return [
        dict(
            code=e["code"],
            thscode=e["thscode"],
            name=e["name"],
            board=e["board"],
            buy_price=e["buy_mid"],
            buy_high=e["buy_high"],
            stop_loss_price=e["stop_loss_price"],
            target_profit_price=e["target_price"],
            latest_price=e["latest_close"],
            pick_style=e["final_style"],
            entry_temp_level=level,
            position_scale_pct=e["position_scale_pct"],
        )
        for e in top
    ]


def gate(m, day, s):
    # EOD temperature can only affect the next order batch.
    with db() as c:
        snapshot = one(
            c,
            "select level,suggested_pos_max from market_temperature_snapshots where snapshot_phase='EOD' and trade_date=?",
            day,
        )
    if snapshot:
        s["entry_temp_level"] = snapshot["level"]
        return 0 if snapshot["level"] == "RED" else snapshot["suggested_pos_max"]
    count = m.execute(
        """with b as (select thscode,trade_date,close,lag(close) over(partition by thscode order by trade_date) prev from daily_bars where trade_date between ?::date-10 and ?)
    select count(*) from b join dim_stocks using(thscode) where trade_date=? and (list_date is null or list_date<=?) and close<=round(prev::decimal(18,4)*case when board='MAIN' and (is_st or upper(name) like '%ST%') then 0.95 when board='MAIN' then 0.9 when board='BSE' then 0.7 else 0.8 end,2)""",
        [day, day, day, day],
    ).fetchone()[0]
    temp = funnel.closing(m, s, day, (0, count))
    if not temp:
        s["entry_temp_level"] = None
        return 0
    level, _, limit = funnel.temperature(s, temp)
    s["entry_temp_level"] = level
    return 0 if level == "RED" else limit


def exit_fill(p, s, b, down):
    # Conservative daily path: opening gap, low, high, close. No use of
    # today's high when checking an earlier low against the trailing line.
    opening, low, high, close = (D(str(b[k])) for k in ("open", "low", "high", "close"))
    if p.get("pending"):
        if opening > down or high > down:
            return "LIMIT_DOWN_NEXT_OPEN", max(opening, down + D(".01"))
        return
    p["days"] += 1
    reason = paper.exit_reason(p, s, opening, 0)
    price = opening
    if not reason:
        line = max(D(p["stop_loss_price"]), D(p.get("trailing_stop_price") or 0))
        if low <= line:
            price = D(money(line))
            reason = paper.exit_reason(p, s, line, 0)
        elif high >= D(p["target_profit_price"]):
            reason, price = "TARGET_PROFIT", D(p["target_profit_price"])
        else:
            paper.exit_reason(p, s, high, 0)
            reason = paper.exit_reason(p, s, close, p["days"])
            price = close
    if reason:
        if price <= down:
            p["pending"] = True
            return
        return reason, price


def replay(m, i, r, s):
    dates = [
        str(row[0])
        for row in m.execute(
            "select distinct trade_date from daily_bars where trade_date between ? and ? order by 1",
            [r["start_date"], r["end_date"]],
        ).fetchall()
    ]
    if not dates:
        raise ValueError("无历史行情")
    cash = initial = D(s["total_capital"])
    held = {}
    trades = []
    curve = []
    navs = []
    pending = []
    cap = 0
    base = None
    start = time.monotonic()
    for index, day in enumerate(dates, 1):
        if (
            pending
            and m.execute(
                "select 1 from trading_calendar where is_open and trade_date>? and trade_date<? limit 1",
                [dates[index - 2], day],
            ).fetchone()
        ):
            pending = []
        symbols = list(held) + [p["thscode"] for p in pending]
        bars = (
            {
                b["thscode"]: b
                for b in rows(
                    m,
                    "select * from daily_bars where trade_date=? and thscode in (select unnest(?::varchar[]))",
                    day,
                    symbols,
                )
            }
            if symbols
            else {}
        )
        events = {
            e["thscode"]: e
            for e in rows(m, "select * from adjustment_factors where ex_date=?", day)
        }
        for th, p in held.items():
            if e := events.get(th):
                d, bonus = D(str(e["dividend_per_share"])), D(str(e["per_share_bonus"]))
                cash += D(money(d * p["total_shares"]))
                p.update(paper.adjustment(p, d, bonus))
        # Reserve at the previous close. Intraday sale proceeds and closing
        # marks cannot finance an earlier fill.
        room = initial * D(cap) / 100 - sum(paper.value(p) for p in held.values())
        for p in pending:
            th = p["thscode"]
            b = bars.get(th)
            if not b or th in events or not b["volume"]:
                continue
            price = D(p["buy_price"])
            down, up = paper.limits(p["board"], D(p["latest_price"]))
            low = D(str(b["low"]))
            if low > price or low >= up or not down <= price <= up:
                continue
            if D(str(b["high"])) < price or (
                p["pick_style"] == "BREAKOUT"
                and D(str(b["open"]))
                > D(
                    money(D(p["buy_high"]) * (1 + D(s["breakout_gap_abort_pct"]) / 100))
                )
            ):
                continue
            single = (
                initial
                * D(s["max_single_position_pct"])
                * p["position_scale_pct"]
                / 10000
            )
            if fill := paper.order(s, cash, min(room, single), price):
                basis = D(fill["total_cost_basis"])
                cash -= basis
                room -= price * fill["total_shares"]
                p.update(
                    fill,
                    buy_date=day,
                    days=1,
                    buy_fee=basis - price * fill["total_shares"],
                )
                held[th] = p
        for th, p in list(held.items()):
            b = bars.get(th)
            if not b or not b["volume"]:
                continue
            down, _ = paper.limits(p["board"], D(p["latest_price"]))
            sale = exit_fill(p, s, b, down) if p["buy_date"] < day else None
            if p["buy_date"] == day:
                paper.exit_reason(p, s, D(str(b["close"])), 0)
            p["latest_price"] = money(b["close"])
            if sale:
                reason, price = sale
                n = p["total_shares"]
                fee = D(
                    ledger.fees(s, dict(side="SELL", price=money(price), shares=n))[
                        "total_fee"
                    ]
                )
                cash += price * n - fee
                cost = D(p["total_cost_basis"])
                pnl = price * n - fee - cost
                trades.append(
                    dict(
                        code=p["code"],
                        name=p["name"],
                        buy_date=p["buy_date"],
                        pick_style=p["pick_style"],
                        entry_temp_level=p["entry_temp_level"],
                        stop_loss_price=p["stop_loss_price"],
                        buy_price=p["buy_price"],
                        sell_date=day,
                        sell_price=money(price),
                        shares=n,
                        sell_reason=reason,
                        total_fee=money(fee + p["buy_fee"]),
                        net_pnl=money(pnl),
                        return_pct=ledger.pct(pnl, cost),
                    )
                )
                del held[th]
        benchmark = one(
            m,
            "select close from index_daily_bars where trade_date=? and index_code='000300.SH'",
            day,
        ).get("close")
        if benchmark:
            base = base or D(str(benchmark))
        nav = (cash + sum(paper.value(p) for p in held.values())) / initial
        navs.append(nav)
        curve.append(
            dict(
                date=day,
                strategyNav=float(money(nav, "0.000001")),
                hs300Nav=float(money(D(str(benchmark)) / base, "0.000001"))
                if benchmark
                else None,
            )
        )
        if index < len(dates):
            s["entry_temp_level"] = "GREEN"
            cap = gate(m, day, s) if r.get("enable_temperature_gate", True) else 100
            if s["entry_temp_level"] == "RED" and r.get("enable_red_trial", True):
                cap = 20
            pending = (
                signals(m, day, s, r["mode"] == "FULL_KRONOS_AI", held) if cap else []
            )
        progress = index * 99 // len(dates)
        if index == 1 or progress != (index - 1) * 99 // len(dates):
            with db(True) as c:
                update(
                    c,
                    "backtest_runs",
                    dict(
                        progress_pct=progress,
                        estimated_remain_s=int(
                            (time.monotonic() - start) * (len(dates) - index) / index
                        )
                        + 1,
                    ),
                    "id=?",
                    i,
                )
    dd = list(paper.drawdowns(navs))
    for point, draw in zip(curve, dd, strict=True):
        point["drawdownPct"] = float(money(draw))
    result = dict(
        total_trades=len(trades),
        style_stats_json=dumps(paper.style_stats(trades)),
        equity_curve_json=dumps(curve),
        **paper.statistics([D(t["net_pnl"]) for t in trades]),
    )
    if trades:
        span = (date.fromisoformat(dates[-1]) - date.fromisoformat(dates[0])).days + 1
        result.update(
            total_return_pct=money(100 * (nav - 1)),
            annual_return_pct=money(100 * (nav ** (D(365) / span) - 1)),
            max_drawdown_pct=money(max(dd)),
        )
    return result, trades
