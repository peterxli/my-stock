# 个人 A 股智能盯盘与波段决策平台（`my_stock`）总体技术架构与方案设计 V1.0

| 项目 | 内容 |
| :--- | :--- |
| 交付单编号 | `DO-2026-0005` |
| 权威上游输入 | [`docs/PRD.md`](../PRD.md)（V1.2 终审拍板版，0 遗留开放项） |
| 目标运行环境 | Apple M4 Mac mini（10C CPU + MPS GPU / 16 GB 统一内存 / 88 GB 可用 SSD / macOS 原生） |
| 风险等级评定 | **R1 中风险**（个人本机内网单用户应用、无实盘下单与资金划转、无公网暴露；含本地多表数据持久化、密钥加密与 macOS `launchd` 常驻部署） |
| 架构状态 | **已拍板定稿 · 待主人审阅确认后启动开发**（A1–A3 已全部拍板关闭；配套契约：`schema.sql`、`openapi.yaml`、`spec.yaml`、`DAG.md`） |

---

## 1. 架构设计原则与硬约束对齐

本架构针对「Apple M4 Mac mini 原生运行 + WireGuard 内网访问 + 双行情源热备 + 本地 Kronos MPS 预测 + 16GB 统一内存节制」五大硬约束，确立六项核心原则：

1. **单主进程低内存常驻 + 推理子进程按需拉起即退（严守 `≤ 300 MB` / `≤ 1.5 GB`）**
   - PyTorch + MPS 分配器一旦加载模型便会长期占用数百 MB 至 1 GB+ 统一内存且不易归还操作系统。因此 **严禁在常驻 API/盯盘进程中导入 `torch` 或加载 `Kronos`**。
   - 常驻守护进程（FastAPI + APScheduler）保持纯轻量化运行，常驻 RSS 控制在 **100–220 MB（≤ 300 MB）**。
   - 仅在每日盘后（16:15）、手动触发选股或「含 Kronos AI 回测」时，按需拉起短生命周期的独立推理子进程 `kronos_runner`（使用 M4 MPS 加速、分批推理、峰值内存 ≤ 1.5 GB），落盘结果后进程立即退出，100% 释放统一内存。
2. **OLAP（DuckDB）与 OLTP（SQLite WAL）双引擎分离**
   - 直接复用同花顺 `Financial-API/python` 原生 **DuckDB + Parquet Market Dumps** 能力承担全市场 5300+ 只股票 10 年日 K（~945 万行）、除权事件（~5.2 万行）与 1~2 年快速回测的列式扫描，将盘后初筛与 2 年回测耗时压至秒级。
   - 个人配置、实盘持仓与 **T+1 批次（FIFO Lots）**、10 万模拟仓、每日候选计划、警报去重流水、回测任务与备份日志全部存入 **SQLite 3（WAL 模式）**，提供 ACID 事务、极低内存占用、无额外数据库守护进程以及在线原子热备份能力。
3. **单端口一体化托管与零公网暴露**
   - 前端构建产物（Vue 3 SPA）由 FastAPI 同端口静态托管（默认监听 `0.0.0.0:8686`，仅限本机局域网与 WireGuard 隧道访问，不做公网映射、不额外运行 Nginx 或 Docker 虚拟机）。
   - 手机连 WireGuard 后，从钉钉卡片一键跳转 `{内网基础URL}/stock/{code}` 或 `{内网基础URL}/portfolio/{code}`，零跨域、零多端口配置烦恼。
4. **第三方开源仓只读零侵入 + Worktree 友好隔离**
   - 不修改 `Kronos/` 与 `Financial-API/` 内任何上游源码；通过顶层 `.gitignore` + `vendor.lock.json` + 环境变量 `MY_STOCK_VENDOR_ROOT` 实现主仓与多 Agent 隔离 Worktree 的无缝只读引用。
5. **全链路失败降级与金融数值确定性**
   - 同花顺实时快照连续失败 2 次自动切 AKShare/东财备源，10 分钟自动探活回切；双源同时断连暂停信号防误报。
   - 自建文字大模型超时/报错/未配自动降级规则白话模板；Kronos MPS 异常自动单只重试或降级 CPU；NAS 离线不影响本地滚动备份。
   - 所有金额/价格/税费/股数核算在后端统一采用 `Decimal` 精确十进制计算，杜绝浮点误差（严格通过 PRD 附录 C 全部算例）。
6. **密钥零明文回显、零入仓、零日志泄露**
   - 大模型 `API Key`、钉钉加签 `Secret`、同花顺 `API Key` 均在后端用本机独立随机主密钥（`~/.config/my_stock/master.key`，权限 `0600`，仓库外存储）做 AES-GCM / Fernet 加密后落入 SQLite，前端接口仅返回脱敏掩码（前 4 后 4）。

---

## 2. 系统总体拓扑与进程模型

