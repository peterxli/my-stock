# 观澜（`my_stock`）V2.0 研发任务 DAG 与 6 道硬门禁规范（`DO-2026-0009`）

## 1. 并行执行 DAG

```mermaid
flowchart LR
    P0["Phase 0 架构契约锁定\nmain: PRD_V2.0 + OpenAPI v2.0.0\nschema.sql + spec.yaml + AGENTS.md"]
    BE["T9-BE 后端与数据开发\nfeat/do-2026-0009-backend\n(仅 backend/**)"]
    FE["T9-FE 前端与 UI/UX Pro Max 重构\nfeat/do-2026-0009-frontend\n(仅 frontend/**)"]
    QA["T9-QA 独立 6 门禁 + 双视口 DOM 审计\nverify/do-2026-0009-r1\n(只审测 0 改代码)"]
    REL["T9-REL SRE 受控无损发布\n热备 + 验签合码 + 构建 + v2.0.0 打签\n平滑重启 8686 + 真机实测"]

    P0 --> BE
    P0 --> FE
    BE --> QA
    FE --> QA
    QA -- "APPROVED_FOR_RELEASE" --> REL
    QA -. "REJECTED_FOR_FIX (<=3轮)" .-> BE
    QA -. "REJECTED_FOR_FIX (<=3轮)" .-> FE
```

## 2. 严格写边界与交付契约

| 任务节点 | 负责 Bot | 分支名 | 唯一允许写范围 | 必达门禁 |
| :--- | :--- | :--- | :--- | :--- |
| `T9-BE` | 后端与数据开发工程师 | `feat/do-2026-0009-backend` | `backend/**` | V1.0 201 项单测 0 回归 + V2.0 `AC-18`~`AC-24` 全覆盖、OpenAPI v2.0.0 70/70 操作 1:1、0 端内专用调用、`alert_logs` 无损迁移测试、Ruff/uv lock/0 torch/Gitleaks 0 命中 |
| `T9-FE` | 前端与端侧开发工程师 | `feat/do-2026-0009-frontend` | `frontend/**` | 先跑 `ui-ux-pro-max` 生成 Design System；全站 6 菜单 + 详情 + 5 秒记账弹窗 Naive UI + Tailwind + Lucide SVG 重构；0 裸 HTML 控件、0 Emoji UI 图标、100% `tabular-nums`、A 股红涨绿跌浅深双主题；`types:api`/`type-check`/`vitest`/`build` 全绿；双视口深浅色 H5 实测 0 横溢 |
| `T9-QA` | 审查与自动化验收守门员 | `verify/do-2026-0009-r1` | 只读（仅写 `/Users/lixingyu/orca/verify-mystock-do9-r1/` 报告与截图） | 6 道硬门禁全绿 + PRD_V2.0 附录 C.3.1~C.3.4（含真实 Chromium 双视口深浅色 DOM 裸控件零残留审计、0 Emoji 审计、`tabular-nums` 审计与全 6 菜单+详情+弹窗实景截图）+ 线上 8686/数据零触碰证明 |
| `T9-REL` | 发布与 SRE 运维官 | `main`（合码打签 `v2.0.0-do-2026-0009`） | 主仓合码 + 前端构建（严禁 `git push`） | 切换前/终态热备、Tree SHA 精确验签、主人 2 只持仓/2 笔交割单/6 只自选股 100% 无损验证、平滑重启 `8686`、真机实测 V2.0 全球风向/商品链/风口雷达推演及 `600219 南山铝业` 持仓反向体检、RSS ≤ 300 MB / 0 `torch` / 0 泄露 |
