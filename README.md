# 观澜 · 个人 A 股智能盯盘、产业风口雷达与两级 AI 投委会选股平台 (`my-stock` V3.0)

一套专为个人投资者（尤其是工作日白天无暇盯盘的上班族）打造的 **两级 AI 投委会双风格智能选股、全球产业风口催化挖掘、盘中自动盯盘与买卖纪律辅助平台**。

深度融合 **同花顺官方金融数据（[`Financial-API`](https://github.com/Hithink-Tech-Org/Financial-API)）**、**全球免注册公开宏观/商品/资讯源（Yahoo Finance · SEC EDGAR · 国际财经/科技巨头 RSS）**、**金融 K 线基座大模型（[`Kronos`](https://github.com/shiyu-coder/Kronos)）** 与 **自定义 OpenAI 兼容文字大模型**，以 **「双赛道宽网海选 + 两级 AI 投委会深审拍板 · 零幻觉真成分股锚定 · 先模拟验钞再上桌 · 零公网暴露」** 为核心原则，系统性解决个人交易中「不知买什么、机械选股过于死板、看不懂宏观与公告暗雷、上班没空盯、缺少止盈止损纪律」五大痛点。

---

## 核心特性

### 1. 大盘环境总闸门（市场温度计）+ 全天候弹性配额 + 全球隔夜风向条
- **A 股市场温度计与全天候弹性配额（V3.0）**：综合上证指数与沪深 300 均线趋势、涨跌家数占比、跌停家数与两市成交额动态判定 **绿灯（进攻期，精选 `4~5` 只）/ 黄灯（震荡期，精选 `3~4` 只）/ 红灯（防守期，降档精选 `1~2` 只抗跌/强催化标的并自动将建议仓位折半，显著标注「轻仓试错 / 等企稳」）**。
- **全球隔夜风向条（V2.0）**：实时追踪离岸人民币（`CNH=X`，严格遵循下跌=升值顺风、上涨=贬值逆风）、十年期美债收益率、美元指数、纳斯达克中国金龙指数、恒生科技指数及美股科技风向标（`^SOX`、`NVDA`、`TSM`、`MU` 等），一眼看清外围顺逆风。

### 2. 两级 AI 投委会 · 双风格（低位潜伏 + 强势突破）智能选股引擎（V3.0 核心升级）
- **5 步透明选股漏斗与 35 强审评轨迹**：`全市场股票池 → 9 项主板底线安全排雷 → 双赛道宽网候选 (35 强) → AI 初审入围 (10~12 强) → AI 终审每日精选`，全流程得分、淘汰理由与一票否决记录 100% 透明可查，严格限制在用户已开启交易板块内（默认仅沪深主板 `60/00`，确保推出来的每一只票 100% 可直接下单）。
- **双赛道连续量化打分（打通 V2.0 风口催化与拥挤度压制）**：
  - **【低位潜伏】赛道**：融合 V2.0 当日 S/A 级催化事件、商品涨价去库共振、单季业绩加速/回购增持与均线/箱体低吸安全垫；
  - **【强势突破】赛道**：锁定主线活跃板块（自动对 V2.0「极度拥挤过热预警」板块强力扣分防接最后一棒），捕捉温和放量右侧点火突破与相对大盘领涨龙头。
- **Apple Silicon `MPS` 加速 Kronos 概率通道 + 动态支撑止损走廊**：独立短生命周期子进程输出未来 8 个交易日 `P20 / P50 / P80` 通道；告别死板的固定 `-7%` 止损，综合近期技术支撑位与 `Kronos P20` 下轨在 **`3.0% ~ 8.0%` 安全走廊** 内自动锚定动态支撑止损价，潜伏型以 `P50` 评估稳健空间，突破型融合 `P50 + P80` 评估右侧爆发弹性。
- **两级文字大模型「AI 投委会」深审拍板（每轮严格 `6~10` 次调用）**：
  - **第 1 级 AI 初审**：分组横向比选 35 强，筛除纯蹭概念边缘股、量价背离假突破与产业链下游承压标的；
  - **第 2 级 AI 终审主审官**：自动补齐晋级股的 **近 30 天真实公司公告、单季财报增速、解禁/财报盲盒暗雷与关联催化链**，逐只输出 AI 逻辑置信度分、行使 **公告语义隐性利空一票否决权**，结合同细分板块最多入选 2 只的行业集中度风控敲定最终榜单（大模型离线时自动无缝降级为「双赛道量化 + Kronos」模式）。
- **三档作战风格毫秒级切换**：提供 **「保守稳健 / 均衡波段（默认）/ 进取猎手」** 三档一键切换，基于当日已缓存的 35 强与 AI 评分毫秒级重算排序、配额与建议整手股数（零额外大模型消耗）。

### 3. 全球视野 · 产业风口与逻辑催化雷达（V2.0 深度联动）
- **内外盘大宗商品涨价 + 期货仓单去库共振**：联动国际黄金/白银/美铜/原油/外盘铝与国内期货主力及仓单库存变化，捕捉「商品涨价 + 持续去库」强基本面共振，自动映射 A 股上下游受益/承压链条。
- **710 板块拥挤度分位雷达**：基于 DuckDB 向量化计算全市场同花顺板块成交额占比与 120/250 日历史分位，自动分级 **低位潜伏期 / 主升分歧期 / 极度拥挤过热预警（只卖不买）**。
- **零幻觉真成分股锚定 & 交互式投研推演沙盘**：本地规则过滤 85%+ 噪音快讯；随时粘贴任意新闻或涨价线索即可推演受益/承压板块与低位核心股，支持 **「+ 加入自选并立即单票测算 Kronos」** 与 1/3/5/10 日事后涨跌复盘，并自动为实盘持仓挂载反向体检徽章。

### 4. 盘中双源热备盯盘哨兵 + 钉钉机器人克制防骚扰推送
- **交易日自动巡检与双源无缝切换**：仅在 A 股交易时段（`09:15–11:30`、`13:00–15:05`）巡检；同花顺实时快照优先，连续失败自动切东财/AKShare 免费备源并定时探活回切。
- **贴合 A 股实战的持仓守护**：支持铁律止损 + **T+1 可卖/冻结智能拆分**、移动止盈最高价回撤保护、横盘时间止损、突发公告【利好 / 中性 / 利空】解读、持仓反向预警与 **除权除息盘前自动等比折算**；配合 `09:10`、`15:15`、`16:30` 三份双风格融合简报。

### 5. 双账本（10 万双风格模拟验钞仓 + 5 秒实盘记账）与双模式历史回测
- **我的实盘持仓账本**：支持 **1~4 位小数成交价**（如 `5.5905`）与 **「按券商含费成本价录入（税费自动置 0）」** 快捷开关，全链路 `Decimal` 精确核算税费，加仓止损遵循「只上不下」风控底线。
- **10 万系统自动模拟验钞仓（V3.0 双风格驱动）**：直接跟随 V3.0 每日精选自动撮合（区分低位潜伏回踩买点与强势突破确认买点，次日开盘跳空超过 `+2.0%` 自动放弃追高，红灯试错自动减半仓位），独立统计【低位潜伏】与【强势突破】胜率战绩，与实盘、沪深 300 三曲线同屏对照。
- **双模式历史策略回测器**：对齐 V3.0 双赛道连续评分与动态支撑止损，支持 **1~2 年快速纪律回测（0 外部 LLM 调用，分钟级出结果）** 与 **近 1~3 个月含 Kronos AI 推理完整回测**，全站列表均支持一键导出 `.xlsx`。

### 6. 现代金融作战台双端自适应界面
- 全站 6 大一级菜单基于 **Naive UI + Tailwind CSS + `@lucide/vue` 矢量图标 + ECharts 5** 统一打造（0 原生裸 HTML 表单控件、0 Emoji 界面图标），支持 **清爽浅色 / OLED 深色双主题** 无缝切换。
- 100% 金融数字等宽对齐（`tabular-nums`），严格遵循 **A 股红涨绿跌** 视觉规范，同时适配桌面大屏（`1440×900`）与手机竖屏（`375×812`）；仅监听内网端口（默认 `0.0.0.0:8686`），配合局域网或 WireGuard 直连安全访问。

---

## 系统架构与技术栈

```mermaid
flowchart TB
    subgraph Client["内网访问端（局域网 / WireGuard 直连）"]
        PC["桌面浏览器工作台"]
        Mobile["手机竖屏浏览器"]
        Ding["钉钉群自定义机器人"]
    end

    subgraph Host["macOS 主机 (Apple Silicon M4 原生 / launchd 守护)"]
        subgraph MainProc["常驻主进程 FastAPI + APScheduler (禁引 torch, RSS ≤ 300MB)"]
            API["FastAPI REST + Vue 3 SPA 静态托管 (:8686)"]
            Sentinel["盘中双源盯盘哨兵 & 防骚扰引擎"]
            Radar["全球产业风口雷达 & 710板块拥挤度引擎"]
            Committee["双赛道宽网海选 & 两级 AI 投委会选股引擎"]
            Ledger["Decimal 双账本引擎 (T+1 FIFO / 除权折算 / 10万双风格模拟仓)"]
        end

        subgraph Workers["按需短生命周期子进程 (算完即退, 100% 释放统一内存)"]
            KronosRunner["kronos_runner (PyTorch MPS / CPU 降级 · P20/P50/P80)"]
            ParquetRunner["parquet_ingest_runner (10年千万行分年流式灌库)"]
        end

        subgraph Storage["本地双存储引擎与仓外密钥"]
            SQLite[("data/app.sqlite (WAL OLTP 36表)")]
            DuckDB[("data/market.duckdb (OLAP 9表 · 710板块 & 1000万+日K)")]
            MasterKey["~/.config/my_stock/master.key (Fernet 0600)"]
        end
    end

    PC & Mobile -->|HTTP :8686| API
    Sentinel & Radar & Committee -->|HTTPS Webhook| Ding
    Committee & Radar -.->|JSON IPC| KronosRunner
    Committee -.->|Subprocess| ParquetRunner
    API & Sentinel & Radar & Committee & Ledger --> SQLite
    Committee & Radar & ParquetRunner --> DuckDB
    API --> MasterKey
```

| 分层 | 技术选型 |
| :--- | :--- |
| **后端与调度** | Python 3.12 (`uv` 锁定虚拟环境) · FastAPI · Uvicorn · APScheduler (`Asia/Shanghai`) · `Decimal` 精确账本 |
| **双引擎存储** | **SQLite 3 (WAL, 36 表)** 负责账本、AI 投委会 35 强审评轨迹、风口催化与警报流水；**DuckDB + Parquet (9 表)** 负责 10 年全市场千万行日 K、710 板块拥挤度与高速回测 |
| **内外数据源** | 同花顺 `Financial-API` 公开接口 + AKShare/东财热备 + Yahoo Finance 全球宏观/商品 + SEC EDGAR 实时公告 + 全球财经/科技 RSS |
| **AI 推理与投委会** | 本地独立子进程 `Kronos`（默认 `Kronos-small`，Apple Silicon `mps` 加速 + 动态支撑止损）+ OpenAI 兼容文字大模型（两级 AI 投委会，每轮 6~10 次调用） |
| **前端工作台** | Vue 3 · TypeScript · Vite 6 · Pinia · Naive UI · Tailwind CSS · `@lucide/vue` · ECharts 5 |
| **常驻与备份** | macOS `launchd` 开机自启守护 · 每日 `17:00` SQLite 在线原子热备 + 可选家用 NAS 挂载目录冷备 |

---

## 快速开始

### 1. 环境准备
- **操作系统**：推荐 macOS（Apple Silicon M 系列芯片可原生开启 PyTorch `mps` GPU 加速，避免容器虚拟化丢失 GPU 直通；普通 CPU 环境亦可自动降级运行）
- **基础工具**：[`uv`](https://docs.astral.sh/uv/)（管理 Python 3.12 环境）、`Node.js 22+`（构建前端静态产物）、`Git`

### 2. 克隆仓库与只读外部组件

本项目通过 [`vendor.lock.json`](vendor.lock.json) 锁定两个只读外部开源仓库，将其克隆至项目根目录即可（已由 `.gitignore` 隔离，零侵入上游源码）：

```bash
git clone git@github.com:peterxli/my-stock.git
cd my-stock

# 拉取只读外部依赖：Kronos (K线预测模型) 与 Financial-API (同花顺金融数据服务)
git clone https://github.com/shiyu-coder/Kronos.git Kronos
git -C Kronos checkout 67b630e67f6a18c9e9be918d9b4337c960db1e9a

git clone https://github.com/Hithink-Tech-Org/Financial-API.git Financial-API
git -C Financial-API checkout 7ca5f59299262c8911091d9e9e1f7aa713b96baa
```

### 3. 安装依赖与构建前后端

```bash
# 1. 同步后端 Python 3.12 锁定依赖
cd backend
uv sync --frozen
cd ..

# 2. 构建前端生产静态包（由 FastAPI 同端口一体化托管）
cd frontend
npm ci
npm run build
cd ..
```

### 4. 启动服务

**方式 A：安装为 macOS `launchd` 开机自启常驻服务（推荐）**

```bash
./deploy/install_launchd.sh install
./deploy/healthcheck.sh
```

常用运维管理命令：
```bash
./deploy/install_launchd.sh status    # 查看服务状态与健康指标
./deploy/install_launchd.sh restart   # 平滑重启服务
./deploy/install_launchd.sh stop      # 停止服务
```

**方式 B：本地前台手动启动（开发调试）**

```bash
cd backend
uv run uvicorn app.main:app --host 0.0.0.0 --port 8686
```

---

## 首次使用 3 分钟配置指南

服务启动后，在浏览器打开 **`http://127.0.0.1:8686`**，进入 **「系统配置中心」**：

1. **资金、板块权限与作战风格**：设置实盘总本金、单票仓位上限（默认 `30%`）、已开通板块开关（默认仅开启沪深主板 `60/00`）及默认作战风格（`保守稳健 / 均衡波段 / 进取猎手`）。
2. **同花顺 API Key**：前往 [同花顺金融数据管理台](https://fuyao.aicubes.cn/admin/) 登录获取 API Key，填入后点击 **「立即体检」** 确认主备行情源连通。
3. **自建/兼容文字大模型（推荐开启 AI 投委会）**：填入任意 OpenAI 兼容接口的 `Base URL`、`API Key` 与 `Model Name`，点击 **「一键测试大模型连通性」**（未配置时自动降级量化+Kronos 规则模式）。
4. **全球风口雷达源（开箱即用）**：Yahoo Finance 全球宏观/商品与 6 大国际财经/科技 RSS 默认免 Key 启用；如需开启美国证监会 `SEC EDGAR` 实时 8-K 重大公告采集，按 SEC 合规要求填入一个联系邮箱即可自动激活。
5. **钉钉群机器人与内网跳转（可选）**：填入钉钉自定义机器人 HTTPS `Webhook URL`（及可选加签 `Secret`）与内网访问地址（如 `http://192.168.x.x:8686`），点击 **「一键发测试消息」**。
6. **触发首次全量建库与 V3.0 选股**：回到 **「今日作战台」** 或 **「选股与自选池」** 点击 **「手动重跑盘后选股」**（首次自动下载近 10 年逾 1,000 万行全市场日 K 与 710+ 板块指数日线入库，并缓存 `Kronos` 权重至 `~/.cache/huggingface/`；后续每日均为秒级增量同步 + 两级 AI 投委会自动选股）。

---

## 目录结构与文档索引

```text
my-stock/
├── backend/                 # Python 3.12 FastAPI 后端、两级 AI 投委会、产业风口雷达、双账本、哨兵与独立子进程
├── frontend/                # Vue 3 + TypeScript + Naive UI + @lucide/vue + ECharts 5 双端自适应作战台
├── deploy/                  # macOS launchd 常驻部署脚本、健康探活与备份恢复演练手册
├── docs/
│   ├── PRD.md               # V1.0 产品需求规格说明书（V1.2 终审定稿）
│   ├── PRD_V2.0.md          # V2.0 全球视野·产业风口与逻辑催化雷达需求说明书（V2.1 终审定稿）
│   ├── PRD_V3.0.md          # V3.0 两级 AI 投委会·双风格智能选股引擎需求说明书（V3.0 终审定稿）
│   └── architecture/        # V1.0~V3.0 总体架构方案、SQLite/DuckDB DDL、OpenAPI 3.1 契约、Spec 与 DAG
├── .env.example             # 非敏感环境变量示例模板
├── vendor.lock.json         # 外部只读开源仓库版本锁定清单
└── AGENTS.md                # 研发协作边界与工程安全红线规范
```

- 产品需求文档：[docs/PRD.md](docs/PRD.md)（V1.0） · [docs/PRD_V2.0.md](docs/PRD_V2.0.md)（V2.0） · [docs/PRD_V3.0.md](docs/PRD_V3.0.md)（V3.0）
- 总体技术架构方案：[docs/architecture/TECHNICAL_ARCHITECTURE_V1.0.md](docs/architecture/TECHNICAL_ARCHITECTURE_V1.0.md) · [docs/architecture/TECHNICAL_ARCHITECTURE_V2.0.md](docs/architecture/TECHNICAL_ARCHITECTURE_V2.0.md) · [docs/architecture/TECHNICAL_ARCHITECTURE_V3.0.md](docs/architecture/TECHNICAL_ARCHITECTURE_V3.0.md)
- 数据库契约（SQLite 36 表 + DuckDB 9 表）：[docs/architecture/schema.sql](docs/architecture/schema.sql)
- 接口契约（OpenAPI 3.1 `v3.0.0`）：[docs/architecture/openapi.yaml](docs/architecture/openapi.yaml)
- 运维与灾难恢复手册：[deploy/README.md](deploy/README.md) · 后端说明：[backend/README.md](backend/README.md) · 前端说明：[frontend/README.md](frontend/README.md)

---

## 隐私安全与免责声明

- **本地加密与零公网暴露**：所有外部密钥（同花顺 Key、大模型 Key、钉钉加签密钥）均使用存放在仓库目录之外的 `0600` 随机主密钥（`~/.config/my_stock/master.key`）经 Fernet 加密后存入本地 `data/app.sqlite`，接口仅回显前 4 后 4 掩码；`data/` 目录下的全部行情、个人持仓账本、备份与日志均被 `.gitignore` 严格忽略，绝不上传代码仓库。
- **非投资建议声明**：本平台所有量化筛选、AI 投委会评审、产业逻辑推演、模型概率通道预测、回测统计与大模型白话解读仅供个人技术学习、历史研究与交易纪律辅助，**不构成任何证券投资建议或收益承诺**。股市有风险，实盘交易请务必独立判断并严格做好风险控制。
