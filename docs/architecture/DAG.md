# DO-2026-0005 分阶段多端任务 DAG 与编排门禁方案

> **状态**：架构设计终审拍板定稿（A1–A3 已全部确认回填；当前暂不写业务代码，待主人审阅文档完毕下令后，由 `研发总控与架构师` 执行阶段 0 仓库初始化并正式派单）。  
> **对齐最新 Bot 分工**：后端与数据开发工程师（`backend/**` + `deploy/` 模板除外）、前端与端侧开发工程师（`frontend/**`，含 UI 视觉设计）、审查与自动化验收守门员（6 道硬门禁 + 实景全链路 E2E，只读审查）、发布与 SRE 运维官（合码打签 + `launchd` 部署 + 备份恢复演练）。

---

## 1. 总体分期交付路线（对齐 PRD 附录 C.1）

| 阶段 | 目标范围 | 交付成果 |
| :--- | :--- | :--- |
| **Phase 0（基线锁定）** | 主人拍板后由总控初始化顶层 Git 仓 `main`、`.gitignore`、`vendor.lock.json`、`AGENTS.md`、提交 `docs/architecture/*` 契约 | 唯一事实来源 `main` 基线 SHA，0 业务代码、0 第三方仓污染 |
| **Phase 1（核心闭环 MVP）** | 大盘温度计 + 同花顺/DuckDB 同步与四层漏斗（含独立子进程 M4 MPS Kronos + 自建大模型/规则模板降级）+ 盘中双源热备哨兵与钉钉推送 + 实盘 5 秒记账/T+1 FIFO/加仓只上不下/除权自动折算 + 响应式 5 菜单 Web 工作台（今日作战台、选股与自选池、警报流水、实盘账本、配置中心） | 端到端可用核心交易决策与盘中守护闭环，过 6 道硬门禁 |
| **Phase 2（验钞与复盘闭环）** | 10 万系统自动模拟验钞仓（盘中实时优先 + 盘后校准兜底 + 涨跌停顺延 + 三曲线对照）+ 双模式历史策略回测器（1~2 年快速 DuckDB / 1~3 月含 Kronos AI）+ 盘中突发公告大模型一句话解读 + 全表 Excel 导出 | 策略赚钱能力客观验证与全量复盘闭环，过 6 道硬门禁 |
| **Phase 3（长期稳健部署上线）** | 每日 17:00 本地滚动备份 + 家用 NAS 冷备与恢复演练 + macOS `launchd` 开机自启与休眠唤醒补偿 + 手机竖屏 WireGuard 交互与 K 线图表精修 + 内存红线压测（常驻 ≤300MB、Kronos 峰值 ≤1.5GB） | 生产级本机常驻上线、`v1.0.0-do-2026-0005` 打签与运维交付档案 |

---

## 2. 多 Bot 并行任务 DAG 拓扑图

```mermaid
flowchart LR
    P0["Phase 0: 总控锁定 main 契约<br/>(schema.sql / openapi.yaml / spec.yaml / vendor.lock.json)"]

    subgraph Phase1["Phase 1: 核心闭环 MVP (并行开发 → 异构验收)"]
        T1_BE["T1-BE 后端与数据开发工程师<br/>FastAPI+SQLite+DuckDB+四层漏斗<br/>+Kronos子进程+双源哨兵+实盘T+1+除权"]
        T1_FE["T1-FE 前端与端侧开发工程师<br/>UI视觉体系+Vue3+TS+ECharts<br/>+5大菜单基础页+单股K线预测+5秒记账"]
        T1_QA["T1-QA 审查与自动化验收守门员<br/>6道硬门禁+AC-01~AC-12实测+内存红线"]
    end

    subgraph Phase2["Phase 2: 验钞与复盘闭环 (并行开发 → 异构验收)"]
        T2_BE["T2-BE 后端与数据开发工程师<br/>10万模拟仓引擎+双模式回测引擎<br/>+突发公告大模型解读+Excel导出"]
        T2_FE["T2-FE 前端与端侧开发工程师<br/>模拟仓三曲线对照+双模式回测器<br/>+回测明细与全表导出交互"]
        T2_QA["T2-QA 审查与自动化验收守门员<br/>6道硬门禁+AC-13~AC-15全链路回归"]
    end

    subgraph Phase3["Phase 3: 备份/自启/发版上线"]
        T3_OPS["T3-REL 发布与 SRE 运维官<br/>验签合码+launchd常驻部署<br/>+本地/NAS备份恢复实测+v1.0.0打签"]
    end

    P0 --> T1_BE & T1_FE
    T1_BE & T1_FE --> T1_QA
    T1_QA -->|APPROVED| T2_BE & T2_FE
    T1_QA -.->|REJECTED 最多3轮自愈| T1_BE & T1_FE
    T2_BE & T2_FE --> T2_QA
    T2_QA -->|APPROVED| T3_OPS
    T2_QA -.->|REJECTED 最多3轮自愈| T2_BE & T2_FE
```

---

## 3. 子任务卡写边界与准入/准出标准

