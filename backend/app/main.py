import json
import logging
import os
import subprocess
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import psutil
import yaml
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse, JSONResponse, Response
from jsonschema import Draft202012Validator, FormatChecker
from starlette.concurrency import run_in_threadpool

from . import (
    backtest,
    backup_service,
    config,
    funnel,
    ledger,
    paper,
    radar,
    sentinel,
    v3_engine,
    views,
)
from . import db as db_mod
from .adapters import radar_sources, ths
from .db import (
    DOC,
    ROOT,
    TZ,
    Error,
    db,
    dto,
    init,
    market,
    one,
    require,
    rows,
    settings,
    snake,
    stamp,
    today,
    update,
)

for name in ("httpx", "httpcore"):
    logging.getLogger(name).disabled = True
    logging.getLogger(name).propagate = False
contract = yaml.safe_load((DOC / "openapi.yaml").read_text())
schemas = contract["components"]["schemas"]
device = "cpu"


def probe():
    global device
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import torch;print(torch.backends.mps.is_available())",
            ],
            capture_output=True,
            timeout=25,
        )
        device = "mps" if result.stdout.strip() == b"True" else "cpu"
    except Exception:
        device = "cpu"


@asynccontextmanager
async def lifespan(app):
    init()
    with db(True) as c:
        c.execute(
            "update funnel_runs set status='FAILED',error_message='服务重启' where status='RUNNING'"
        )
        c.execute(
            "update backtest_runs set status='FAILED',error_message='服务重启',finished_at=? where status in ('RUNNING','PENDING')",
            (stamp(),),
        )
        c.execute(
            "update radar_runs set status='FAILED',error_message='服务重启',finished_at=? where status='RUNNING'",
            (stamp(),),
        )
        c.execute(
            "update radar_kronos_tasks set status='FAILED',error_message='服务重启',finished_at=? where status in ('PENDING','RUNNING')",
            (stamp(),),
        )
    scheduler = AsyncIOScheduler(timezone=TZ)
    if os.getenv("MY_STOCK_SCHEDULER", "1") != "0":
        scheduler.add_job(
            sentinel.poll, "interval", seconds=5, coalesce=True, misfire_grace_time=None
        )
        scheduler.add_job(
            sentinel.tick,
            "interval",
            seconds=20,
            coalesce=True,
            misfire_grace_time=None,
        )
        scheduler.start()
    threading.Thread(target=probe, daemon=True).start()
    try:
        yield
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=True)


app = FastAPI(lifespan=lifespan)
app.openapi = lambda: contract


def sync_at(c):
    return one(
        c,
        "select created_at from system_job_logs where job_name='job_eod_sync' and status='SUCCESS' order by id desc",
    ).get("created_at")


def health():
    sql = duck = "DOWN"
    llm = "UNCONFIGURED"
    latest = None
    try:
        with db() as c:
            llm = sentinel.llm_status(settings(c))
            latest = sync_at(c)
            sql = "UP"
    except Exception:
        pass
    if db_mod.is_market_ingesting() and (db_mod.data() / "market.duckdb").exists():
        duck = "UP"
    else:
        try:
            with market() as m:
                m.execute("select 1 from dim_stocks limit 1")
                duck = "UP"
        except Exception:
            pass
    return dict(
        status="UP"
        if sql == duck == "UP" and sentinel.router.state == "PRIMARY_THS"
        else "DEGRADED",
        version=contract["info"]["version"],
        sqliteStatus=sql,
        duckdbStatus=duck,
        residentMemoryMb=round(psutil.Process().memory_info().rss / 1048576, 2),
        kronosDevice=device,
        launchdAutoStart=any(
            (Path.home() / "Library/LaunchAgents").glob("*my_stock*.plist")
        ),
        latestDailySyncAt=latest,
        quoteSourceState=sentinel.router.state,
        llmStatus=llm,
    )


