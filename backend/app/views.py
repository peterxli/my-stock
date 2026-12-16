import json
from datetime import timedelta

from . import funnel, ledger, sentinel
from .adapters import ths
from .db import (
    D,
    Error,
    amount,
    boards,
    dto,
    insert,
    market,
    money,
    now,
    one,
    require,
    rows,
    settings,
    stamp,
    stock,
    today,
    update,
)


def candidates(c, day=None):
    q = "select max(id) from funnel_runs where status in ('SUCCESS','PARTIAL')"
    args = ()
    if day:
        q += " and trade_date=?"
        args = (day,)
    result = rows(c, f"select * from funnel_candidates where run_id=({q})", *args)
    return sorted(result, key=lambda r: -D(r["rr_ratio"] or "-1"))


def dashboard(c):
    temp = funnel.snapshot(c)
    picks = candidates(c)
    red = temp.get("level") == "RED"
    top = [
        dto(p)
        for p in picks
        if temp
        and not p["removed_from_today"]
        and (p["tier"] == "TOP_PICK" or red and p["tier"] == "NEAR_MISS")
    ]
    return dict(
        temperature=dto(temp) if temp else None,
        sentinel=sentinel.status(c),
        positions=ledger.overview(c)["positions"],
        topCandidates=top,
        nearMissCount=sum(p["tier"] == "NEAR_MISS" for p in picks),
        candidateEmptyReason="MARKET_RED"
        if red
        else None
        if top
        else "NOT_RUN_YET"
        if not temp
        else "NO_QUALIFIED_STOCK"
        if funnel.latest(c)
        else "NOT_RUN_YET",
    )


def search(c, q, limit):
    with market() as m:
        records = rows(
            m,
            """select code,thscode,name,board,(select close from daily_bars b where b.thscode=d.thscode and trade_date<=? order by trade_date desc limit 1) price from dim_stocks d where contains(upper(code||name||pinyin_abbr),upper(?)) order by code limit ?""",
            today(),
            q,
            limit,
        )
    allowed = boards(settings(c))
    return [
        dict(
            **{k: r[k] for k in ("code", "thscode", "name", "board")},
            boardAllowed=r["board"] in allowed,
            latestPrice=money(r["price"]) if r["price"] else None,
        )
        for r in records
    ]


def detail(c, code, n):
    info = stock(code)
    with market() as m:
        bars = funnel.bars(m, info["thscode"], today(), n)
        risk = one(
            m, "select * from stock_fundamental_risks where thscode=?", info["thscode"]
        )
    e = one(c, "select * from funnel_candidates where code=? order by id desc", code)
    points = one(
        c,
        "select points_json from kronos_predictions where id=?",
        e.get("kronos_prediction_id"),
    )
    price = money(bars[-1]["close"]) if bars else None
    change = (
        money((D(str(bars[-1]["close"])) / D(str(bars[-2]["close"])) - 1) * 100)
        if len(bars) > 1 and bars[-2]["close"]
        else None
    )
    quote = sentinel.current_quotes.get(info["thscode"])
    if quote and quote[0] == today():
        _, price, change = quote
    pe = risk.get("pe_ttm")
    return (
        info
        | dict(
            boardAllowed=info["board"] in boards(settings(c)),
            sectorName=e.get("sector_name", ""),
            latestPrice=price,
            dayChangePct=change,
            bars=bars,
            kronosPoints=json.loads(points.get("points_json", "[]")),
            kronosStatus=e.get("kronos_status", "SKIPPED"),
            l1Checks=funnel.assess(c, code)["rules"],
            valuationSummary=f"过去一年每赚一元，对应股价约 {money(pe)} 元。"
            if pe and pe > 0
            else "暂无有效市盈率。",
            summarySource=e.get("summary_source", "RULE_TEMPLATE"),
            plainWhyFocus=e.get("plain_why_focus", "暂未评估该标的。"),
            plainRiskTips=e.get("plain_risk_tips", "请核对财报和公告。"),
            plainTomorrowPlan=e.get("plain_tomorrow_plan", "等待盘后评估。"),
            newsList=ths.news(info["thscode"]),
        )
        | {
            k: dto(e).get(k)
            for k in ("buyLow", "buyHigh", "stopLossPrice", "targetPrice", "rrRatio")
        }
    )


