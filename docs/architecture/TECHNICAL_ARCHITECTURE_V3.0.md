# 观澜（my_stock）V3.0《两级 AI 投委会 · 双风格智能选股引擎》技术架构设计方案

- **交付单号**：`DO-2026-0011`（目标版本 `v3.0.0-do-2026-0011`）
- **风险等级**：**R1（中风险·全栈核心选股引擎与前端重构，Expand-Only 无损兼容既有实盘与风口数据）**
- **权威上游**：`docs/PRD_V3.0.md`（只读）、`docs/architecture/openapi.yaml`（`v3.0.0`，66 路径 / 75 操作 / 148 Schema）、`docs/architecture/schema.sql`（SQLite 36 表 + DuckDB 9 表）、`docs/architecture/spec.yaml`（`AC-01`–`AC-32`）

---

## 1. 系统演进与架构全景

V3.0 经主人正式授权，**废止并替换 V1.0 旧版机械布尔选股漏斗与固定 `-7%` 止损口径**，将选股主引擎升级为三阶段流水线（**Stage 1 主板排雷与双赛道 35 强 → Stage 2 M4 `mps` Kronos 动态支撑止损与空间评估 → Stage 3 两级文字大模型 AI 投委会深审拍板**），并与 V2.0 产业风口雷达、10 万系统自动模拟仓、双模式历史回测器及钉钉简报深度打通；同时 **100% 无损保留** V1.0 大盘温度计、实盘账本、双源盘中盯盘与 V2.0 风口雷达。

```mermaid
flowchart LR
    U["全市场 ~5585 股 (DuckDB)"] --> S1A["Stage 1A: 9项主板底线排雷\n(60/00权限/ST/盈利/立案/30日解禁>=5%/上市180日/成交额/一字板/5日>=2板)"]
    R2["V2.0 产业风口雷达\n(S/A级催化/商品共振/710板块拥挤度)"] --> S1B
    S1A --> S1B["Stage 1B: 双赛道连续打分\nS_lurk(0~100) & S_break(0~100)\n合并去重 Top 35 强"]
    W["自选池 (独立观察通道)\n不占35强与精选配额"] --> S2
    S1B --> S2["Stage 2: 独立子进程 M4 mps Kronos\n8日 P20/P50/P80 + 3%~8%动态支撑止损\n风格化 P_target / RR / S_kronos"]
    S2 --> S3A["Stage 3A: AI 初审委员会\n35 -> 10~12 强 (3~4批 LLM)"]
    D30["按需深度档案补齐\n(近30日公告/单季增速/PE PB/V2暗雷)"] --> S3B
    S3A --> S3B["Stage 3B: AI 终审主审官\nS_ai(0~100) / 一票否决 / 三段大白话 (2~5次 LLM)"]
    S3B --> GATE["零幻觉白名单校验 + S_final排序\n+ 同板块<=2只 + 双风格保底 + 红黄绿灯配额(红灯仓位x0.5)"]
    GATE --> OUT1["今日作战台 & 选股5步漏斗"]
    GATE --> OUT2["16:30/09:10 钉钉双风格简报"]
    GATE --> OUT3["10万模拟仓双风格自动撮合\n(突破跳空>+2%放弃 / 红灯减半)"]
```

---

## 2. 核心模块设计与精确公式契约

### 2.1 三档作战风格参数矩阵（`backend/app/v3_engine.py` 唯一实现源）

| 参数 | `CONSERVATIVE`（保守稳健） | `BALANCED`（均衡波段·默认） | `AGGRESSIVE`（进取猎手） |
|---|---|---|---|
| 绿 / 黄 / 红灯默认配额上限 | `min(quota_green, 4)` / `min(quota_yellow, 3)` / `min(quota_red, 1)` | `quota_green (5)` / `quota_yellow (4)` / `quota_red (2)` | `quota_green (5)` / `quota_yellow (4)` / `quota_red (2)` |
| 绿 / 黄 / 红灯单票仓位系数 | `0.85` / `0.70` / `red_position_scale_pct/100 (0.50)` | `1.00` / `0.80` / `0.50` | `1.00` / `0.90` / `0.50` |
| 宽网 35 强 潜伏 : 突破配比 | `70% : 30%`（24 : 11） | `50% : 50%`（18 : 17） | `30% : 70%`（11 : 24） |
| 动态盈亏比底线 (`min_rr`) | `min_rr_conservative (1.50)` | `min_rr_balanced (1.20)` | `min_rr_aggressive (1.10)` |
| 终局分权重 (`S_track / S_kronos / S_ai`) | `0.35 / 0.35 / 0.30` | `0.30 / 0.30 / 0.40` | `0.35 / 0.25 / 0.40` |
| 突破型 `P_target` 权重 (`P50 / P80`) | `0.70 / 0.30` | `1 - w_p80 / w_p80`（默认 `0.50 / 0.50`） | `0.30 / 0.70` |

