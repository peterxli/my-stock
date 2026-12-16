import json
import logging
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from itertools import batched

from . import config, ledger, predict
from . import db as db_mod
from .adapters import ths
from .db import (
    TZ,
    D,
    Error,
    StageError,
    boards,
    db,
    dto,
    dumps,
    future_trading_days,
    insert,
    market,
    money,
    one,
    rows,
    sanitize,
    settings,
    stamp,
    stock,
    today,
    update,
)

lock = threading.Lock()
SHORTLIST_LIMIT = 60
_LOG = logging.getLogger("my_stock")


def resolve_trade_date(current=None):
    """Resolve target closed A-share trading date using Asia/Shanghai clock.

    On non-trading days or before 15:15 on a trading day, falls back to the
    most recent closed trading day strictly earlier than today.
    """
    if current is None:
        dt = db_mod.now()
    elif current.tzinfo is None:
        dt = current.replace(tzinfo=TZ)
    else:
        dt = current.astimezone(TZ)
    d = dt.date()
    day_str = d.isoformat()
    with market() as m:
        cal_count = m.execute("select count(*) from trading_calendar").fetchone()[0]
    if cal_count == 0 and config.secret("ths_api_key"):
        try:
            ths.calendar()
        except Exception:
            pass
    with market() as m:
        row = one(m, "select is_open from trading_calendar where trade_date=?", day_str)
        is_open_today = (
            bool(row["is_open"]) if row else db_mod.calendar_fallback(day_str)
        )
        if is_open_today and (dt.hour, dt.minute) >= (15, 15):
            return day_str
        prev = m.execute(
            "select max(trade_date) from trading_calendar where is_open and trade_date<?",
            [day_str],
        ).fetchone()[0]
        if prev is not None and 0 < (d - prev).days <= 15:
            return str(prev)
    cur = d - timedelta(days=1)
    for _ in range(30):
        if db_mod.calendar_fallback(cur.isoformat()):
            return cur.isoformat()
        cur -= timedelta(days=1)
    return (d - timedelta(days=1)).isoformat()


def temperature(s, r):
    changes = min(D(r["sh_change_pct"]), D(r["hs300_change_pct"]))
    above = [D(r[k + "_close"]) >= D(r[k + "_ma20"]) for k in ("sh", "hs300")]
    if (
        (not any(above) and changes <= -D(s["temp_red_drop_pct"]))
        or r["limit_down_count"] >= s["temp_red_limit_down_count"]
        or D(r["up_ratio_pct"]) < D(s["temp_red_up_ratio_pct"])
        or (
            r["snapshot_phase"] == "INTRADAY"
            and changes <= -D(s["temp_intraday_red_drop_pct"])
        )
    ):
        return "RED", 0, 20
    if (
        all(above)
        and D(r["up_ratio_pct"]) >= D(s["temp_green_up_ratio_pct"])
        and D(r["turnover_vs_5d_pct"]) >= D(s["temp_green_turnover_ratio"])
    ):
        return "GREEN", 70, 100
    return "YELLOW", 0, 50


def snapshot(c):
    r = one(
        c, "select * from market_temperature_snapshots order by trade_date desc,id desc"
    )
    if r:
        r["level_label"] = {
            "GREEN": "绿灯·进攻",
            "YELLOW": "黄灯·震荡",
            "RED": "红灯·防守",
        }[r["level"]]
    return r


def save_temp(c, s, r):
    level, lo, hi = temperature(s, r)
    fields = dict(
        level=level,
        suggested_pos_min=lo,
        suggested_pos_max=hi,
        plain_summary=f"上涨占比 {r['up_ratio_pct']}%，跌停 {r['limit_down_count']} 家，建议仓位 {lo}% 至 {hi}%。",
    )
    c.execute(
        "delete from market_temperature_snapshots where trade_date=? and snapshot_phase=?",
        (r["trade_date"], r["snapshot_phase"]),
    )
    insert(c, "market_temperature_snapshots", r | fields)
    return level


