-- =============================================================================
-- 个人 A 股智能盯盘与波段决策平台 (my_stock) 数据模型 DDL 契约 V1.0
-- 唯一事实来源（SSOT）：
--   Part 1: SQLite 3 (WAL 模式) —— data/app.sqlite（个人 OLTP 业务与配置库）
--   Part 2: DuckDB —— data/market.duckdb（A 股 OLAP 行情、除权、板块与回测库）
-- 注意：
--   1. 所有金额/价格/比例在业务层以 Decimal 精确核算；SQLite 存 TEXT 或 REAL 遵循下表注释规范，
--      所有金融账本核心数值字段采用 TEXT 存储十进制字符串（如 '10.00', '984.29'）或精确整数（股数），
--      彻底杜绝 SQLite IEEE-754 浮点舍入误差。
--   2. 严禁在任何表或日志中以明文存储外部 API Key / Secret（仅存 Fernet 密文）。
-- =============================================================================

-- =============================================================================
-- PART 1: SQLite 3 OLTP SCHEMA (data/app.sqlite)
-- 运行时必填 PRAGMA：
--   PRAGMA journal_mode = WAL;
--   PRAGMA foreign_keys = ON;
--   PRAGMA synchronous = FULL;
--   PRAGMA busy_timeout = 5000;
-- =============================================================================