> **D1 毫秒级即时重算机制 (`POST /api/v1/screener/style`)**：
> 1. 持久化更新 `v3_engine_settings.strategy_style`；
> 2. 读取最近一轮已完成 V3.0 `funnel_runs` 对应的全部 `v3_candidate_profiles`（已持久化原始 `s_lurk`、`s_break`、`kronos_p20/p50/p80`、`tech_support_price`、`s_ai`、`ai_veto`、`ai_veto_reason` 等字段）；
> 3. **零 LLM 调用、零 Kronos 重算**：按新风格权重重算每只宽网候选的赛道归属与 `s_track`、突破型 `P_target`、动态盈亏比 `RR` 与 `s_kronos`、盈亏比底线过滤、`s_final`（若原 run 为 `llm_degraded` 或该股无 `s_ai` 则按 `0.50×S_track + 0.50×S_kronos`）、保留 `ai_veto=1` 硬剔除、重新应用「同板块 `≤ max_per_sector` 只」递补、双风格保底与灯色配额/单票仓位折算手数；
> 4. 事务内更新 `v3_candidate_profiles`、`funnel_candidates`、`v3_run_meta` 与 `funnel_runs.n4_final_top`，在 `< 50 ms` 内返回最新榜单与提示文案。

### 2.2 Stage 1：9 项底线安全排雷 + 双赛道连续打分（融合 V2.0）
1. **9 项硬性一票否决排雷**（任一失败直接剔除并记录 `funnel_l1_rejections`，绝不进入 35 强）：
   - ① `board_allowed`：属于用户已开启交易板块（默认仅 `MAIN` 沪深主板 `60/00`）；
   - ② `not_st_or_delisting`：非 `ST/*ST` 或退市整理；
   - ③ `earnings_ok`：最近报告期净利润 `>= 0` 且无预亏/暴雷公告（注：若 `stock_fundamental_risks` 尚未覆盖某股，先对通过其余 8 项的高分初筛池按批同步最新财报/公告，保证效率同时严守排雷）；
   - ④ `risk_notice_ok`：近 90 自然日无立案调查或违规减持；
   - ⑤ `unlock_30d_ok`：未来 30 自然日限售股解禁占流通股本 `< 5.0%`（读取 SQLite `radar_stock_calendars` / 东财解禁缓存；日历源正常且 `unlock_ratio_pct >= 5.0` 且 `0 <= (unlock_date - day) <= 30` 则剔除）；
   - ⑥ `listing_days_ok`：上市满 `min_listing_days`（默认 180）自然日；
   - ⑦ `liquidity_ok`：近 20 交易日日均成交额 `>= min_avg_turnover_20d`（默认 1.5 亿元）；
   - ⑧ `not_one_word_limit_up`：当日未一字涨停（`low < limit_up_price`，主板 `1.10`、创/科 `1.20`、北交 `1.30` 四舍五入 2 位小数）；
   - ⑨ `not_consecutive_limit_up`：近 5 个交易日累计涨停 `< 2` 次（`close >= round(prev_close * (1 + limit_rate), 2) - 0.01`）。
2. **双赛道连续打分（0~100 分，全部基于 DuckDB 日 K / 板块行情 + V2.0 本地缓存向量化计算，毫秒级完成）**：
   - **潜伏赛道分 `S_lurk`（0~100）**：
     - 位置安全垫与均线/箱体支撑企稳（0~35 分）：近 20 日涨幅温和、回踩 MA10/MA20/近 20 日箱体下沿附近且下影/缩量止跌；
     - V2.0 当日/近 2 日 S/A 级催化事件或商品涨价去库共振命中（0~30 分）：命中 S 级/强共振给高分、A 级/观察给中分；**若所属板块在 `radar_sector_crowding` 为 `OVERHEATED` 极度拥挤过热预警，固定扣 20 分**（最低截断 0）；
     - 业绩加速/困境反转/近 60 日回购增持（0~20 分）：读取 `radar_stock_calendars`（`latest_q_yoy_pct`、`has_positive_preannounce_30d`、`has_buyback_60d`）与 `stock_fundamental_risks`；
     - 缩量企稳量能健康（0~15 分）：近 5 日相对 20 日温和缩量且最新日无放量长阴破位。
   - **突破赛道分 `S_break`（0~100）**：
     - 主线板块动量与非过热约束（0~30 分）：来自 `ths.leaders()` Top 20 主线板块动量映射；**若所属板块为 V2.0 `OVERHEATED` 极度拥挤过热预警，直接扣 40 分强力压制**（最低截断 0）；
     - 放量突破近 20/60 日平台或均线质量（0~30 分）：量比 `1.3~3.5` 倍、阳线实体饱满、无长上影炸板高分；
     - 近 10/20 日相对沪深 300 超额强度 RS（0~25 分）；
     - 近 5 日龙虎榜机构净买与承接热度（0~15 分）：读取 `radar_stock_calendars.org_net_buy_5d` 与近 5 日量价承接度。
   - **宽网合并去重（Top `wide_net_size`，默认 35 只）**：
     - 按当前风格 `lurk_ratio : break_ratio` 分别取潜伏赛道前 `N_lurk` 与突破赛道前 `N_break` 并集补齐至 `wide_net_size`；同一股票双向入围时取 `max(S_lurk, S_break)` 作为初始赛道分 `S_track` 与初始风格（`LURK` 或 `BREAKOUT`）。

