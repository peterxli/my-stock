from datetime import date, timedelta

from .db import (
    D,
    Error,
    amount,
    calendar_fallback,
    dto,
    format_price,
    insert,
    market,
    money,
    one,
    price_amount,
    require,
    rows,
    settings,
    stamp,
    stock,
    today,
    trading,
    update,
)


def fees(s, r):
    n = r["shares"]
    if n > 2**63 - 1:
        raise Error("shares", "股数超出存储范围")
    if r["side"] == "BUY" and n % 100:
        raise Error("shares", "买入必须为100股整数倍", "LOT_SIZE_INVALID")
    g = price_amount(r.get("price"), "price", "成交价格") * n
    a = money(max(D(s["min_commission"]), g * D(s["commission_rate"])))
    b = money(g * D(s["transfer_fee_rate"]))
    tax = money(g * D(s["stamp_duty_rate"]) if r["side"] == "SELL" else 0)
    return dict(
        gross_amount=money(g),
        commission=a,
        transfer_fee=b,
        stamp_duty=tax,
        total_fee=money(D(a) + D(b) + D(tax)),
    )


def position(c, code):
    return one(c, "select * from portfolio_positions where code=?", code)


def apply_action(c, p, event):
    code = p["code"]
    d = D(str(event["dividend_per_share"]))
    ratio = 1 + D(str(event["bonus_per_share"]))

    def price(v):
        return (
            format_price((D(v) - d) / ratio, min_decimals=2, max_decimals=4)
            if v
            else None
        )

    def shares(n):
        return int(money(n * ratio, "1"))

    n = shares(p["total_shares"])
    avg = price(p["avg_cost_incl_fee"])
    stop, target = price(p["stop_loss_price"]), price(p["target_profit_price"])
    before = after = 0
    for lot in rows(
        c,
        "select * from portfolio_lots where code=? and remaining_shares>0 order by buy_date,id",
        code,
    ):
        before += lot["remaining_shares"]
        remaining = shares(before) - after
        after += remaining
        update(
            c,
            "portfolio_lots",
            dict(
                initial_shares=max(remaining, shares(lot["initial_shares"])),
                remaining_shares=remaining,
                unit_cost_incl_fee=price(lot["unit_cost_incl_fee"]),
            ),
            "id=?",
            lot["id"],
        )
    update(
        c,
        "portfolio_positions",
        dict(
            total_shares=n,
            avg_cost_incl_fee=avg,
            total_cost_basis=money(D(avg) * n),
            stop_loss_price=stop,
            target_profit_price=target,
            **{
                k: price(p[k])
                for k in ["trailing_high_price", "trailing_stop_price", "latest_price"]
            },
        ),
        "code=?",
        code,
    )
    record = dict(
        old_shares=p["total_shares"],
        new_shares=n,
        old_cost_price=p["avg_cost_incl_fee"],
        new_cost_price=avg,
        old_stop_loss=p["stop_loss_price"],
        new_stop_loss=stop,
        old_target_price=p["target_profit_price"],
        new_target_price=target,
    )
    if "id" in event:
        update(c, "corporate_action_adjustments", record, "id=?", event["id"])
    else:
        insert(
            c,
            "corporate_action_adjustments",
            dict(
                **event, **record, account_type="REAL", code=code, thscode=p["thscode"]
            ),
        )


def adjust(c, code, day, d, s):
    p = position(c, code)
    if (
        not p
        or p["first_buy_date"] >= day
        or one(
            c,
            "select id from corporate_action_adjustments where account_type='REAL' and code=? and ex_date=?",
            code,
            day,
        )
    ):
        return False
    apply_action(
        c, p, dict(ex_date=day, dividend_per_share=str(d), bonus_per_share=str(s))
    )
    # A wake-up may happen after a same-day trade. Apply the action before that trade.
    if one(
        c,
        "select id from portfolio_trades where code=? and trade_date>=? and not is_deleted",
        code,
        day,
    ):
        replay(c, code)
    return True


