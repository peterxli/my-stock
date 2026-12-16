# my_stock 后端 · DO-2026-0005 Phase 2

分支 `feat/do-2026-0005-p2-backend` 从 `867ca8ad3756f65d7a4ff144786d2430e462738a` 继续，契约 v1.0.2。

## 启动与联调

从该仓的 backend 目录运行。保留相邻 docs/architecture 目录，服务从中读取锁定的表结构和 OpenAPI 路由、参数、枚举与状态码。

```sh
/opt/homebrew/bin/uv sync --locked
/opt/homebrew/bin/uv run alembic upgrade head
/opt/homebrew/bin/uv run python -m app.main
```

默认监听 0.0.0.0:8686。隔离联调可在运行以上命令前设置以下环境变量，临时目录由联调人员在验收后清理。

```sh
export MY_STOCK_HOST=127.0.0.1 MY_STOCK_PORT=18686
export MY_STOCK_DATA_DIR="$(mktemp -d)"
export MY_STOCK_MASTER_KEY_PATH="$MY_STOCK_DATA_DIR/master.key"
export MY_STOCK_SCHEDULER=0
```

- 健康检查和首页分别是 `/api/v1/health`、`/api/v1/dashboard`。冷启动 temperature 为 null，candidateEmptyReason 为 NOT_RUN_YET，最近批次 data 为 null。正式联调需要先同步标的目录与交易日历。测试数据准备见 tests/test_core.py 的 storage、load_bars 和 test_eod_public_inputs_and_rr，服务本身没有测试数据入口。外部进程写 DuckDB 前应停止同一目录的服务。
- 无 Webhook 时三项简报默认关闭。以事务更新后的配置为准。重置仅影响温度和排雷阈值。默认主密钥保存在仓外 ~/.config/my_stock/master.key，恢复备份需保留此文件。
- 默认读取仓根 data，自动初始化 SQLite 和 DuckDB。内网 SPA 由 frontend/dist/index.html 开启，API 前缀不回退。前端构建与浏览器联调由前端和 QA 工位完成。
- `MY_STOCK_VENDOR_ROOT` 指向包含两个供应商目录的根目录。缺省按当前仓根、Git 主工作树查找。模型在独立 Python 子进程中从本机 Hugging Face 缓存离线加载，small/base 使用 Kronos-Tokenizer-base，mini 使用 Kronos-Tokenizer-2k。环境变量 `MY_STOCK_KRONOS_PATHS` 为 6–20，默认 10。单次只处理一只股票的多条路径，父进程监测 RSS 和超时。
- 未规定低吸区间算法时默认采用当日收盘价的 98% 至 100%，自选可覆盖区间和止损。预测目标取最高中位收盘价。缺行情温度时关闭买点。未取得现价与日 K 时持仓按成本暂估，latestPrice 为 null。交易日优先查询本地日历，缺行时按中国节假日和工作日交集回退。推理日期仅取已同步的开市日。

## 自测与边界

- macOS arm64，Python 3.12.13。运行 `uv run pytest`、`uv run ruff check`、`uv lock --check`。测试使用隔离 SQLite WAL、DuckDB、合成 Parquet、交易日历、行情和 HTTP 响应样例。逐一请求 40 路径的 45 个操作，按 OpenAPI 校验 JSON 响应及 Excel 流。测试覆盖 AC-01 至 AC-12、冷启动、Fernet、主进程模块隔离、定时补跑、重试、SPA 回退和子进程 IPC。
- 实测东财公开单票查询成功。未使用真实 API 密钥、钉钉群、自建模型或 NAS。未验证同花顺真实鉴权、全量同步耗时、盘中时效及真实触达。上游财报及近 90 天公告按需查询，公告风险根据标题关键词判断，缺失信息会影响通过数量。盘中温度沿用最近快照的市场宽度与成交额，更新两指数和跌停家数，缺少实时指数时暂停低吸。
- MPS 可用性由子进程探测。真实供应商离线无权重时返回 UNAVAILABLE。替代模型经独立子进程返回 P20/P50/P80 13.8、16.5、19.2，强制 MPS 失败回退 CPU 样例峰值 254427136 字节。以上只验证协议和降级，未验证真实权重 MPS 推理、1.5 GB 上限或全市场容量。