```mermaid
flowchart TB
    subgraph Client["访问端（仅局域网 / WireGuard 内网直连）"]
        WebPC["电脑浏览器大屏"]
        WebMobile["手机浏览器竖屏"]
        DingTalk["钉钉群自定义机器人"]
    end

    subgraph MacMini["Apple M4 Mac mini（macOS 原生，launchd 守护自启）"]
        subgraph Daemon["常驻主进程：my-stock-server (uv Python 3.12, RSS ≤ 300MB)"]
            API["FastAPI REST + Static SPA (:8686)"]
            Sched["APScheduler 交易日历调度器"]
            Sentinel["盘中双源盯盘哨兵 & 防骚扰引擎"]
            Ledger["双账本引擎 (实盘 T+1 FIFO / 10万模拟仓 / 除权折算)"]
            Funnel["盘后四层漏斗引擎 (L1排雷 + L2形态 + L4白话)"]
            Backtest["双模式历史回测引擎 (快速DuckDB / AI完整)"]
            Backup["本地滚动备份 + NAS冷备模块"]
        end

        subgraph Worker["按需短生命周期子进程 (峰值 ≤ 1.5GB，完算即退出)"]
            KronosProc["kronos_runner (PyTorch MPS -> CPU降级)"]
        end

        subgraph Storage["本地双引擎持久化 (my_stock/data/)"]
            SQLite[("app.sqlite (WAL OLTP)")]
            DuckDB[("market.duckdb (OLAP 行情库)")]
            Parquet["Parquet Dumps 缓存"]
            SecKey["~/.config/my_stock/master.key (0600)"]
        end

        subgraph Vendors["只读外部开源资产 (不入顶层 Git 跟踪)"]
            V_Kronos["Kronos/ (67b630e)"]
            V_FinAPI["Financial-API/ (7ca5f59)"]
        end
    end

    subgraph External["外部服务与冷备"]
        THS["同花顺 Financial-API (fuyao.aicubes.cn)"]
        AK["AKShare / 东财 免费实时备源"]
        LLM["自建 OpenAI 兼容文字大模型"]
        NAS["家用 NAS 挂载目录 (可选冷备)"]
    end

    WebPC & WebMobile -->|HTTP 内网 :8686| API
    Sentinel -->|Webhook + HMAC-SHA256| DingTalk
    DingTalk -->|内网详情直达链接| WebMobile

    API --> Ledger & Funnel & Backtest & Backup
    Sched --> Sentinel & Funnel & Ledger & Backup
    Funnel & Backtest -.->|subprocess JSON IPC| KronosProc
    KronosProc -->|只读加载模型类| V_Kronos
    Funnel & Sentinel -->|优先主源| THS
    Sentinel -->|主源连续2次失败热备| AK
    Funnel & Sentinel -->|超时20s降级模板| LLM
    Funnel -->|复用 marketdb Parquet同步| V_FinAPI

    Ledger & Sentinel & Funnel & Backtest --> SQLite
    Funnel & Backtest --> DuckDB
    DuckDB --- Parquet
    API --> SecKey
    Backup --> SQLite & DuckDB & NAS
```

---

## 3. 技术栈选型与关键架构决策（ADR）

### 3.1 选型总览

| 分层 | 选型方案 | 选型依据 |
| :--- | :--- | :--- |
| Python 运行时 | **Python 3.12（由 `/opt/homebrew/bin/uv` 管理独立 `.venv`）** | 系统自带 3.9.6 不满足 `Financial-API/python` (`>=3.11`) 与新版 PyTorch MPS；`uv` 锁定依赖极快且隔离干净 |
| Web & API 框架 | **FastAPI 0.115+ / Uvicorn（单 worker 异步）+ Pydantic v2** | 原生类型校验、与 OpenAPI 3.1 天然契合、轻量低内存、直接托管 Vue 构建产物 |
| 后台调度 | **APScheduler 3.x（`AsyncIOScheduler`，时区固定 `Asia/Shanghai`）** | 进程内零外部中间件（无需 Redis/Celery），原生结合 A 股交易日历、支持唤醒错峰补跑 |
| 交易/配置存储（OLTP） | **SQLite 3（WAL 模式）+ SQLAlchemy 2.0 + Alembic** | 单文件 ACID、极低内存、并发读写无锁争用、`sqlite3.backup()` 在线热备极稳 |
| 行情/回测存储（OLAP） | **DuckDB（复用 `Financial-API/python` 的 `marketdb`）+ Parquet** | 3 次 Market Dump 请求拿 10 年全市场日 K + 除权因子；SQL 向量化支撑秒级 5300 股筛选与 2 年回测 |
| K 线预测引擎 | **本地 `Kronos`（默认 `Kronos-Tokenizer-base` + `Kronos-small`，支持配置 `mini`/`base`）** | 独立子进程按需加载 + M4 `mps` 加速 + 分块推理，兼顾精度、5 分钟盘后时效与 ≤1.5GB 内存红线 |
| 实时行情备源 | **AKShare（东财实时快照接口 `stock_zh_a_spot_em` / 单票快照）** | 零付费、Python 原生接入，作为同花顺断连/限流时的无缝热备 |
| 前端技术栈 | **Vue 3 + TypeScript + Vite 6 + Pinia + Naive UI + Tailwind CSS + ECharts 5** | 清爽浅色金融作战台为主（支持切换深色）+ 严格 A 股红涨绿跌；ECharts 5 承接 K 线 + Kronos 置信阴影带 + 净值/回撤双图；一套代码兼顾电脑大屏与手机竖屏 |
| 导出引擎 | **后端 `openpyxl` 生成真实 `.xlsx` 流** | 严格满足 PRD 列表筛选全量导出、带中文表头与 `模块名_YYYYMMDD.xlsx` 命名 |
| 守护进程 | **macOS 原生 `launchd`（`LaunchAgents`）** | 随用户登录/开机自动后台拉起、异常自动重启、原生权限直连 MPS GPU 与本地挂载 NAS |

