"""Decimal fills and exit discipline shared by the live paper account and replay."""

from datetime import datetime

from . import funnel, ledger
from .db import (
    D,
    db,
    dto,
    insert,
    market,
    money,
    one,
    rows,
    settings,
    stamp,
    today,
    update,
)

CAPITAL = D("100000.00")
PENDING_REASON_LABELS = {
    "STOP_LOSS": "跌停挂起：红牌止损",
    "TRAILING_STOP": "跌停挂起：移动止盈",
    "TIME_STOP": "跌停挂起：时间止损",
    "TARGET_PROFIT": "跌停挂起：目标止盈",
}
PENDING_LABEL_TO_REASON = {v: k for k, v in PENDING_REASON_LABELS.items()}


def limits(board, previous):
    rate = D(dict(MAIN="0.1", CHINEXT="0.2", STAR="0.2", BSE="0.3")[board])
    return D(money(previous * (1 - rate))), D(money(previous * (1 + rate)))


def statistics(pnls):
    wins = [x for x in pnls if x > 0]
    losses = [-x for x in pnls if x < 0]
    return dict(
        win_rate_pct=money(D(len(wins)) * 100 / len(pnls), "0.1") if pnls else None,
        profit_loss_ratio=money(sum(wins) * len(losses) / (sum(losses) * len(wins)))
        if wins and losses
        else None,
    )


def drawdowns(values):
    peak = D(1)
    for value in values:
        peak = max(peak, value)
        yield 100 * (peak - value) / peak


def value(p):
    return (
        D(p["latest_price"]) * p["total_shares"]
        if p["latest_price"]
        else D(p["total_cost_basis"])
    )


def order(s, cash, room, price):
    n, _ = funnel.size(s, min(cash, room), price)
    while n:
        fee = D(
            ledger.fees(s, dict(side="BUY", price=money(price), shares=n))["total_fee"]
        )
        basis = n * price + fee
        if basis <= cash:
            return dict(
                total_shares=n,
                avg_cost_incl_fee=money(basis / n, "0.001"),
                total_cost_basis=money(basis),
                latest_price=money(price),
            )

        n -= 100


def exit_reason(p, s, price, days):
    p["latest_price"] = money(price)
    cost = D(p["avg_cost_incl_fee"])
    stop = D(p["stop_loss_price"])
    if price <= stop:
        return "STOP_LOSS"
    if p.get("trailing_activated") or price >= cost * (
        1 + D(s["trailing_activate_pct"]) / 100
    ):
        high = max(price, D(p.get("trailing_high_price") or 0))
        line = max(stop, high * (1 - D(s["trailing_drawdown_pct"]) / 100))
        p.update(
            trailing_activated=True,
            trailing_high_price=money(high),
            trailing_stop_price=money(line, "0.001"),
        )
        if price <= line:
            return "TRAILING_STOP"
    if days >= s["time_stop_trading_days"] and D(s["time_stop_min_pnl_pct"]) <= 100 * (
        price / cost - 1
    ) <= D(s["time_stop_max_pnl_pct"]):
        return "TIME_STOP"
    if price >= D(p["target_profit_price"]):
        return "TARGET_PROFIT"


def adjustment(p, d, bonus):
    ratio = 1 + bonus
    n = int(money(p["total_shares"] * ratio, "1"))
    result = dict(
        total_shares=n,
        total_cost_basis=money(D(p["total_cost_basis"]) - d * p["total_shares"]),
    )
    for k in (
        "avg_cost_incl_fee",
        "stop_loss_price",
        "target_profit_price",
        "trailing_high_price",
        "trailing_stop_price",
        "latest_price",
    ):
        if p.get(k):
            result[k] = money((D(p[k]) - d) / ratio)
    return result


def adjust(c, e):
    day = str(e["ex_date"])
    p = one(
        c,
        "select * from paper_positions where thscode=? and buy_date<?",
        e["thscode"],
        day,
    )
    if not p or one(
        c,
        "select id from corporate_action_adjustments where account_type='PAPER' and code=? and ex_date=?",
        p["code"],
        day,
    ):
        return
    d, b = D(str(e["dividend_per_share"])), D(str(e["per_share_bonus"]))
    new = adjustment(p, d, b)
    update(c, "paper_positions", new, "code=?", p["code"])
    update(
        c, "paper_account", dict(cash_balance=money(balance(c) + d * p["total_shares"]))
    )
    record = {
        prefix + key: item[field]
        for prefix, item in [("old_", p), ("new_", new)]
        for key, field in dict(
            shares="total_shares",
            cost_price="avg_cost_incl_fee",
            stop_loss="stop_loss_price",
            target_price="target_profit_price",
        ).items()
    }
    insert(
        c,
        "corporate_action_adjustments",
        dict(
            account_type="PAPER",
            code=p["code"],
            thscode=p["thscode"],
            ex_date=day,
            dividend_per_share=str(d),
            bonus_per_share=str(b),
            **record,
        ),
    )

    return p | new