def closing(m, s, day, limits):
    r = dict(trade_date=day, snapshot_phase="EOD")
    for key, index in zip(["sh", "hs300"], ths.BROAD, strict=False):
        data = m.execute(
            "select trade_date,close from index_daily_bars where index_code=? and trade_date<=? order by trade_date desc limit ?",
            [index, day, s["temp_ma_period"]],
        ).fetchall()
        if len(data) < s["temp_ma_period"] or str(data[0][0]) != day:
            return None
        prices = [D(str(i[1])) for i in data]
        r.update(
            {
                key + "_close": money(prices[0]),
                key + "_ma20": money(sum(prices) / len(prices)),
                key + "_change_pct": money(100 * (prices[0] / prices[1] - 1)),
            }
        )
    totals = m.execute(
        "select trade_date,sum(turnover::decimal(23,2)) from daily_bars where trade_date between ?::date - 30 and ? and right(thscode,2) in ('SH','SZ') group by 1 order by 1 desc limit 6",
        [day, day],
    ).fetchall()
    if len(totals) < 6:
        totals = m.execute(
            "select trade_date,sum(turnover::decimal(23,2)) from daily_bars where trade_date<=? and right(thscode,2) in ('SH','SZ') group by 1 order by 1 desc limit 6",
            [day],
        ).fetchall()
    if len(totals) < 6 or str(totals[0][0]) != day:
        return None
    up, down, count = m.execute(
        """select countif(close>prev),countif(close<prev),count(prev) from (select *,lag(close) over(partition by thscode order by trade_date) prev from daily_bars where trade_date between ? and ?) where trade_date=?""",
        [totals[1][0], day, day],
    ).fetchone()
    if not count or not limits or not sum(i[1] for i in totals[1:]):
        return None
    return r | dict(
        up_count=up,
        down_count=down,
        up_ratio_pct=money(D(up) * 100 / count),
        limit_up_count=limits[0],
        limit_down_count=limits[1],
        total_turnover=money(totals[0][1]),
        turnover_vs_5d_pct=money(totals[0][1] * 500 / sum(i[1] for i in totals[1:])),
    )


def size(s, cash, mid):
    n = (
        int(
            max(
                D(0),
                min(
                    D(s["total_capital"]) * D(s["max_single_position_pct"]) / 100,
                    D(cash),
                ),
            )
            / mid
            / 100
        )
        * 100
    )
    return n, money(n * mid)


def raw_rr(mid, stop, target):
    if target > mid > stop:
        return (target - mid) / (mid - stop)


def rr(mid, stop, target):
    ratio = raw_rr(mid, stop, target)
    return money(ratio) if ratio is not None else None


def universe(m, day, code=None):
    return rows(
        m,
        """with b as (select *,row_number() over(partition by thscode order by trade_date desc) n from daily_bars where trade_date between ?::date-180 and ?),
 a as (select thscode,max(trade_date) last_day,max(close) filter(n=1) latest,sum(turnover::decimal(22,2)) filter(n<=20) liquidity,count(*) cnt from b where n<=60 group by 1)
 select d.*,a.* exclude(thscode),f.* exclude(thscode,updated_at),f.updated_at risk_date from dim_stocks d left join a using(thscode) left join stock_fundamental_risks f on d.thscode=f.thscode where (? is null or code=?)""",
        day,
        day,
        code,
        code,
    )


def checks(r, s, day):
    listing = r["list_date"]
    tests = [
        ("board_allowed", "板块权限", r["board"] in boards(s)),
        (
            "is_st_or_delisting",
            "非 ST 或退市",
            not (
                r["is_st"]
                or r["is_delisting"]
                or "ST" in r["name"].upper()
                or "退" in r["name"]
            ),
        ),
        (
            "listing_days_ok",
            f"上市满 {s['min_listing_days']} 天",
            listing
            and (date.fromisoformat(day) - listing).days >= s["min_listing_days"],
        ),
        (
            "liquidity_ok",
            "近20日成交额达标",
            (r["cnt"] or 0) >= 20
            and r["liquidity"] >= 20 * D(s["min_avg_turnover_20d"]),
        ),
        (
            "earnings_ok",
            "财报盈利且无预亏",
            r["latest_net_profit"] is not None
            and r["latest_net_profit"] >= 0
            and not r["has_loss_warning"],
        ),
        ("risk_notice_ok", "近90日无立案或违规减持", r["has_regulatory_risk"] is False),
    ]
    return [
        dict(
            ruleKey=k,
            label=label,
            passed=bool(v),
            detail=label + ("，通过" if v else "，未通过或数据不足"),
        )
        for k, label, v in tests
    ]


