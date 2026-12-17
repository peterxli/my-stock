# 观澜（`my_stock`）V2.0 总体技术架构与设计方案

| 项目 | 内容 |
| :--- | :--- |
| 交付单编号 | `DO-2026-0009` |
| 权威需求基线 | [`docs/PRD.md`](../PRD.md)（V1.2 只读）+ [`docs/PRD_V2.0.md`](../PRD_V2.0.md)（V2.1 终审拍板版，只读，0 开放项） |
| 权威契约基线 | [`openapi.yaml`](./openapi.yaml)（`v2.0.0`，62 路径 / 70 操作 / 134 Schema）、[`schema.sql`](./schema.sql)（SQLite 32 表 + DuckDB 9 表）、[`spec.yaml`](./spec.yaml)（`AC-01`~`AC-25`） |
| 风险等级评定 | **R1 中风险**（个人本机内网应用，零实盘下单与公网暴露；含既有在线 SQLite `alert_logs` 无损迁移、11 张增量表及全站 6 菜单 UI 重构） |
| 运行主机 | Apple M4 Mac mini（macOS 原生 `launchd` `0.0.0.0:8686`，常驻 RSS `≤ 300 MB`，主进程 0 `torch`） |

---

## 1. V2.0 架构核心原则（零侵入解耦 + 零幻觉 + 全站现代 Fintech 视觉）

1. **V1.0 量化核心绝对零回归解耦**
   - 严禁修改 V1.0 四层漏斗量化选股公式、大盘温度计判定公式、10 万模拟仓自动撮合引擎及历史回测器核心逻辑；
   - V2.0 配置独立落入 `radar_settings`（绝不触碰 V1.0 `system_settings` 表结构），V2.0 全部新增业务表以 `radar_*` 命名；
   - 唯一需要兼容升级的既有表为 `alert_logs`（`queue_type` CHECK 约束新增 `'RADAR'`），在 `db.init()` 中通过**幂等单事务无损表重建迁移**完成，100% 保留既有线上持仓、交割单、自选股、警报流水与加密密钥。
2. **全免费免 Key 国内外数据适配器（严守合规红线）**
   - **同花顺公开接口（严格禁止任何「端内专用」端点）**：
     - 期货公开域：`GET /api/futures/contracts/main-continuous-list`、`GET /api/futures/prices/daily`、`GET /api/futures/prices/intraday`、`GET /api/futures/warehouse-receipts/historical`、`GET /api/futures/basis/main-continuous-latest`、`GET /api/futures/basis/historical`
     - 资讯公开域：`GET /api/news/flash/list`、`GET /api/news/flash/refresh`、`GET /api/news/topic/hot-list`、`GET /api/news/anomaly/analysis`、`GET /api/news/stock/timeline-list`、`GET /api/news/notice/list`、`GET /api/news/notice/detail`、`GET /api/news/article/detail`
     - 龙虎榜与板块公开域：`GET /api/a-share/special-data/dragon-tiger-stock-institution`、同花顺行业/概念指数日线与真实成分股、单季利润表与估值快照
     - **显式禁用黑名单（代码级守卫拦截）**：`news/events/search`、`capital-flow/*`、`a-share-index/baseinfo/new-concepts`、`futures/fundamentals/indicators-historical`
   - **国外免注册免 Key 三件套**：
     - `Yahoo Finance`（v8 chart HTTP 轻量化调用，无需引入重型依赖）：外盘商品（`GC=F`、`SI=F`、`HG=F`、`ALI=F`、`CL=F`、`BZ=F`、`NG=F`）、美股 9 大科技标杆（`^SOX`、`NVDA`、`AAPL`、`TSLA`、`MU`、`TSM`、`MSFT`、`META`、`AMZN`）、全球资金水位（`CNH=X`、`DX-Y.NYB`、`^TNX`、`^HXC`、`^HSTECH`）；单品种超时 10s、重试 1 次，失败降级留旧值标「数据延迟」。
     - `SEC EDGAR Form 8-K`（官方 JSON/Atom API）：无合规邮箱 `sec_user_agent` 时静默暂停（状态 `PAUSED` 不报错）；填写后强制携带合规 `User-Agent` 并采用令牌桶限速 `≤ 5 req/s`，遇 429/503 指数退避（10s/30s/60s）并跳过当前批次。
     - `全球权威财经与科技巨头官网 RSS`（内置标准库 `xml.etree.ElementTree` 解析 RSS 2.0 / Atom，零重型依赖）：预置 CNBC、PR Newswire、Business Wire、NVIDIA、OpenAI、AMD 6 源；单源失败隔离，连续失败 3 次标黄提示。
   - **国内免费开源补充（`AKShare` / 公开 HTTP）**：30 天限售股解禁日历、预计定期财报披露日历及细分现货价；内置 3 日 `radar_stock_calendars` 本地缓存兜底，无缓存且源不可用时明确返回 `calendarSourceOk=false`（前端显示灰色「解禁/财报日历暂缺」，绝不误报无风险）。