def watches(c):
    allowed = boards(settings(c))
    return [
        dto(r)
        | dict(
            boardAllowed=r["board"] in allowed,
            latestPrice=q[1]
            if (q := sentinel.current_quotes.get(r["thscode"])) and q[0] == today()
            else r["latest_price"],
        )
        for r in rows(
            c,
            """select w.*,f.rr_ratio latest_rr_ratio,f.latest_close latest_price from watchlist_items w left join funnel_candidates f on f.id=(select max(id) from funnel_candidates where code=w.code) order by w.id desc""",
        )
    ]


def save_watch(c, r, code=None):
    old = one(c, "select * from watchlist_items where code=?", code or r["code"])
    if not code and old:
        raise Error("code", "已在自选池", "TASK_CONFLICT", 409)
    if code:
        require(old)
    for k, v in r.items():
        if k.startswith("custom_") and v is not None:
            r[k] = money(amount(v, k))
    merged = old | r
    if (
        merged.get("custom_buy_low")
        and merged.get("custom_buy_high")
        and D(merged["custom_buy_low"]) > D(merged["custom_buy_high"])
    ):
        raise Error("customBuyLow", "下限不能高于上限")
    if code:
        update(c, "watchlist_items", r | dict(updated_at=stamp()), "code=?", code)
    else:
        code = r["code"]
        insert(c, "watchlist_items", stock(code) | r)
    return next(v for v in watches(c) if v["code"] == code)


def page(c, kind, q, export=False):
    sectors = []
    if kind == "ScreenerCandidates":
        data = [dto(e) for e in candidates(c, q.get("tradeDate"))]
        sectors = sorted({x["sectorName"] for x in data if x["sectorName"]})
    elif kind == "Watchlist":
        data = watches(c)
    elif kind == "Alerts":
        q.setdefault("startDate", str(now().date() - timedelta(days=6)))
        data = [
            dto(a)
            for a in rows(
                c, "select * from alert_logs order by triggered_at desc,id desc"
            )
        ]
    elif kind == "PortfolioTrades":
        data = [
            dto(t)
            for t in rows(
                c,
                "select * from portfolio_trades where not is_deleted order by trade_date desc,id desc",
            )
        ]
    elif kind == "Backtests":
        data = [
            dto(b) | dict(equityCurve=[])
            for b in rows(c, "select * from backtest_runs order by id desc")
        ]
    else:
        data = []
    threshold = D(settings(c)["min_rr_ratio"])

    def match(x):
        if (
            q.get("keyword", "").lower()
            not in " ".join(
                x.get(k) or "" for k in ("code", "name", "sectorName", "plainAdvice")
            ).lower()
        ):
            return False
        for key, field in dict(
            sources="source",
            patterns="patternType",
            sectors="sectorName",
            tier="tier",
            levels="level",
            signalTypes="signalType",
            pushStatuses="pushStatus",
            code="code",
        ).items():
            if q.get(key) and x.get(field) not in q[key].split(","):
                return False
        if q.get("minRrOnly") and D(x.get("rrRatio") or "0") < threshold:
            return False
        pnl = D(x.get("realizedNetPnl") or 0)
        if (
            q.get("pnlFilter") == "PROFIT"
            and pnl <= 0
            or q.get("pnlFilter") == "LOSS"
            and pnl >= 0
        ):
            return False
        return (
            q.get("startDate", "") <= x.get("tradeDate", "") <= q.get("endDate", "9999")
        )

    result = list(filter(match, data))
    if export:
        return workbook(result)
    p, n = q.get("page", 1), q.get("pageSize", 50)
    out = dict(items=result[(p - 1) * n : p * n], page=p, pageSize=n, total=len(result))
    if kind == "ScreenerCandidates":
        out.update(availableSectors=sectors)
    return out


def workbook(records):
    import io

    import openpyxl
    from fastapi.responses import Response

    book = openpyxl.Workbook(write_only=True)
    sheet = book.create_sheet()
    if records:
        sheet.append(list(records[0]))
        for row in records:
            sheet.append(
                [
                    "'" + v if isinstance(v, str) and v.startswith("=") else v
                    for v in row.values()
                ]
            )
    out = io.BytesIO()
    book.save(out)
    return Response(
        out.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="export_{today()}.xlsx"'
        },
    )
