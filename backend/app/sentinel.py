import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from . import backup_service, config, funnel, ledger, news, paper, radar, v3_engine
from .adapters import ths
from .adapters.quote_router import Router
from .db import (
    TZ,
    D,
    StageError,
    db,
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
    today,
    trading,
    update,
)
from .db import boards as ledger_boards

router = Router()
paused = False
last_poll = None
current_quotes = {}
pool = ThreadPoolExecutor(4)
poll_lock = threading.Lock()
delivery_lock = threading.Lock()
inflight = set()
last = {"portfolio": 0, "watchlist": 0}


def _clock(clock_override=None):
    return clock_override if clock_override is not None else now()


def session(clock=None):
    cur = _clock(clock)
    t = cur.strftime("%H:%M")
    if not trading(cur.date().isoformat()):
        return "CLOSED_NON_TRADING_DAY"
    return (
        "TRADING"
        if "09:15" <= t <= "11:30" or "13:00" <= t <= "15:05"
        else "CLOSED_OFF_HOURS"
    )


def llm_status(s):
    base_url = (s.get("llm_base_url") or "").strip()
    model_name = (s.get("llm_model_name") or "").strip()
    if not base_url or not model_name:
        return "UNCONFIGURED"
    return "DEGRADED_TEMPLATE" if config.llm_ok is False else "OK"


def watch(c, paper=False):
    with market() as m:
        previous = m.execute(
            "select max(trade_date) from trading_calendar where trade_date<? and is_open",
            [today()],
        ).fetchone()[0]
    allowed = ledger_boards(settings(c))
    candidates = rows(
        c,
        """select f.*,p.final_style pick_style,p.red_trial_mode,p.position_scale_pct,case when p.run_id is not null then r.temperature_level end entry_temp_level,p.stage_status,p.s_final,p.ai_core_logic from funnel_candidates f join funnel_runs r on f.run_id=r.id left join v3_candidate_profiles p on p.code=f.code and p.run_id=f.run_id left join watchlist_items w on w.code=f.code
 where f.run_id=(select max(id) from funnel_runs where status in ('SUCCESS','PARTIAL'))
 and tier='TOP_PICK' and f.intraday_watch_enabled and not removed_from_today and board_allowed and (? or not capital_insufficient)
 and (source='SYSTEM' or w.intraday_watch_enabled) order by p.s_final desc,p.s_track desc""",
        paper,
    )

    return [
        v
        for v in candidates
        if v["board"] in allowed
        and v["trade_date"] in (str(previous), today())
        and (
            not v["stage_status"]
            or v["stage_status"] == "FINAL_SELECTED"
            and (not paper or v["trade_date"] == str(previous))
        )
    ]


def status(c):
    phase = session()
    next_time = None
    for n in range(18):
        day = (now().date() + timedelta(days=n)).isoformat()
        if not trading(day):
            continue
        next_time = next(
            (
                day + "T" + t + ":00+08:00"
                for t in ("09:15", "13:00")
                if n or t > now().strftime("%H:%M")
            ),
            None,
        )
        if next_time:
            break
    return dict(
        marketPhase=phase,
        isPaused=paused,
        statusText="巡检已暂停"
        if paused
        else "休市中"
        if phase != "TRADING"
        else "行情中断"
        if router.state == "BOTH_DOWN"
        else "盘中巡检中",
        lastPollAt=last_poll,
        nextSessionAt=next_time,
        quoteSourceState=router.state,
        quoteSourceLabel={
            "PRIMARY_THS": "同花顺",
            "FALLBACK_AKSHARE": "东财备源",
            "BOTH_DOWN": "双源中断",
        }[router.state],
        llmStatus=llm_status(settings(c)),
        portfolioCount=c.execute("select count(*) from portfolio_positions").fetchone()[
            0
        ],
        watchlistCount=len(watch(c)),
        mutedCodesToday=[
            r[0]
            for r in c.execute(
                "select code from alert_daily_mutes where trade_date=?", (today(),)
            )
        ],
    )


def gate(c, key, day, code):
    if one(
        c, "select 1 from alert_daily_mutes where trade_date=? and code=?", day, code
    ):
        return "MUTED"
    if one(
        c, "select 1 from alert_logs where dedup_key=? and push_status='DELIVERED'", key
    ):
        return "SUPPRESSED"
    if not settings(c)["dingtalk_webhook_url"]:
        return "SKIPPED_NO_WEBHOOK"
    return "FAILED"