### 2.3 Stage 2：M4 `mps` Kronos 8 日通道 + 动态支撑止损走廊
- 继续由独立短生命周期子进程 `backend/app/workers/kronos_runner.py` 批量执行（35 强 + 自选观察股），主进程 0 `torch`；单票超时/异常隔离降级使用纯技术支撑 + 历史波动率估算（标 `kronosStatus='UNAVAILABLE'` 与 `Kronos 暂缺·技术估算`）。
- 精确计算公式（`Decimal` 2 位小数 `ROUND_HALF_UP`）：
  - `P_entry`：潜伏型取建议低吸区间中值（如 `[0.985*close, 1.005*close]` 或支撑位附近），突破型取建议突破确认区间中值（如 `[0.995*close, 1.015*close]`）；
  - `tech_support = max(min_low_10d, ma20 * 0.99)`（若均高于 `P_entry` 则取二者中低于 `P_entry` 的较优值；均无时取 `min_low_10d`）；
  - `raw_anchor = max(tech_support, kronos_p20)`（`kronos_p20` 缺失时取 `tech_support`）；
  - `P_stop = clamp(raw_anchor, P_entry * (1 - stop_max_pct/100), P_entry * (1 - stop_min_pct/100))`；同步生成 `stop_anchor_source` 清晰中文说明；
  - `P_target`：潜伏型 `= kronos_p50`；突破型 `= (1 - w_p80) * kronos_p50 + w_p80 * kronos_p80`（保守 `0.30` / 均衡 `breakout_p80_weight_pct` 默认 `0.50` / 进取 `0.70`）；
  - `RR = (P_target - P_entry) / (P_entry - P_stop)`（`P_target <= P_entry` 时 `RR = 0.00`）；
  - `S_kronos`：分段线性映射（`<1.0 → 0~30`、`1.0~1.2 → 30~50`、`1.2~2.0 → 50~80`、`2.0~3.0 → 80~100`、`>=3.0 → 100`）+ 8 日 `P50` 曲线斜率微调（±5 分，总分夹逼 `0~100`）；
  - `RR < min_rr(style)` 标记 `stage_status = 'LOW_RR'`，保留在 35 强明细中供透明复盘，不进入 AI 终审强推池。

### 2.4 Stage 3：两级文字大模型 AI 投委会（每轮严格 `6~10` 次调用 & 零幻觉自愈）
1. **全局 LLM 预算计次器**：严格受 `v3_engine_settings.max_llm_calls_per_run`（默认 10，范围 4–15）硬约束。
2. **第 1 级 · AI 初审委员会（`35 → 10~12` 只，3~4 次分组调用）**：
   - 将通过 `min_rr` 的宽网候选按每组 8~12 只切分 3~4 批，发送结构化 Prompt（含股票代码/名称、风格、板块与拥挤度、技术位置、`S_lurk`/`S_break`、Kronos `P20/P50/P80`、动态止损与 `RR`、命中 V2.0 催化摘要）；
   - 要求返回严格 JSON（兼容 `extract_json_object` 围栏提取）：`{"selected":[{"code":"...","reason":"..."}],"eliminated":[{"code":"...","reason":"..."}]}`；
   - **零幻觉校验**：所有返回 `code` 必须属于当批真实白名单，虚构代码立即丢弃并累加 `hallucination_dropped_count`；
   - **单批故障自愈**：单批超时/报错/JSON 解析失败仅重试 1 次；仍失败时对该组按 `0.50×S_track + 0.50×S_kronos` 自动取前 3 名保底晋级，不中断其他组与整轮流程。