| 任务编号 | 承接 Bot | 隔离 Worktree 分支 | 允许修改目录（严格白名单） | 核心准出硬指标 |
| :--- | :--- | :--- | :--- | :--- |
| `T1-BE` | 后端与数据开发工程师 | `feat/do-2026-0005-p1-backend` | `backend/**` | 100% 契约路径注册；`pytest` 覆盖 AC-01~AC-12 全部精确数值算例（4000 股、2.29/1.71、984.29 元、11.155 移动止盈、除权折算、T+1 拦截）；常驻进程不导入 `torch`（RSS ≤ 300MB）；`kronos_runner` 独立子进程 MPS 推理峰值 ≤ 1.5GB；密钥 Fernet 加密 0 明文回显 |
| `T1-FE` | 前端与端侧开发工程师 | `feat/do-2026-0005-p1-frontend` | `frontend/**` | 严格对齐 `openapi.yaml`；A 股红涨绿跌色彩统一 + 温度计/警报中文标签；ECharts K 线 + 成交量 + MA + Kronos 预测阴影带 + 止损/止盈横线；桌面大屏与手机竖屏（375×812）响应式无溢出；Vitest + `type-check` + `vite build` + `npm audit` 0 高危 |
| `T1-QA` | 审查与自动化验收守门员 | `verify/do-2026-0005-p1` | 只读审查（0 改业务代码） | 隔离端口拉起真后端 + 真实前端 SPA + Chromium（桌面 1440×900 + 手机 375×812），验证 6 道硬门禁、AC-01~AC-12、首屏 ≤ 2s、常驻内存 ≤ 300MB、Console/5xx=0，签发 `APPROVED` 与 Merge Tree SHA |
| `T2-BE` | 后端与数据开发工程师 | `feat/do-2026-0005-p2-backend` | `backend/**` | 10 万模拟仓实时优先 + 盘后校准兜底 + 跌停挂起顺延；双模式回测（快速 DuckDB ≤ 60s / AI 模式限 ≤95 天复用缓存）；盘中公告大模型一句话解读与超时降级；4 类 Excel `.xlsx` 真实流导出；备份服务（本地滚动 + NAS 断连降级） |
| `T2-FE` | 前端与端侧开发工程师 | `feat/do-2026-0005-p2-frontend` | `frontend/**` | 模拟仓三净值曲线对照（模拟 vs 实盘 vs 沪深 300）与二次确认重置；双模式回测表单、进度轮询、6 大指标卡与净值/回撤双图；全表 Excel 下载；备份/NAS 校验与主机健康面板；手机端细节精修 |
| `T2-QA` | 审查与自动化验收守门员 | `verify/do-2026-0005-p2` | 只读审查（0 改业务代码） | 全量回归 6 道硬门禁 + AC-01~AC-15 + 备份恢复与断 NAS 降级实测 + 内存与 5 分钟盘后选股耗时实测，签发 `APPROVED_FOR_RELEASE` 与最终签章 Tree SHA |
| `T3-REL` | 发布与 SRE 运维官 | `main`（验签合并） | `deploy/**`（独立补签） | 严格断言 `HEAD^{tree}` == 守门员签章 Tree SHA；交付 `deploy/com.mystock.server.plist.template`、`deploy/install_launchd.sh`、`deploy/healthcheck.sh`、`deploy/README.md`；本机隔离验证 `launchd` 启动、内网端口可达、0 公网监听、0 密钥泄露；打 Annotated Tag `v1.0.0-do-2026-0005`（未获主人授权不 `git push`） |

---

## 4. 6 道机器硬门禁与自愈熔断规则

1. **G1 契约门禁**：`openapi.yaml` 全部操作注册率 100%，`schema.sql` 与 SQLite/DuckDB 建表 0 差异，`Kronos/`、`Financial-API/`、`docs/PRD.md` 0 改动。
2. **G2 构建与算例门禁**：后端 `pytest` 100% 通过（含全部数值算例），前端 `type-check` / Vitest / `vite build` 全绿，依赖审计 0 高危/严重漏洞。
3. **G3 安全与隐私门禁**：零明文密钥入库/日志/前端回显；仅监听内网端口，无公网暴露逻辑；全仓库秘密扫描 0 命中。
4. **G4 异构代码审查门禁**：逐行审查 diff，0 Blocker / 0 Major，严防浮点精度错误、未来函数、未关闭连接或主进程误导入 `torch`。
5. **G5 实景全链路 E2E 门禁**：隔离端口真实后端 + Chromium 桌面/手机双视口实景验收 AC-01~AC-15，Console Error = 0、5xx = 0，常驻 RSS ≤ 300 MB，Kronos 峰值 ≤ 1.5 GB。
6. **G6 发布与清理门禁**：验收临时进程与端口彻底释放；阶段 3 合码 Tree SHA 逐字节验签一致，`launchd` 健康检查与备份恢复演练实测通过。
7. **自愈熔断**：同一阶段开发↔验收自愈循环上限 **3 轮**；超过 3 轮立即熔断并打包「人工接管包」呈报主人。