def emit(
    signal,
    title,
    text,
    level="BLUE",
    queue="SYSTEM",
    code=None,
    name=None,
    *,
    job_name=None,
    news_id=None,
    dedup_key=None,
    trade_date_override=None,
    **extra,
):
    day = trade_date_override or today()
    key = dedup_key or f"{day}:{code or 'SYS'}:{signal}"
    if news_id and not dedup_key:
        key = f"{day}:{code}:NEWS:{news_id}"
    if job_name and not dedup_key:
        key += f":{job_name}"
    with db(True) as c:
        if (job_name or news_id) and one(
            c, "select id from alert_logs where dedup_key=?", key
        ):
            return
        base = settings(c)["intranet_base_url"].rstrip("/")
        path = (
            ("/portfolio/" if queue == "PORTFOLIO" else "/stock/") + code
            if code
            else "/"
        )
        body = f"### {title}\n\n{text}" + (
            f"\n\n[查看详情]({base}{path})" if base else ""
        )
        state = gate(c, key, day, code)
        i = insert(
            c,
            "alert_logs",
            dict(
                trade_date=day,
                triggered_at=stamp(),
                level=level,
                queue_type=queue,
                code=code,
                name=name,
                signal_type=signal,
                dedup_key=key,
                title=title,
                plain_advice=text,
                markdown_payload=body,
                push_status=state,
                **extra,
            ),
        )
    if state == "FAILED":
        deliver(i)
    return i


def deliver(i, retry=0):
    with db(True) as c:
        a = require(one(c, "select * from alert_logs where id=?", i))
        key = a["dedup_key"]
        if a["push_status"] == "DELIVERED":
            return dto(a)
        state = gate(c, key, a["trade_date"], a["code"])
        with delivery_lock:
            if key in inflight:
                state = "SUPPRESSED"
            if state == "FAILED":
                inflight.add(key)
        if state != "FAILED":
            update(c, "alert_logs", dict(push_status=state), "id=?", i)
            return dto(a) | dict(pushStatus=state)
        s = settings(c)
    try:
        try:
            ok = config.ding(s, a["title"], a["markdown_payload"])
        except Exception:
            ok = False
        with db(True) as c:
            update(
                c,
                "alert_logs",
                dict(
                    push_status="DELIVERED" if ok else "FAILED",
                    retry_count=retry,
                    error_detail=None if ok else "推送失败",
                ),
                "id=?",
                i,
            )
            if ok and a["signal_type"] == "EX_DIVIDEND":
                c.execute(
                    "update corporate_action_adjustments set dingtalk_notified=1 where code=? and ex_date=?",
                    (a["code"], a["trade_date"]),
                )
            result = dto(one(c, "select * from alert_logs where id=?", i))
    finally:
        with delivery_lock:
            inflight.discard(key)
    if not ok and retry < 3:
        timer = threading.Timer((5, 30, 120)[retry], deliver, args=(i, retry + 1))
        timer.daemon = True
        timer.start()
    return result