3. **深度投研档案按需补齐（仅针对晋级的 `10~12` 只，设 40s 总耗时预算守护）**：
   - 拉取近 30 天公司真实公告列表（复用 `ths.notices` / `ths.news`，单票失败设 `notice_missing=1` 不中断并标注「近 30 天公司公告暂缺，下单前请核对」）；
   - 汇总最新单季营收/净利增速、PE/PB、`radar.stock_checkup()` 单股暗雷体检（解禁/财报盲盒/上游商品）及关联 V2.0 催化逻辑链。
4. **第 2 级 · AI 终审主审官（`10~12 → Top N`，2~5 次调用）**：
   - 按 2~4 组或分组精读 + 1 次总决选（严格控制第 1 级 + 第 2 级总调用次数在 `6~10` 次且 `<= max_llm_calls_per_run`），输出每只的 `s_ai (0~100)`、`veto (bool)`、`veto_reason`、`final_style (LURK/BREAKOUT)`、`core_logic`（大白话核心入选逻辑）与 `risk_audit`（大白话风险与暗雷排查）；
   - **零幻觉与全断降级**：虚构代码丢弃并计 `hallucination_dropped_count`；若大模型未配置或全断，无缝降级为 `0.50×S_track + 0.50×S_kronos` 排序与规则化大白话模板，置 `llm_degraded=1`。
5. **终局风控与全天候配额收口**：
   - 剔除 `ai_veto == true`（置 `VETOED`）；
   - 计算 `S_final = round(w_track*S_track + w_kronos*S_kronos + w_ai*S_ai, 1)`（降级态 `0.50*S_track + 0.50*S_kronos`）；
   - 按 `S_final` 降序遍历：
     - 行业集中度风控：若同细分 `sector_name` 已入选 `>= max_per_sector`（默认 2）只，置 `SECTOR_CAP_REPLACED` 并记录原因「同板块已有 K 只更高分标的入选，按行业集中度风控自动递补下一板块标的」；
     - 双风格保底：在 `BALANCED` 绿/黄灯且配额 `>= 3`、两赛道均有合格非否决终审股时，确保最终榜单至少各含 1 只 `LURK` 与 1 只 `BREAKOUT`；
     - 配额与红灯折半：按大盘灯色取配额上限（绿/黄/红），红灯日置 `red_trial_mode=1` 且 `position_scale_pct = red_position_scale_pct`（默认 50%），建议股数 `floor(total_capital * max_single_position_pct/100 * position_scale_pct/100 / P_entry / 100) * 100`。

### 2.5 10 万模拟仓 & 双模式回测器 V3.0 对齐
- **10 万模拟仓（`backend/app/paper.py`）**：
  - Expand-Only 保留既有持仓与历史记录（D3：`showV3ResetHint` 引导但不自动清空）；
  - 买入跟随最新 V3.0 `FINAL_SELECTED` 精选池：
    - `LURK`：实时价落入 `[buy_low, buy_high]`（且未封涨停）撮合；盘后断网校准按日内最低价触及区间中值补齐；
    - `BREAKOUT`：实时价进入突破确认区间 `[buy_low, buy_high]`（且未封涨停）撮合；若次日开盘价/首笔撮合价 `> buy_high * (1 + breakout_gap_abort_pct/100)`（默认 `+2.0%`），自动放弃追高并写入 `paper_match_logs`（`action='SKIPPED_GAP_TOO_HIGH'`，当日去重不重复刷日志）；
    - 红灯日入选标的按 `red_position_scale_pct/100`（默认 `0.5`）折半单票资金上限；
  - 持仓与交割单持久化 `pick_style`、`entry_temp_level`、`stop_loss_price`，`getPaperOverview` 返回 `styleStats`（`lurk` / `breakout` 各自交易笔数、胜率、盈亏比、净盈亏、平均收益率）与 `recentMatchLogs`，新增 `GET /paper/trades/export`。
- **双模式历史回测器（`backend/app/backtest.py`）**：
  - `FAST_DISCIPLINE`（默认 1~2 年，**0 次外部 LLM 调用**）：基于 DuckDB 历史行情高速跑通 V3.0 9 项排雷 + 双赛道连续打分 + `3.0%~8.0%` 动态支撑止损 + 三档作战风格 + 红灯轻仓折半（`enableRedTrial`）；
  - `FULL_KRONOS_AI`（1~3 个月短周期专项）：叠加 `kronos_runner.py` 8 日 `P20/P50/P80` 与动态支撑止损；
  - 输出 `strategyStyle`、`styleStats`（双风格收益与胜率对照），逐笔记录 `pickStyle`、`entryTempLevel`、`stopLossPrice` 并同步体现在 Excel 导出中。