def bars(m, code, day, n=120, adjust=False):
    data = rows(
        m,
        "select trade_date as date,open,high,low,close,volume,turnover from daily_bars where thscode=? and trade_date<=? order by trade_date desc limit ?",
        code,
        day,
        n + 59,
    )[::-1]
    if not data:
        return []
    actions = (
        rows(
            m,
            "select * from adjustment_factors where thscode=? and ex_date between ? and ? order by ex_date",
            code,
            data[0]["date"],
            day,
        )
        if adjust
        else []
    )
    return indicators(data, actions)[-n:]


def _batch_bars(m, thscodes, day, n=120):
    unique = list(dict.fromkeys(thscodes))
    if not unique:
        return {}
    need = n + 59
    lookback_days = max(540, need * 3)
    result = {}
    for group in batched(unique, 64):
        codes = list(group)
        history = defaultdict(list)
        actions = defaultdict(list)
        for b in rows(
            m,
            """select thscode,trade_date as date,open,high,low,close,volume,turnover
            from daily_bars where trade_date between ?::date - cast(? as integer) and ?
              and thscode in (select unnest(?::varchar[]))
            qualify row_number() over(partition by thscode order by trade_date desc)<=?
            order by thscode,trade_date""",
            day,
            lookback_days,
            day,
            codes,
            need,
        ):
            history[b.pop("thscode")].append(b)
        min_date = min(
            (seq[0]["date"] for seq in history.values() if seq),
            default=None,
        )
        if min_date is not None:
            for action in rows(
                m,
                "select * from adjustment_factors where ex_date between ? and ? and thscode in (select unnest(?::varchar[])) order by ex_date",
                min_date,
                day,
                codes,
            ):
                actions[action["thscode"]].append(action)
        for code in codes:
            seq = history.get(code)
            if seq:
                first_date = seq[0]["date"]
                rel_actions = [
                    a for a in actions.get(code, []) if a["ex_date"] >= first_date
                ]
                result[code] = indicators(seq, rel_actions)[-n:]
    return result


def indicators(data, actions, latest_only=False):
    for j, b in enumerate(data):
        for a in actions:
            if b["date"] >= a["ex_date"]:
                continue
            d, bonus, ratio, price = [
                D(str(a[k]))
                for k in (
                    "dividend_per_share",
                    "per_share_bonus",
                    "allotment_ratio",
                    "allotment_price",
                )
            ]
            for k in ("open", "high", "low", "close"):
                b[k] = (D if latest_only else float)(
                    money((D(str(b[k])) - d + ratio * price) / (1 + bonus + ratio))
                )
        b["date"] = str(b["date"])
        if latest_only and j != len(data) - 1:
            continue
        for w in (5, 10, 20, 60):
            if j >= w - 1:
                b["ma" + str(w)] = (D if latest_only else float)(
                    money(sum(D(str(v["close"])) for v in data[j + 1 - w : j + 1]) / w)
                )
    return data


def pattern(b, board):
    if len(b) < 60:
        return None
    v = b[-1]
    p = D(str(v["close"]))
    prev = D(str(b[-2]["close"]))
    rate = D({"MAIN": "1.1", "CHINEXT": "1.2", "STAR": "1.2", "BSE": "1.3"}[board])
    if p > D(str(b[-4]["close"])) * D("1.22") or (
        p >= D(money(prev * rate)) and prev >= D(money(D(str(b[-3]["close"])) * rate))
    ):
        return None
    box = b[-21:-1]
    vol = sum(D(str(i["volume"])) for i in box) / 20
    if not vol:
        return None
    if (
        p > D(str(v["ma20"])) > D(str(v["ma60"]))
        and v["close"] >= v["open"]
        and sum(D(str(i["volume"])) for i in b[-3:]) < 3 * vol
        and any(
            D(".98") <= p / D(str(v[k])) <= D("1.03") for k in ("ma5", "ma10", "ma20")
        )
    ):
        return "PULLBACK"
    high = max(D(str(i["high"])) for i in box)
    if (
        high <= min(D(str(i["low"])) for i in box) * D("1.18")
        and p > high
        and D("1.3") <= D(str(v["volume"])) / vol <= D("2.8")
        and D("1.02") <= p / prev <= D("1.06")
    ):
        return "BREAKOUT"
    return "WATCHING"