def signals(c, p, price, change, s):
    code = p["code"]
    price = D(price)
    stop = D(p["stop_loss_price"])
    target = D(p["target_profit_price"])
    cost = D(p["avg_cost_incl_fee"])
    fields = dict(
        latest_price=money(price), latest_change_pct=change, latest_price_at=stamp()
    )
    triggers = []
    if price <= stop:
        triggers.append(("STOP_LOSS", "红牌止损", stop))
    if price >= target:
        triggers.append(("TARGET_PROFIT", "目标止盈", target))
    if p["trailing_enabled"] and (
        p["trailing_activated"]
        or price >= cost * (1 + D(s["trailing_activate_pct"]) / 100)
    ):
        high = max(price, D(p["trailing_high_price"] or "0"))
        line = max(stop, high * (1 - D(s["trailing_drawdown_pct"]) / 100))
        fields.update(
            trailing_activated=True,
            trailing_high_price=money(high),
            trailing_stop_price=money(line, "0.001"),
        )
        if price <= line:
            triggers.append(("TRAILING_STOP", "移动止盈", line))
    update(c, "portfolio_positions", fields, "code=?", code)
    v = ledger.view(c, p | fields)
    if v["holdingTradingDays"] >= s["time_stop_trading_days"] and D(
        s["time_stop_min_pnl_pct"]
    ) <= D(v["unrealizedPnlPct"]) <= D(s["time_stop_max_pnl_pct"]):
        triggers.append(("TIME_STOP", "时间止损", cost))
    for signal, label, reference in triggers:
        free, frozen = v["sellableShares"], v["frozenShares"]
        text = f"现价 {price} 元，参考线 {reference} 元，成本 {cost} 元，浮盈亏 {v['unrealizedPnlPct']}%。今日可卖 {free} 股"
        if frozen:
            text += f"，另有 {frozen} 股受 T+1 限制明日开盘处置"
        text += "。"
        text += (
            f"已持有 {v['holdingTradingDays']} 个交易日，建议评估换股。"
            if signal == "TIME_STOP"
            else "请按计划控制风险。"
        )
        if signal == "TRAILING_STOP":
            text += f"最高价 {high} 元。"
        yield dict(
            signal=signal,
            title=f"【{label}】{p['name']}（{code}）",
            text=text,
            level="RED" if signal == "STOP_LOSS" else "ORANGE",
            queue="PORTFOLIO",
            code=code,
            name=p["name"],
            trigger_price=money(price),
            reference_price=str(reference),
            t1_sellable_shares=free,
            t1_frozen_shares=frozen,
        )


def intraday(s):
    with db() as c:
        r = funnel.snapshot(c)
    if not r:
        return None
    try:
        indexes = {
            i["thscode"]: i
            for i in ths.items(
                ths.INDEX + "prices/snapshot", thscodes=",".join(ths.BROAD)
            )
        }
        count = ths.get(ths.SPECIAL + "limit-down-pool")["pagination"]["total"]
        for key, index in zip(("sh", "hs300"), ths.BROAD, strict=False):
            r[key + "_close"] = money(indexes[index]["last_price"])
            r[key + "_change_pct"] = money(indexes[index]["price_change_ratio_pct"])
    except Exception:
        return None
    previous = r["level"]
    for k in ("id", "created_at", "level_label"):
        r.pop(k)
    r.update(snapshot_phase="INTRADAY", trade_date=today(), limit_down_count=count)
    with db(True) as c:
        level = funnel.save_temp(c, s, r)
    if level == "RED" and previous != "RED":
        pool.submit(
            emit,
            "MARKET_RED",
            "大盘转红",
            "暂停新买点，关注持仓风险。",
            "RED",
            "MARKET",
        )
    return (
        level != "RED"
        and previous != "RED"
        and not (previous == "GREEN" and level == "YELLOW")
    )