---

## 3. 数据库 Expand-Only 无损迁移规范

1. 新增 4 张 SQLite 表（`v3_engine_settings`、`v3_run_meta`、`v3_candidate_profiles`、`paper_match_logs`），幂等创建与种子初始化；
2. 对既有 4 张表执行幂等 `ALTER TABLE ADD COLUMN`（`db.py` `init()` 内检查 `PRAGMA table_info`，已存在则跳过）：
   - `paper_positions`：`pick_style TEXT NOT NULL DEFAULT 'LURK'`、`entry_temp_level TEXT NOT NULL DEFAULT 'GREEN'`
   - `paper_trades`：`pick_style TEXT NOT NULL DEFAULT 'LURK'`、`entry_temp_level TEXT NOT NULL DEFAULT 'GREEN'`、`stop_loss_price TEXT NULL`
   - `backtest_runs`：`strategy_style TEXT NOT NULL DEFAULT 'BALANCED'`、`style_stats_json TEXT NOT NULL DEFAULT '{}'`
   - `backtest_trades`：`pick_style TEXT NOT NULL DEFAULT 'LURK'`、`entry_temp_level TEXT NOT NULL DEFAULT 'GREEN'`、`stop_loss_price TEXT NULL`
3. 严禁 `DROP TABLE` 或破坏既有 `portfolio_*` / `watchlist_items` / `alert_logs` / `radar_*` / `encrypted_secrets` / DuckDB `daily_bars` 任何一行数据。

---

## 4. 前端 V3.0 现代金融作战台重构规范（严守 `ui-ux-pro-max` 红线）

1. **选股与自选池（`Screener.vue`）**：
   - 顶部 **5 步透明漏斗条**（点击第 2~5 步自动切换/联动筛选下方明细）、**三档作战风格分段切换器**（调用 `POST /screener/style` 毫秒级重算并轻提示，旁置「手动重跑选股」按钮）、生效板块徽章与本轮 AI 投委会调用/降级状态徽章；
   - 默认页签「今日每日精选（AI 终审榜单）」：红灯防守期顶部醒目警示横幅 + 高密度双风格卡片（蓝绿「低位潜伏」/赤橙「强势突破」、红灯轻仓试错徽章、三维度进度条 `S_track / S_kronos / S_ai`、AI 核心逻辑与暗雷排查大白话、四块 `tabular-nums` 操作数字、公告暂缺橙色复核徽章、底部「查看详情 / 5 秒记实盘 / 加入自选」）；
   - 「宽网 35 强与 AI 审评轨迹」透明复盘表：全部 7 要素、状态徽章高亮（终审入选/一票否决/集中度递补/初审淘汰/盈亏比低于底线/终审淘汰）、顶部关键字+状态+风格+催化查询与表头多选筛选、固定名称与操作列、50/200 分页与 Excel 导出；
   - 「我的自选观察股」明确分区标识「已开权限自选」与「未开权限自选（仅观察·不占每日精选名额）」。
2. **今日作战台（`Home.vue`）**：顶部新增当前作战风格徽章与快捷切换、配额徽章与「查看 35 强审评轨迹 →」入口；精选卡片直接复用 V3.0 双风格卡片；红灯日不再折叠为空白，醒目展示 1~2 只轻仓试错卡与红色警示横幅。
3. **单股详情页（`Stock.vue`）**：ECharts K 线与 Kronos 图新增动态支撑止损线（悬停提示 `stopAnchorSource` 锚点来源）与风格化有效目标线；新增只读「AI 投委会终审档案」卡片展示初审/终审状态、三维分、近 30 天精读公告标题、一票否决标记与大白话投研结论。
4. **双账本与历史回测（`Portfolio.vue` / `Paper.vue` / `Backtest.vue`）**：实盘账本 0 回归；模拟仓新增顶部「低位潜伏 vs 强势突破」双风格战绩对照卡、D3 温和重置引导、持仓/交割单新增风格/灯色/动态止损列、按风格筛选、Excel 导出与跳空放弃撮合日志展示；回测器新增三档风格、动态止损走廊、红灯轻仓开关与分风格胜率/盈亏比对照表。
5. **系统配置中心（`Settings.vue`）**：新增「V3.0 两级 AI 投委会与双风格引擎配置」卡片，完整落地附录 A.3 表单校验与「恢复 V3.0 推荐默认值」二次确认弹窗。