def connectivity(c, op, r):
    start = time.monotonic()
    s = settings(c) | r
    config.urls(s)
    if op == "testDatasource":

        def test(f):
            try:
                return bool(f(["600519.SH"]))
            except Exception:
                return False

        a, b = test(ths.snapshot), test(ths.eastmoney)
        return dict(
            thsOk=a,
            akshareOk=b,
            thsMessage="正常" if a else "同花顺不可用",
            akshareMessage="正常" if b else "东财不可用",
            latestDailySyncAt=sync_at(c),
        )
    try:
        if op == "testLlm":
            ok = bool(config.llm(s, "请回复正常"))
        elif op == "testDingtalk":
            ok = config.ding(
                s, "连通测试", "测试消息 [查看工作台](" + s["intranet_base_url"] + ")"
            )
        else:
            ok = config.writable(s["nas_backup_dir"])
    except Exception:
        ok = False
    return dict(
        ok=ok,
        latencyMs=int((time.monotonic() - start) * 1000),
        message="连接成功"
        if ok
        else "连接失败，请检查配置" + ("，将降级为规则模板" if op == "testLlm" else ""),
    )


def dispatch(op, q, r, method):
    if op == "triggerBackupNow":
        return backup_service.run()
    if op == "createBacktest":
        return backtest.start(r)
    if op == "getHealth":
        return health()
    if op == "triggerFunnelRun":
        run = funnel.begin(r)
        threading.Thread(
            target=funnel.execute,
            args=(run, r.get("sync_market_data", True), bool(r.get("trade_date"))),
            daemon=True,
        ).start()
        return run
    if op == "refreshQuotesNow":
        return dict(
            updatedCount=sentinel.poll(True),
            quoteSourceState=sentinel.router.state,
            refreshedAt=stamp(),
        )
    if op == "controlSentinel":
        if r["action"] == "POLL_NOW":
            sentinel.poll(True)
        else:
            sentinel.paused = r["action"] == "PAUSE"
    if op == "triggerRadarRun":
        mode = r.get("mode", "FULL")
        use_external = r.get("use_external", True)
        if not radar.try_acquire_run_lock():
            raise Error(
                "radar",
                "产业风口雷达批处理正在运行中，请稍候",
                "TASK_CONFLICT",
                409,
            )
        try:
            run = radar.begin_radar_run(mode)

            def _run_triggered():
                try:
                    radar.execute_radar_run(
                        run["id"],
                        mode=mode,
                        use_external=use_external,
                        _lock_acquired=True,
                    )
                finally:
                    radar.release_run_lock()

            threading.Thread(
                target=_run_triggered,
                name=f"radar-manual-{run['id']}",
                daemon=True,
            ).start()
            return run
        except Exception:
            radar.release_run_lock()
            raise
    if op == "testRadarSource":
        return radar_sources.test_source_connectivity(
            r["source"],
            rss_id=r.get("rss_id"),
            sec_user_agent=r.get("sec_user_agent"),
        )
    if op == "quickAddWatchlistFromRadar":
        with db(True) as c:
            res = radar.quick_add_watchlist(c, r)
        if res.get("taskId"):
            radar.start_kronos_task_thread(res["taskId"], res["code"])
        return res
    if op == "resendAlert":
        return sentinel.deliver(q["alertId"])
    code = q.get("code")
    with db(method != "get" and not op.startswith(("test", "check", "control"))) as c:
        if op in ("getV3Settings", "updateV3Settings", "resetV3Settings"):
            return v3_engine.save(c, r, op == "resetV3Settings")
        if op == "switchStrategyStyle":
            return views.switch(c, r)
        if op == "getSettings":
            return config.public(c)
        if op == "updateSettings":
            return config.save(c, r)
        if op == "resetThresholdDefaults":
            return config.reset(c)
        if op.startswith(("test", "check")):
            return connectivity(c, op, r)
        if op == "listSystemJobs":
            return dict(
                health=health(),
                jobs=[
                    dto(a)
                    for a in rows(
                        c,
                        """select * from system_job_logs
                        where julianday(created_at)>=julianday('now')-?
                          and not (
                            job_name glob 'paper_pending_*'
                            or job_name glob 'sentinel_heartbeat_*'
                            or job_name glob 'internal:*'
                          )
                        order by id desc""",
                        q["days"],
                    )
                ],
            )
        if op == "getDashboard":
            return views.dashboard(c)
        if op == "getLatestFunnelRun":
            return funnel.latest(c)
        if op == "toggleCandidateWatch":
            controls = {
                k: v
                for k, v in r.items()
                if k in ("intraday_watch_enabled", "removed_from_today")
            }
            update(c, "funnel_candidates", controls, "id=?", q["candidateId"])
            e = require(
                one(c, "select * from funnel_candidates where id=?", q["candidateId"])
            )
            return views.candidate(
                e
                | one(
                    c,
                    "select * from v3_candidate_profiles where run_id=? and code=?",
                    e["run_id"],
                    e["code"],
                )
            )
        if op == "getStockL1Check":
            return funnel.assess(c, code, q.get("runId"))
        if op == "searchStocks":
            return views.search(c, q["q"], q["limit"])
        if op == "getStockDetail":
            return views.detail(c, code, q["bars"])
        if op in ("addWatchlistItem", "updateWatchlistItem"):
            return views.save_watch(c, r, code)
        if op == "deleteWatchlistItem":
            c.execute("delete from watchlist_items where code=?", (code,))
            return {}
        if op in ("getSentinelStatus", "controlSentinel"):
            return sentinel.status(c)
        if op == "setDailyMute":
            c.execute(
                "insert or ignore into alert_daily_mutes(trade_date,code) values (?,?)"
                if r["muted"]
                else "delete from alert_daily_mutes where trade_date=? and code=?",
                (today(), code),
            )
            return {}
        if op == "getPortfolioOverview":
            return ledger.overview(c)
        if op == "previewTradeFee":
            return dto(ledger.fees(settings(c), r))
        if op == "createPortfolioTrade":
            return ledger.create(c, r)
        if op == "deletePortfolioTrade":
            return ledger.delete(c, q["tradeId"])
        if op == "updatePositionDiscipline":
            return ledger.discipline(c, code, r)
        # --- V2.0 Radar Operations ---
        if op == "getRadarOverview":
            return radar.get_overview(c)
        if op == "getLatestRadarRun":
            return radar.run_dto(
                one(c, "select * from radar_runs order by id desc limit 1")
            )
        if op == "listRadarCommodities":
            return radar.list_commodities(c, q)
        if op == "exportRadarCommodities":
            return views.workbook(
                "RadarCommodities", radar.list_commodities(c, q, export=True)
            )
        if op == "listRadarSectorCrowding":
            return radar.list_sector_crowding(c, q)
        if op == "listRadarEvents":
            return radar.list_events(c, q)
        if op == "exportRadarEvents":
            return views.workbook("RadarEvents", radar.list_events(c, q, export=True))
        if op == "getRadarEventDetail":
            return radar.get_event_detail(
                c,
                q["eventId"],
                hide_unallowed_boards=bool(q.get("hideUnallowedBoards", False)),
            )
        if op == "toggleRadarEventBookmark":
            return radar.toggle_event_bookmark(c, q["eventId"], bool(r["bookmarked"]))
        if op == "analyzeRadarSandbox":
            return radar.analyze_sandbox(c, r)
        if op == "listRadarSandboxHistory":
            return radar.list_sandbox_history(c, q)
        if op == "exportRadarSandboxHistory":
            return views.workbook(
                "RadarSandboxHistory", radar.list_sandbox_history(c, q, export=True)
            )
        if op == "getRadarSandboxDetail":
            return radar.get_sandbox_detail(c, q["runId"])
        if op == "deleteRadarSandboxRun":
            return radar.delete_sandbox_run(c, q["runId"])
        if op == "getRadarKronosTask":
            return radar.get_kronos_task(c, q["taskId"])
        if op == "getStockRadarCheckup":
            return radar.stock_checkup(c, code)
        if op == "getRadarSettings":
            return radar.get_radar_settings(c)
        if op == "updateRadarSettings":
            return radar.update_radar_settings(c, r)
        if op == "resetRadarSettings":
            return radar.reset_radar_settings(c)
        if op == "createRadarRssSource":
            return radar.create_rss_source(c, r)
        if op == "updateRadarRssSource":
            return radar.update_rss_source(c, q["rssId"], r)
        if op == "deleteRadarRssSource":
            return radar.delete_rss_source(c, q["rssId"])
        if op.startswith("list"):
            return views.page(c, op[4:], q)
        if op.startswith("export"):
            return views.page(c, op[6:], q, True)
        if op in ("getPaperOverview", "resetPaperAccount"):
            return paper.overview(c, op == "resetPaperAccount")
        if op == "getBacktestDetail":
            return backtest.view(
                require(one(c, "select * from backtest_runs where id=?", q["runId"]))
            )
        raise RuntimeError