def assess(c, code, run=None):
    r = stock(code)
    run = (
        one(c, "select * from funnel_runs where id=?", run)
        if run
        else one(c, "select * from funnel_runs order by id desc")
    )
    day = run.get("trade_date", today())
    stored = one(
        c,
        "select l1_checks_json rules from funnel_candidates where run_id=? and code=? union all select failed_rules_json from funnel_l1_rejections where run_id=? and code=?",
        run.get("id"),
        code,
        run.get("id"),
        code,
    )
    with market() as m:
        rules = (
            json.loads(stored["rules"])
            if stored
            else checks(universe(m, day, code)[0], settings(c), day)
        )
    return r | dict(rules=rules, overallPassed=all(i["passed"] for i in rules))


def run_view(r):
    return (
        dto(r) | dict(activeBoards=json.loads(r["active_boards_json"])) if r else None
    )


def latest(c):
    return run_view(one(c, "select * from funnel_runs order by id desc"))


def begin(r, trigger="MANUAL"):
    if not lock.acquire(False):
        raise Error("run", "已有选股任务正在运行", "TASK_CONFLICT", 409)
    try:
        explicit = r.get("trade_date")
        day = explicit or resolve_trade_date()
        if day > today():
            raise Error("tradeDate", "不可晚于今日")
        with db(True) as c:
            insert(
                c,
                "funnel_runs",
                dict(
                    trade_date=day,
                    trigger_type=trigger,
                    status="RUNNING",
                    temperature_level=snapshot(c).get("level", "RED"),
                    active_boards_json=dumps(boards(settings(c))),
                    started_at=stamp(),
                    kronos_device="skipped",
                ),
            )
            return latest(c)
    except Exception:
        lock.release()
        raise


def execute(run, sync=True, explicit_date=True):
    start = time.monotonic()
    try:
        if explicit_date:
            fields = screen(run["id"], run["tradeDate"], sync)
        else:
            fields = screen(run["id"], run["tradeDate"], sync, explicit_date=False)
    except StageError as exc:
        msg = f"[{exc.stage}] {sanitize(exc.detail)}"
        _LOG.error(
            "选股失败 run_id=%s trade_date=%s [%s] %s",
            run["id"],
            run["tradeDate"],
            exc.stage,
            sanitize(exc.detail),
        )
        fields = dict(status="FAILED", error_message=msg)
    except Exception as exc:
        _LOG.error(
            "选股失败 run_id=%s trade_date=%s stage=funnel:screen exception=%s",
            run["id"],
            run["tradeDate"],
            type(exc).__name__,
        )
        fields = dict(
            status="FAILED",
            error_message=f"[funnel:screen] 行情、配置或选股计算异常（{type(exc).__name__}）",
        )
    try:
        with db(True) as c:
            update(
                c,
                "funnel_runs",
                fields
                | dict(duration_sec=time.monotonic() - start, finished_at=stamp()),
                "id=?",
                run["id"],
            )
        return fields["status"]
    finally:
        lock.release()


