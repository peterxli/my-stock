# my_stock 后端 · DO-2026-0005 Phase 1

开发分支为 `feat/do-2026-0005-p1-backend`，工作树为 `/Users/lixingyu/orca/workspaces/my_stock/do-2026-0005-p1-backend/my_stock`。最初的基线为 `728b5d70c97b3518d0dce7d247a8374946eb651a`，经总控裁定快进至 `8aad4cb6ef7a1312b7e1aa1637e4e80cdb843936`。本地提交可通过 `git log -1 --format=%H -- backend` 在仓根核验。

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
- 后续模拟仓需补实时撮合、盘后校准和收益曲线。双模式回测保留参数校验与任务记录，返回 FAILED 并说明引擎待开放。四类导出提供基础 xlsx 流，待完善中文列与全量复核。备份触发明确返回未执行，待完成滚动及 NAS 备份和恢复演练。盘中突发新闻的模型解读、launchd 安装和长期压力测试未纳入本次验证。

最终回归通过 25/25，Starlette TestClient 提示 httpx 兼容层弃用警告 1 条。Ruff 检查、格式检查、锁文件检查均通过。临时目录执行 Alembic 后 current 为 0001 (head)。使用 `uv run python -m app.main` 同一入口启动 Uvicorn，绑定 127.0.0.1:18695，调度器开启，访问健康、首页、设置与系统任务均为 200。运行 26 秒时 `ps -o pid,rss,etime -p 5651` 显示 RSS 92512 KiB，健康接口 90.34 MiB。此为无真实行情负载的常驻采样，临时服务已关闭。