-- 1. 系统配置表（单行主配置 id=1）
CREATE TABLE IF NOT EXISTS system_settings (
    id                          INTEGER PRIMARY KEY CHECK (id = 1),
    -- 资金、仓位与板块权限
    total_capital               TEXT    NOT NULL DEFAULT '100000.00',  -- 实盘总本金（元，2位小数）
    max_single_position_pct     TEXT    NOT NULL DEFAULT '30.00',      -- 单票仓位上限（%，10-50）
    board_main_enabled          INTEGER NOT NULL DEFAULT 1,            -- 沪深主板 60/00
    board_chinext_enabled       INTEGER NOT NULL DEFAULT 0,            -- 创业板 300/301
    board_star_enabled          INTEGER NOT NULL DEFAULT 0,            -- 科创板 688
    board_bse_enabled           INTEGER NOT NULL DEFAULT 0,            -- 北交所 8/92/4
    -- 交易纪律参数
    default_stop_loss_pct       TEXT    NOT NULL DEFAULT '7.00',       -- 默认止损幅度（%，3-15）
    min_rr_ratio                TEXT    NOT NULL DEFAULT '2.00',       -- 最低预期盈亏比（1.5-5.0）
    trailing_activate_pct       TEXT    NOT NULL DEFAULT '8.00',       -- 移动止盈激活阈值（%，3-30）
    trailing_drawdown_pct       TEXT    NOT NULL DEFAULT '3.00',       -- 移动止盈回撤触发比例（%，1-10）
    time_stop_trading_days      INTEGER NOT NULL DEFAULT 10,           -- 时间止损交易日数（5-20）
    time_stop_min_pnl_pct       TEXT    NOT NULL DEFAULT '-3.00',      -- 滞涨下限（%）
    time_stop_max_pnl_pct       TEXT    NOT NULL DEFAULT '3.00',       -- 滞涨上限（%）
    -- A 股费率
    commission_rate             TEXT    NOT NULL DEFAULT '0.00025',    -- 佣金率（万2.5）
    min_commission              TEXT    NOT NULL DEFAULT '5.00',       -- 最低佣金（元）
    transfer_fee_rate           TEXT    NOT NULL DEFAULT '0.00001',    -- 过户费率（万0.1）
    stamp_duty_rate             TEXT    NOT NULL DEFAULT '0.0005',     -- 卖出印花税率（千0.5）
    -- 市场温度计与排雷阈值
    temp_ma_period              INTEGER NOT NULL DEFAULT 20,           -- 大盘均线周期
    temp_red_drop_pct           TEXT    NOT NULL DEFAULT '1.50',       -- 收盘双指数跌破MA且跌幅红灯阈值（%）
    temp_intraday_red_drop_pct  TEXT    NOT NULL DEFAULT '2.00',       -- 盘中跌幅熔断红灯阈值（%）
    temp_red_limit_down_count   INTEGER NOT NULL DEFAULT 30,           -- 跌停家数红灯阈值
    temp_red_up_ratio_pct       TEXT    NOT NULL DEFAULT '25.00',      -- 上涨家数占比红灯阈值（%）
    temp_green_up_ratio_pct     TEXT    NOT NULL DEFAULT '50.00',      -- 上涨家数占比绿灯阈值（%）
    temp_green_turnover_ratio   TEXT    NOT NULL DEFAULT '85.00',      -- 两市成交额占5日均值绿灯阈值（%）
    min_avg_turnover_20d        TEXT    NOT NULL DEFAULT '150000000',  -- 硬性排雷近20日日均成交额下限（1.5亿元）
    min_listing_days            INTEGER NOT NULL DEFAULT 180,          -- 最低上市天数
    -- 巡检与 Kronos 参数
    portfolio_poll_interval_sec INTEGER NOT NULL DEFAULT 45,           -- 实盘巡检周期（30-60秒）
    watchlist_poll_interval_sec INTEGER NOT NULL DEFAULT 120,          -- 观察池巡检周期（60-180秒）
    kronos_model_tier           TEXT    NOT NULL DEFAULT 'small' CHECK (kronos_model_tier IN ('mini', 'small', 'base')),
    kronos_pred_days            INTEGER NOT NULL DEFAULT 8 CHECK (kronos_pred_days BETWEEN 5 AND 10),
    kronos_sample_paths         INTEGER NOT NULL DEFAULT 10 CHECK (kronos_sample_paths BETWEEN 6 AND 20),
    -- 外部非密配置
    llm_base_url                TEXT    NOT NULL DEFAULT '',
    llm_model_name              TEXT    NOT NULL DEFAULT '',
    llm_timeout_sec             INTEGER NOT NULL DEFAULT 20 CHECK (llm_timeout_sec BETWEEN 5 AND 60),
    dingtalk_webhook_url        TEXT    NOT NULL DEFAULT '',
    intranet_base_url           TEXT    NOT NULL DEFAULT '',
    brief_premarket_enabled     INTEGER NOT NULL DEFAULT 0,
    brief_premarket_time        TEXT    NOT NULL DEFAULT '09:10',
    brief_close_enabled         INTEGER NOT NULL DEFAULT 0,
    brief_close_time            TEXT    NOT NULL DEFAULT '15:15',
    brief_plan_enabled          INTEGER NOT NULL DEFAULT 0,
    brief_plan_time             TEXT    NOT NULL DEFAULT '16:30',
    -- 备份配置
    backup_retention_days       INTEGER NOT NULL DEFAULT 30 CHECK (backup_retention_days BETWEEN 7 AND 90),
    nas_backup_dir              TEXT    NOT NULL DEFAULT '',
    updated_at                  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 2. 加密密钥存储表（仅存 Fernet 密文 + 脱敏展示片段，严禁明文）
CREATE TABLE IF NOT EXISTS encrypted_secrets (
    secret_key      TEXT PRIMARY KEY,  -- 'THS_API_KEY' | 'LLM_API_KEY' | 'DINGTALK_SECRET'
    ciphertext      TEXT NOT NULL,     -- Fernet 加密密文
    masked_preview  TEXT NOT NULL,     -- 如 'sk-a****9f2e'
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 3. 我的自选观察股表
CREATE TABLE IF NOT EXISTS watchlist_items (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    code                    TEXT    NOT NULL UNIQUE,                   -- 6位A股代码如 '600519'
    thscode                 TEXT    NOT NULL UNIQUE,                   -- 如 '600519.SH'
    name                    TEXT    NOT NULL,
    board                   TEXT    NOT NULL CHECK (board IN ('MAIN', 'CHINEXT', 'STAR', 'BSE')),
    custom_buy_low          TEXT    NULL,                              -- 自定义低吸下限（元）
    custom_buy_high         TEXT    NULL,                              -- 自定义低吸上限（元）
    custom_stop_loss        TEXT    NULL,                              -- 自定义铁律止损价（元）
    custom_target_price     TEXT    NULL,                              -- 自定义第一目标价（元）
    intraday_watch_enabled  INTEGER NOT NULL DEFAULT 1,                -- 是否纳入盘中低吸盯盘
    notes                   TEXT    NOT NULL DEFAULT '',
    created_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 4. 每日大盘温度计快照表
CREATE TABLE IF NOT EXISTS market_temperature_snapshots (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_date          TEXT    NOT NULL,                              -- YYYY-MM-DD
    snapshot_phase      TEXT    NOT NULL CHECK (snapshot_phase IN ('EOD', 'INTRADAY')),
    level               TEXT    NOT NULL CHECK (level IN ('GREEN', 'YELLOW', 'RED')),
    suggested_pos_min   INTEGER NOT NULL,                              -- 如 70 / 0 / 0
    suggested_pos_max   INTEGER NOT NULL,                              -- 如 100 / 50 / 20
    sh_close            TEXT    NOT NULL,
    sh_ma20             TEXT    NOT NULL,
    sh_change_pct       TEXT    NOT NULL,
    hs300_close         TEXT    NOT NULL,
    hs300_ma20          TEXT    NOT NULL,
    hs300_change_pct    TEXT    NOT NULL,
    up_count            INTEGER NOT NULL,
    down_count          INTEGER NOT NULL,
    up_ratio_pct        TEXT    NOT NULL,
    limit_up_count      INTEGER NOT NULL,
    limit_down_count    INTEGER NOT NULL,
    total_turnover      TEXT    NOT NULL,                              -- 两市成交额（元）
    turnover_vs_5d_pct  TEXT    NOT NULL,                              -- 占近5日均值百分比
    plain_summary       TEXT    NOT NULL,                              -- 一句话白话摘要
    triggered_rules_json TEXT   NOT NULL DEFAULT '[]',
    created_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE(trade_date, snapshot_phase)
);

-- 5. 每日四层漏斗运行批次表
CREATE TABLE IF NOT EXISTS funnel_runs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_date          TEXT    NOT NULL,                              -- YYYY-MM-DD
    trigger_type        TEXT    NOT NULL CHECK (trigger_type IN ('SCHEDULED', 'MANUAL', 'WAKE_CATCHUP')),
    status              TEXT    NOT NULL CHECK (status IN ('RUNNING', 'SUCCESS', 'PARTIAL', 'FAILED')),
    temperature_level   TEXT    NOT NULL CHECK (temperature_level IN ('GREEN', 'YELLOW', 'RED')),
    active_boards_json  TEXT    NOT NULL,                              -- 本次生效板块列表
    n0_universe         INTEGER NOT NULL DEFAULT 0,                    -- 全市场数
    n1_after_l1         INTEGER NOT NULL DEFAULT 0,                    -- 硬性排雷后
    n2_after_l2         INTEGER NOT NULL DEFAULT 0,                    -- 主线形态初筛+自选
    n3_after_kronos     INTEGER NOT NULL DEFAULT 0,                    -- Kronos 盈亏比 >= 阈值
    n4_final_top        INTEGER NOT NULL DEFAULT 0,                    -- 最终 Top 候选数
    kronos_device       TEXT    NOT NULL DEFAULT 'mps',                -- 'mps' | 'cpu' | 'skipped'
    llm_degraded        INTEGER NOT NULL DEFAULT 0,
    duration_sec        REAL    NOT NULL DEFAULT 0,
    error_message       TEXT    NULL,
    started_at          TEXT    NOT NULL,
    finished_at         TEXT    NULL
);
CREATE INDEX IF NOT EXISTS idx_funnel_runs_date ON funnel_runs(trade_date DESC, id DESC);

-- 6. 每日漏斗候选与自选评估明细表（含 L2/L3/L4、接近达标观察股、自选体检）
CREATE TABLE IF NOT EXISTS funnel_candidates (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id                  INTEGER NOT NULL REFERENCES funnel_runs(id) ON DELETE CASCADE,
    trade_date              TEXT    NOT NULL,
    code                    TEXT    NOT NULL,
    thscode                 TEXT    NOT NULL,
    name                    TEXT    NOT NULL,
    board                   TEXT    NOT NULL,
    sector_name             TEXT    NOT NULL DEFAULT '',
    source                  TEXT    NOT NULL CHECK (source IN ('SYSTEM', 'WATCHLIST', 'BOTH')),
    pattern_type            TEXT    NOT NULL CHECK (pattern_type IN ('PULLBACK', 'BREAKOUT', 'WATCHING')),
    tier                    TEXT    NOT NULL CHECK (tier IN ('TOP_PICK', 'NEAR_MISS', 'WATCHLIST_ONLY', 'FILTERED_L3')),
    board_allowed           INTEGER NOT NULL DEFAULT 1,
    latest_close            TEXT    NOT NULL,
    buy_low                 TEXT    NULL,
    buy_high                TEXT    NULL,
    buy_mid                 TEXT    NULL,
    stop_loss_price         TEXT    NULL,
    stop_loss_pct           TEXT    NULL,
    target_price            TEXT    NULL,
    target_gain_pct         TEXT    NULL,
    rr_ratio                TEXT    NULL,                              -- NULL 表示无效
    suggested_shares        INTEGER NOT NULL DEFAULT 0,
    suggested_amount        TEXT    NOT NULL DEFAULT '0.00',
    capital_insufficient    INTEGER NOT NULL DEFAULT 0,                -- 不足买1手标志
    kronos_status           TEXT    NOT NULL DEFAULT 'OK' CHECK (kronos_status IN ('OK', 'UNAVAILABLE', 'SKIPPED')),
    kronos_prediction_id    INTEGER NULL REFERENCES kronos_predictions(id),
    summary_source          TEXT    NOT NULL DEFAULT 'RULE_TEMPLATE' CHECK (summary_source IN ('LLM', 'RULE_TEMPLATE')),
    plain_why_focus         TEXT    NOT NULL DEFAULT '',
    plain_risk_tips         TEXT    NOT NULL DEFAULT '',
    plain_tomorrow_plan     TEXT    NOT NULL DEFAULT '',
    l1_checks_json          TEXT    NOT NULL DEFAULT '[]',             -- 6项排雷清单 JSON
    intraday_watch_enabled  INTEGER NOT NULL DEFAULT 1,
    removed_from_today      INTEGER NOT NULL DEFAULT 0,
    created_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE(run_id, code)
);
CREATE INDEX IF NOT EXISTS idx_funnel_candidates_date_tier ON funnel_candidates(trade_date DESC, tier);

-- 7. 第一层硬性排雷剔除审计表（支持前端按股查询未入选原因）
CREATE TABLE IF NOT EXISTS funnel_l1_rejections (
    run_id          INTEGER NOT NULL REFERENCES funnel_runs(id) ON DELETE CASCADE,
    code            TEXT    NOT NULL,
    thscode         TEXT    NOT NULL,
    name            TEXT    NOT NULL,
    board           TEXT    NOT NULL,
    failed_rules_json TEXT  NOT NULL,                                  -- 失败项列表与白话原因
    PRIMARY KEY (run_id, code)
);

-- 8. Kronos 概率通道预测缓存表（选股与含 AI 回测复用，防重复计算）
CREATE TABLE IF NOT EXISTS kronos_predictions (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    code                TEXT    NOT NULL,
    thscode             TEXT    NOT NULL,
    as_of_date          TEXT    NOT NULL,                              -- 历史截止交易日 YYYY-MM-DD
    model_tier          TEXT    NOT NULL,                              -- mini | small | base
    pred_days           INTEGER NOT NULL,                              -- 5..10
    sample_paths        INTEGER NOT NULL,
    device_used         TEXT    NOT NULL,                              -- mps | cpu
    points_json         TEXT    NOT NULL,                              -- [{date, medianClose, upperBand, lowerBand, predOpen, predHigh, predLow}]
    median_target_price TEXT    NOT NULL,
    risk_floor_price    TEXT    NOT NULL,
    inference_ms        INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE(code, as_of_date, model_tier, pred_days)
);
CREATE INDEX IF NOT EXISTS idx_kronos_pred_lookup ON kronos_predictions(code, as_of_date DESC);

-- 9. 实盘当前持仓汇总表（由 portfolio_trades + portfolio_lots + corporate_action_adjustments 精确维护）
CREATE TABLE IF NOT EXISTS portfolio_positions (
    code                    TEXT    PRIMARY KEY,
    thscode                 TEXT    NOT NULL UNIQUE,
    name                    TEXT    NOT NULL,
    board                   TEXT    NOT NULL,
    total_shares            INTEGER NOT NULL CHECK (total_shares >= 0),
    avg_cost_incl_fee       TEXT    NOT NULL,                          -- 加权含税成本价（存3位小数）
    total_cost_basis        TEXT    NOT NULL,                          -- 剩余总含税成本（元）
    first_buy_date          TEXT    NOT NULL,                          -- 首次建仓交易日（用于计算持仓交易日数）
    stop_loss_price         TEXT    NOT NULL,                          -- 铁律止损价（元）
    target_profit_price     TEXT    NOT NULL,                          -- 第一目标止盈价（元）
    trailing_activated      INTEGER NOT NULL DEFAULT 0,                -- 是否已激活移动止盈
    trailing_high_price     TEXT    NULL,                              -- 激活后的盘中最高价 H_max
    trailing_stop_price     TEXT    NULL,                              -- 当前移动止盈保护价 max(H_max*(1-dd), stop_loss)
    trailing_enabled        INTEGER NOT NULL DEFAULT 1,                -- 允许手动关闭移动止盈
    latest_price            TEXT    NULL,
    latest_change_pct       TEXT    NULL,
    latest_price_at         TEXT    NULL,
    updated_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 10. 实盘 T+1 FIFO 持仓批次表
CREATE TABLE IF NOT EXISTS portfolio_lots (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    code                TEXT    NOT NULL REFERENCES portfolio_positions(code) ON DELETE CASCADE,
    trade_id            INTEGER NOT NULL,                              -- 关联买入 portfolio_trades.id
    buy_date            TEXT    NOT NULL,                              -- 买入交易日 YYYY-MM-DD（T+1 判定唯一依据）
    initial_shares      INTEGER NOT NULL CHECK (initial_shares > 0),
    remaining_shares    INTEGER NOT NULL CHECK (remaining_shares >= 0),
    unit_cost_incl_fee  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_portfolio_lots_fifo ON portfolio_lots(code, buy_date ASC, id ASC);

-- 11. 实盘交割单事件表（5秒记账/加仓/卖出/撤销重算事实源）
CREATE TABLE IF NOT EXISTS portfolio_trades (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    code                TEXT    NOT NULL,
    thscode             TEXT    NOT NULL,
    name                TEXT    NOT NULL,
    board               TEXT    NOT NULL,
    side                TEXT    NOT NULL CHECK (side IN ('BUY', 'SELL')),
    trade_date          TEXT    NOT NULL,                              -- YYYY-MM-DD
    price               TEXT    NOT NULL,                              -- 成交价（元）
    shares              INTEGER NOT NULL CHECK (shares > 0),
    gross_amount        TEXT    NOT NULL,                              -- price * shares
    commission          TEXT    NOT NULL,
    transfer_fee        TEXT    NOT NULL,
    stamp_duty          TEXT    NOT NULL,
    total_fee           TEXT    NOT NULL,                              -- 可人工微调后的实际税费
    realized_net_pnl    TEXT    NULL,                                  -- 仅 SELL 有效：扣买卖双边税费后的真实净盈亏
    stop_loss_price     TEXT    NULL,                                  -- 买入时设定的止损价
    target_profit_price TEXT    NULL,                                  -- 买入时设定的第一目标价
    note                TEXT    NOT NULL DEFAULT '',                   -- 最长100字
    is_deleted          INTEGER NOT NULL DEFAULT 0,                    -- 撤销软删，触发全量重算
    created_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_portfolio_trades_active ON portfolio_trades(is_deleted, trade_date DESC, id DESC);

-- 12. 除权除息自动折算日志表（实盘与模拟仓共用，严格幂等）
CREATE TABLE IF NOT EXISTS corporate_action_adjustments (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    account_type            TEXT    NOT NULL CHECK (account_type IN ('REAL', 'PAPER')),
    code                    TEXT    NOT NULL,
    thscode                 TEXT    NOT NULL,
    ex_date                 TEXT    NOT NULL,                          -- YYYY-MM-DD
    dividend_per_share      TEXT    NOT NULL,                          -- D
    bonus_per_share         TEXT    NOT NULL,                          -- S
    old_shares              INTEGER NOT NULL,
    new_shares              INTEGER NOT NULL,
    old_cost_price          TEXT    NOT NULL,
    new_cost_price          TEXT    NOT NULL,
    old_stop_loss           TEXT    NOT NULL,
    new_stop_loss           TEXT    NOT NULL,
    old_target_price        TEXT    NOT NULL,
    new_target_price        TEXT    NOT NULL,
    dingtalk_notified       INTEGER NOT NULL DEFAULT 0,
    created_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE(account_type, code, ex_date)
);

-- 13. 10万模拟验钞仓账户状态表（单行 id=1）
CREATE TABLE IF NOT EXISTS paper_account (
    id                  INTEGER PRIMARY KEY CHECK (id = 1),
    initial_capital     TEXT    NOT NULL DEFAULT '100000.00',
    cash_balance        TEXT    NOT NULL DEFAULT '100000.00',
    reset_count         INTEGER NOT NULL DEFAULT 0,
    started_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 14. 10万模拟仓当前持仓表
CREATE TABLE IF NOT EXISTS paper_positions (
    code                    TEXT    PRIMARY KEY,
    thscode                 TEXT    NOT NULL UNIQUE,
    name                    TEXT    NOT NULL,
    board                   TEXT    NOT NULL,
    total_shares            INTEGER NOT NULL CHECK (total_shares > 0),
    buy_date                TEXT    NOT NULL,                          -- 严格 T+1 约束
    avg_cost_incl_fee       TEXT    NOT NULL,
    total_cost_basis        TEXT    NOT NULL,
    stop_loss_price         TEXT    NOT NULL,
    target_profit_price     TEXT    NOT NULL,
    trailing_activated      INTEGER NOT NULL DEFAULT 0,
    trailing_high_price     TEXT    NULL,
    trailing_stop_price     TEXT    NULL,
    pending_limit_down_sell INTEGER NOT NULL DEFAULT 0,                -- 跌停封死待次日开板卖出标志
    latest_price            TEXT    NULL,
    pick_style              TEXT    NOT NULL DEFAULT 'LURK',           -- V3.0: 'LURK' | 'BREAKOUT'
    entry_temp_level        TEXT    NOT NULL DEFAULT 'GREEN',          -- V3.0: 'GREEN' | 'YELLOW' | 'RED'
    updated_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 15. 10万模拟仓自动成交明细表
CREATE TABLE IF NOT EXISTS paper_trades (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    code                TEXT    NOT NULL,
    thscode             TEXT    NOT NULL,
    name                TEXT    NOT NULL,
    side                TEXT    NOT NULL CHECK (side IN ('BUY', 'SELL')),
    match_mode          TEXT    NOT NULL CHECK (match_mode IN ('INTRADAY_LIVE', 'EOD_BACKFILL', 'LIMIT_DOWN_NEXT_OPEN')),
    trigger_reason      TEXT    NOT NULL,                              -- LOW_BUY | BREAKOUT_BUY | STOP_LOSS | TARGET_PROFIT | TRAILING_STOP | TIME_STOP
    trade_date          TEXT    NOT NULL,
    price               TEXT    NOT NULL,
    shares              INTEGER NOT NULL,
    gross_amount        TEXT    NOT NULL,
    total_fee           TEXT    NOT NULL,
    realized_net_pnl    TEXT    NULL,
    return_pct          TEXT    NULL,
    pick_style          TEXT    NOT NULL DEFAULT 'LURK',               -- V3.0: 'LURK' | 'BREAKOUT'
    entry_temp_level    TEXT    NOT NULL DEFAULT 'GREEN',              -- V3.0: 'GREEN' | 'YELLOW' | 'RED'
    stop_loss_price     TEXT    NULL,                                  -- V3.0: 动态支撑止损价
    created_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_paper_trades_date ON paper_trades(trade_date DESC, id DESC);

-- 16. 双账本与基准每日净值曲线表
CREATE TABLE IF NOT EXISTS daily_nav_snapshots (
    trade_date          TEXT    PRIMARY KEY,
    real_total_assets   TEXT    NOT NULL,
    real_return_pct     TEXT    NOT NULL,
    paper_total_assets  TEXT    NOT NULL,
    paper_return_pct    TEXT    NOT NULL,
    hs300_close         TEXT    NULL,
    hs300_return_pct    TEXT    NULL,
    created_at          TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 17. 盯盘警报、防骚扰去重与钉钉推送流水表
CREATE TABLE IF NOT EXISTS alert_logs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_date          TEXT    NOT NULL,
    triggered_at        TEXT    NOT NULL,
    level               TEXT    NOT NULL CHECK (level IN ('RED', 'ORANGE', 'GREEN', 'BLUE')),
    queue_type          TEXT    NOT NULL CHECK (queue_type IN ('PORTFOLIO', 'WATCHLIST', 'MARKET', 'BRIEF', 'SYSTEM', 'RADAR')),
    code                TEXT    NULL,
    name                TEXT    NULL,
    signal_type         TEXT    NOT NULL,                              -- STOP_LOSS | NEGATIVE_NEWS | MARKET_RED | TARGET_PROFIT | TRAILING_STOP | TIME_STOP | POSITIVE_NEWS | LOW_BUY | BRIEF_* | EX_DIVIDEND | OPS_*
    dedup_key           TEXT    NOT NULL,                              -- '{trade_date}:{code or SYS}:{signal_type}'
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
CREATE INDEX IF NOT EXISTS idx_alert_logs_query ON alert_logs(triggered_at DESC, level, push_status);
CREATE INDEX IF NOT EXISTS idx_alert_logs_dedup ON alert_logs(dedup_key, push_status);

-- 18. 单票当日静默表（次一交易日自然失效）
CREATE TABLE IF NOT EXISTS alert_daily_mutes (
    trade_date  TEXT NOT NULL,
    code        TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (trade_date, code)
);

-- 19. 历史策略回测任务与结果表
CREATE TABLE IF NOT EXISTS backtest_runs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    mode                TEXT    NOT NULL CHECK (mode IN ('FAST_DISCIPLINE', 'FULL_KRONOS_AI')),
    status              TEXT    NOT NULL CHECK (status IN ('PENDING', 'RUNNING', 'SUCCESS', 'FAILED')),
    progress_pct        INTEGER NOT NULL DEFAULT 0,
    estimated_remain_s  INTEGER NULL,
    start_date          TEXT    NOT NULL,
    end_date            TEXT    NOT NULL,
    params_json         TEXT    NOT NULL,
    -- 6 大核心指标（无交易或分母为0存 NULL，前端展示 '—'）
    total_return_pct    TEXT    NULL,
    annual_return_pct   TEXT    NULL,
    win_rate_pct        TEXT    NULL,
    profit_loss_ratio   TEXT    NULL,
    max_drawdown_pct    TEXT    NULL,
    total_trades        INTEGER NOT NULL DEFAULT 0,
    equity_curve_json   TEXT    NOT NULL DEFAULT '[]',                 -- [{date, strategyNav, hs300Nav, drawdownPct}]
    strategy_style      TEXT    NOT NULL DEFAULT 'BALANCED',           -- V3.0: CONSERVATIVE | BALANCED | AGGRESSIVE
    style_stats_json    TEXT    NOT NULL DEFAULT '{}',                 -- V3.0: {lurk:{...}, breakout:{...}}
    error_message       TEXT    NULL,
    started_at          TEXT    NOT NULL,
    finished_at         TEXT    NULL
);

CREATE TABLE IF NOT EXISTS backtest_trades (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          INTEGER NOT NULL REFERENCES backtest_runs(id) ON DELETE CASCADE,
    code            TEXT    NOT NULL,
    name            TEXT    NOT NULL,
    buy_date        TEXT    NOT NULL,
    buy_price       TEXT    NOT NULL,
    sell_date       TEXT    NOT NULL,
    sell_price      TEXT    NOT NULL,
    shares          INTEGER NOT NULL,
    sell_reason     TEXT    NOT NULL,
    total_fee       TEXT    NOT NULL,
    net_pnl         TEXT    NOT NULL,
    return_pct      TEXT    NOT NULL,
    pick_style      TEXT    NOT NULL DEFAULT 'LURK',                   -- V3.0: LURK | BREAKOUT
    entry_temp_level TEXT   NOT NULL DEFAULT 'GREEN',                  -- V3.0: GREEN | YELLOW | RED
    stop_loss_price TEXT    NULL                                       -- V3.0: 动态支撑止损价
);
CREATE INDEX IF NOT EXISTS idx_backtest_trades_run ON backtest_trades(run_id, id ASC);

-- 20. 调度任务与备份审计日志表
CREATE TABLE IF NOT EXISTS system_job_logs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    job_name        TEXT    NOT NULL,
    trade_date      TEXT    NULL,
    status          TEXT    NOT NULL CHECK (status IN ('SUCCESS', 'WARN', 'FAILED')),
    duration_ms     INTEGER NOT NULL DEFAULT 0,
    summary         TEXT    NOT NULL DEFAULT '',
    local_path      TEXT    NULL,
    nas_status      TEXT    NULL,                                      -- SUCCESS | FAILED | UNCONFIGURED
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_job_logs_recent ON system_job_logs(created_at DESC, job_name);

-- 初始单行默认种子（幂等）
INSERT OR IGNORE INTO system_settings (id) VALUES (1);
INSERT OR IGNORE INTO paper_account (id) VALUES (1);

-- =============================================================================
-- PART 1B: V2.0 全球视野·产业风口与逻辑催化雷达 SQLite OLTP 增量表（Expand-Only，零侵入 V1.0）
-- =============================================================================

-- 21. V2.0 全球视野与风口雷达配置表（单行 id=1，与 V1.0 system_settings 物理隔离零风险）
CREATE TABLE IF NOT EXISTS radar_settings (
    id                          INTEGER PRIMARY KEY CHECK (id = 1),
    yahoo_enabled               INTEGER NOT NULL DEFAULT 1,
    sec_enabled                 INTEGER NOT NULL DEFAULT 1,
    sec_user_agent              TEXT    NOT NULL DEFAULT '',
    rss_enabled                 INTEGER NOT NULL DEFAULT 1,
    akshare_enabled             INTEGER NOT NULL DEFAULT 1,
    us_tech_symbols_json        TEXT    NOT NULL DEFAULT '["^SOX","NVDA","AAPL","TSLA","MU","TSM","MSFT","META","AMZN"]',
    premarket_batch_time        TEXT    NOT NULL DEFAULT '08:45',
    postmarket_batch_time       TEXT    NOT NULL DEFAULT '15:45',
    intraday_interval_min       INTEGER NOT NULL DEFAULT 15,
    s_tier_push_enabled         INTEGER NOT NULL DEFAULT 1,
    s_tier_daily_limit          INTEGER NOT NULL DEFAULT 3,
    commodity_1d_pct_threshold  TEXT    NOT NULL DEFAULT '2.5',
    commodity_5d_pct_threshold  TEXT    NOT NULL DEFAULT '5.0',
    receipt_5d_drop_threshold   TEXT    NOT NULL DEFAULT '5.0',
    crowding_overheat_pct       INTEGER NOT NULL DEFAULT 85,
    crowding_window_days        INTEGER NOT NULL DEFAULT 120 CHECK (crowding_window_days IN (120, 250)),
    high_pos_10d_pct            INTEGER NOT NULL DEFAULT 20,
    high_pos_20d_pct            INTEGER NOT NULL DEFAULT 35,
    unlock_ratio_threshold_pct  TEXT    NOT NULL DEFAULT '5.0',
    earnings_blindbox_days      INTEGER NOT NULL DEFAULT 5,
    updated_at                  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 22. V2.0 全球权威财经与科技官网 RSS 源配置表
CREATE TABLE IF NOT EXISTS radar_rss_sources (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    name                 TEXT    NOT NULL,
    url                  TEXT    NOT NULL UNIQUE,
    category             TEXT    NOT NULL DEFAULT 'GLOBAL_TECH',
    is_preset            INTEGER NOT NULL DEFAULT 0,
    enabled              INTEGER NOT NULL DEFAULT 1,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    last_ok_at           TEXT    NULL,
    last_error_at        TEXT    NULL,
    last_error_msg       TEXT    NULL,
    created_at           TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at           TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 23. V2.0 雷达批处理执行日志表
CREATE TABLE IF NOT EXISTS radar_runs (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    mode                 TEXT    NOT NULL CHECK (mode IN ('PREMARKET', 'POSTMARKET', 'INTRADAY', 'FULL')),
    status               TEXT    NOT NULL CHECK (status IN ('RUNNING', 'SUCCESS', 'PARTIAL', 'FAILED')),
    raw_items_count      INTEGER NOT NULL DEFAULT 0,
    filtered_items_count INTEGER NOT NULL DEFAULT 0,
    noise_reduction_pct  TEXT    NOT NULL DEFAULT '0.00',
    llm_calls_count      INTEGER NOT NULL DEFAULT 0,
    events_created_count INTEGER NOT NULL DEFAULT 0,
    alerts_sent_count    INTEGER NOT NULL DEFAULT 0,
    error_message        TEXT    NULL,
    started_at           TEXT    NOT NULL,
    finished_at          TEXT    NULL
);
CREATE INDEX IF NOT EXISTS idx_radar_runs_started ON radar_runs(started_at DESC, id DESC);

-- 24. V2.0 全球隔夜风向与汇率水龙头快照表
CREATE TABLE IF NOT EXISTS radar_macro_snapshots (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_date       TEXT    NOT NULL,
    captured_at      TEXT    NOT NULL,
    regime           TEXT    NOT NULL CHECK (regime IN ('TAILWIND', 'NEUTRAL', 'HEADWIND')),
    total_score      INTEGER NOT NULL DEFAULT 0,
    cnh_rate         TEXT    NULL,
    cnh_change_pct   TEXT    NULL,
    cnh_direction    TEXT    NOT NULL DEFAULT 'UNKNOWN' CHECK (cnh_direction IN ('APPRECIATION', 'DEPRECIATION', 'FLAT', 'UNKNOWN')),
    tnx_yield        TEXT    NULL,
    tnx_change_bp    TEXT    NULL,
    dxy_value        TEXT    NULL,
    dxy_change_pct   TEXT    NULL,
    hxc_change_pct   TEXT    NULL,
    hstech_change_pct TEXT   NULL,
    sox_change_pct   TEXT    NULL,
    us_market_closed INTEGER NOT NULL DEFAULT 0,
    us_tech_json     TEXT    NOT NULL DEFAULT '[]',
    plain_summary    TEXT    NOT NULL DEFAULT '',
    source_notes_json TEXT   NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS idx_radar_macro_date ON radar_macro_snapshots(trade_date DESC, id DESC);

-- 25. V2.0 内外盘商品涨价与去库雷达信号表
CREATE TABLE IF NOT EXISTS radar_commodity_signals (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_date           TEXT    NOT NULL,
    symbol               TEXT    NOT NULL,
    name                 TEXT    NOT NULL,
    market_source        TEXT    NOT NULL CHECK (market_source IN ('YAHOO_GLOBAL', 'THS_FUTURES', 'AKSHARE_SPOT')),
    latest_price         TEXT    NULL,
    unit                 TEXT    NOT NULL DEFAULT '',
    change_1d_pct        TEXT    NULL,
    change_5d_pct        TEXT    NULL,
    is_60d_high          INTEGER NOT NULL DEFAULT 0,
    receipt_5d_change_pct TEXT   NULL,
    basis_value          TEXT    NULL,
    basis_status         TEXT    NOT NULL DEFAULT 'UNKNOWN' CHECK (basis_status IN ('PREMIUM', 'DISCOUNT', 'FLAT', 'UNKNOWN')),
    resonance_level      TEXT    NOT NULL DEFAULT 'NORMAL' CHECK (resonance_level IN ('STRONG_RESONANCE', 'PRICE_WATCH', 'DESTOCK_LURK', 'NORMAL', 'DROP_WARN')),
    benefit_sectors_json TEXT    NOT NULL DEFAULT '[]',
    pressure_sectors_json TEXT   NOT NULL DEFAULT '[]',
    holding_related      INTEGER NOT NULL DEFAULT 0,
    data_delayed         INTEGER NOT NULL DEFAULT 0,
    updated_at           TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE(trade_date, symbol)
);
CREATE INDEX IF NOT EXISTS idx_radar_commodity_date ON radar_commodity_signals(trade_date DESC, resonance_level);

-- 26. V2.0 行业/概念板块拥挤度周期表
CREATE TABLE IF NOT EXISTS radar_sector_crowding (
    trade_date            TEXT    NOT NULL,
    sector_code           TEXT    NOT NULL,
    sector_name           TEXT    NOT NULL,
    change_1d_pct         TEXT    NULL,
    turnover              TEXT    NOT NULL DEFAULT '0.00',
    market_total_turnover TEXT    NOT NULL DEFAULT '0.00',
    turnover_share_pct    TEXT    NOT NULL DEFAULT '0.00',
    percentile_120d       TEXT    NULL,
    percentile_250d       TEXT    NULL,
    volume_ratio_5_20     TEXT    NULL,
    history_days          INTEGER NOT NULL DEFAULT 0,
    crowding_stage        TEXT    NOT NULL CHECK (crowding_stage IN ('LURKING', 'MAIN_DIVERGENCE', 'OVERHEATED', 'NEW_CONCEPT')),
    catalyst_count        INTEGER NOT NULL DEFAULT 0,
    updated_at            TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (trade_date, sector_code)
);
CREATE INDEX IF NOT EXISTS idx_radar_crowding_date ON radar_sector_crowding(trade_date DESC, catalyst_count DESC);

-- 27. V2.0 全渠道催化事件与零幻觉双向传导卡片表
CREATE TABLE IF NOT EXISTS radar_catalyst_events (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_date             TEXT    NOT NULL,
    published_at           TEXT    NOT NULL,
    tier                   TEXT    NOT NULL CHECK (tier IN ('S', 'A', 'B')),
    source_type            TEXT    NOT NULL CHECK (source_type IN ('THS_FLASH', 'THS_TOPIC', 'THS_ANOMALY', 'SEC_8K', 'GLOBAL_RSS', 'COMMODITY')),
    source_name            TEXT    NOT NULL,
    external_id            TEXT    NOT NULL UNIQUE,
    original_title         TEXT    NOT NULL,
    zh_title               TEXT    NOT NULL,
    original_snippet       TEXT    NOT NULL DEFAULT '',
    source_url             TEXT    NULL,
    plain_essence          TEXT    NOT NULL DEFAULT '',
    benefit_chain_json     TEXT    NOT NULL DEFAULT '[]',
    pressure_chain_json    TEXT    NOT NULL DEFAULT '[]',
    anchored_sectors_json  TEXT    NOT NULL DEFAULT '[]',
    crowding_stage         TEXT    NOT NULL DEFAULT 'NEW_CONCEPT',
    candidates_json        TEXT    NOT NULL DEFAULT '[]',
    benchmark_leaders_json TEXT    NOT NULL DEFAULT '[]',
    risk_folded_json       TEXT    NOT NULL DEFAULT '[]',
    risk_folded_count      INTEGER NOT NULL DEFAULT 0,
    llm_used               INTEGER NOT NULL DEFAULT 0,
    llm_degraded           INTEGER NOT NULL DEFAULT 0,
    holding_related        INTEGER NOT NULL DEFAULT 0,
    bookmarked             INTEGER NOT NULL DEFAULT 0,
    push_status            TEXT    NOT NULL DEFAULT 'NOT_PUSHED',
    created_at             TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_radar_events_query ON radar_catalyst_events(trade_date DESC, tier, published_at DESC);

-- 28. V2.0 交互式《投研推演沙盘》历史与事后 1/3/5/10 日复盘表
CREATE TABLE IF NOT EXISTS radar_sandbox_runs (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    created_trade_date     TEXT    NOT NULL,
    input_text             TEXT    NOT NULL,
    only_allowed_boards    INTEGER NOT NULL DEFAULT 1,
    fold_risk_stocks       INTEGER NOT NULL DEFAULT 1,
    llm_used               INTEGER NOT NULL DEFAULT 0,
    llm_degraded           INTEGER NOT NULL DEFAULT 0,
    zh_title               TEXT    NOT NULL DEFAULT '',
    plain_essence          TEXT    NOT NULL DEFAULT '',
    benefit_chain_json     TEXT    NOT NULL DEFAULT '[]',
    pressure_chain_json    TEXT    NOT NULL DEFAULT '[]',
    anchored_sectors_json  TEXT    NOT NULL DEFAULT '[]',
    crowding_stage         TEXT    NOT NULL DEFAULT 'NEW_CONCEPT',
    candidates_json        TEXT    NOT NULL DEFAULT '[]',
    benchmark_leaders_json TEXT    NOT NULL DEFAULT '[]',
    risk_folded_json       TEXT    NOT NULL DEFAULT '[]',
    risk_folded_count      INTEGER NOT NULL DEFAULT 0,
    top3_codes_json        TEXT    NOT NULL DEFAULT '[]',
    ret_1d_sector          TEXT    NULL,
    ret_1d_top3            TEXT    NULL,
    ret_3d_sector          TEXT    NULL,
    ret_3d_top3            TEXT    NULL,
    ret_5d_sector          TEXT    NULL,
    ret_5d_top3            TEXT    NULL,
    ret_10d_sector         TEXT    NULL,
    ret_10d_top3           TEXT    NULL,
    created_at             TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_radar_sandbox_date ON radar_sandbox_runs(created_at DESC, id DESC);

-- 29. V2.0 个股解禁/财报日历/内部人与单季业绩缓存表（支持 3 日缓存降级）
CREATE TABLE IF NOT EXISTS radar_stock_calendars (
    code                         TEXT    PRIMARY KEY,
    thscode                      TEXT    NOT NULL,
    unlock_date                  TEXT    NULL,
    unlock_ratio_pct             TEXT    NULL,
    next_earnings_date           TEXT    NULL,
    earnings_trading_days_left   INTEGER NULL,
    has_positive_preannounce_30d INTEGER NOT NULL DEFAULT 0,
    has_buyback_60d              INTEGER NOT NULL DEFAULT 0,
    has_reduction_30d            INTEGER NOT NULL DEFAULT 0,
    reduction_ratio_pct          TEXT    NULL,
    latest_q_net_profit          TEXT    NULL,
    latest_q_yoy_pct             TEXT    NULL,
    prev_q_yoy_pct               TEXT    NULL,
    org_net_buy_5d               TEXT    NULL,
    calendar_source_ok           INTEGER NOT NULL DEFAULT 0,
    fetched_at                   TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 30. V2.0 外部数据源健康状态表
CREATE TABLE IF NOT EXISTS radar_source_health (
    source_key           TEXT    PRIMARY KEY,
    display_name         TEXT    NOT NULL,
    status               TEXT    NOT NULL DEFAULT 'UP' CHECK (status IN ('UP', 'DEGRADED', 'PAUSED')),
    last_ok_at           TEXT    NULL,
    last_error_at        TEXT    NULL,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    latency_ms           INTEGER NULL,
    message              TEXT    NOT NULL DEFAULT '',
    updated_at           TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 31. V2.0 单票异步 Kronos 立即测算任务表
CREATE TABLE IF NOT EXISTS radar_kronos_tasks (
    task_id       TEXT    PRIMARY KEY,
    code          TEXT    NOT NULL,
    status        TEXT    NOT NULL CHECK (status IN ('PENDING', 'RUNNING', 'SUCCESS', 'FAILED')),
    result_json   TEXT    NULL,
    error_message TEXT    NULL,
    created_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    finished_at   TEXT    NULL
);

-- V2.0 默认单行与预置全球 RSS 种子（幂等）
INSERT OR IGNORE INTO radar_settings (id) VALUES (1);
INSERT OR IGNORE INTO radar_rss_sources (name, url, category, is_preset, enabled) VALUES
    ('CNBC 全球财经', 'https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114', 'GLOBAL_FINANCE', 1, 1),
    ('PR Newswire 科技通稿', 'https://www.prnewswire.com/rss/technology-latest-news/technology-latest-news-list.rss', 'TECH_WIRE', 1, 1),
    ('Business Wire 商业科技', 'https://feed.businesswire.com/rss/home/?rss=G1QFDERJXkJeEFtQWQ==', 'TECH_WIRE', 1, 1),
    ('NVIDIA 官方博客', 'https://blogs.nvidia.com/feed/', 'TECH_GIANT', 1, 1),
    ('OpenAI 官方新闻', 'https://openai.com/news/rss.xml', 'TECH_GIANT', 1, 1),
    ('AMD 官方新闻室', 'https://ir.amd.com/rss/news-releases.xml', 'TECH_GIANT', 1, 1);


-- =============================================================================
-- PART 1C: V3.0 两级 AI 投委会·双风格智能选股引擎 SQLite OLTP 增量表（Expand-Only，100% 无损兼容既有库）
-- 注意：对已存在的线上 app.sqlite，应用启动 init() 须以 PRAGMA table_info 幂等补齐
--       paper_positions / paper_trades / backtest_runs / backtest_trades 的 V3.0 新增列。
-- =============================================================================

-- 32. V3.0 两级 AI 投委会与双风格引擎配置表（单行 id=1，与 system_settings 物理隔离）
CREATE TABLE IF NOT EXISTS v3_engine_settings (
    id                      INTEGER PRIMARY KEY CHECK (id = 1),
    strategy_style          TEXT    NOT NULL DEFAULT 'BALANCED' CHECK (strategy_style IN ('CONSERVATIVE', 'BALANCED', 'AGGRESSIVE')),
    quota_green             INTEGER NOT NULL DEFAULT 5 CHECK (quota_green BETWEEN 2 AND 6),
    quota_yellow            INTEGER NOT NULL DEFAULT 4 CHECK (quota_yellow BETWEEN 1 AND 5),
    quota_red               INTEGER NOT NULL DEFAULT 2 CHECK (quota_red BETWEEN 0 AND 2),
    red_position_scale_pct  INTEGER NOT NULL DEFAULT 50 CHECK (red_position_scale_pct BETWEEN 20 AND 60),
    wide_net_size           INTEGER NOT NULL DEFAULT 35 CHECK (wide_net_size BETWEEN 20 AND 50),
    stop_corridor_min_pct   TEXT    NOT NULL DEFAULT '3.0',
    stop_corridor_max_pct   TEXT    NOT NULL DEFAULT '8.0',
    breakout_p80_weight_pct INTEGER NOT NULL DEFAULT 50 CHECK (breakout_p80_weight_pct BETWEEN 0 AND 80),
    min_rr_balanced         TEXT    NOT NULL DEFAULT '1.20',
    min_rr_conservative     TEXT    NOT NULL DEFAULT '1.50',
    min_rr_aggressive       TEXT    NOT NULL DEFAULT '1.10',
    max_llm_calls_per_run   INTEGER NOT NULL DEFAULT 10 CHECK (max_llm_calls_per_run BETWEEN 4 AND 15),
    max_per_sector          INTEGER NOT NULL DEFAULT 2 CHECK (max_per_sector BETWEEN 1 AND 3),
    breakout_gap_abort_pct  TEXT    NOT NULL DEFAULT '2.0',
    updated_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 33. V3.0 选股批次扩展元数据表（与 funnel_runs 1:1 关联，承载 5 步漏斗与投委会审计指标）
CREATE TABLE IF NOT EXISTS v3_run_meta (
    run_id                      INTEGER PRIMARY KEY REFERENCES funnel_runs(id) ON DELETE CASCADE,
    engine_version              TEXT    NOT NULL DEFAULT 'V3',
    active_style                TEXT    NOT NULL DEFAULT 'BALANCED' CHECK (active_style IN ('CONSERVATIVE', 'BALANCED', 'AGGRESSIVE')),
    n0_universe                 INTEGER NOT NULL DEFAULT 0,
    n1_board_safe               INTEGER NOT NULL DEFAULT 0,
    n2_wide_net                 INTEGER NOT NULL DEFAULT 0,
    n3_preliminary              INTEGER NOT NULL DEFAULT 0,
    n4_final_selected           INTEGER NOT NULL DEFAULT 0,
    llm_calls_used              INTEGER NOT NULL DEFAULT 0,
    llm_calls_budget            INTEGER NOT NULL DEFAULT 10,
    llm_degraded                INTEGER NOT NULL DEFAULT 0,
    llm_degraded_reason         TEXT    NOT NULL DEFAULT '',
    veto_count                  INTEGER NOT NULL DEFAULT 0,
    sector_cap_replaced_count   INTEGER NOT NULL DEFAULT 0,
    hallucination_dropped_count INTEGER NOT NULL DEFAULT 0,
    recalculated_at             TEXT    NULL,
    updated_at                  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- 34. V3.0 宽网候选与 AI 投委会审评明细档案表（持久化 S_lurk/S_break/P20/P50/P80/S_ai，支撑 D1 毫秒级零 LLM 风格切换重算）
CREATE TABLE IF NOT EXISTS v3_candidate_profiles (
    run_id                 INTEGER NOT NULL REFERENCES funnel_runs(id) ON DELETE CASCADE,
    trade_date             TEXT    NOT NULL,
    code                   TEXT    NOT NULL,
    thscode                TEXT    NOT NULL,
    engine_version         TEXT    NOT NULL DEFAULT 'V3',
    initial_style          TEXT    NOT NULL CHECK (initial_style IN ('LURK', 'BREAKOUT', 'WATCHING')),
    final_style            TEXT    NOT NULL CHECK (final_style IN ('LURK', 'BREAKOUT', 'WATCHING')),
    stage_status           TEXT    NOT NULL CHECK (stage_status IN ('FINAL_SELECTED', 'FINAL_ELIMINATED', 'VETOED', 'PRELIMINARY_ELIMINATED', 'LOW_RR', 'SECTOR_CAP_REPLACED', 'WATCHLIST_ONLY')),
    stage_reason           TEXT    NOT NULL DEFAULT '',
    in_wide_net            INTEGER NOT NULL DEFAULT 0,
    passed_preliminary     INTEGER NOT NULL DEFAULT 0,
    s_lurk                 REAL    NOT NULL DEFAULT 0,
    s_break                REAL    NOT NULL DEFAULT 0,
    s_track                REAL    NOT NULL DEFAULT 0,
    s_kronos               REAL    NOT NULL DEFAULT 0,
    s_ai                   REAL    NULL,
    s_final                REAL    NOT NULL DEFAULT 0,
    score_breakdown_json   TEXT    NOT NULL DEFAULT '{}',
    kronos_p20             TEXT    NULL,
    kronos_p50             TEXT    NULL,
    kronos_p80             TEXT    NULL,
    tech_support_price     TEXT    NULL,
    stop_anchor_source     TEXT    NOT NULL DEFAULT '',
    target_formula_note    TEXT    NOT NULL DEFAULT '',
    sector_crowding_stage  TEXT    NOT NULL DEFAULT 'NEW_CONCEPT',
    catalyst_matched       INTEGER NOT NULL DEFAULT 0,
    catalyst_summary       TEXT    NOT NULL DEFAULT '',
    preliminary_reason     TEXT    NOT NULL DEFAULT '',
    ai_veto                INTEGER NOT NULL DEFAULT 0,
    ai_veto_reason         TEXT    NOT NULL DEFAULT '',
    ai_core_logic          TEXT    NOT NULL DEFAULT '',
    ai_risk_audit          TEXT    NOT NULL DEFAULT '',
    notice_titles_json     TEXT    NOT NULL DEFAULT '[]',
    notice_missing         INTEGER NOT NULL DEFAULT 0,
    red_trial_mode         INTEGER NOT NULL DEFAULT 0,
    position_scale_pct     INTEGER NOT NULL DEFAULT 100,
    created_at             TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (run_id, code)
);
CREATE INDEX IF NOT EXISTS idx_v3_profiles_run_status ON v3_candidate_profiles(run_id, stage_status, s_final DESC);
CREATE INDEX IF NOT EXISTS idx_v3_profiles_code_date ON v3_candidate_profiles(code, trade_date DESC, run_id DESC);

-- 35. V3.0 10万模拟仓双风格撮合与跳空放弃审计日志表（D2 跳空 > +2.0% 自动放弃追高留痕）
CREATE TABLE IF NOT EXISTS paper_match_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_date  TEXT    NOT NULL,
    code        TEXT    NOT NULL,
    name        TEXT    NOT NULL,
    pick_style  TEXT    NOT NULL CHECK (pick_style IN ('LURK', 'BREAKOUT')),
    action      TEXT    NOT NULL CHECK (action IN ('FILLED', 'SKIPPED_GAP_TOO_HIGH', 'SKIPPED_LIMIT_UP', 'SKIPPED_NO_CASH', 'SKIPPED_RED_CAP')),
    open_price  TEXT    NULL,
    limit_price TEXT    NULL,
    gap_pct     TEXT    NULL,
    reason      TEXT    NOT NULL,
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_paper_match_logs_date ON paper_match_logs(trade_date DESC, id DESC);

-- V3.0 默认配置单行种子（幂等）
INSERT OR IGNORE INTO v3_engine_settings (id) VALUES (1);


-- =============================================================================
-- PART 2: DuckDB OLAP SCHEMA (data/market.duckdb)
-- 说明：兼容 Financial-API/python marketdb 的 Parquet Dump 布局，扩展支撑选股与回测
-- =============================================================================

-- 1. A 股交易日历表
CREATE TABLE IF NOT EXISTS trading_calendar (
    trade_date  DATE PRIMARY KEY,
    is_open     BOOLEAN NOT NULL
);

-- 2. A 股标的维表（支持代码/名称/拼音首字母搜索与板块权限判定）
CREATE TABLE IF NOT EXISTS dim_stocks (
    thscode         VARCHAR PRIMARY KEY,  -- '600519.SH'
    code            VARCHAR NOT NULL,     -- '600519'
    name            VARCHAR NOT NULL,
    pinyin_abbr     VARCHAR NOT NULL DEFAULT '',
    board           VARCHAR NOT NULL,     -- 'MAIN' | 'CHINEXT' | 'STAR' | 'BSE'
    list_date       DATE,
    is_st           BOOLEAN NOT NULL DEFAULT FALSE,
    is_delisting    BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 3. 全市场日 K 表（由 daily-k / daily-k-10d Parquet UPSERT 入库）
CREATE TABLE IF NOT EXISTS daily_bars (
    thscode     VARCHAR NOT NULL,
    trade_date  DATE    NOT NULL,
    open        DOUBLE  NOT NULL,
    high        DOUBLE  NOT NULL,
    low         DOUBLE  NOT NULL,
    close       DOUBLE  NOT NULL,
    volume      DOUBLE  NOT NULL,
    turnover    DOUBLE  NOT NULL,
    PRIMARY KEY (thscode, trade_date)
);

-- 4. 全市场除权除息复权事件表（由 adjustment-factors Parquet UPSERT 入库）
CREATE TABLE IF NOT EXISTS adjustment_factors (
    thscode             VARCHAR NOT NULL,
    ex_date             DATE    NOT NULL,
    dividend_per_share  DOUBLE  NOT NULL DEFAULT 0,
    per_share_bonus     DOUBLE  NOT NULL DEFAULT 0,
    allotment_ratio     DOUBLE  NOT NULL DEFAULT 0,
    allotment_price     DOUBLE  NOT NULL DEFAULT 0,
    PRIMARY KEY (thscode, ex_date)
);

-- 5. 核心指数与同花顺行业/概念板块日 K 表（含 000001.SH 上证、000300.SH 沪深300 及主线板块）
CREATE TABLE IF NOT EXISTS index_daily_bars (
    index_code  VARCHAR NOT NULL,
    index_name  VARCHAR NOT NULL,
    index_type  VARCHAR NOT NULL,  -- 'BROAD' | 'INDUSTRY' | 'CONCEPT'
    trade_date  DATE    NOT NULL,
    open        DOUBLE,
    high        DOUBLE,
    low         DOUBLE,
    close       DOUBLE,
    volume      DOUBLE,
    turnover    DOUBLE,
    PRIMARY KEY (index_code, trade_date)
);

-- 6. 板块成分股映射与最新基本面/风险排雷快照表
CREATE TABLE IF NOT EXISTS sector_constituents (
    sector_code VARCHAR NOT NULL,
    sector_name VARCHAR NOT NULL,
    thscode     VARCHAR NOT NULL,
    updated_at  DATE    NOT NULL,
    PRIMARY KEY (sector_code, thscode)
);

CREATE TABLE IF NOT EXISTS stock_fundamental_risks (
    thscode             VARCHAR PRIMARY KEY,
    pe_ttm              DOUBLE,
    pb                  DOUBLE,
    roe_pct             DOUBLE,
    latest_net_profit   DOUBLE,
    has_loss_warning    BOOLEAN NOT NULL DEFAULT FALSE,  -- 亏损/预亏暴雷
    has_regulatory_risk BOOLEAN NOT NULL DEFAULT FALSE,  -- 立案调查/违规减持
    risk_summary        VARCHAR NOT NULL DEFAULT '',
    updated_at          DATE    NOT NULL
);

-- 7. V2.0 期货主连日 K、历史仓单库存与基差表（同花顺公开接口）
CREATE TABLE IF NOT EXISTS futures_daily_bars (
    thscode           VARCHAR NOT NULL,
    variety_code      VARCHAR NOT NULL,
    variety_name      VARCHAR NOT NULL,
    trade_date        DATE    NOT NULL,
    open              DOUBLE,
    high              DOUBLE,
    low               DOUBLE,
    close             DOUBLE,
    volume            DOUBLE,
    open_interest     DOUBLE,
    warehouse_receipt DOUBLE,
    basis             DOUBLE,
    PRIMARY KEY (thscode, trade_date)
);

-- 8. V2.0 行业/概念板块历史成交额与全市场占比表（支撑 120/250 日拥挤度分位计算）
CREATE TABLE IF NOT EXISTS sector_turnover_history (
    sector_code           VARCHAR NOT NULL,
    sector_name           VARCHAR NOT NULL,
    trade_date            DATE    NOT NULL,
    close                 DOUBLE,
    change_1d_pct         DOUBLE,
    turnover              DOUBLE  NOT NULL DEFAULT 0,
    market_total_turnover DOUBLE  NOT NULL DEFAULT 0,
    turnover_share_pct    DOUBLE  NOT NULL DEFAULT 0,
    PRIMARY KEY (sector_code, trade_date)
);
