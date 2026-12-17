# 观澜（my_stock）V3.0 研发交付 DAG（`DO-2026-0011`）

```mermaid
flowchart TD
    P0["Phase 0: 架构与权威契约锁定\nAGENTS.md / OpenAPI v3.0.0 / schema.sql / spec.yaml / ARCH / DAG\n提交至 main 锁定基线"]
    P0 --> BE["T11-BE: 后端与数据开发工程师\nfeat/do-2026-0011-backend\n(仅改 backend/**)"]
    P0 --> FE["T11-FE: 前端与端侧开发工程师\nfeat/do-2026-0011-frontend\n(仅改 frontend/**)"]
    BE --> QA["T11-QA: 审查与自动化验收守门员\nverify/do-2026-0011-r1\n6 道硬门禁 + AC-26~AC-32 + 双视口 Chromium 巡检"]
    FE --> QA
    QA -->|REJECTED_FOR_FIX 最多3轮自愈| BE
    QA -->|REJECTED_FOR_FIX 最多3轮自愈| FE
    QA -->|APPROVED_FOR_RELEASE 精确 Tree SHA| REL["T11-REL: 发布与 SRE 运维官\n热备 -> 验签合码 -> 前端构建 -> 本地打签 v3.0.0-do-2026-0011\n-> 重启 8686 -> 真机 V3.0 全市场选股实跑(切回均衡波段)"]
```

## 并行任务卡矩阵

| 任务 ID | 责任 Bot | 分支名 | 目录写边界 | 核心交付范围 | 硬门禁标准 |
|---|---|---|---|---|---|
| `T11-BE` | 后端与数据开发工程师 | `feat/do-2026-0011-backend` | 严格 `backend/**` | Expand-Only 无损迁移（4 新表 + 4 表加列）；`v3_engine.py`（9 项排雷、双赛道打分融合 V2.0、动态支撑止损与风格化目标价、两级 AI 投委会 6~10 次调用/零幻觉/一票否决/单批与全断降级、D1 毫秒级零 LLM 风格切换）；`funnel.py`/`views.py`/`main.py` 75 操作 1:1 对齐 OpenAPI `v3.0.0`；`paper.py` 双风格撮合与跳空放弃日志；`backtest.py` V3.0 双模式对齐；`sentinel.py` V3.0 双风格钉钉简报；覆盖 `AC-26`~`AC-31` 单测 | `pytest` 100% PASS、`ruff` 0 错、`uv lock --check`、主进程 0 `torch`、`gitleaks` 0 泄露、V1.0 温度计/实盘/盯盘 & V2.0 风口 0 回归 |
| `T11-FE` | 前端与端侧开发工程师 | `feat/do-2026-0011-frontend` | 严格 `frontend/**` | `npm run types:api` 同步 OpenAPI `v3.0.0` 75 操作；重构 `Screener.vue`（5 步漏斗、三档即时切换、双风格卡片、35 强审评轨迹表、自选权限分区）；联动升级 `Home.vue`（红灯轻仓试错卡）、`Stock.vue`（动态止损锚点线 + AI 终审档案卡）、`Paper.vue`（分风格战绩卡 + 跳空日志 + 导出）、`Backtest.vue`（V3.0 参数 + 分风格对照）、`Settings.vue`（V3.0 配置卡 + A.3 校验） | `type-check` / `vitest` / `build` 全绿、`npm audit` 0 high/critical、Chromium `1440×900` & `375×812` × 浅深双主题 0 裸控件/0 Emoji/100% `tabular-nums`/0 溢出/0 报错/0 裸英文 |
| `T11-QA` | 审查与自动化验收守门员 | `verify/do-2026-0011-r1` | 0 改业务代码 | 隔离按序 `--no-ff` 合入 BE + FE，执行 G1–G6 全部硬门禁、AC-26~AC-32 算例实测、真实 Chromium 双视口双主题全页面 DOM 审计与截图、真 V2.0 老库无损迁移演练、RSS `≤ 300 MB` & 0 `torch` & 0 泄露验证 | 签发 `APPROVED_FOR_RELEASE` 与精确 Merge Tree SHA |
| `T11-REL` | 发布与 SRE 运维官 | `main` + Tag `v3.0.0-do-2026-0011` | 合码 + 构建 + `deploy/**` | 切换前在线热备 → 验签合码 → `npm ci && npm run build` & `uv sync --frozen` → 本地打签（**严禁 `git push`**）→ 平滑重启 `8686` → 真机实跑 `2026-12-17` V3.0 两级 AI 投委会全市场选股 → 实测三档风格即时切换并**切回默认「均衡波段」** → 静默驻留与无损/RSS 核验 | `RELEASE_SUCCEEDED`、常驻 RSS `≤ 300 MB`、0 `torch`、0 泄露、主人全部实盘/自选/雷达/模拟仓 100% 无损、回传 V3.0 每日精选清单 |