### 3.2 ADR-001：顶层 Git 仓库初始化与 `Kronos` / `Financial-API` 隔离方案

**现状痛点**：`/Users/lixingyu/hualai/code/personal/my_stock` 目前无顶层 `.git`，但其下 `Kronos/`（`67b630e6`）与 `Financial-API/`（`7ca5f592`）是两个独立克隆的第三方 Git 仓库。

| 维度 | 方案 A（推荐）：顶层 Git + `.gitignore` 忽略两仓 + `vendor.lock.json` + `MY_STOCK_VENDOR_ROOT` | 方案 B：Git Submodule 引入两仓 |
| :--- | :--- | :--- |
| 多 Agent Worktree 体验 | **极佳**：任意 `git worktree add` 无需重复克隆/初始化两仓，通过环境变量直接共享只读 vendor 目录，0 gitlink 脏状态 | 较差：每个子 Worktree 都要 `submodule update` 或产生空目录，易因未初始化导致单测失败 |
| 上游版本可追溯性 | `vendor.lock.json` 精确锁定远端 URL 与 Commit SHA，配套 `scripts/sync_vendors.sh` 一键核验/拉取 | 原生记录 gitlink SHA |
| 第三方源码防误改 | 顶层仓库完全隔离，绝不会意外把第三方改动混入业务 PR | 子模块内任何临时缓存都会把父仓标 dirty |

**推荐拍板结论（ADR-001）**：采用 **方案 A**。顶层 `.gitignore` 忽略 `Kronos/`、`Financial-API/`、`data/`、`.env*`、`.secrets/`、`backend/.venv/`、`frontend/dist/`、`frontend/node_modules/`；根目录维护 `vendor.lock.json` 锁定精确版本：
```json
{
  "vendors": {
    "Kronos": {
      "remote": "https://github.com/shiyu-coder/Kronos",
      "commit": "67b630e67f6a18c9e9be918d9b4337c960db1e9a",
      "readonly": true
    },
    "Financial-API": {
      "remote": "https://github.com/Hithink-Tech-Org/Financial-API.git",
      "commit": "7ca5f59299262c8911091d9e9e1f7aa713b96baa",
      "readonly": true
    }
  }
}
```
后端运行时通过 `VendorResolver` 解析外部路径：优先读取 `MY_STOCK_VENDOR_ROOT` 环境变量 → 回退仓库根目录 → 若在子 Worktree 中自动沿 `git worktree list` 主仓路径定位 `Kronos/` 与 `Financial-API/`。

### 3.3 ADR-002：同花顺 `Financial-API` 真实能力边界映射与避坑设计

经实地审阅 `Financial-API/docs/api/`，明确以下**关键能力边界**并提前在架构层规避：

1. **端内专用接口不可经 API Key 调用（避免运行时 `code=2004`）**：
   - `GET /api/a-share/capital-flow/*`、`GET /api/a-share-index/capital-flow/intraday`、`GET /api/news/events/search` 均标记为「端内专用」，公开 API Key 无权限调用。
   - **架构解法（Layer 2 主线板块量化替代）**：完全基于公开可用端点组合计算「近 5~10 日主线板块资金/强弱评分」：
     - `GET /api/a-share-index/catalog/ths-index-list`（行业/概念板块目录）
     - `GET /api/a-share-index/prices/historical-batch`（计算板块 5 日/10 日涨幅、相对沪深 300 超额收益、近 5 日成交额相对 20 日均额放大倍数）
     - `GET /api/a-share/special-data/limit-up-pool` & `GET /api/a-share/special-data/hot-stock-list`（统计涨停/热股聚集度）
     - `GET /api/a-share-index/constituents/ths-stock-list`（拉取 Top 主线板块成分股映射）
     - 可选叠加 AKShare 公开板块资金流排行作为辅助因子（失败自动忽略，不影响主流程）。
2. **全市场日 K 与除权事件严禁逐只调 REST**：
   - 必须通过 Market Dumps 三端点（`daily-k` 首次全量、`daily-k-10d` 每日盘后增量、`adjustment-factors` 每日除权事件）下载 Parquet 入库 `market.duckdb`；预签名 URL 有效期 5 分钟，仅进程内即时消费、绝不落日志或数据库。
3. **盘中实时快照不含中文名**：
   - `GET /api/a-share/prices/snapshot` 仅返回 `thscode` / `ticker` 与 OHLCV，不返回中文名 `name`；必须在本地 `market.duckdb` 的 `dim_stocks` 表（由 `GET /api/meta/tickers/list` 每日同步刷新）中完成 `code ↔ thscode ↔ name ↔ board ↔ list_date` 映射与拼音首字母索引。
4. **同花顺全部公开接口返回 HTTP 200**：
   - 业务成败必须校验 JSON 内 `code == 0`；`4001`（限流）与 `5001–5003`（服务端异常）走有界退避重试并触发双源熔断计次；`2001/2003/2004`（鉴权/无权）直接标记告警不盲目重试。