def balance(c):
    return D(c.execute("select cash_balance from paper_account").fetchone()[0])


def record(c, s, p, side, price, mode, reason):
    n = p["total_shares"]
    trade = dict(side=side, price=money(price), shares=n)
    fee = ledger.fees(s, trade)
    delta = (price * n if side == "SELL" else -price * n) - D(fee["total_fee"])
    if side == "SELL":
        basis = D(p["total_cost_basis"])
        trade.update(
            realized_net_pnl=money(delta - basis),
            return_pct=ledger.pct(delta - basis, basis) if basis else None,
        )
        c.execute("delete from paper_positions where code=?", (p["code"],))
    else:
        insert(c, "paper_positions", p)
    insert(
        c,
        "paper_trades",
        dict(
            code=p["code"],
            thscode=p["thscode"],
            name=p["name"],
            match_mode=mode,
            pick_style=p.get("pick_style", "LURK"),
            entry_temp_level=p.get("entry_temp_level", "GREEN"),
            stop_loss_price=p["stop_loss_price"],
            trigger_reason=reason,
            trade_date=today(),
            gross_amount=fee["gross_amount"],
            total_fee=fee["total_fee"],
            **trade,
        ),
    )
    update(
        c,
        "paper_account",
        dict(cash_balance=money(balance(c) + delta), updated_at=stamp()),
    )


def style_stats(trades):
    out = {}
    for style in ("LURK", "BREAKOUT"):
        group = [x for x in trades if x["pick_style"] == style]
        pnls = [
            D(v)
            for x in group
            if (v := x.get("net_pnl", x.get("realized_net_pnl"))) is not None
        ]
        returns = [D(x["return_pct"]) for x in group if x.get("return_pct") is not None]
        out[style.lower()] = dict(
            pickStyle=style,
            totalTrades=len(group),
            closedTrades=len(pnls),
            netPnl=money(sum(pnls)),
            avgReturnPct=money(sum(returns) / len(returns)) if returns else None,
            **dto(statistics(pnls)),
        )
    return out


def match_log(c, w, action, reason, **extra):
    if not one(
        c,
        "select 1 from paper_match_logs where code=? and trade_date=? and action=?",
        w["code"],
        today(),
        action,
    ):
        insert(
            c,
            "paper_match_logs",
            dict(
                code=w["code"],
                name=w["name"],
                trade_date=today(),
                pick_style=w["pick_style"],
                action=action,
                reason=reason,
                **extra,
            ),
        )


def skip_gap(c, w, price, first=True):
    if w.get("pick_style") != "BREAKOUT":
        return False
    if one(
        c,
        "select 1 from paper_match_logs where trade_date=? and code=? and action='SKIPPED_GAP_TOO_HIGH'",
        today(),
        w["code"],
    ):
        return True
    high = D(w["buy_high"])
    threshold = D(
        one(c, "select breakout_gap_abort_pct from v3_engine_settings")[
            "breakout_gap_abort_pct"
        ]
    )
    limit = D(money(high * (1 + threshold / 100)))
    if first and price > limit:
        match_log(
            c,
            w,
            "SKIPPED_GAP_TOO_HIGH",
            "开盘跳空超过追高上限，今日放弃",
            open_price=money(price),
            limit_price=money(limit),
            gap_pct=money(100 * (price / high - 1)),
        )
        return True
    return False


def buy(c, s, w, price, backfill=False):
    temp = funnel.snapshot(c)
    level = w.get("entry_temp_level") or temp.get("level", "RED")
    if (
        (level == "RED" and not w.get("red_trial_mode"))
        or not w["target_price"]
        or price <= 0
    ):
        return
    if one(
        c,
        "select 1 from paper_positions where code=? union all select 1 from paper_trades where code=? and trade_date=?",
        w["code"],
        w["code"],
        today(),
    ):
        return
    used = sum(value(p) for p in rows(c, "select * from paper_positions"))
    room = (
        CAPITAL * D(100 if level == "RED" else temp.get("suggested_pos_max", 100)) / 100
        - used
    )
    scale = w.get("position_scale_pct") or 100
    room = min(room, CAPITAL * D(s["max_single_position_pct"]) * scale / 10000)
    fill = order(s | dict(total_capital=str(CAPITAL)), balance(c), room, price)
    if fill:
        p = {k: w[k] for k in ("code", "name", "thscode", "board", "stop_loss_price")}
        p.update(
            fill,
            buy_date=today(),
            target_profit_price=w["target_price"],
            pick_style=w.get("pick_style") or "LURK",
            entry_temp_level=level,
        )
        if w.get("pick_style"):
            match_log(c, w, "FILLED", "进入建议区间，按整手成交")
        record(
            c,
            s,
            p,
            "BUY",
            price,
            "EOD_BACKFILL" if backfill else "INTRADAY_LIVE",
            "BREAKOUT_BUY" if p["pick_style"] == "BREAKOUT" else "LOW_BUY",
        )