## Phase 2 联调和复验

下列路径相对于 `/api/v1`。运行 `uv run pytest tests/test_phase2.py --durations=5` 可复验。隔离目录需要调度时设 `MY_STOCK_SCHEDULER=1`。

- `GET /paper/overview` 返回持仓、现金、总资产、收益、平仓统计和三条曲线。持仓按最新价计入资产。单票上限按固定十万元本金计算，买入还受总仓位、现金和费用约束。卖出跌停线按报价和涨跌幅还原昨收计算。`GET /paper/trades` 交割单按日期倒序，totalFee 为当边费用，realizedNetPnl 已扣双边费用。
- 每只候选按交易日记录最近成功报价和漏检状态，午休不计时，容许轮询间隔外 15 秒调度抖动。15:15 校准并记录净值，日线延迟时当天行情同步后再次幂等校准。缺基准时 hs300ReturnPct 为 null。`POST /paper/reset` 需 `{"confirmed":true}`。三条曲线共用日期行且模拟值不可为空，重置将历史模拟资产和收益归为 100000.00、0.00，保留实盘与基准。
- 向 `POST /backtests` 提交 `{"mode":"FAST_DISCIPLINE","startDate":"2025-12-16","endDate":"2026-12-15"}`，202 返回 data.id。与选股互斥，冲突返回 409 TASK_CONFLICT。轮询 `GET /backtests/{runId}`，progressPct 为整数进度，estimatedRemainSec 首次估算前为空。列表 `GET /backtests` 和明细 `GET /backtests/{runId}/trades` 使用 page、pageSize，明细可传 pnlFilter=ALL、PROFIT 或 LOSS。明细 totalFee 为双边费用。
- FAST 按当日收盘的 98% 至 100% 取低吸中值，目标价按最小盈亏比推算。下一交易日低点触及才成交。日 K 无法辨认高低点先后，退出按开、低、高、收的顺序处理。跌停顺延后若开盘仍封板但日内开板，按跌停价加一分钱估算。期末不强制清仓。年化按首尾交易日含当日的自然天数复利折算至 365 天，胜率分母为闭合笔数，盈亏比按平均盈利除以平均亏损绝对值，回撤为正幅度。无闭合交易时五个统计值为空。曲线 strategyNav、hs300Nav 以 1 为基准，drawdownPct 单位为百分点。
- FULL_KRONOS_AI 的起止日期差最多 95 天。预测日期标签仅使用开市日历，历史行情和除权事件截至信号日。按标的、日期、模型档位、预测天数查缓存。缺少历史股票状态、风险快照、板块成分或行情时跳过相应信号。现有快照表只保留最新版本，若 updated_at 晚于历史日期，不能据此还原当日状态。整个区间缺日 K 或调用模型失败时任务为 FAILED。
- `GET /stocks/{code}/detail` 的 newsList 含 sentiment 和 plainInterpretation。持仓消息在独立线程读取公开端点，按标的和消息编号去重。未配置、超时或返回无效时使用关键词规则。
- 对 `/screener/candidates`、`/alerts`、`/portfolio/trades`、`/backtests/{runId}/trades` 追加 `/export`，筛选条件随 GET 请求提交。导出不分页，从 Content-Disposition 的 filename* 解码中文名。
- `POST /system/backups/trigger` 与 17:00 备份串行执行。`GET /system/jobs?days=7` 可查 job_manual_backup 与 job_daily_backup。localOk 与 nasStatus 分别表示本地和网络结果。恢复演练将通过完整性检查的文件复制到新的空数据目录并命名为 app.sqlite。恢复加密配置还需原主密钥，行情库需独立同步。
- 一年合成单股样本见 tests/test_phase2.py 的 history 和 test_year，261 个交易日、21 笔平仓，首笔双边税费 30.41、净盈亏 529.59，累计及年化 11.20%，胜率 100.0%，无亏损故盈亏比为空，最大回撤 0.00%。这些数值仅用于回归断言。公告、推送和 AI 预测使用替代响应，NAS 使用临时目录，未验证真实服务、物理挂载或全市场耗时。