### 3.4 ADR-003：Kronos 概率通道带生成与 M4 MPS 内存治理

经审阅 `Kronos/model/kronos.py`（L465–468），`KronosPredictor.predict()` 内部会对 `sample_count` 条采样路径求 `np.mean(preds, axis=1)`，仅返回单条均值 OHLCV，**不直接输出上下轨**。

- **零侵入适配方案**：不改动 `Kronos/` 一行源码。`kronos_runner.py` 针对每只待预测股票（输入近 120–240 个交易日前复权 OHLCV + 未来 5~10 个交易日真实 A 股交易日历时间戳 `y_timestamp`），复制 `K=10` 份（可配置 `8–16`）调用 `predict_batch(..., sample_count=1, T=1.0, top_p=0.9)`，得到 10 条独立未来价格路径，逐日计算：
  - **预测中位收盘路径（`median_close`）**：`P50(close_t)`
  - **乐观上轨（`upper_band`）**：`P80(high_t)`（或 `P80(close_t)`，保证 `upper ≥ median ≥ lower`）
  - **风险下轨（`lower_band`）**：`P20(low_t)`
  - **预测目标价（`target_price`）**：未来 `pred_len`（默认 8 个交易日）内 `max(P50_close_t)`，结合 `plan_buy_mid` 与 `stop_loss_price` 严格计算预期盈亏比 `(target_price - plan_buy_mid) / (plan_buy_mid - stop_loss_price)`。
- **M4 MPS 内存上限保障（≤ 1.5 GB）**：
  - 默认选用 `NeoQuasar/Kronos-Tokenizer-base` + `NeoQuasar/Kronos-small`（参数轻量，M4 MPS 推理单批 ~0.7–1.1 GB）；
  - 严格分块：每次 `predict_batch` 仅处理 1 只股票 × 10 条路径（`B=10`）或 2 只 × 8 条，单只完成后立即 `del` 张量并调用 `torch.mps.empty_cache()`；
  - 预期耗时：25 只股票在 M4 MPS 上约 **40–90 秒**（远优于 PRD ≤ 5 分钟要求）；
  - 异常降级：MPS OOM 或异常时自动捕获，先以 `B=5` 重试单只，再失败则降级 `device="cpu"` 单只重试，仍失败标记 `PREDICTION_UNAVAILABLE` 不阻断整批。

---

## 4. 工程目录规划

```text
my_stock/                                   # 顶层 Git 仓库（main 分支）
├── .gitignore                              # 忽略 Kronos/ Financial-API/ data/ .env* .secrets/
├── .env.example                            # 仅非敏感运行配置示例（端口、日志级别、VENDOR_ROOT）
├── vendor.lock.json                        # 锁定 Kronos & Financial-API 上游地址与 Commit SHA
├── AGENTS.md                               # 多 Agent 协作与安全红线总规范
├── docs/
│   ├── PRD.md                              # V1.2 终审定稿 PRD（只读禁改）
│   └── architecture/
│       ├── TECHNICAL_ARCHITECTURE_V1.0.md  # 本文档
│       ├── schema.sql                      # SQLite OLTP + DuckDB OLAP 完整 DDL 契约
│       ├── openapi.yaml                    # OpenAPI 3.1.0 前后端接口契约（唯一事实来源）
│       ├── spec.yaml                       # 机器可读业务规格、算例与 AC 映射
│       └── DAG.md                          # 分阶段多端任务 DAG 拆解与门禁清单
├── backend/
│   ├── pyproject.toml                      # uv 管理的 Python 3.12 项目配置
│   ├── uv.lock
│   ├── alembic.ini / alembic/              # SQLite 增量迁移脚本
│   ├── app/
│   │   ├── main.py                         # FastAPI 入口 + lifespan 调度器 + SPA 静态托管
│   │   ├── core/                           # config, crypto(Fernet), calendar, decimal_math, logging
│   │   ├── db/                             # sqlite_session.py, duckdb_repo.py, models.py
│   │   ├── adapters/
│   │   │   ├── vendor_resolver.py          # 只读定位 Kronos 与 Financial-API
│   │   │   ├── ths_client.py               # 同花顺 REST + Market Dumps 客户端
│   │   │   ├── akshare_client.py           # AKShare / 东财实时行情与备源适配
│   │   │   ├── quote_router.py             # 双源热备路由与熔断状态机
│   │   │   ├── llm_client.py               # OpenAI 兼容文字大模型 + 规则白话降级模板
│   │   │   └── dingtalk_client.py          # 钉钉 Webhook + HMAC-SHA256 加签 + 退避重试
│   │   ├── domain/
│   │   │   ├── temperature.py              # 市场温度计（绿/黄/红灯 + 盘中实时熔断）
│   │   │   ├── funnel.py                   # 四层漏斗筛选引擎（L1排雷/L2形态/L3整合/L4计划）
│   │   │   ├── trading_rules.py            # 100股整手/盈亏比/税费/T+1 FIFO/移动止盈/时间止损/除权折算
│   │   │   ├── portfolio_service.py        # 实盘账本服务（5秒记账/撤销重算/加仓只上不下）
│   │   │   ├── paper_engine.py             # 10万自动模拟验钞仓（盘中实时+盘后校准+涨跌停顺延）
│   │   │   ├── sentinel.py                 # 盘中分级巡检（30-60s持仓 / 1-3m观察池）+ 防骚扰静默
│   │   │   ├── backtest_engine.py          # 双模式回测引擎（快速DuckDB / 含Kronos AI）
│   │   │   └── backup_service.py           # SQLite热备 + 本地滚动清理 + NAS冷备
│   │   ├── workers/
│   │   │   └── kronos_runner.py            # 独立子进程 Kronos MPS/CPU 概率通道推理器
│   │   ├── scheduler/
│   │   │   └── jobs.py                     # 交易日历定时任务（08:50除权/09:10简报/盘中/15:15/16:00/16:30/17:00）
│   │   └── api/v1/                         # routers: dashboard, screener, watchlist, alerts, portfolio, paper, backtest, settings, system
│   └── tests/                              # unit + integration + contract + AC 数值算例回归套件
├── frontend/
│   ├── package.json / tsconfig.json / vite.config.ts
│   ├── src/
│   │   ├── api/                            # 严格基于 openapi.yaml 生成/对齐的 TS Client
│   │   ├── stores/                         # Pinia stores
│   │   ├── views/                          # 5 大一级菜单视图 + 单股详情页
│   │   ├── components/                     # KLineKronosChart, EquityCurveChart, QuickTradeModal, TempBanner 等
│   │   └── utils/                          # A股红涨绿跌格式化、数值精度、Excel下载
│   └── tests/                              # Vitest 组件与规则单测
├── deploy/
│   ├── com.mystock.server.plist.template   # macOS launchd 开机后台自启配置模板
│   ├── install_launchd.sh                  # 安装/启停/日志查看脚本
│   ├── healthcheck.sh                      # 健康检查与内存/MPS 巡检脚本
│   └── README.md                           # 本机部署、WireGuard 配置与备份恢复演练手册
├── data/                                   # 运行期数据目录（.gitignore 忽略）
│   ├── app.sqlite                          # OLTP 个人业务库
│   ├── market.duckdb                       # OLAP 行情库
│   ├── dumps/                              # Parquet 临时缓存
│   ├── backups/                            # 本地滚动备份（默认 30 天）
│   └── logs/                               # 轮转运行日志（严禁打密钥）
├── Kronos/                                 # 只读外部开源仓库（.gitignore 忽略）
└── Financial-API/                          # 只读外部开源仓库（.gitignore 忽略）
```

