import json
from datetime import timedelta

from . import backtest, funnel, ledger, news, radar, sentinel
from . import v3_engine as v3
from .db import (
    D,
    Error,
    boards,
    dto,
    format_price,
    insert,
    market,
    money,
    now,
    one,
    price_amount,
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
    records = rows(
        c,
        f"select * from funnel_candidates where run_id=({q}) order by cast(rr_ratio as real) desc",
        *args,
    )
    if not records:
        return []
    profiles = {
        e["code"]: e
        for e in rows(
            c,
            "select * from v3_candidate_profiles where run_id=?",
            records[0]["run_id"],
        )
    }
    for e in records:
        e.update(profiles.get(e["code"], {}))
    return sorted(
        records,
        key=lambda e: (
            e.get("stage_status") != "FINAL_SELECTED",
            -e.get("s_final", 0),
            -e.get("s_track", 0),
        ),
    )


def candidate(e):
    if not e.get("stage_status"):
        return dto(e)
    return dto(e) | dict(
        pickStyle=e["final_style"],
        noticeTitles=json.loads(e["notice_titles_json"]),
        scoreBreakdown=json.loads(e["score_breakdown_json"]),
    )


def switch(c, r):
    style = r["strategy_style"]
    v3.save(c, dict(strategy_style=style))
    run = one(
        c,
        "select f.* from funnel_runs f join v3_run_meta m on f.id=m.run_id where status in ('SUCCESS','PARTIAL') order by id desc",
    )
    meta = one(c, "select * from v3_run_meta where run_id=?", run.get("id"))
    active = bool(meta and r.get("recalculate_now", True))
    top = []
    if active:
        entries = rows(
            c,
            "select f.*,p.* from funnel_candidates f join v3_candidate_profiles p using(run_id,code) where f.run_id=?",
            run["id"],
        )
        pool = [e for e in entries if e["in_wide_net"]]
        engine = settings(c) | v3.read(c)
        v3.wide(
            pool,
            engine | dict(wide_net_size=max(engine["wide_net_size"], len(pool))),
            True,
        )
        for e in pool:
            if e["stage_status"] == "LOW_RR" and not e["preliminary_reason"]:
                e["passed_preliminary"] = True
        top = v3.finalize(
            entries,
            engine,
            run["temperature_level"],
            meta["llm_degraded"],
        )
        meta.update(active_style=style)
        v3.persist(c, entries, meta, True)
        update(c, "funnel_runs", dict(n4_final_top=len(top)), "id=?", run["id"])
        run = funnel.run_view(
            one(
                c,
                "select f.*,m.* from funnel_runs f join v3_run_meta m on m.run_id=f.id where f.id=?",
                run["id"],
            )
        )
    return dict(
        strategyStyle=style,
        recalculated=active,
        llmCallsUsed=0,
        message="已按最新风格重算" if active else "已保存风格",
        run=run if active else None,
        topCandidates=[candidate(e) for e in top if not e["removed_from_today"]],
    )


def dashboard(c):
    temp = funnel.snapshot(c)
    picks = candidates(c)
    red = temp.get("level") == "RED"
    allowed = boards(settings(c))
    top = [
        candidate(p)
        for p in picks
        if temp
        and p["board"] in allowed
        and not p["removed_from_today"]
        and (
            p["tier"] == "TOP_PICK"
            or red
            and not p.get("stage_status")
            and p["tier"] == "NEAR_MISS"
        )
    ]
    summary = one(
        c,
        "select m.*,f.trade_date from v3_run_meta m join funnel_runs f on f.id=m.run_id where status in ('SUCCESS','PARTIAL') order by f.id desc",
    )
    return dict(
        activeStyle=v3.read(c)["strategy_style"],
        redTrialBanner="红灯防守期，仅轻仓试错，切忌重仓追高" if red else None,
        latestRunSummary=dto(summary) | dict(quotaLabel=f"精选 {len(top)} 只")
        if summary
        else None,
        temperature=dto(temp) if temp else None,
        sentinel=sentinel.status(c),
        positions=ledger.overview(c)["positions"],
        topCandidates=top,
        nearMissCount=sum(p["tier"] == "NEAR_MISS" for p in picks),
        candidateEmptyReason="MARKET_RED"
        if red and not any(p.get("redTrialMode") for p in top)
        else None
        if top
        else "NOT_RUN_YET"
        if not temp
        else "NO_QUALIFIED_STOCK"
        if funnel.latest(c)
        else "NOT_RUN_YET",
        globalMacro=radar.latest_macro_summary(c),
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
    profile = one(
        c,
        "select * from v3_candidate_profiles where code=? and run_id=?",
        code,
        e.get("run_id"),
    )
    pe = risk.get("pe_ttm")
    return (
        info
        | dict(
            boardAllowed=info["board"] in boards(settings(c)),
            aiCommitteeArchive=candidate(profile) if profile else None,
            **(
                {
                    k: candidate(profile)[k]
                    for k in (
                        "pickStyle",
                        "stopAnchorSource",
                        "targetFormulaNote",
                        "kronosP20",
                        "kronosP50",
                        "kronosP80",
                        "techSupportPrice",
                    )
                }
                if profile
                else {}
            ),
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
            newsList=list(news.items(info["thscode"])),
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
            r[k] = format_price(price_amount(v, k, "有效价格"))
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
        data = [candidate(e) for e in candidates(c, q.get("tradeDate"))]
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
    elif kind == "PaperTrades":
        data = [
            dto(row)
            for row in rows(
                c, "select * from paper_trades order by trade_date desc,id desc"
            )
        ]
    elif kind == "Backtests":
        p, n = q["page"], q["pageSize"]
        table, ordering, convert = "backtest_runs", "id desc", backtest.view
        total = c.execute("select count(*) from " + table).fetchone()[0]
        page = rows(
            c,
            f"select * from {table} order by {ordering} limit ? offset ?",
            n,
            min(total, (p - 1) * n),
        )
        return dict(
            items=[convert(row) for row in page], page=p, pageSize=n, total=total
        )
    elif kind == "BacktestTrades":
        require(one(c, "select id from backtest_runs where id=?", q["runId"]))
        data = [
            dto(r)
            for r in rows(
                c,
                "select * from backtest_trades where run_id=? order by id",
                q["runId"],
            )
        ]
    else:
        data = []
    engine = v3.read(c)
    threshold = (
        D(engine["min_rr_" + engine["strategy_style"].lower()])
        if kind == "ScreenerCandidates"
        else D(settings(c)["min_rr_ratio"])
    )

    def match(x):
        if (
            q.get("keyword", "").lower()
            not in " ".join(
                x.get(k) or ""
                for k in ("code", "name", "sectorName", "plainAdvice", "title")
            ).lower()
        ):
            return False
        for key, field in dict(
            pickStyles="pickStyle",
            stageStatuses="stageStatus",
            pickStyle="pickStyle",
            sources="source",
            patterns="patternType",
            sectors="sectorName",
            tier="tier",
            levels="level",
            signalTypes="signalType",
            pushStatuses="pushStatus",
            queueTypes="queueType",
            queueType="queueType",
            code="code",
        ).items():
            if q.get(key) and x.get(field) not in q[key].split(","):
                return False
        if (
            q.get("wideNetOnly")
            and not x.get("inWideNet")
            or q.get("catalystOnly")
            and not x.get("catalystMatched")
        ):
            return False
        if q.get("minRrOnly") and D(x.get("rrRatio") or "0") < threshold:
            return False
        pnl = D(x.get("realizedNetPnl") or x.get("netPnl") or 0)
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
        return workbook(kind, result)
    p, n = q.get("page", 1), q.get("pageSize", 50)
    out = dict(items=result[(p - 1) * n : p * n], page=p, pageSize=n, total=len(result))
    if kind == "ScreenerCandidates":
        out.update(availableSectors=sectors)
    return out


SHEETS = {
    "ScreenerCandidates": (
        "选股候选池",
        "tradeDate code name board sectorName source patternType tier boardAllowed latestClose buyLow buyHigh buyMid stopLossPrice stopLossPct targetPrice targetGainPct rrRatio suggestedShares suggestedAmount capitalInsufficient kronosStatus summarySource plainWhyFocus plainRiskTips plainTomorrowPlan intradayWatchEnabled removedFromToday pickStyle stageStatus sTrack sKronos sAi sFinal stopAnchorSource aiVetoReason",
        "交易日 代码 名称 板块 所属行业 来源 形态 层级 板块允许 收盘价 低吸下限 低吸上限 低吸均价 止损价 止损比例 目标价 预期涨幅 盈亏比 建议股数 建议金额 资金不足 预测状态 点评来源 关注原因 风险提示 次日计划 盘中盯盘 今日移除 风格 阶段 赛道分 空间分 终审分 综合分 止损锚点 否决理由",
    ),
    "Alerts": (
        "盯盘警报流水",
        "triggeredAt code name level queueType signalType triggerPrice referencePrice t1SellableShares t1FrozenShares title plainAdvice pushStatus retryCount errorDetail",
        "触发时间 代码 名称 级别 队列 信号 触发价 参考价 可卖股数 冻结股数 标题 建议 推送状态 重试次数 错误详情",
    ),
    "PortfolioTrades": (
        "实盘交割单",
        "tradeDate code name board side price shares grossAmount commission transferFee stampDuty totalFee realizedNetPnl stopLossPrice targetProfitPrice note",
        "交易日 代码 名称 板块 方向 成交价 股数 成交额 佣金 过户费 印花税 总税费 已实现净盈亏 止损价 目标价 备注",
    ),
    "PaperTrades": (
        "模拟仓交割单",
        "tradeDate code name side price shares grossAmount totalFee realizedNetPnl returnPct pickStyle entryTempLevel stopLossPrice",
        "日期 代码 名称 方向 成交价 股数 金额 税费 净盈亏 收益率 风格 入场温度 止损价",
    ),
    "BacktestTrades": (
        "历史回测明细",
        "code name buyDate buyPrice sellDate sellPrice shares sellReason totalFee netPnl returnPct pickStyle entryTempLevel stopLossPrice",
        "代码 名称 买入日期 买入价 卖出日期 卖出价 股数 卖出原因 双边税费 净盈亏 收益率（%） 风格 入场温度 止损价",
    ),
    "RadarCommodities": (
        "商品涨价与去库雷达",
        "tradeDate symbol name marketSourceLabel latestPrice unit change1dPct change5dPct is60dHigh receipt5dChangePct basisLabel resonanceLabel benefitSectors pressureSectors holdingRelated dataDelayed updatedAt",
        "交易日 代码 品种名称 市场来源 最新价 单位 当日涨跌(%) 近5日涨跌(%) 60日新高 5日仓单变化(%) 基差状态 共振等级 受益板块 承压板块 关联持仓 数据延迟 更新时间",
    ),
    "RadarEvents": (
        "产业催化事件流",
        "tradeDate publishedAt tier sourceTypeLabel sourceName zhTitle originalTitle anchoredSectors crowdingLabel holdingRelated bookmarked riskFoldedCount llmDegraded pushStatus",
        "交易日 发布时间 事件等级 渠道类型 来源名称 中文标题 原始标题 锚定板块 拥挤度阶段 关联持仓 已收藏 折叠风险股数 大模型降级 推送状态",
    ),
    "RadarSandboxHistory": (
        "投研推演沙盘复盘台账",
        "createdTradeDate createdAt zhTitle inputPreview anchoredSectors crowdingLabel top3Stocks ret1dSector ret1dTop3 ret3dSector ret3dTop3 ret5dSector ret5dTop3 ret10dSector ret10dTop3 llmDegraded",
        "推演日期 创建时间 推演标题 输入摘要 锚定板块 拥挤度阶段 前3核心股 1日板块(%) 1日Top3(%) 3日板块(%) 3日Top3(%) 5日板块(%) 5日Top3(%) 10日板块(%) 10日Top3(%) 大模型降级",
    ),
}
LABELS = dict(
    LURK="低位潜伏",
    YELLOW="黄灯",
    FINAL_SELECTED="终审入选",
    FINAL_ELIMINATED="终审淘汰",
    PRELIMINARY_ELIMINATED="初审淘汰",
    VETOED="否决",
    LOW_RR="盈亏比不足",
    SECTOR_CAP_REPLACED="板块递补",
    MAIN="主板",
    CHINEXT="创业板",
    STAR="科创板",
    BSE="北交所",
    SYSTEM="系统",
    WATCHLIST="自选",
    BOTH="系统及自选",
    PULLBACK="缩量回踩",
    BREAKOUT="放量突破",
    WATCHING="观察中",
    TOP_PICK="精选",
    NEAR_MISS="接近达标",
    WATCHLIST_ONLY="仅自选",
    FILTERED_L3="第三层筛除",
    OK="正常",
    UNAVAILABLE="不可用",
    SKIPPED="跳过",
    LLM="大模型",
    RULE_TEMPLATE="规则模板",
    RED="红色",
    GREEN="绿色",
    BLUE="蓝色",
    ORANGE="橙色",
    PORTFOLIO="实盘",
    MARKET="大盘",
    BRIEF="简报",
    DELIVERED="已送达",
    SUPPRESSED="重复抑制",
    MUTED="已静默",
    FAILED="失败",
    SKIPPED_NO_WEBHOOK="未配置机器人",
    BUY="买入",
    SELL="卖出",
    STOP_LOSS="铁律止损",
    TARGET_PROFIT="目标止盈",
    TIME_STOP="时间止损",
    TRAILING_STOP="移动止盈",
    LIMIT_DOWN_NEXT_OPEN="跌停后开板",
    MARKET_RED="大盘红灯",
    NEGATIVE_NEWS="利空消息",
    POSITIVE_NEWS="利好消息",
    LOW_BUY="低吸买点",
    BREAKOUT_BUY="突破买点",
    EX_DIVIDEND="除权折算",
    BRIEF_PREMARKET="盘前简报",
    BRIEF_CLOSE="收盘简报",
    BRIEF_PLAN="次日计划",
    OPS_QUOTES="行情中断",
    OPS_JOB_FAILED="任务失败",
    OPS_NAS_BACKUP_FAILED="网络备份失败",
    RADAR="产业雷达",
    RADAR_S_TIER="S级产业催化",
    RADAR_HOLDING_COMMODITY="持仓商品异动",
    RADAR_HOLDING_UNLOCK="持仓解禁预警",
    RADAR_HOLDING_RISK="持仓风向预警",
    RADAR_HOLDING_EARNINGS="持仓财报盲盒",
    NOT_PUSHED="未推送",
    SKIPPED_DAILY_LIMIT="已达日上限不推送",
    S="S级",
    A="A级",
    B="B级",
)


def workbook(kind, records):
    import tempfile
    from urllib.parse import quote

    import openpyxl
    from fastapi.responses import StreamingResponse

    name, keys, labels = SHEETS[kind]
    book = openpyxl.Workbook(write_only=True)
    sheet = book.create_sheet(name)
    sheet.append(labels.split())

    def cell(k, v):
        if v is None:
            return None
        if isinstance(v, list):
            return "、".join(str(x) for x in v)
        if k in (
            "boardAllowed",
            "intradayWatchEnabled",
            "capitalInsufficient",
            "removedFromToday",
            "is60dHigh",
            "holdingRelated",
            "dataDelayed",
            "bookmarked",
            "llmUsed",
            "llmDegraded",
        ):
            return "是" if v else "否"
        if k in (
            "board",
            "source",
            "patternType",
            "tier",
            "kronosStatus",
            "summarySource",
            "level",
            "queueType",
            "signalType",
            "pushStatus",
            "side",
            "sellReason",
            "pickStyle",
            "entryTempLevel",
            "stageStatus",
        ):
            return LABELS.get(v, "其他")
        if isinstance(v, str) and v.startswith("="):
            return "'" + v
        return v

    for row in records:
        sheet.append([cell(k, row.get(k)) for k in keys.split()])
    out = tempfile.SpooledTemporaryFile(max_size=1024 * 1024)
    book.save(out)
    out.seek(0)

    def chunks():
        with out:
            while chunk := out.read(65536):
                yield chunk

    filename = quote(name + "_" + today().replace("-", "") + ".xlsx")
    return StreamingResponse(
        chunks(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename*=UTF-8''" + filename},
    )
