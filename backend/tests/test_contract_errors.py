from test_core import CODE, DAY, trade

from app import db, funnel, ledger


def test_all_declared_errors(runtime_contract):
    request = runtime_contract
    assert funnel.lock.acquire(False)
    try:
        request("triggerFunnelRun", {}, status=409, error="TASK_CONFLICT")
    finally:
        funnel.lock.release()
    request(
        "updateV3Settings",
        dict(stopCorridorMinPct="5", stopCorridorMaxPct="5"),
        status=400,
        error="VALIDATION_ERROR",
    )
    request("getStockDetail", code="609999", status=404, error="NOT_FOUND")
    with db.db(True) as c:
        db.insert(c, "watchlist_items", db.stock(CODE))
    request("addWatchlistItem", dict(code=CODE), status=409, error="TASK_CONFLICT")
    request("createPortfolioTrade", trade(n=101), status=400, error="LOT_SIZE_INVALID")

    with db.db(True) as c:
        for payload in (trade(), trade(n=500, side="SELL", day=DAY)):
            ledger.create(c, {db.snake(k): v for k, v in payload.items()})
    request("deletePortfolioTrade", tradeId=1, status=400, error="VALIDATION_ERROR")
    request(
        "createBacktest",
        dict(mode="FULL_KRONOS_AI", startDate="2026-01-01", endDate=DAY),
        status=400,
        error="VALIDATION_ERROR",
    )
    request(
        "updateSettings", dict(totalCapital="0"), status=400, error="VALIDATION_ERROR"
    )
    request.verify("errors")