def apply_trade(c, t, *, undo_buy=False):
    code, n, day = t["code"], t["shares"], t["trade_date"]
    p = position(c, code)
    total = p.get("total_shares", 0)
    gross, fee = D(t["gross_amount"]), D(t["total_fee"])
    basis = D(p.get("total_cost_basis", "0"))
    if t["side"] == "BUY":
        basis += gross + fee
        fields = dict(
            total_shares=total + n,
            avg_cost_incl_fee=format_price(
                basis / (total + n), min_decimals=2, max_decimals=4
            ),
            total_cost_basis=money(basis),
            stop_loss_price=t["stop_loss_price"],
            target_profit_price=t["target_profit_price"],
        )
        if p:
            update(c, "portfolio_positions", fields, "code=?", code)
        else:
            insert(
                c,
                "portfolio_positions",
                dict(
                    **{k: t[k] for k in ("code", "thscode", "name", "board")},
                    first_buy_date=day,
                    **fields,
                ),
            )
        insert(
            c,
            "portfolio_lots",
            dict(
                code=code,
                trade_id=t["id"],
                buy_date=day,
                initial_shares=n,
                remaining_shares=n,
                unit_cost_incl_fee=format_price(
                    (gross + fee) / n, min_decimals=2, max_decimals=4
                ),
            ),
        )
        return
    lots = rows(
        c,
        "select * from portfolio_lots where code=? and buy_date<? and remaining_shares>0 order by buy_date,id",
        code,
        day,
    )
    free = sum(lot["remaining_shares"] for lot in lots)
    if undo_buy and n > total:
        raise Error(
            "tradeId", "撤销该笔买入将导致后续历史卖出出现负持仓，请先撤销关联卖出记录"
        )
    if n > free:
        raise Error(
            "shares",
            f"当前可卖股数为 {free} 股，另有 {total - free} 股受 T+1 限制今日不可卖",
            "T1_INSUFFICIENT",
        )
    if (n % 100 and n != total) or 0 < total - n < 100:
        raise Error("shares", "零股须一次性全卖", "LOT_SIZE_INVALID")
    cost = D(money(basis * n / total))
    update(
        c,
        "portfolio_trades",
        dict(realized_net_pnl=money(gross - fee - cost)),
        "id=?",
        t["id"],
    )
    if total == n:
        c.execute("delete from portfolio_positions where code=?", (code,))
        return
    update(
        c,
        "portfolio_positions",
        dict(total_shares=total - n, total_cost_basis=money(basis - cost)),
        "code=?",
        code,
    )
    for lot in lots:
        take = min(n, lot["remaining_shares"])
        c.execute(
            "update portfolio_lots set remaining_shares=remaining_shares-? where id=?",
            (take, lot["id"]),
        )
        n -= take
        if not n:
            break


def replay(c, code, *, undo_buy=False):
    previous = position(c, code)
    c.execute("delete from portfolio_positions where code=?", (code,))
    events = rows(
        c, "select * from portfolio_trades where code=? and not is_deleted", code
    ) + rows(
        c,
        "select * from corporate_action_adjustments where code=? and account_type='REAL'",
        code,
    )
    for e in sorted(
        events,
        key=lambda r: (r.get("trade_date") or r["ex_date"], "side" in r, r["id"]),
    ):
        if "side" in e:
            apply_trade(c, e, undo_buy=undo_buy)
        elif p := position(c, code):
            apply_action(c, p, e)
    if (
        previous
        and position(c, code).get("first_buy_date") == previous["first_buy_date"]
    ):
        update(
            c,
            "portfolio_positions",
            {
                k: v
                for k, v in previous.items()
                if k.startswith(("latest_", "trailing_"))
            },
            "code=?",
            code,
        )


def create(c, r):
    s = settings(c)
    day = r["trade_date"]
    if day > today() or not trading(day):
        raise Error("tradeDate", "请选择不晚于今天的交易日")
    f = fees(s, r)
    if r.get("total_fee_override") is not None:
        f["total_fee"] = money(
            amount(r["total_fee_override"], "totalFeeOverride", True)
        )
    code = r["code"]
    p = position(c, code)
    price = price_amount(r.get("price"), "price", "成交价格")
    if r["side"] == "BUY":
        stop = (
            price_amount(r["stop_loss_price"], "stop_loss_price", "铁律止损价")
            if r.get("stop_loss_price") is not None
            else D(format_price(price * (1 - D(s["default_stop_loss_pct"]) / 100)))
        )
        target = (
            price_amount(
                r["target_profit_price"], "target_profit_price", "第一目标止盈价"
            )
            if r.get("target_profit_price") is not None
            else D(format_price(price + (price - stop) * D(s["min_rr_ratio"])))
        )
        if stop >= price:
            raise Error("stopLossPrice", "止损价必须低于成交价")
        if target <= price:
            raise Error("targetProfitPrice", "目标价必须高于成交价")
        if p and not r.get("allow_lower_stop_loss"):
            stop = max(stop, D(p["stop_loss_price"]))
        f.update(
            stop_loss_price=format_price(stop),
            target_profit_price=format_price(target),
        )
    info = {k: p[k] for k in ("code", "name", "board", "thscode")} if p else stock(code)
    i = insert(
        c,
        "portfolio_trades",
        dict(
            **info,
            **f,
            trade_date=day,
            side=r["side"],
            shares=r["shares"],
            price=format_price(price),
            note=r.get("note", ""),
        ),
    )
    t = one(c, "select * from portfolio_trades where id=?", i)
    if one(
        c,
        "select id from portfolio_trades where code=? and trade_date>? and not is_deleted union all select id from corporate_action_adjustments where account_type='REAL' and code=? and ex_date>?",
        code,
        day,
        code,
        day,
    ):
        replay(c, code)
    else:
        apply_trade(c, t)
    return dict(
        trade=dto(one(c, "select * from portfolio_trades where id=?", i)),
        overview=overview(c),
    )