---

## 5. 核心状态机与计算流水线设计

### 5.1 盘中双源热备与行情路由状态机

```mermaid
stateDiagram-v2
    [*] --> PRIMARY_THS: 交易日 09:15 启动
    PRIMARY_THS --> PRIMARY_THS: 同花顺快照 code=0 (清零失败计数)
    PRIMARY_THS --> FALLBACK_AKSHARE: 连续 2 次超时/限流(4001)/报错(5xxx)
    FALLBACK_AKSHARE --> FALLBACK_AKSHARE: AKShare 正常返回 (网页黄灯提示)
    FALLBACK_AKSHARE --> PRIMARY_THS: 每 10 分钟探活同花顺成功，自动切回主源
    FALLBACK_AKSHARE --> BOTH_DOWN: 备源亦失败
    PRIMARY_THS --> BOTH_DOWN: 切备源首次即失败
    BOTH_DOWN --> BOTH_DOWN: 暂停全部买卖/止损信号，每 2 分钟重试；超 5 分钟发 1 条钉钉运维提醒
    BOTH_DOWN --> PRIMARY_THS: 主源恢复
    BOTH_DOWN --> FALLBACK_AKSHARE: 备源恢复
```

### 5.2 交易日全天自动化调度时间轴（`Asia/Shanghai`）