def screen(i, day, sync, explicit_date=True):
    requested_day = day
    with db() as c:
        s = settings(c)
        cash = ledger.overview(c)["availableCash"]
        watch = {r["code"]: r for r in rows(c, "select * from watchlist_items")}
        level = one(
            c,
            "select level from market_temperature_snapshots where trade_date=? and snapshot_phase='EOD'",
            day,
        ).get("level")

    if sync:
        if ths.sync is ths._DEFAULT_SYNC:
            day, main, streak, limits = ths.sync_with_fallback(
                day, allow_fallback=not explicit_date
            )
        else:
            try:
                main, streak, limits = ths.sync(day)
            except StageError:
                raise
            except Exception as exc:
                raise StageError(
                    "eod_sync:daily_bars", f"{type(exc).__name__}: {exc}"
                ) from None
            if not explicit_date:
                with market() as m:
                    has_day = m.execute(
                        "select count(*) from daily_bars where trade_date=?", [day]
                    ).fetchone()[0]
                    if not has_day:
                        latest_bar_day = m.execute(
                            "select max(trade_date) from daily_bars where trade_date<=?",
                            [day],
                        ).fetchone()[0]
                        if latest_bar_day is not None:
                            day = str(latest_bar_day)
        if day != requested_day:
            with db(True) as c:
                update(c, "funnel_runs", dict(trade_date=day), "id=?", i)
                level = one(
                    c,
                    "select level from market_temperature_snapshots where trade_date=? and snapshot_phase='EOD'",
                    day,
                ).get("level")
        with db(True) as c:
            insert(
                c,
                "system_job_logs",
                dict(
                    job_name="job_eod_sync",
                    trade_date=day,
                    status="SUCCESS",
                    summary="收盘行情同步完成",
                    created_at=stamp(),
                ),
            )
        if day == today():
            from . import sentinel

            if db_mod.now().strftime("%H:%M") >= "15:15":
                sentinel.settle_paper_close(day, force_refresh=True)
    else:
        if not explicit_date:
            with market() as m:
                has_day = m.execute(
                    "select count(*) from daily_bars where trade_date=?", [day]
                ).fetchone()[0]
                if not has_day:
                    latest_bar_day = m.execute(
                        "select max(trade_date) from daily_bars where trade_date<=?",
                        [day],
                    ).fetchone()[0]
                    if latest_bar_day is not None:
                        day = str(latest_bar_day)
            if day != requested_day:
                with db(True) as c:
                    update(c, "funnel_runs", dict(trade_date=day), "id=?", i)
                    level = one(
                        c,
                        "select level from market_temperature_snapshots where trade_date=? and snapshot_phase='EOD'",
                        day,
                    ).get("level")

    with market() as m:
        if not sync:
            main, streak, limits = ths.leaders(m, day, set()), set(), None
        if temp := closing(m, s, day, limits):
            with db(True) as c:
                level = save_temp(c, s, temp)

        universe_rows = universe(m, day)

        # Stage 1: Local DuckDB static L1 + L2 wave-pattern pre-screen to converge shortlist.
        static_passed_map = {}
        bars_needed = []
        for a in universe_rows:
            code, th = a["code"], a["thscode"]
            static_ok = all(t["passed"] for t in checks(a, s, day)[:4])
            static_passed_map[code] = static_ok
            if not a["latest"] or str(a["last_day"]) != day:
                continue
            if code in watch:
                bars_needed.append(th)
            elif static_ok and level != "RED" and th in main and th not in streak:
                bars_needed.append(th)

        bars_by_th = _batch_bars(m, bars_needed, day, 120)
        kind_by_code = {}
        l2_system = []
        for a in universe_rows:
            code, th = a["code"], a["thscode"]
            b = bars_by_th.get(th)
            if not b:
                continue
            kind = pattern(b, a["board"]) if th not in streak else None
            kind_by_code[code] = kind
            if (
                static_passed_map.get(code)
                and level != "RED"
                and th in main
                and kind in ("PULLBACK", "BREAKOUT")
            ):
                _, sector_score = main[th]
                l2_system.append(
                    (
                        sector_score,
                        1 if kind == "PULLBACK" else 0,
                        D(str(a["liquidity"] or 0)),
                        code,
                    )
                )

        l2_system.sort(key=lambda item: (-item[0], -item[1], -item[2], item[3]))
        shortlist_codes = {item[3] for item in l2_system[:SHORTLIST_LIMIT]} | set(watch)

        # Stage 2: Remote fundamentals/notices ONLY for uncached shortlist stocks.
        remote_fund_failed = set()
        if sync:
            need_remote = [
                a["thscode"]
                for a in universe_rows
                if a["code"] in shortlist_codes and str(a["risk_date"]) != day
            ]
            if need_remote:
                try:
                    failed = ths.fundamentals(m, need_remote, day)
                    if isinstance(failed, (set, list, tuple)):
                        remote_fund_failed.update(failed)
                except StageError:
                    raise
                except Exception as exc:
                    raise StageError(
                        "funnel:fundamentals", f"{type(exc).__name__}: {exc}"
                    ) from None
                universe_rows = universe(m, day)
            for a in universe_rows:
                if a["code"] in shortlist_codes and str(a["risk_date"]) != day:
                    a["latest_net_profit"] = a["has_regulatory_risk"] = None

        # Stage 3: Kronos future dates (extrapolate weekdays if official calendar ends at today).
        dates = future_trading_days(m, day, s["kronos_pred_days"])

        selected = []
        rejected = []
        passed = 0
        for a in universe_rows:
            code, th = a["code"], a["thscode"]
            rules = checks(a, s, day)
            static_ok = all(t["passed"] for t in rules[:4])
            if not static_ok:
                ok = False
                rejected.append((i, code, th, a["name"], a["board"], dumps(rules)))
            elif code in shortlist_codes:
                ok = all(t["passed"] for t in rules)
                if not ok:
                    rejected.append((i, code, th, a["name"], a["board"], dumps(rules)))
            else:
                explicit_fund_fail = (
                    a["has_loss_warning"] is True
                    or a["has_regulatory_risk"] is True
                    or (
                        a["latest_net_profit"] is not None
                        and a["latest_net_profit"] < 0
                    )
                )
                ok = not explicit_fund_fail
                if not ok:
                    rejected.append((i, code, th, a["name"], a["board"], dumps(rules)))
            passed += int(ok)

            if code not in shortlist_codes:
                continue
            if (not ok or th not in main or level == "RED") and code not in watch:
                continue
            if not a["latest"] or str(a["last_day"]) != day:
                continue
            b = bars_by_th.get(th) or bars(m, th, day, 120, True)
            kind = kind_by_code.get(
                code, pattern(b, a["board"]) if th not in streak else None
            )
            system = (
                ok
                and level != "RED"
                and th in main
                and kind in ("PULLBACK", "BREAKOUT")
            )
            if not system and code not in watch:
                continue
            sector, score = main.get(th, ("", 0))
            w = watch.get(code, {})
            src = ("BOTH" if system else "WATCHLIST") if w else "SYSTEM"
            entry = dict(
                run_id=i,
                trade_date=day,
                code=code,
                thscode=th,
                name=a["name"],
                board=a["board"],
                sector_name=sector,
                source=src,
                pattern_type=kind or "WATCHING",
                board_allowed=rules[0]["passed"],
                latest_close=money(a["latest"]),
                intraday_watch_enabled=w.get("intraday_watch_enabled", True),
                l1_checks_json=dumps(rules),
            )
            selected.append((score, entry, b, ok and kind is not None, w))

    with db(True) as c:
        c.executemany("insert into funnel_l1_rejections values (?,?,?,?,?,?)", rejected)
    selected.sort(key=lambda v: -v[0])
    system_codes = {
        v[1]["code"]
        for v in [x for x in selected if x[1]["source"] != "WATCHLIST"][:25]
    }
    selected = [v for v in selected if v[1]["code"] in system_codes or v[4]]
    predictions = predict.run(
        [
            dict(code=e["code"], bars=b, dates=dates)
            for _, e, b, _, _ in selected
            if len(dates) == s["kronos_pred_days"] and len(b) >= 120
        ],
        s["kronos_model_tier"],
    )
    device = "skipped"
    qualified = []
    for _, e, _, ok, w in selected:
        pred = predictions.get(e["code"], {})
        close = D(e["latest_close"])
        low = D(w.get("custom_buy_low") or money(close * D(".98")))
        high = D(w.get("custom_buy_high") or close)
        if not w.get("custom_buy_high"):
            high = max(high, low)
        if not w.get("custom_buy_low"):
            low = min(low, high)
        mid = D(money((low + high) / 2))
        stop = D(
            w.get("custom_stop_loss")
            or money(mid * (1 - D(s["default_stop_loss_pct"]) / 100))
        )
        e.update(
            kronos_status=pred.get("status", "UNAVAILABLE"),
            buy_low=money(low),
            buy_high=money(high),
            buy_mid=money(mid),
            stop_loss_price=money(stop),
            stop_loss_pct=ledger.pct(mid - stop, mid),
            tier="WATCHLIST_ONLY" if w else "FILTERED_L3",
            target_price=None,
            rr_ratio=None,
        )
        if e["kronos_status"] != "OK":
            continue
        device = pred["device"]
        target = D(str(pred["target"]))
        cache_prediction(e, day, s, pred)
        ratio = raw_rr(mid, stop, target)
        e.update(
            target_price=money(target),
            target_gain_pct=ledger.pct(target - mid, mid),
            rr_ratio=money(ratio) if ratio is not None else None,
        )
        if (
            not ok
            or not ratio
            or level not in ("GREEN", "YELLOW")
            or level == "YELLOW"
            and e["pattern_type"] != "PULLBACK"
        ):
            continue
        if ratio >= D(s["min_rr_ratio"]):
            qualified.append((ratio, e))
        elif ratio >= D("1.5"):
            e["tier"] = "NEAR_MISS"
    top = [e for _, e in sorted(qualified, key=lambda pair: -pair[0])[:5]]
    for e in top:
        n, total = size(s, cash, D(e["buy_mid"]))
        e.update(
            tier="TOP_PICK",
            suggested_shares=n,
            suggested_amount=total,
            capital_insufficient=n < 100,
        )
    candidates = [v[1] for v in selected]
    with ThreadPoolExecutor(4) as pool:
        summaries = list(pool.map(lambda e: config.summary(s, e), candidates))
    with db(True) as c:
        for e, words in zip(candidates, summaries, strict=False):
            insert(c, "funnel_candidates", e | words)
    gaps = []
    if not level:
        gaps.append("行情温度")
    if not universe_rows or not any(str(a["last_day"]) == day for a in universe_rows):
        gaps.append("当日日K")
    if watch.keys() - {e["code"] for e in candidates}:
        gaps.append("自选日K")
    if any(e["kronos_status"] != "OK" for e in candidates):
        gaps.append("模型预测")
    if any(
        a["code"] in shortlist_codes
        and (
            str(a["risk_date"]) != day
            or a["has_regulatory_risk"] is None
            or a["thscode"] in remote_fund_failed
        )
        and all(t["passed"] for t in checks(a, s, day)[:4])
        for a in universe_rows
    ):
        gaps.append("财报或风险公告")
    partial = bool(gaps)
    return dict(
        trade_date=day,
        status="PARTIAL" if partial else "SUCCESS",
        temperature_level=level or "RED",
        n0_universe=len(universe_rows),
        n1_after_l1=passed,
        n2_after_l2=len(selected),
        n3_after_kronos=len(qualified),
        n4_final_top=len(top),
        kronos_device=device,
        llm_degraded=any(a["summary_source"] == "RULE_TEMPLATE" for a in summaries),
        error_message="缺少" + "、".join(gaps) if partial else None,
    )


def cache_prediction(e, day, s, pred):
    device = pred["device"]
    target = D(str(pred["target"]))
    with db(True) as c:
        args = (e["code"], day, s["kronos_model_tier"], s["kronos_pred_days"])
        old = one(
            c,
            "select id from kronos_predictions where code=? and as_of_date=? and model_tier=? and pred_days=?",
            *args,
        )
        fields = dict(
            code=e["code"],
            thscode=e["thscode"],
            as_of_date=day,
            model_tier=args[2],
            pred_days=args[3],
            sample_paths=pred["paths"],
            device_used=device,
            points_json=dumps(pred["points"]),
            median_target_price=str(target),
            risk_floor_price=money(min(p["lowerBand"] for p in pred["points"])),
            inference_ms=pred["ms"],
        )
        if old:
            update(c, "kronos_predictions", fields, "id=?", old["id"])
        e["kronos_prediction_id"] = old.get("id") or insert(
            c, "kronos_predictions", fields
        )