3. **本地初筛降噪（≥85% 省 Token）+ 零幻觉两段式推演**
   - **第一段（本地初筛 + 大模型结构化语义提取）**：
     - 黑名单口水词过滤 + 标题相似度去重 + 高价值产业链/商品/巨头/政策词库初筛（过滤 ≥ 85% 常规噪音，主人持仓/自选所属行业与商品永不过滤）；
     - 合并打包调用 V1.0 已配置的自建大模型（复用 `config.extract_json_object()` 稳健解析），仅提取中文直译标题、事件本质、「受益环节（含行业关键词）」与「承压环节」；**代码层强制剥离丢弃大模型输出中任何 6 位股票代码或虚构板块名**；大模型不可用时无缝降级为内置商品映射字典 + 关键词匹配同花顺板块 + 规则白话模板。
   - **第二段（本地确定性锚定 + 6 维度打分 + 风险折叠）**：
     - 100% 通过本地 DuckDB `sector_constituents` + `dim_stocks` + `daily_bars` + `radar_stock_calendars` 完成板块成分股提取、拥挤度周期计算、6 大金融维度打分（RS 35 + 成交额容量 25 + 位置安全垫 20 + 机构/业绩/回购共振 20 − 暗雷扣分 25）、高位/解禁/未过 V1.0 排雷风险折叠、以及未开权限创业/科创龙头前 1~2 只保留标灰「行业风向标·未开权限」。
4. **双按钮无缝联动 V1.0 Kronos 与盘中克制推送**
   - `POST /api/v1/radar/watchlist/quick-add`：支持仅加自选（复用 V1.0 `watchlist_items`）与「加入自选并立即测算 Kronos」（后台线程异步调用现有 `predict.run([stock], tier)` 复用隔离短生命周期 `kronos_runner` 子进程在 M4 `mps` 上约 10 秒内产出 8 日 `P20/P50/P80` 通道与低吸区间/止损/盈亏比，并落入 `kronos_predictions`）；
   - 09:10 盘前简报与 16:30 盘后简报分别以非侵入附加段融入 08:45 全球风向与 15:45 风口雷达摘要；盘中每 15 分钟轻量巡检仅推送持仓/自选反向预警（按 `交易日+代码+子类型` 去重，不受上限限制）与全市场 S 级未过热催化（默认每日上限 3 条，写入 `alert_logs` `queue_type='RADAR'`）。

---

## 2. 系统模块与数据流拓扑

```mermaid
flowchart LR
    subgraph Ext["全免费免 Key 外部数据源"]
        YF["Yahoo Finance\n(外盘商品/9大美股/CNH/美债)"]
        SEC["SEC EDGAR 8-K\n(<=5req/s 合规UA)"]
        RSS["全球财经/巨头官网 RSS\n(CNBC/NVDA/OpenAI等)"]
        THS["同花顺公开接口\n(期货/仓单/基差/快讯/专题/机构)"]
        AK["AKShare / 公开日历\n(30天解禁/预计财报/现货)"]
    end

    subgraph Daemon["Mac mini 常驻主进程 (:8686, RSS<=300MB, 0 torch)"]
        R_AD["adapters/radar_sources.py\n(限流/超时/降级隔离)"]
        R_ENG["radar.py\n(>=85%初筛 / 零幻觉两段式\n6维度评分 / 拥挤度 / 沙盘复盘)"]
        V1["V1.0 核心引擎 (零改动)\n(Funnel / Ledger / Paper / Sentinel)"]
        DB["SQLite WAL (32表)\n+ DuckDB OLAP (9表)"]
    end

    subgraph Sub["短生命周期隔离子进程"]
        KR["kronos_runner.py\n(M4 MPS .eval() + RoPE重置)"]
    end

    subgraph UI["Vue 3 + Naive UI + Tailwind + Lucide (ui-ux-pro-max)"]
        M1["1 今日作战台 + 隔夜风向条"]
        M2["2 产业风口雷达 (V2.0 新增)"]
        M3["3 选股与自选 + 暗雷体检"]
        M4["4 盯盘警报 + 产业雷达队列"]
        M5["5 双账本与回测 + 持仓体检"]
        M6["6 系统配置 + V2.0 雷达配置"]
    end

    Ext --> R_AD --> R_ENG --> DB
    R_ENG -- "一键加自选 / 立即测算" --> V1
    R_ENG -- "单票异步测算" --> KR
    V1 <--> DB
    Daemon <--> UI
```