| 时间 | 任务 ID | 执行内容 | 失败/唤醒补偿策略 |
| :--- | :--- | :--- | :--- |
| `08:30` | `job_calendar_sync` | 同步交易日历与最新标的目录 `dim_stocks`（若非交易日，全天后续盘中/简报任务跳过） | 失败沿用本地缓存日历 |
| `08:50` | `job_ex_dividend_adjust` | 检查当日除权除息事件（`adjustment-factors`），自动等比折算实盘与模拟仓持仓股数、成本、止损/止盈线，记录日志并推钉钉告知；同时执行 T+1 日切（昨日冻结股数转可卖） | 幂等键 `(account_type, code, ex_date)` 防止重复折算 |
| `09:10` | `job_brief_premarket` | 结合隔夜公告汇总推送钉钉《今日盘前作战速览》 | 钉钉 5s/30s/120s 3 次退避重试 |
| `09:15–11:30`<br>`13:00–15:05` | `job_sentinel_portfolio` (30–60s)<br>`job_sentinel_watch` (1–3m) | 持仓最高优先级巡检（铁律止损、第一目标止盈、移动止盈更新与回撤触发、时间止损、新发公告大模型解读、大盘盘中跌停≥30或跌≥2%熔断转红灯）；观察池巡检（低吸买点推绿卡）；同步驱动 **10 万模拟仓实时撮合** | 遵循防骚扰去重键 `(trade_date, code, signal_type)` 与单票今日静默；休眠唤醒若在盘中立即补拉一次 |
| `15:15` | `job_brief_close` | 计算实盘当日盈亏、模拟仓日终净值快照 & **模拟仓盘后漏盯校准兜底**，推送钉钉《今日收盘持仓小结》 | 校准逻辑按 `trade_date` 幂等 |
| `16:00` | `job_eod_sync` | 下载同花顺 `daily-k-10d` + `adjustment-factors` Parquet 增量入库 `market.duckdb`；同步涨跌停池、板块指数、最新财务/估值与公告风险 | 落后 >7 交易日自动切换 `daily-k` 全量同步 |
| `16:05` | `job_temperature_eod` | 计算收盘大盘温度计（绿/黄/红灯 + 建议总仓位 + 白话摘要）并落盘 | — |
| `16:08–16:25` | `job_funnel_eod` | 执行四层漏斗（红灯跳过买点推荐但仍更新自选股体检）→ 拉起 `kronos_runner` 子进程 MPS 预测并退出 → 调用自建大模型生成三句大白话（超时降级规则模板）→ 严守盈亏比 ≥ 2.0 宁缺毋滥原则生成 Top 3~5 | 休眠唤醒错过 16:00 时，若当日尚未产出选股批次则自动补跑 1 次 |
| `16:30` | `job_brief_plan` | 推送钉钉《明日作战清单》（红灯推送防守休战提示；无达标股推送宁缺毋滥观望提示） | 3 次退避重试 |
| `17:00` | `job_daily_backup` | 执行 `app.sqlite` 在线热备 + 关键配置导出至 `data/backups/YYYYMMDD/`（滚动保留 7–90 天）；若配置 NAS 路径则同步冷备一份 | NAS 失败不影响本地备份，发 1 条钉钉运维提醒 |

### 5.3 四层漏斗精确筛选流水线

1. **Layer 1（硬性排雷，DuckDB SQL 向量化，< 3 秒）**：
   - 板块权限硬过滤：`60*`/`00*`（沪深主板，默认开）、`300*`/`301*`（创业板，默认关）、`688*`（科创板，默认关）、`8*`/`92*`/`4*`（北交所，默认关）。
   - 6 项一票否决（结果逐项写入 `funnel_stock_checks` 供前端查看通过/剔除白话原因）：
     1. `is_st_or_delisting`: 名称含 `ST`/`*ST`/`退` 或退市整理状态；
     2. `listing_days_ok`: 上市天数 ≥ `min_listing_days`（默认 180 天）；
     3. `liquidity_ok`: 近 20 个交易日日均成交额 ≥ `min_avg_turnover_20d`（默认 1.5 亿元）；
     4. `earnings_ok`: 最新财报/业绩预告无亏损或预亏暴雷；
     5. `risk_notice_ok`: 近 90 日无证监会立案调查或违规减持公告；
     6. `board_allowed`: 命中当前开启的板块权限。
2. **Layer 2（主线板块 + 形态初筛 + 合并自选池）**：
   - 计算行业/概念板块综合热度分（5/10 日动量 + 量能放大 + 涨停/热股密度），取 Top 8–12 主线板块；
   - 在 Layer 1 通过池中识别两类波段形态（绝不选近 3 日累计涨幅 > 22% 或连板涨停的追高妖股）：
     - **回调低吸型（`PULLBACK`）**：`Close > MA20 > MA60`（中期趋势向上），近 3 日缩量回踩 `MA5/MA10/MA20` 支撑位（距离支撑 -2%~+3%）且当日收止跌企稳 K 线；
     - **温和启动型（`BREAKOUT`）**：近 20 日箱体振幅 ≤ 18% 底部整理，当日温和放量（量比 1.3–2.8）突破箱体上沿且当日涨幅 2%–6%；
   - 取综合排序前 15–25 只精选池，**并集**用户「我的自选观察股」（记录来源 `SYSTEM` / `WATCHLIST`，未开板块的自选股标记 `board_warning=true` 仍参与 Kronos 评估但不进入系统买点推荐）。
3. **Layer 3（Kronos MPS 概率预测与盈亏比准入）**：
   - 独立子进程 `kronos_runner` 批量预测未来 `pred_len=8` 个交易日（可配 5–10）的 `P20 / P50 / P80` 价格通道；
   - 计算计划低吸区间 `[buy_low, buy_high]`、计划均价 `buy_mid`、默认/自定义铁律止损价 `stop_loss`、目标价 `target_price`、预期盈亏比 `rr_ratio`；
   - **宁缺毋滥硬门槛**：仅 `rr_ratio >= min_rr_ratio`（默认 `2.0`）且 `target_price > buy_mid > stop_loss` 的标的进入 Top 3–5 候选计划；若 0 只达标，Top 候选列表为空，并将最接近达标（如 `1.5 <= rr_ratio < 2.0`）的标的标记为 `NEAR_MISS`（仅在选股页折叠区展示，绝不进入盘中低吸盯盘）。
4. **Layer 4（大模型白话解读与交易计划生成）**：
   - 严格按 PRD 公式计算 100 股整数手建议股数与金额；
   - 并发限流调用自建 OpenAI 兼容接口生成 3 句大白话 JSON（`why_focus`、`risk_tips`、`tomorrow_plan`）；单票超时（默认 20s）或报错立即走确定性规则白话模板并打标 `summary_source = "RULE_TEMPLATE"`。