def seconds(clock):
    # Count continuous auction seconds, excluding the lunch break.
    t = clock.hour * 3600 + clock.minute * 60 + clock.second
    return sum(max(0, min(t - start, 7200)) for start in (34200, 46800))


def heartbeat(c, w, interval, closing=False):
    name = "sentinel_heartbeat_" + w["code"]
    row = one(
        c,
        "select * from system_job_logs where job_name=? and trade_date=?",
        name,
        today(),
    )
    prior = seconds(datetime.fromisoformat(row["created_at"])) if row else 0
    current = 14400 if closing else seconds(datetime.fromisoformat(stamp()))
    gap = row.get("status") == "WARN" or current - prior > interval + 15
    if not closing:
        fields = dict(
            created_at=stamp(),
            status="WARN" if gap else "SUCCESS",
            summary="巡检存在缺口" if gap else "正常巡检",
        )
        if row:
            update(c, "system_job_logs", fields, "id=?", row["id"])
        else:
            insert(
                c, "system_job_logs", dict(job_name=name, trade_date=today(), **fields)
            )
    return gap


def live(s, watches, quotes, allowed):
    with market() as m, db(True) as c:
        for p in rows(c, "select * from paper_positions"):
            q = quotes.get(p["thscode"])
            if not q:
                continue
            price = D(q[0])
            p["latest_price"] = money(price)
            pending = p["pending_limit_down_sell"]
            if p["buy_date"] == today():
                # T+1 freezes exits, while the observed high remains sticky.
                exit_reason(p, s, price, 0)
            if p["buy_date"] < today():
                days = m.execute(
                    "select count(*) from trading_calendar where is_open and trade_date between ? and ?",
                    [p["buy_date"], today()],
                ).fetchone()[0]
                if pending:
                    raw = one(
                        c,
                        "select summary from system_job_logs where job_name=? and trade_date=? order by id desc limit 1",
                        "paper_pending_" + p["code"],
                        p["updated_at"][:10],
                    ).get("summary", "")
                    reason = PENDING_LABEL_TO_REASON.get(
                        raw, raw if raw in PENDING_REASON_LABELS else "STOP_LOSS"
                    )
                else:
                    reason = exit_reason(p, s, price, days)
                if reason:
                    previous = price / (1 + D(q[1]) / 100)
                    down, _ = limits(p["board"], previous)
                    if price > down and (not pending or p["updated_at"][:10] < today()):
                        record(
                            c,
                            s,
                            p,
                            "SELL",
                            price,
                            "LIMIT_DOWN_NEXT_OPEN" if pending else "INTRADAY_LIVE",
                            reason,
                        )
                        continue
                    if not pending:
                        p.update(pending_limit_down_sell=1, updated_at=stamp())
                        insert(
                            c,
                            "system_job_logs",
                            dict(
                                job_name="paper_pending_" + p["code"],
                                trade_date=today(),
                                summary=PENDING_REASON_LABELS.get(
                                    reason, "跌停挂起：红牌止损"
                                ),
                                status="WARN",
                                created_at=stamp(),
                            ),
                        )
            update(c, "paper_positions", p, "code=?", p["code"])
        for w in watches:
            q = quotes.get(w["thscode"])
            if not q:
                continue
            first = not one(
                c,
                "select 1 from system_job_logs where job_name=? and trade_date=?",
                "sentinel_heartbeat_" + w["code"],
                today(),
            )
            heartbeat(c, w, s["watchlist_poll_interval_sec"])
            if skip_gap(c, w, D(q[0]), first):
                continue
            price = D(q[0])
            down, up = limits(w["board"], D(w["latest_close"]))
            if (
                allowed
                and w["buy_low"]
                and w["buy_high"]
                and w["stop_loss_price"]
                and D(w["buy_low"]) * (1 if w.get("pick_style") else D(".985"))
                <= price
                <= D(w["buy_high"])
                and down <= price < up
            ):
                buy(c, s, w, price)