---

## 3. 全站 `ui-ux-pro-max` 现代 Fintech 视觉重构规范

1. **设计系统生成前置**：前端开工前必须阅读 `/Users/lixingyu/.agents/skills/ui-ux-pro-max/SKILL.md` 并执行 `python3 /Users/lixingyu/.agents/skills/ui-ux-pro-max/scripts/search.py` 生成统一金融作战台 Design Tokens（`frontend/src/theme.ts` + `frontend/src/style.css`）。
2. **Naive UI 全量组件化**：根组件统一包裹 `<NConfigProvider :theme="isDark ? darkTheme : null" :theme-overrides="themeOverrides" :locale="zhCN" :date-locale="dateZhCN">` + `<NMessageProvider>` + `<NDialogProvider>`；业务交互区 **0 裸原生 HTML `<input>/<select>/<button>/<textarea>/<table>`**。
3. **纯矢量 `@lucide/vue` 图标体系**：全站导航、状态胶囊、温度计、6 维度徽章、空状态、按钮图标 100% 使用 `@lucide/vue` SVG，**0 Emoji 充当 UI 图标**。
4. **A 股「红涨绿跌」金融色板 + 等宽数字**：
   - 覆盖 `ui-ux-pro-max` 默认美股绿涨配色，定义统一 CSS 变量与 Naive UI 语义色：上涨/利好/红涨 `#DC2626`（浅色）/`#F87171`（深色）、下跌/绿跌 `#059669`（浅色）/`#34D399`（深色）、主品牌金融靛青 `#0F766E` / `#14B8A6`、三级 Bento 表面层次（浅色 `#F4F6F9 → #FFFFFF → #F8FAFC`，深色 OLED `#090D16 → #111827 → #1E293B`）；
   - 全部金融数字列强制 `font-variant-numeric: tabular-nums`；
   - ECharts 5 图表监听主题切换同步刷新坐标轴、网格线、置信区间与 Tooltip 配色（无闪烁）。
5. **双端布局**：
   - 桌面 `1440×900`：左侧可折叠精致侧边栏（6 大一级菜单 + 品牌标识「观澜」）+ 顶部全局状态横条（市场温度胶囊、哨兵与源健康灯、浅/深主题切换、醒目「+ 5 秒记一笔实盘」主行动按钮）；
   - 手机 `375×812`：顶部精简栏 + 底部固定导航栏（触控热区 `≥ 44×44px`）+ 宽表优雅降级为结构化指标卡片，严格 0 横向滚动溢出。

---

## 4. 无损升级与性能红线

- **SQLite 无损迁移**：`db.init()` 检测到既有 `alert_logs` CHECK 约束不含 `'RADAR'` 时，单事务无损迁移全部既有警报行并重建索引；所有 V2.0 新表使用 `CREATE TABLE IF NOT EXISTS` 与 `INSERT OR IGNORE` 幂等初始化；绝不触碰 `portfolio_*`、`watchlist_items`、`system_settings`、`encrypted_secrets` 中的既有用户数据。
- **常驻内存红线**：不引入任何重型 Python ML/浏览器包（Yahoo/SEC/RSS 均复用轻量 `httpx` + 标准库 `xml.etree.ElementTree`，AKShare 仅按需懒导入且外围隔离）；主进程常驻 RSS 严格 `≤ 300 MB`、0 `torch`。