### 5.4 实盘账本核心不变量（T+1 FIFO、税费、加仓止损、除权折算）

- **T+1 批次台账（`portfolio_lots`）**：每笔买入新增一条批次记录（`buy_date`, `remaining_shares`, `cost_per_share_incl_fee`）。
  - 任意交易日 `T`：`sellable_shares = SUM(remaining_shares WHERE buy_date < T)`，`frozen_shares = SUM(remaining_shares WHERE buy_date == T)`。
  - 卖出时：校验 `0 < sell_shares <= sellable_shares`；若 `sell_shares % 100 != 0`，必须满足 `sell_shares == total_shares`（且 `frozen_shares == 0`，一次性清空零股），禁止卖出后残留 `0 < remain < 100` 的零股；按 `buy_date ASC, id ASC` 先进先出扣减 `portfolio_lots`。
- **加仓止损「只上不下」规则**：
  - 加仓提交前后端共同校验：若未显式勾选「我确认主动下调止损价」，系统对下跌补仓默认保持原 `stop_loss_price` 不变；对浮盈加仓提供按新成本测算的上移建议值。
- **撤销/误录删除重算**：
  - `portfolio_trades` 作为不可变事件溯源账本（撤销标记 `is_deleted=1` 或物理删除后），通过 `recalculate_position(code)` 按时间序完整重放该股买入、卖出与历史除权事件，100% 保证持仓股数、T+1 批次、加权含税成本与累计已实现盈亏零漂移。
- **除权除息自动折算**：
  - 开盘前检测 `ex_date == today`，按 PRD 附录 A.1 公式：`new_shares = round(old_shares * (1 + S))`，`new_price = round((old_price - D) / (1 + S), 2)`（同步等比折算持仓表、未清空批次、铁律止损价、第一目标价、以及移动止盈最高价 `trailing_high_price`），写入 `corporate_action_adjustments` 并推送钉钉告知。

### 5.5 10 万模拟仓撮合与双模式历史回测引擎

- **10 万模拟仓（`paper_account`）**：
  - 独立固定初始资金 `100,000.00` 元，共享与实盘一致的费率与板块/仓位/止盈止损配置；
  - **盘中实时优先**：盘中巡检捕获候选股首次 `last_price <= buy_high`（且 `last_price >= buy_low * 0.985`、未封涨停板 `last_price < limit_up_price`、大盘非红灯、未超总仓位与单票上限），立即以 `last_price` 按 100 股整数手撮合买入；
  - **盘后校准兜底**：`15:15` 检查当日是否有候选股因主机断网/重启导致盘中漏检（存在 `sentinel_heartbeat_gap`），若当日日线 `low <= buy_mid` 且非一字涨停（`low < limit_up_price`），按 `buy_mid` 回填撮合；
  - **卖出与跌停顺延**：次一交易日起触发铁律止损、移动止盈回撤、时间止损或第一目标止盈时，若当前未封跌停（`last_price > limit_down_price`）立即成交；若封死跌停则置状态 `PENDING_LIMIT_DOWN_SELL`，次一交易日开板（`open > limit_down` 或盘中开板）第一时间成交。
- **双模式历史回测器（`backtest_runs`）**：
  - 异步后台任务执行（单并发锁避免与盘后选股抢占 MPS 资源），支持轮询进度百分比与预计剩余耗时；
  - **模式 1：`FAST_DISCIPLINE`（默认，支持 1~2 年）**：基于 `market.duckdb` 历史日 K + 前复权因子，逐交易日严格无未来函数（`date <= t`）复现大盘温度计、L1 排雷、L2 形态与次日低吸/止盈/止损/时间止损/T+1/涨跌停/真实税费撮合，2 年回测预计 **10–45 秒**；
  - **模式 2：`FULL_KRONOS_AI`（限定 1~3 个月，强制校验区间 ≤ 95 自然日）**：在模式 1 基础上，对每日通过 L2 初筛的候选股调用 `kronos_runner` 子进程（带历史缓存表 `kronos_predictions` 复用同一 `(code, as_of_date, model_name, pred_len)` 避免重复推理）叠加 `rr_ratio >= min_rr_ratio` 过滤。

---

## 6. 风险等级评定与非功能指标验证设计

### 6.1 风险等级评定：**R1 中风险**
- **定级依据**：个人本机内网单用户应用，不接券商交易接口、不碰真实资金、不暴露公网端口（不构成 R2）；涉及 SQLite/DuckDB 多表持久化、加密密钥管理、macOS `launchd` 常驻守护与本地/NAS 备份恢复，属于标准 R1 中风险交付。
- **门禁要求**：严格遵循 6 道机器硬门禁（契约一致性、构建与单元/算例测试、安全脱敏与内网合规、异构代码审查、隔离环境实景浏览器+API全链路E2E、发布与 `launchd`/备份恢复就绪）。

### 6.2 关键非功能指标量化保障