def poll(force=False):
    global last_poll
    if not poll_lock.acquire(False):
        return 0
    try:
        live = session() == "TRADING" and not paused
        if not live and not force:
            return 0
        with db() as c:
            s = settings(c)
            due = {
                k: force or time.time() - last[k] >= s[k + "_poll_interval_sec"]
                for k in last
            }
            if not any(due.values()):
                return 0
            positions = (
                rows(c, "select * from portfolio_positions") if due["portfolio"] else []
            )
            watches = watch(c) if due["watchlist"] else []
            if watches:
                engine = v3_engine.read(c)
                style_floor = D(engine["min_rr_" + engine["strategy_style"].lower()])
            picks = watch(c, paper=True) if live and due["watchlist"] else []
            held = (
                rows(c, "select thscode from paper_positions")
                if live and due["portfolio"]
                else []
            )
            observing = (
                rows(
                    c,
                    "select thscode from watchlist_items where intraday_watch_enabled",
                )
                if due["watchlist"]
                else []
            )
        if live:
            news.enqueue(positions)
        for k in due:
            if due[k]:
                last[k] = time.time()
        codes = sorted(
            {p["thscode"] for p in positions + watches + observing + picks + held}
        )
        last_poll = stamp()
        if not codes:
            if live and due["portfolio"] and router.state != "BOTH_DOWN":
                intraday(s)
            return 0
        quotes = router.fetch(
            codes,
            lambda: pool.submit(
                emit, "OPS_QUOTES", "行情中断", "实时行情暂断，正在重连"
            ),
        )
        if not quotes:
            return 0
        notifications = []
        current_quotes.update(
            {t: (today(), price, change) for t, (price, change) in quotes.items()}
        )
        with db(True) as c:
            for p in positions:
                q = quotes.get(p["thscode"])
                current = ledger.position(c, p["code"])
                if not q or not current:
                    continue
                if live:
                    notifications.extend(signals(c, current, *q, s))
                else:
                    update(
                        c,
                        "portfolio_positions",
                        dict(
                            latest_price=q[0],
                            latest_change_pct=q[1],
                            latest_price_at=stamp(),
                        ),
                        "code=?",
                        p["code"],
                    )
        for a in notifications:
            pool.submit(emit, **a)
        allowed = live and intraday(s)
        if live and (held or picks):
            paper.live(s, picks, quotes, allowed is not None)
        if allowed:
            for w in watches:
                q = quotes.get(w["thscode"])
                is_v3 = w.get("stage_status") == "FINAL_SELECTED" or w.get("pick_style")
                floor = style_floor if is_v3 else D(s["min_rr_ratio"])
                if (
                    q
                    and D(w["buy_low"]) <= D(q[0]) <= D(w["buy_high"])
                    and D(w["rr_ratio"]) >= floor
                ):
                    breakout = w.get("pick_style") == "BREAKOUT"
                    action = "突破确认" if breakout else "低吸"
                    text = f"现价 {q[0]}，{action} {w['buy_low']} 至 {w['buy_high']}，建议 {w['suggested_shares']} 股约 {w['suggested_amount']} 元，止损 {w['stop_loss_price']}，目标 {w['target_price']}，盈亏比 {w['rr_ratio']}。"
                    if breakout:
                        text += f"若开盘跳空超过买点上限 {engine['breakout_gap_abort_pct']}%，今日放弃，切勿追高。"
                    pool.submit(
                        emit,
                        "LOW_BUY",
                        f"【{action}买点】" + w["name"],
                        text,
                        "GREEN",
                        "WATCHLIST",
                        w["code"],
                        w["name"],
                        trigger_price=q[0],
                        reference_price=w["buy_high"],
                    )
        return len(quotes)
    finally:
        poll_lock.release()


def actions():
    failed = False
    if config.secret("ths_api_key"):
        try:
            ths.download("adjustment-factors")
        except ValueError:
            failed = True
    with market() as m:
        events = rows(m, "select * from adjustment_factors where ex_date=?", today())
    for e in events:
        code = e["thscode"][:6]
        with db(True) as c:
            adjusted = []
            if simulated := paper.adjust(c, e):
                adjusted.append(("模拟仓", simulated))
            if ledger.adjust(
                c, code, today(), e["dividend_per_share"], e["per_share_bonus"]
            ):
                adjusted.append(("实盘", ledger.position(c, code)))
        if not adjusted:
            continue
        message = "\n".join(
            f"{label}已折算为 {p['total_shares']} 股，成本 {p['avg_cost_incl_fee']}，止损 {p['stop_loss_price']}，目标 {p['target_profit_price']}。"
            for label, p in adjusted
        )
        pool.submit(
            emit,
            "EX_DIVIDEND",
            "除权折算告知",
            message,
            code=code,
            name=adjusted[0][1]["name"],
        )

    if failed:
        return "PARTIAL"


