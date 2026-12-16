# 观澜 · A 股工作台

Phase 1 前端，分支基线 `728b5d70c97b3518d0dce7d247a8374946eb651a`。按协调者指定的 `8aad4cb6ef7a1312b7e1aa1637e4e80cdb843936:docs/architecture/openapi.yaml` v1.0.1 生成客户端，未合并主分支。生成器和契约测试通过 git show 读取该对象，浅克隆需保留这个提交。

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
| /stock/:code | Stock、chart.ts、Summary、Checks | /stocks/{code}/detail，bars 为 60 或 120 |
| /alerts | Alerts、Sentinel、Filter、Pager | /sentinel/status、/sentinel/control、/alerts 及 export、/{alertId}/resend、/mutes/{code} |
| /portfolio 和 /portfolio/:code | Portfolio、Positions、Trade、Search | /portfolio/overview、/portfolio/trades 及 export、撤销、/portfolio/positions/{code}/discipline、/portfolio/fee-preview、/stocks/search、/settings、/paper/overview、/backtests |
| /settings | Settings | /settings、reset-thresholds、test-datasource、test-llm、test-dingtalk、check-nas-path、/system/jobs、/system/backups/trigger |

首页温度为空时保持中性，漏斗为空时允许触发选股。未配置机器人时三份简报按后端冷启动关闭值展示，清空地址时同一次 PUT 关闭三份简报。密钥仅在提交时按需发送，留空保留，浏览器持久化仅含主题。推送消息用文本展示 Markdown 源文，避免执行外部 HTML。重发、测试发送和可能触发推送的手动巡检需确认。

## 检查证据与边界

- 2026-12-16 本地 npm ci、vue-tsc、Vitest 46 项、Vite 6 构建通过。覆盖枚举、颜色、K 线和预测通道、T+1、整手与零股、止损确认、费率预览、板块、地址、冷启动渲染、简报联动、分页导出参数和配置错误脱敏。
- npm audit 高危及严重均为 0。固定 ECharts 5 有一项中危 GHSA-fgmj-fm8m-jvvx，采用画布与 richText 提示框，未升级至契约外的 ECharts 6。Gitleaks 扫描源码、测试及构建目录无命中。
- 运行 node tests/preview.mjs 启动仅监听 127.0.0.1:46173 的独立测试服务。用 Orca 打开该地址的专用标签，执行 `node tests/viewport.mjs <browserPageId>`。它切换主题和视口，逐页检查文档宽度、控制台、图表画布及记账弹窗。夹具数据仅由测试服务提供，未导入应用。检查后关闭测试标签和服务。
- 1440×900 和 375×812，浅深各测 7 条路由，28 张截图在当前工作树 frontend/coverage/evidence，结果在 frontend/coverage/viewport.log。文件由仓库既有规则忽略，可用上述命令重建。
- 这些是契约夹具检查。未验证真实后端、交易日历、全量跨页排序、真实 Excel 流、推理效果、推送、主机同步、备份恢复和首屏性能指标。未发送真实钉钉消息。真实全栈 E2E 由 Phase 1 守门员执行。
- 模拟仓为只读概览，回测提供快速纪律模式的日期提交和任务列表。三曲线、模拟重置、双模式详细参数、回测进度与逐笔复盘留给 Phase 2。signalType 是开放字符串，已映射 schema 中的信号，对新增运维或简报类型采用中文分类兜底。