def validate(schema, v, key):
    if "$ref" in schema:
        schema = schemas[schema["$ref"].split("/")[-1]]
    if v is None and schema.get("nullable"):
        return
    if schema.get("type") == "object" and isinstance(v, dict):
        for field in schema.get("required", []):
            if field not in v:
                raise Error(field, "必填项")
        for field, value in v.items():
            if field not in schema["properties"]:
                raise Error("body", "存在未定义字段")
            validate(schema["properties"][field], value, field)
    elif (
        not Draft202012Validator(
            schema | {"components": contract["components"]},
            format_checker=FormatChecker(),
        ).is_valid(v)
        or schema.get("type") == "integer"
        and type(v) is not int
    ):
        raise Error(
            key, v3_engine.VALIDATION_MESSAGES.get(key, "字段类型、格式或取值范围错误")
        )


def route(method, definition):
    op = definition["operationId"]
    status = int(next(iter(definition["responses"])))

    async def handler(request: Request):
        rid = uuid.uuid4().hex
        try:
            raw = dict(request.query_params) | request.path_params
            q = {}
            for p in definition.get("parameters", []):
                key, spec = p["name"], p["schema"]
                value = raw.get(key, spec.get("default"))
                if value is None and not p.get("required"):
                    continue
                if spec.get("type") == "integer":
                    try:
                        value = int(value)
                    except (ValueError, TypeError):
                        raise Error(key, "请输入整数") from None
                if spec.get("type") == "boolean" and value in ("true", "false"):
                    value = value == "true"
                validate(spec, value, key)
                q[key] = value
            if op == "exportScreenerCandidates" and "tier" in raw:
                validate(schemas["CandidateTier"], raw["tier"], "tier")
                q["tier"] = raw["tier"]
            body = {}
            if b := definition.get("requestBody"):
                try:
                    body = json.loads(await request.body() or b"{}")
                except Exception:
                    raise Error("body", "请求格式错误") from None
                validate(b["content"]["application/json"]["schema"], body, "body")
            data = await run_in_threadpool(
                dispatch, op, q, {snake(k): v for k, v in body.items()}, method
            )
            if isinstance(data, Response):
                return data
            return JSONResponse(
                dict(code="OK", message="成功", requestId=rid, data=data),
                status_code=status,
            )
        except Error as exc:
            return JSONResponse(
                dict(
                    code=exc.code,
                    message=exc.message,
                    requestId=rid,
                    data=dict(fieldErrors=exc.fields),
                ),
                status_code=exc.status,
            )
        except Exception as exc:
            logging.getLogger("my_stock").error("%s %s %s", op, rid, type(exc).__name__)
            return JSONResponse(
                dict(
                    code="UPSTREAM_ERROR",
                    message="数据暂不可用",
                    requestId=rid,
                    data={},
                ),
                status_code=503,
            )

    return handler