def brief(k, label):
    with db() as c:
        overview = ledger.overview(c)
        level = funnel.snapshot(c).get("level")
        picks = watch(c, paper=True) if k == "premarket" else watch(c)
        names = "、".join(w["name"] for w in picks)
        run = funnel.latest(c) or {}
        url = settings(c)["intranet_base_url"].rstrip("/") + "/selector"
        count = c.execute(
            "select count(*) from alert_logs where trade_date=?", (today(),)
        ).fetchone()[0]
        radar_appendix = radar.brief_radar_appendix(c, k)
    plan = "休战防守" if level == "RED" else names or "暂无达标股，建议观望"
    if k in ("plan", "premarket") and run.get("activeStyle"):
        style = {
            "BALANCED": "均衡波段",
            "CONSERVATIVE": "保守稳健",
            "AGGRESSIVE": "进取猎手",
        }[run["activeStyle"]]
        lamp = {"GREEN": "绿灯·进攻", "YELLOW": "黄灯·震荡", "RED": "红灯·防守"}.get(
            level, "温度暂缺"
        )
        lines = [
            f"【{today()} 观澜 V3.0 {label}】",
            f"大盘温度计：{lamp} | 作战风格：{style} | 精选 {len(picks)} 只",
        ]
        if level == "RED":
            lines.append("红灯防守期，单票仓位已折算，仅轻仓试错，切忌重仓追高")
        if run.get("llmDegraded"):
            lines.append("大模型暂未连通，量化与模型降级评分")
        for i, w in enumerate(picks, 1):
            kind = "低位潜伏" if w["pick_style"] == "LURK" else "强势突破确认"
            lines.extend(
                [
                    f"{i}. [{kind}] {w['name']}（{w['code']}）· 综合 {w['s_final']} 分",
                    f"- 建议区间 {w['buy_low']}~{w['buy_high']} 元，建议买 {w['suggested_shares']} 股（约 {w['suggested_amount']} 元）",
                    f"- 动态支撑止损 {w['stop_loss_price']} 元（-{w['stop_loss_pct']}%），目标 {w['target_price']} 元，动态盈亏比 {w['rr_ratio']}",
                    f"- AI 逻辑：{w['plain_why_focus']}；{w['plain_risk_tips']}",
                ]
            )
        lines.append(f"[查看完整审评轨迹与记账]({url})")
        plan = "\n\n".join(lines)
    emit(
        "BRIEF_" + k.upper(),
        label,
        f"实盘浮盈亏 {overview['totalUnrealizedPnl']} 元，今日警报 {count} 条。{plan}。{radar_appendix}",
        queue="BRIEF",
    )


BACKOFF = (60, 300, 900)
tick_lock = threading.Lock()
paper_close_lock = threading.Lock()
funnel_future = None


def local_time(ts):
    return datetime.fromisoformat(ts).astimezone(TZ)


def notify_failure(name):
    emit(
        "OPS_JOB_FAILED",
        "定时任务连续失败",
        f"{name} 已连续失败 3 次，请检查行情及配置。",
        job_name=name,
    )


def job(name, fn, day, attempt, *, created_at=None):
    start = time.monotonic()
    stage_note = ""
    try:
        result = fn()
        state = {"FAILED": "FAILED", "PARTIAL": "WARN", "WARN": "WARN"}.get(
            result, "SUCCESS"
        )
    except StageError as exc:
        state = "FAILED"
        stage_note = f"[{exc.stage}] "
    except Exception:
        state = "FAILED"
    if state == "SUCCESS":
        summary = "任务完成"
    elif state == "WARN" and name == "job_paper_close":
        summary = "收盘日线或基准尚未就绪，待同步后重试"
    elif state == "WARN":
        summary = "部分完成，请检查行情及配置"
    else:
        summary = f"{stage_note}执行失败，请检查行情及配置"
    with db(True) as c:
        insert(
            c,
            "system_job_logs",
            dict(
                job_name=name,
                status=state,
                trade_date=day,
                created_at=created_at or now().isoformat(),
                summary=summary,
                duration_ms=int((time.monotonic() - start) * 1000),
            ),
        )

    if state != "SUCCESS" and attempt == 3 and day == today():
        notify_failure(name)


def settle_paper_close(day, attempt=1, force_refresh=False):
    with paper_close_lock:
        with db() as c:
            done = one(
                c,
                "select 1 from system_job_logs where job_name='job_paper_close' and trade_date=? and status='SUCCESS'",
                day,
            )
        if done:
            if force_refresh:
                paper.close()
            return
        job("job_paper_close", paper.close, day, attempt)


def tick(now=None):
    if not tick_lock.acquire(False):
        return
    try:
        schedule(clock=now)
    finally:
        tick_lock.release()