| PRD 量化指标 | 架构保障措施 | 机器验证方式 |
| :--- | :--- | :--- |
| 首屏加载 ≤ 2 秒 | 单端口同源静态托管 + Vite 分包（ECharts 按需导入）+ 首页聚合接口 `/api/v1/dashboard` 单次返回 | 守门员 Chromium 实测 `DOMContentLoaded` & 首屏渲染耗时 |
| 实盘巡检端到端 ≤ 10 秒 | 批量单次 `prices/snapshot?thscodes=...` 请求 + 内存规则引擎 + 异步发钉钉 | 集成测试实测 6 只持仓触发至钉钉发送完成耗时 |
| 盘后选股 ≤ 5 分钟 | DuckDB 向量化 L1/L2（<5s）+ M4 MPS 分块 `kronos_runner`（~60s）+ 并发 4 协程调大模型（20s超时降级） | 实测 20 只精选池 + 5 只自选股全流程耗时 |
| 常驻内存 ≤ 300 MB / 峰值 ≤ 1.5 GB | 主进程禁引 `torch`；推理放独立短生命周期子进程并分块清理 MPS 缓存 | 实测常驻 RSS 与 `kronos_runner` 峰值 RSS/MPS 占用 |
| 密钥安全与备份恢复 | `master.key` 仓库外 `0600` 加密存储、API 脱敏掩码、日志过滤器脱敏、`sqlite3.backup()` 原子热备 | 安全扫描 0 泄露 + 实测断 NAS 降级与从备份文件完整恢复 |

---

## 7. 关键工程架构决策拍板记录（A1–A3 全部已确认关闭）

PRD V1.2 业务层面与工程架构层面的待决项均已 **0 遗留关闭**（当前暂不启动编码，待主人审阅文档完毕下令后，即刻执行 Phase 0 仓库初始化与多端研发派工）：

| 编号 | 工程决策项 | 主人拍板定稿结论 |
| :--- | :--- | :--- |
| **A1** | 第三方开源仓隔离方式 | **轻量隔离锁版本**：顶层 `.gitignore` 忽略 `Kronos/` 与 `Financial-API/` + `vendor.lock.json` 锁定精确版本号 + `MY_STOCK_VENDOR_ROOT` 环境变量只读加载（多 Agent Worktree 零冲突、零重复拷贝） |
| **A2** | 内网监听端口与默认 AI 模型档位 | **内网端口 `0.0.0.0:8686`**（本机已实测空闲，仅局域网与 WireGuard 访问）+ **默认 `Kronos-small`**（速度与精度最均衡，配置中心支持随时切换 `Kronos-mini` / `Kronos-base`） |
| **A3** | 前端 UI 技术栈与视觉风格 | **Vue 3 + TypeScript + Tailwind CSS + Naive UI + ECharts 5**；**清爽浅色金融作战台为主（支持切换深色主题）** + 严格 A 股「红涨绿跌」色板 + 电脑大屏与手机竖屏自适应布局 |

---

## 8. 增量演进与契约修订记录（DO-2026-0006 ~ DO-2026-0008）

1. **DO-2026-0006（`v1.0.2-do-2026-0006`）**：新增隔离短生命周期 DuckDB 灌库子进程 `app.workers.parquet_ingest_runner`（独立 `1536MB` 配额 + 按年分块 `CHECKPOINT` + `.duckdb_tmp` 磁盘溢写），在不突破主进程 RSS `≤ 300 MB` 的前提下支持 10 年全量 1,045 万行 `daily_bars` 稳定落库；凌晨/盘前自动回退至最近已收盘交易日；Kronos 未来交易日外推与 2 年历史日历回填。
2. **DO-2026-0007（`v1.0.3-do-2026-0007`）**：解除 `kronos_runner` 强制离线锁并适配 `huggingface_hub==0.33.1` 完整 `hf-mirror.com` URL 模板回退；`config.extract_json_object()` 兼容大模型 Markdown 代码块围栏且消除 $O(N^2)$ 退化；`llm_ok` 三态化消除重启启动态 `llmStatus` 误报 `DEGRADED_TEMPLATE`。
3. **DO-2026-0008（OpenAPI `v1.0.3` / 目标 `v1.0.4-do-2026-0008`）**：
   - **价格精度与精准校验契约**：全部股票价格类字段（`price`、`stopLossPrice`、`targetProfitPrice`、`customBuyLow/High/StopLoss/TargetPrice`、`avgCostInclFee`/`unitCostInclFee`）统一支持 1~4 位小数（`0.0001` 元精度，返回保留 2~4 位有效小数如 `5.5905`），金额/税费/盈亏维持 `0.01` 元精度并 100% 兼容 `AC-01`~`AC-15`；前后端拆分精准错误提示（「价格最多支持 4 位小数」vs「大于 0 的有效价格」vs「金额最多支持 2 位小数」）；前端「5 秒记一笔实盘」弹窗 `BUY` 模式新增「按券商含费成本价录入（税费自动置 0，不重复计费）」快捷勾选开关。
   - **Kronos MPS 推理评估态与跨设备缓存治理**：`kronos_runner` 加载权重后强制调用 `tokenizer.eval()` 与 `model.eval()` 消除 PyTorch MPS `scaled_dot_product_attention` dropout 报错，且每次切换推理设备前重置 `RotaryPositionalEmbedding` 模块的 `seq_len_cached/cos_cached/sin_cached` 避免 `mps:0` 与 `cpu` 张量设备混用，同时在 `stderr` 输出脱敏异常摘要便于排障。