def delete(c, i):
    trade = require(
        one(
            c, "select code,side from portfolio_trades where id=? and not is_deleted", i
        )
    )
    c.execute("update portfolio_trades set is_deleted=1 where id=?", (i,))
    replay(c, trade["code"], undo_buy=trade["side"] == "BUY")
    return overview(c)


def discipline(c, code, r):
    p = require(position(c, code))
    for k in ("stop_loss_price", "target_profit_price"):
        if k in r:
            label = "铁律止损价" if k == "stop_loss_price" else "第一目标止盈价"
            r[k] = format_price(price_amount(r.get(k), k, label))
    if D(r.get("stop_loss_price", p["stop_loss_price"])) >= D(
        r.get("target_profit_price", p["target_profit_price"])
    ):
        raise Error("targetProfitPrice", "目标价须高于止损价")
    if r.get("trailing_enabled") is False:
        r.update(
            trailing_activated=False, trailing_high_price=None, trailing_stop_price=None
        )
    update(c, "portfolio_positions", dict(**r, updated_at=stamp()), "code=?", code)
    return view(c, position(c, code))


def pct(v, b):
    return money(v * 100 / b if b else 0)


def view(c, p):
    code = p["code"]
    free = c.execute(
        "select coalesce(sum(remaining_shares),0) from portfolio_lots where code=? and buy_date<?",
        (code, today()),
    ).fetchone()[0]
    with market() as m:
        calendar = dict(
            m.execute(
                "select trade_date,is_open from trading_calendar where trade_date between ? and ?",
                [p["first_buy_date"], today()],
            ).fetchall()
        )
        start = date.fromisoformat(p["first_buy_date"])
        dates = (
            start + timedelta(days=i)
            for i in range((date.fromisoformat(today()) - start).days + 1)
        )
        days = sum(
            calendar[d] if d in calendar else calendar_fallback(d) for d in dates
        )
        last = m.execute(
            "select close,trade_date from daily_bars where thscode=? and trade_date between ? and ? order by trade_date desc limit 1",
            [p["thscode"], p["first_buy_date"], today()],
        ).fetchone()
    latest = p["latest_price"] or (money(last[0]) if last else None)
    if not p["latest_price"] and last:
        # An unadjusted pre-ex close cannot serve as today's mark after an action.
        ex = one(
            c,
            "select max(ex_date) d from corporate_action_adjustments where code=? and account_type='REAL'",
            code,
        )["d"]
        if ex and str(last[1]) < ex:
            latest = None
    basis = D(p["total_cost_basis"])
    value = D(latest) * p["total_shares"] if latest else basis
    from . import radar

    enrichment = radar.position_radar_enrichment(c, code, p["name"])
    return (
        dto(p)
        | dict(
            latestPrice=latest,
            sellableShares=free,
            frozenShares=p["total_shares"] - free,
            holdingTradingDays=days,
            marketValue=money(value),
            unrealizedPnl=money(value - basis),
            unrealizedPnlPct=pct(value - basis, basis),
            dayChangePct=p["latest_change_pct"],
            nearStopLossWarning=bool(
                latest and D(latest) <= D(p["stop_loss_price"]) * D("1.02")
            ),
        )
        | enrichment
    )


def overview(c):
    capital = D(settings(c)["total_capital"])
    positions = [view(c, p) for p in rows(c, "select * from portfolio_positions")]
    value = sum((D(p["marketValue"]) for p in positions), D(0))
    cost = sum(D(p["totalCostBasis"]) for p in positions)
    realized = sum(
        D(r[0])
        for r in c.execute(
            "select realized_net_pnl from portfolio_trades where not is_deleted and side='SELL'"
        )
    )
    limit = one(
        c,
        "select suggested_pos_max from market_temperature_snapshots order by trade_date desc,id desc",
    ).get("suggested_pos_max")
    ratio = pct(value, capital)
    return dict(
        totalCapital=money(capital),
        totalMarketValue=money(value),
        availableCash=money(capital + realized - cost),
        totalUnrealizedPnl=money(value - cost),
        totalUnrealizedPnlPct=pct(value - cost, cost),
        totalRealizedNetPnl=money(realized),
        positionRatioPct=ratio,
        suggestedPosMaxPct=limit,
        overPositionWarning=limit is not None and D(ratio) > limit,
        positions=positions,
    )
