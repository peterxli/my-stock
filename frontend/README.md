# 观澜 · A 股工作台

Phase 2 前端使用 OpenAPI v1.0.2。生成器与预览夹具均按脚本位置读取本地 `../docs/architecture/openapi.yaml`（相对 frontend），无需 Git 历史。契约变更后运行 `node generate.mjs` 并检查 `src/contract.ts`。

## 开发与检查

在 frontend 下使用 Node 25.9.0。Vite 开发代理将 /api 转发到 127.0.0.1:8686，构建入口为 dist/index.html。生产要求同源静态托管，非 API 前端路由应回退到 index.html。

```sh
npm ci
node generate.mjs
npm run type-check
npm test
npm run build
npm audit --audit-level=high
gitleaks dir --redact src
gitleaks dir --redact tests
gitleaks dir --redact dist
npm run dev
```

## 路由与接口

所有接口均使用 /api/v1 前缀。src/contract.ts 含 45 个操作的请求、响应和路径映射。src/api.ts 处理 OK 信封、字段错误、超时、下载与 Pinia 交互状态。列表用逗号分隔多选，分页条件独立，导出提交已应用的查询条件。货币金额、盈亏、整手建议、交易日历与费用核算依赖后端。前端以 Decimal 预填买入纪律线，账本只记录券商已成交结果。

| 路由 | 主要组件 | 接口 |
| --- | --- | --- |
| / | Home、Positions、Sentinel、Summary | /dashboard、/dashboard/refresh-quotes、/screener/runs/trigger、/screener/runs/latest、候选 watch-toggle |
| /screener | Screener、Checks、Watch、Search、Filter、Pager | /screener/runs/latest、/screener/runs/trigger、/screener/candidates 及 export、watch-toggle、/screener/l1-checks/{code}、/stocks/search、/watchlist 及 /watchlist/{code} |
| /stock/:code | Stock、chart.ts、chartEvents.ts、Summary、Checks | /stocks/{code}/detail，bars 为 60 或 120 |
| /alerts | Alerts、Sentinel、Filter、Pager | /sentinel/status、/sentinel/control、/alerts 及 export、/{alertId}/resend、/mutes/{code} |
| /portfolio 和 /portfolio/:code | Portfolio、Positions、Trade、Search | /portfolio/overview、/portfolio/trades 及 export、撤销、/portfolio/positions/{code}/discipline、/portfolio/fee-preview、/stocks/search、/settings |
| /portfolio 模拟仓 | Paper、Performance、Pager | /paper/overview、/paper/trades、POST /paper/reset（确认后刷新概览及交割） |
| /portfolio 历史回测 | Backtest、Performance、Replay、Pager | /settings、GET 和 POST /backtests、/backtests/{runId}、/backtests/{runId}/trades 及 export |
| /settings | Settings | /settings、reset-thresholds、test-datasource、test-llm、test-dingtalk、check-nas-path、/system/jobs、/system/backups/trigger |

首页温度为空时保持中性，漏斗为空时允许触发选股。未配置机器人时三份简报按后端冷启动关闭值展示，清空地址时同一次 PUT 关闭三份简报。密钥仅在提交时按需发送，留空保留，浏览器持久化仅含主题。推送消息用文本展示 Markdown 源文，避免执行外部 HTML。重发、测试发送和可能触发推送的手动巡检需确认。

## 检查证据与边界

- 2026-12-16 本地 npm ci、vue-tsc、Vitest 76 项（保留原有 57 项）、Vite 6 构建通过。覆盖枚举、颜色、K 线和预测通道、T+1、整手与零股、止损确认、费率预览、板块、地址、冷启动渲染、简报联动、分页导出参数和配置错误脱敏。
- npm audit 高危及严重均为 0。固定 ECharts 5 有一项中危 GHSA-fgmj-fm8m-jvvx，采用画布与 richText 提示框，未升级至契约外的 ECharts 6。
- 构建后运行 `node tests/preview.mjs` 启动仅监听 127.0.0.1:46173 的独立测试服务。用 Orca 打开该地址的专用标签，执行 `node tests/viewport.mjs <browserPageId>`。它切换主题和视口，逐页检查文档宽度、控制台、图表画布及记账弹窗。夹具数据仅由测试服务提供，未导入应用。检查后关闭测试标签和服务。
- 运行 `RED_FIXTURE=1 node tests/preview.mjs` 可复核红灯与 MARKET_RED 同时返回候选的场景。1440×900 和 375×812 下检查默认折叠、展开候选及警报筛选。无时区警报按上海本地时间解释。选股页按可见行计数，跨页另列后端总数，分页和导出保留后端筛选语义。
- 这些是契约夹具检查。未验证真实后端、交易日历、全量跨页排序、真实 Excel 流、推理效果、推送、主机同步、备份恢复和首屏性能指标。未发送真实钉钉消息。真实全栈 E2E 由 Phase 2 守门员联合执行。
- Phase 2 检查使用同一独立测试服务，执行 `node tests/viewport.mjs <browserPageId> --phase2`。模拟仓、历史回测、配置、单股详情在两个尺寸及浅深主题共 16 组，控制台无输出，文档宽度均等于视口宽度。截图输出到本地 coverage/evidence，另有 4 张手机图表居中截图。截图不随 Git 提交。长按手势尚未在实体手机验证。
- 新测试覆盖三收益线、联动双图、日期边界、历史切换与轮询取消、四类导出参数和字节、文件名、错误响应、重置确认、枚举及三种 NAS 状态。备份及目录校验只使用测试桩，未访问真实目录、执行真实备份或发送通知。

## 模拟与复盘

- performance.ts 构造收益率三线或净值、回撤双坐标系，共用日期指针。chartEvents.ts 处理尺寸、400 毫秒长按与释放。空指标显示破折号。持仓展示买入日与 T+1，今日冻结按上海日期提示，实际撮合由后端处理。
- 快速模式默认近一年，含 Kronos AI 默认近三个月，95 个自然日按首尾均计入校验。初始资金为 100000 元，板块和纪律沿用配置。仅轮询当前任务，每次请求完成后等待 1.8 秒，终态停止，切换及卸载取消请求。交易与交割每页 50 或 200 条。
- api.ts 优先使用响应头 UTF-8 文件名，其次普通文件名，缺失时使用模块和上海日期。下载前校验 ZIP 文件头，保留原始 Blob，未解析工作簿内容。四个入口均按已应用的后端条件全量导出，不带分页。精选池是否展开观察股仅影响本页展示。signalType 为开放字符串，未知类型使用中文分类兜底。