def schedule(clock=None):
    global funnel_future
    clock = _clock(clock)
    t = clock.strftime("%H:%M")
    day = clock.date().isoformat()
    with db() as c:
        history = rows(
            c,
            "select job_name,status,created_at from system_job_logs where trade_date=? order by id",
            day,
        )
        notified = {
            r[0]
            for r in c.execute(
                "select dedup_key from alert_logs where trade_date=? and signal_type='OPS_JOB_FAILED'",
                (day,),
            )
        }
        s = settings(c)
        ran = one(
            c,
            "select id from funnel_runs where trade_date=? and status in ('RUNNING','SUCCESS','PARTIAL')",
            day,
        )
    jobs = {}
    for row in history:
        jobs.setdefault(row["job_name"], []).append(row)

    def due(name):
        attempts = jobs.get(name, [])
        if name == "job_eod_sync":
            attempts = [
                r
                for r in attempts
                if local_time(r["created_at"]).strftime("%H:%M") >= "16:00"
            ]
        if not attempts:
            return 1
        if any(r["status"] == "SUCCESS" for r in attempts):
            return 0
        if name == "job_paper_close":
            eod_ok = [
                local_time(r["created_at"])
                for r in jobs.get("job_eod_sync", [])
                if r["status"] == "SUCCESS"
            ]
            if eod_ok and max(eod_ok) > local_time(attempts[-1]["created_at"]):
                return 1
            post = [
                r
                for r in attempts
                if r["status"] == "FAILED"
                or local_time(r["created_at"]).strftime("%H:%M") >= "16:00"
            ]
            if not post:
                return 1 if t >= "16:00" else 0
            attempts = post
        n = len(attempts)
        # Recover a restart between committing the third failure and queuing its alert.
        if n >= 3 and f"{day}:SYS:OPS_JOB_FAILED:{name}" not in notified:
            notify_failure(name)
        if n > len(BACKOFF):
            return 0
        last_attempt = local_time(attempts[-1]["created_at"])
        if clock >= last_attempt + timedelta(seconds=BACKOFF[n - 1]):
            return n + 1
        return 0

    if (
        t >= "08:30"
        and (attempt := due("job_calendar_sync"))
        and config.secret("ths_api_key")
    ):
        job("job_calendar_sync", ths.calendar, day, attempt)
    if t >= "17:00" and "job_daily_backup" not in jobs:
        backup_service.run(True, clock)
    if not trading(day):
        return
    if t >= "08:50" and (attempt := due("job_ex_dividend_adjust")):
        job("job_ex_dividend_adjust", actions, day, attempt)
    for k, label in [
        ("premarket", "今日盘前作战速览"),
        ("close", "今日收盘持仓小结"),
        ("plan", "明日作战清单"),
    ]:
        name = "job_brief_" + k
        if (
            s[name[4:] + "_enabled"]
            and (t == s[name[4:] + "_time"] or name in jobs)
            and (attempt := due(name))
        ):
            job(name, lambda k=k, label=label: brief(k, label), day, attempt)
    if (
        t >= "16:00"
        and not ran
        and (funnel_future is None or funnel_future.done())
        and not funnel.lock.locked()
        and (attempt := due("job_funnel_eod"))
        and config.secret("ths_api_key")
    ):
        run = funnel.begin(
            {"trade_date": day}, "SCHEDULED" if t == "16:00" else "WAKE_CATCHUP"
        )
        funnel_future = pool.submit(
            job, "job_funnel_eod", lambda: funnel.execute(run), day, attempt
        )
    elif (
        t >= "16:00"
        and ran
        and (funnel_future is None or funnel_future.done())
        and not funnel.lock.locked()
        and (attempt := due("job_eod_sync"))
        and config.secret("ths_api_key")
    ):

        def sync_eod():
            ths.sync(day)
            settle_paper_close(day, force_refresh=True)

        funnel_future = pool.submit(job, "job_eod_sync", sync_eod, day, attempt)
    if t >= "15:15" and (attempt := due("job_paper_close")):
        settle_paper_close(day, attempt)
    if (
        os.getenv("MY_STOCK_RADAR_SCHEDULER", os.getenv("MY_STOCK_SCHEDULER", "1"))
        != "0"
    ):
        schedule_radar(day, t, jobs, clock=clock)


RADAR_DAILY_MAX_ATTEMPTS = 2
RADAR_RETRY_COOLDOWN_SEC = 1800
_radar_thread_lock = threading.Lock()
_radar_thread: threading.Thread | None = None


