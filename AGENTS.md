# my_stock 多 Agent 研发协作与硬红线总规范（V2.0）

本仓库为「观澜（`my_stock`）个人 A 股智能盯盘与产业风口雷达平台（V1.0 `DO-2026-0005`~`DO-2026-0008` + V2.0 `DO-2026-0009`）」。所有参与研发、审查与发布的 Agent 必须严格遵守以下唯一事实来源（SSOT）与硬边界：

## 1. 唯一事实来源（SSOT）与只读红线
- **权威需求（只读禁改）**：
  - `docs/PRD.md`（V1.2 终审拍板版，只读）
  - `docs/PRD_V2.0.md`（V2.1 终审拍板版，只读）
- **权威架构与契约（仅架构师可修订）**：
  - `docs/architecture/TECHNICAL_ARCHITECTURE_V1.0.md` & `docs/architecture/TECHNICAL_ARCHITECTURE_V2.0.md`
  - `docs/architecture/schema.sql`（SQLite OLTP 32 表 + DuckDB OLAP 9 表，Expand-Only 兼容无损迁移）
  - `docs/architecture/openapi.yaml`（OpenAPI 3.1.0 `v2.0.0`，62 路径 / 70 操作 / 134 Schema，100% 向后兼容 V1.0 全部 45 操作）
  - `docs/architecture/spec.yaml`（核心公式、状态机与 `AC-01`–`AC-25` 算例）
  - `docs/architecture/DAG.md` & `docs/architecture/DAG_V2.0.md`
- **只读第三方资产（严禁修改任何文件、严禁纳入顶层 Git 跟踪）**：
  - `Kronos/`（锁定 `67b630e67f6a18c9e9be918d9b4337c960db1e9a`）
  - `Financial-API/`（锁定 `7ca5f59299262c8911091d9e9e1f7aa713b96baa`）
  - 在隔离 Worktree 中通过 `VendorResolver`（`MY_STOCK_VENDOR_ROOT` → 自动定位主仓根目录）只读引用。

## 2. 强制目录写边界
- **后端与数据开发工程师**：仅允许修改 `backend/**`
- **前端与端侧开发工程师（含 UI/UX）**：仅允许修改 `frontend/**`
- **审查与自动化验收守门员**：只读审查与隔离验收，**0 改动任何业务代码**
- **发布与 SRE 运维官**：仅在门禁全绿验签合码后，执行合码打签、`frontend/dist` 生产构建与维护 `deploy/**`

## 3. 工程、合规与视觉硬红线（违反即 Blocker）
1. **V1.0 量化核心零回归红线**：
   - 严禁修改 V1.0 四层漏斗量化选股公式、大盘温度计公式、10 万模拟仓自动撮合逻辑及历史回测器逻辑；既有 `AC-01`–`AC-17` 算例必须 100% 零回归。
2. **常驻内存与进程隔离红线**：
   - FastAPI + APScheduler 常驻主进程 **严禁直接或间接导入 `torch` 或加载 `Kronos`**，常驻 RSS 必须 `≤ 300 MB`；
   - `Kronos` 推理必须运行在独立短生命周期子进程 `backend/app/workers/kronos_runner.py`（强制 `.eval()`、跨设备重置 `RotaryPositionalEmbedding` 缓存、默认 `Kronos-small`、峰值 `≤ 1.5 GB`），算完即退出释放统一内存；
   - 10 年全量 DuckDB Parquet 灌库走隔离短生命周期子进程 `backend/app/workers/parquet_ingest_runner.py`。
3. **金融数值精度红线**：
   - 股票价格类字段支持 1~4 位小数（`0.0001` 元，保留 2~4 位有效小数如 `5.5905`）；人民币金额/税费/净盈亏严格 `Decimal` `0.01` 元精度，绝不用 `float` 核算账本。
4. **内外数据源合规与零幻觉红线**：
   - **同花顺公开接口红线**：严禁调用任何标注「端内专用」的接口（`news/events/search`、`capital-flow/*`、`a-share-index/baseinfo/new-concepts`、`futures/fundamentals/indicators-historical`）；Market Dumps 预签名 URL 严禁写入日志、数据库或错误消息；
   - **SEC EDGAR 合规红线**：未填合规联系邮箱时静默暂停不报错；启用时强制携带描述性 `User-Agent` 且限速 `≤ 5 req/s`；
   - **零幻觉推演红线**：严禁采用大模型自由输出的股票代码或虚构板块名，全部推荐股 100% 来自本地同花顺真实成分股库；
   - **CNH=X 方向防错红线**：`CNH=X` 下跌 = 人民币升值（利好顺风），上涨 = 人民币贬值（逆风），严禁写反。
5. **全站 `ui-ux-pro-max` 视觉重构硬红线（V2.0 必过门禁）**：
   - 固定技术栈：`Vue 3 + TypeScript + Vite 6 + Pinia + Tailwind CSS + Naive UI + @lucide/vue + ECharts 5`；
   - 前端开工前必须读取 `/Users/lixingyu/.agents/skills/ui-ux-pro-max/SKILL.md` 并运行 `python3 /Users/lixingyu/.agents/skills/ui-ux-pro-max/scripts/search.py` 生成统一金融作战台 Design System；
   - **全站 6 大菜单 + 单股详情 + 5 秒记账弹窗 0 原生裸 HTML 表单控件**（`<input>`/`<select>`/`<button>`/`<textarea>`/`<table>` 均须通过 `Naive UI` 封装呈现）；
   - **0 Emoji 界面图标**（统一采用 `@lucide/vue` SVG 图标，仅发往钉钉的外部 Markdown 允许状态符号）；
   - **100% 金融数字 `tabular-nums`**、严格覆盖为 **A 股「红涨绿跌」** 色板 + 浅色/OLED 深色双主题（对比度 `≥ 4.5:1`，ECharts 同步切换）、桌面 `1440×900` 与手机 `375×812` 全页面 0 横溢、0 控制台报错、0 裸英文枚举。
6. **安全与线上数据无损红线**：
   - 仅监听内网端口（`0.0.0.0:8686`），零公网暴露；外部密钥仅以仓外 `0600` `~/.config/my_stock/master.key` Fernet 加密存储，0 泄露；
   - 开发与守门员全程使用隔离临时目录与端口，零触碰线上 `data/` 与 `8686`；SRE 升级必须先热备并 100% 无损保留主人既有实盘持仓、交割单、自选股与密钥配置；
   - 未获主人明确授权，严禁执行 `git push`。
