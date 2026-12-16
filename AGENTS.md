# my_stock 多 Agent 研发协作与硬红线总规范

本仓库为「个人 A 股智能盯盘与波段决策平台（`my_stock` / 交付单 `DO-2026-0005`）」。所有参与研发、审查与发布的 Agent 必须严格遵守以下唯一事实来源（SSOT）与硬边界：

## 1. 唯一事实来源（SSOT）与只读红线
- **权威需求（只读禁改）**：`docs/PRD.md`（V1.2 终审拍板版）
- **权威架构与契约（仅架构师可修订）**：
  - `docs/architecture/TECHNICAL_ARCHITECTURE_V1.0.md`
  - `docs/architecture/schema.sql`（SQLite OLTP 21 表 + DuckDB OLAP 7 表）
  - `docs/architecture/openapi.yaml`（OpenAPI 3.1.0，40 路径 / 45 操作 / 95 Schema）
  - `docs/architecture/spec.yaml`（核心公式、状态机与 `AC-01`–`AC-15` 算例）
  - `docs/architecture/DAG.md`（分阶段并行边界与 6 道硬门禁）
- **只读第三方资产（严禁修改任何文件、严禁纳入顶层 Git 跟踪）**：
  - `Kronos/`（锁定 `67b630e67f6a18c9e9be918d9b4337c960db1e9a`）
  - `Financial-API/`（锁定 `7ca5f59299262c8911091d9e9e1f7aa713b96baa`）
  - 在隔离 Worktree 中通过 `VendorResolver`（`MY_STOCK_VENDOR_ROOT` → 自动定位主仓根目录）只读引用。

## 2. 强制目录写边界
- **后端与数据开发工程师**：仅允许修改 `backend/**`
- **前端与端侧开发工程师（含 UI/UX）**：仅允许修改 `frontend/**`
- **审查与自动化验收守门员**：只读审查与隔离验收，**0 改动任何业务代码**
- **发布与 SRE 运维官**：仅在门禁全绿验签合码后，以独立提交维护 `deploy/**`

## 3. 工程与安全硬红线（违反即 Blocker）
1. **常驻内存与进程隔离红线**：
   - FastAPI + APScheduler 常驻主进程 **严禁直接或间接导入 `torch` 或加载 `Kronos`**，常驻 RSS 必须 ≤ 300 MB；
   - `Kronos` 推理必须运行在独立短生命周期子进程 `backend/app/workers/kronos_runner.py`（默认 `Kronos-small`，M4 `mps` 分块推理，峰值 ≤ 1.5 GB，MPS 异常自动降级 CPU），算完即退出释放统一内存；
   - 通过 `K=10` 路径 `predict_batch(..., sample_count=1)` 提取逐日 `P20 / P50 / P80` 通道带，绝不修改 `Kronos/` 源码。
2. **金融数值精度红线**：
   - 所有价格、金额、佣金、过户费、印花税、含税成本、净盈亏、盈亏比、除权折算必须使用 Python `Decimal` 精确十进制计算，绝不用 `float` 核算账本，必须 100% 通过 `spec.yaml` 中全部数值算例（如 `4,000` 股、`2.29/1.71`、`984.29` 元、`11.155` 移动止盈、除权折算等）。
3. **同花顺接口能力边界红线**：
   - 严禁调用「端内专用」端点（如 `capital-flow/*`、`news/events/search`）；Layer 2 主线板块统一使用公开端点组合 + 可选 AKShare 补充；
   - Market Dumps 预签名 URL 严禁写入日志、数据库或错误消息；
   - 实时快照必须遵循「全程同花顺优先 → 连续失败 2 次自动切 AKShare/东财备源 → 每 10 分钟探活回切 → 双源全断暂停发信号防误报」。
4. **前端技术栈与视觉规范红线**：
   - 固定技术栈：`Vue 3 + TypeScript + Vite 6 + Pinia + Tailwind CSS + Naive UI + ECharts 5`；
   - 视觉风格：清爽浅色金融作战台为主（支持浅/深色切换），严格遵循 A 股「**红涨绿跌**」色板（温度计与警报级别同步配清晰中文标签防新手混淆），电脑大屏（1440×900）与手机竖屏（375×812）全页面自适应无溢出，0 裸英文枚举外露。
5. **安全与仓库洁净红线**：
   - 仅监听内网端口（默认 `0.0.0.0:8686`），零公网暴露；
   - 所有外部密钥（`THS_API_KEY`、`LLM_API_KEY`、`DINGTALK_SECRET`）仅以 Fernet 密文存于 `encrypted_secrets`，主密钥存于仓库外 `0600` 文件 `~/.config/my_stock/master.key`，接口只回显前 4 后 4 掩码，严禁明文入仓/入日志/回传前端；
   - 未获主人明确授权，严禁执行 `git push`。