def wait_radar_jobs(timeout: float = 5.0) -> bool:
    """Wait for any currently dispatched background radar thread to finish (used in tests/shutdown)."""
    with _radar_thread_lock:
        thread = _radar_thread
    if thread is None:
        return True
    thread.join(timeout=timeout)
    return not thread.is_alive()


def _radar_daily_attempt(logs: list[dict], clock: datetime) -> int:
    """Return next attempt number (1..RADAR_DAILY_MAX_ATTEMPTS) or 0 if done/cooled down.

    Terminal states: any SUCCESS or WARN (PARTIAL) ends automatic retries for the day.
    Failed runs retry at most once (max 2 total attempts/day) after >= 30 minutes cooldown.
    """
    if any(r["status"] in ("SUCCESS", "WARN") for r in logs):
        return 0
    failed = [r for r in logs if r["status"] == "FAILED"]
    if len(failed) >= RADAR_DAILY_MAX_ATTEMPTS:
        return 0
    if failed:
        last_ts = local_time(failed[-1]["created_at"])
        if (clock - last_ts).total_seconds() < RADAR_RETRY_COOLDOWN_SEC:
            return 0
    return len(failed) + 1


def _radar_intraday_due(logs: list[dict], clock: datetime, interval_sec: int) -> bool:
    """Return True if no intraday radar log exists or the latest (any status) is >= interval_sec ago."""
    if not logs:
        return True
    last_ts = local_time(logs[-1]["created_at"])
    return (clock - last_ts).total_seconds() >= interval_sec


def _dispatch_radar_async(
    job_name: str,
    mode: str,
    day: str,
    attempt: int,
    clock: datetime,
) -> bool:
    """Acquire radar single-flight lock and launch radar batch in a daemon thread without blocking tick()."""
    global _radar_thread
    if not radar.try_acquire_run_lock():
        return False

    log_ts = clock.isoformat()

    def _run_radar_job():
        res = radar.run_radar_batch(mode=mode, use_external=True, _lock_acquired=True)
        return res["status"]

    def _worker():
        try:
            job(job_name, _run_radar_job, day, attempt, created_at=log_ts)
        finally:
            radar.release_run_lock()

    try:
        thread = threading.Thread(
            target=_worker,
            name=f"radar-{mode.lower()}",
            daemon=True,
        )
        with _radar_thread_lock:
            _radar_thread = thread
        thread.start()
        return True
    except Exception:
        radar.release_run_lock()
        raise


def schedule_radar(day=None, t=None, jobs=None, *, clock=None):
    """Fault-isolated, non-blocking V2.0 radar scheduling (08:45 premarket / 15:45 postmarket / intraday poll)."""
    try:
        clock = _clock(clock)
        day = day or clock.date().isoformat()
        t = t or clock.strftime("%H:%M")
        with db() as c:
            rcfg = radar.radar_settings_row(c)
            if jobs is None:
                history = rows(
                    c,
                    "select job_name,status,created_at from system_job_logs where trade_date=? order by id",
                    day,
                )
                jobs = {}
                for row in history:
                    jobs.setdefault(row["job_name"], []).append(row)
        pre_time = rcfg.get("premarket_batch_time") or "08:45"
        post_time = rcfg.get("postmarket_batch_time") or "15:45"
        interval_sec = max(5, int(rcfg.get("intraday_interval_min") or 15)) * 60

        if t >= pre_time:
            pre_attempt = _radar_daily_attempt(
                jobs.get("job_radar_premarket", []), clock
            )
            if pre_attempt:
                if _dispatch_radar_async(
                    "job_radar_premarket", "PREMARKET", day, pre_attempt, clock
                ):
                    return
        if t >= post_time:
            post_attempt = _radar_daily_attempt(
                jobs.get("job_radar_postmarket", []), clock
            )
            if post_attempt:
                if _dispatch_radar_async(
                    "job_radar_postmarket", "POSTMARKET", day, post_attempt, clock
                ):
                    return
        if (
            session(clock) == "TRADING"
            and not paused
            and _radar_intraday_due(
                jobs.get("job_radar_intraday", []), clock, interval_sec
            )
        ):
            _dispatch_radar_async(
                "job_radar_intraday",
                "INTRADAY",
                day,
                1,
                clock,
            )
    except Exception:
        # Strict V1.0 fault isolation: V2.0 scheduler errors MUST NEVER affect V1.0 jobs
        pass