def overview(c, reset=False):
    if reset:
        c.execute("delete from paper_positions")
        c.execute("delete from paper_trades")
        c.execute("delete from paper_match_logs")
        c.execute(
            "update daily_nav_snapshots set paper_total_assets='100000.00',paper_return_pct='0.00'"
        )
        c.execute(
            "update paper_account set initial_capital='100000.00',cash_balance='100000.00',reset_count=reset_count+1,started_at=?,updated_at=?",
            (stamp(), stamp()),
        )
    positions = []
    assets = balance(c)
    for p in rows(c, "select * from paper_positions"):
        assets += value(p)
        basis = D(p["total_cost_basis"])
        positions.append(
            dto(p)
            | dict(
                pendingLimitDownSell=bool(p["pending_limit_down_sell"]),
                unrealizedPnlPct=ledger.pct(value(p) - basis, basis)
                if basis and p["latest_price"]
                else None,
            )
        )
    snapshots = rows(c, "select * from daily_nav_snapshots order by trade_date")
    curve = [
        dict(
            date=r["trade_date"],
            paperReturnPct=float(r["paper_return_pct"]),
            realReturnPct=float(r["real_return_pct"]),
            hs300ReturnPct=float(r["hs300_return_pct"])
            if r["hs300_return_pct"]
            else None,
        )
        for r in snapshots
    ]
    pnls = [
        D(r[0])
        for r in c.execute(
            "select realized_net_pnl from paper_trades where realized_net_pnl is not null"
        )
    ]
    dd = max(
        drawdowns(
            [D(r["paper_total_assets"]) / CAPITAL for r in snapshots]
            + [assets / CAPITAL]
        )
    )
    return dict(
        initialCapital=money(CAPITAL),
        styleStats=style_stats(rows(c, "select * from paper_trades")),
        showV3ResetHint=bool(
            one(
                c,
                "select 1 from paper_trades where stop_loss_price is null union all select 1 from paper_positions p where not exists(select 1 from paper_match_logs l where l.code=p.code and l.action='FILLED' and l.trade_date=p.buy_date)",
            )
        ),
        recentMatchLogs=[
            dto(x)
            for x in rows(c, "select * from paper_match_logs order by id desc limit 20")
        ],
        cashBalance=money(balance(c)),
        totalAssets=money(assets),
        totalReturnPct=ledger.pct(assets - CAPITAL, CAPITAL),
        totalClosedTrades=len(pnls),
        positions=positions,
        navCurve=curve,
        maxDrawdownPct=money(dd) if pnls or positions else None,
        **dto(statistics(pnls)),
    )


def close():
    from .sentinel import watch

    day = today()
    with market() as m, db(True) as c:
        s = settings(c)

        def bar(th):
            return one(
                m,
                "select open,high,low,close from daily_bars where thscode=? and trade_date=?",
                th,
                day,
            )

        missing = False
        account = one(c, "select * from paper_account")
        for w in watch(c, paper=True):
            if (
                account["reset_count"]
                and account["started_at"][:10] == day
                and account["started_at"][11:16] >= "15:00"
            ):
                continue
            if not w["buy_mid"] or not w["stop_loss_price"]:
                continue
            if not heartbeat(c, w, s["watchlist_poll_interval_sec"], True):
                continue
            b = bar(w["thscode"])
            if not b:
                missing = True
                continue
            if skip_gap(c, w, D(str(b["open"]))) or (
                w.get("pick_style") and D(str(b["high"])) < D(w["buy_mid"])
            ):
                continue
            mid = D(w["buy_mid"])
            down, up = limits(w["board"], D(w["latest_close"]))
            if D(str(b["low"])) <= mid and D(str(b["low"])) < up and down <= mid <= up:
                buy(c, s, w, mid, True)
        for table in ("paper_positions", "portfolio_positions"):
            for (th,) in c.execute("select thscode from " + table):
                if b := bar(th):
                    update(
                        c, table, dict(latest_price=money(b["close"])), "thscode=?", th
                    )
        real = ledger.overview(c)
        total = D(real["availableCash"]) + D(real["totalMarketValue"])
        capital = D(real["totalCapital"])
        sim = overview(c)
        index = one(
            m,
            "select close from index_daily_bars where index_code='000300.SH' and trade_date=?",
            day,
        ).get("close")
        if not index or not one(
            m, "select 1 from daily_bars where trade_date=? limit 1", day
        ):
            missing = True
        base = one(
            c,
            "select hs300_close from daily_nav_snapshots where trade_date<? and hs300_close is not null order by trade_date limit 1",
            day,
        ).get("hs300_close")
        pct = (
            ledger.pct(D(str(index)) - D(base or str(index)), D(base or str(index)))
            if index
            else None
        )
        c.execute(
            "insert or replace into daily_nav_snapshots(trade_date,real_total_assets,real_return_pct,paper_total_assets,paper_return_pct,hs300_close,hs300_return_pct) values(?,?,?,?,?,?,?)",
            (
                day,
                money(total),
                ledger.pct(total - capital, capital),
                sim["totalAssets"],
                sim["totalReturnPct"],
                money(index) if index else None,
                pct,
            ),
        )
        return "WARN" if missing else "SUCCESS"