for path, operations in contract["paths"].items():
    for method, definition in operations.items():
        app.add_api_route(
            "/api/v1" + path,
            route(method, definition),
            methods=[method.upper()],
            operation_id=definition["operationId"],
            status_code=int(next(iter(definition["responses"]))),
        )


def unknown_api():
    return JSONResponse(
        dict(
            code="NOT_FOUND",
            message="接口不存在",
            requestId=uuid.uuid4().hex,
            data=None,
        ),
        status_code=404,
    )


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    root = (ROOT / "frontend/dist").resolve()
    index = root / "index.html"
    if path.split("/")[0] == "api":
        return unknown_api()
    if not index.is_file():
        raise HTTPException(404)
    file = (root / path).resolve()
    if not file.is_relative_to(root):
        raise HTTPException(404)
    return FileResponse(file if file.is_file() else index)


@app.exception_handler(405)
async def method_not_allowed(request: Request, exc: HTTPException):
    # The GET-only SPA fallback also matches unknown API paths for other methods.
    if request.url.path.startswith("/api/") and request.scope.get("endpoint") is spa:
        return unknown_api()
    return await http_exception_handler(request, exc)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.getenv("MY_STOCK_HOST", "0.0.0.0"),
        port=int(os.getenv("MY_STOCK_PORT", "8686")),
        access_log=False,
    )
