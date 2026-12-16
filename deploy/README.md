# my_stock 本机原生部署与运维手册（Mac mini + launchd）

本文档面向 **DO-2026-0005（个人 A 股智能盯盘与波段决策平台 `my_stock`）** 的 Mac mini 原生常驻部署、日常运维、首次配置、备份恢复与版本回滚。

---

## 1. 访问入口与内网安全边界

- **本机访问**：`http://127.0.0.1:8686`
- **局域网 / WireGuard 内网直连**：`http://<Mac-mini 局域网 IP>:8686`（获取当前局域网 IP：`ipconfig getifaddr en0 || ipconfig getifaddr en1`）
- **安全红线**：
  - 服务监听 `0.0.0.0:8686`，**仅限本机、家庭局域网与 WireGuard 内网访问，严禁在路由器做公网端口映射或内网穿透暴露至公网**。
  - 本机 Fernet 加密主密钥固定存于仓外 `~/.config/my_stock/master.key`（权限 `0600`），**严禁提交入库或泄露**；建议将此密钥离线备份至加密密码管理器，否则更换主机后历史加密凭据需在 Web 端重新录入。

---

## 2. 首次构建与安装常驻守护进程

```bash
cd /Users/lixingyu/hualai/code/personal/my_stock

# 1. 同步后端 Python 3.12 依赖（uv 锁文件）
cd backend && /opt/homebrew/bin/uv sync --frozen && cd ..

# 2. 构建前端生产静态包（由 FastAPI 同端口静态托管）
cd frontend && npm ci && npm run build && cd ..

# 3. 安装并启动 macOS launchd 常驻服务（开机自启 + 异常自动拉起）
./deploy/install_launchd.sh install

# 4. 执行健康检查
./deploy/healthcheck.sh
```

---

## 3. 首次使用：系统配置中心与盘后同步

打开浏览器进入 `http://127.0.0.1:8686/settings`（「系统配置中心」），按需完成以下配置并点击对应连通性测试按钮：

1. **同花顺数据接口 Key**：填入同花顺 API Key（保存后以 Fernet 密文入库，页面仅回显前 4 后 4 掩码），点击「测试数据源连通性」验证同花顺主源与东财备源状态。
2. **自建文字大模型（可选）**：填写 OpenAI 兼容 `Base URL`、模型名称与 API Key，点击「测试大模型连通性」；未配置或超时时系统自动降级为规则大白话模板，不影响核心盯盘与选股。
3. **钉钉机器人推送**：填写 HTTPS Webhook 地址、加签 Secret 及内网基础 URL（例如 `http://<Mac-mini 局域网 IP>:8686`，供手机 WireGuard 一键跳转复盘），点击「发送测试消息」。
4. **家用 NAS 备份目录**：确认 SMB/NFS 卷已在 macOS `/Volumes/...` 挂载且当前用户可写后，填入挂载路径并点击「测试目录可写性」。
5. **首次盘后同步与 Kronos 权重缓存**：
   - 在首页或「每日选股」页触发一次盘后同步与选股，完成交易日历、基础股票维表与历史日线入库；
   - Kronos 推理严格在独立子进程 `backend/app/workers/kronos_runner.py` 中运行（主 Web 进程永不加载 `torch`，确保常驻内存 `≤ 300 MB`）；Apple M4 原生启用 `mps` 加速。首次执行 Kronos 推理时会自动从 HuggingFace 拉取并缓存权重至本机 `~/.cache/huggingface/`（建议首次执行时保持网络畅通，缓存完成后即可高速复用）。

---

## 4. 每日备份与 SQLite 还原演练

### 4.1 自动与手动热备
- **自动热备**：守护进程每日 `17:00` 自动执行 SQLite 在线热备（`sqlite3.backup` + 原子替换 + `PRAGMA integrity_check`）至 `data/backups/YYYYMMDD/app_YYYYMMDD_HHMMSS.sqlite`（默认按保留天数滚动清理），若已配置 NAS 目录则同步冷备一份。
- **手动触发一次备份**：
  ```bash
  curl -sS -X POST http://127.0.0.1:8686/api/v1/system/backups/trigger | python3 -m json.tool
  ```

### 4.2 备份校验与临时还原演练（不影响线上服务）
```bash
BACKUP_FILE="$(ls -t /Users/lixingyu/hualai/code/personal/my_stock/data/backups/*/*.sqlite | head -n 1)"
DRILL_DIR="$(mktemp -d /tmp/mystock-restore-drill-XXXXXX)"

# 1. 校验备份完整性（必须输出 ok）
sqlite3 "${BACKUP_FILE}" "PRAGMA integrity_check;"

# 2. 复制到临时目录并校验表结构与核心表可读
cp "${BACKUP_FILE}" "${DRILL_DIR}/app.sqlite"
sqlite3 "${DRILL_DIR}/app.sqlite" "PRAGMA integrity_check;"
sqlite3 "${DRILL_DIR}/app.sqlite" "SELECT count(*) AS table_count FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
sqlite3 "${DRILL_DIR}/app.sqlite" "SELECT id, total_capital, backup_retention_days FROM system_settings;"
sqlite3 "${DRILL_DIR}/app.sqlite" "SELECT id, initial_capital, cash_balance FROM paper_account;"

# 3. 演练后清理临时目录
rm -rf "${DRILL_DIR}"
```

### 4.3 灾难恢复（正式覆盖还原）
```bash
cd /Users/lixingyu/hualai/code/personal/my_stock

# 1. 停止服务，避免 WAL 并发写入
./deploy/install_launchd.sh stop

# 2. 留存故障现场副本
TS="$(date +%Y%m%d_%H%M%S)"
mv data/app.sqlite "data/app.sqlite.broken.${TS}" 2>/dev/null || true
rm -f data/app.sqlite-wal data/app.sqlite-shm

# 3. 校验并恢复目标备份文件
sqlite3 "<目标备份.sqlite>" "PRAGMA integrity_check;"
cp "<目标备份.sqlite>" data/app.sqlite

# 4. 重新拉起服务并验收
./deploy/install_launchd.sh restart
```

---

## 5. `launchd` 启停与日常排障

| 操作 | 命令 |
| :--- | :--- |
| 安装并启动（首次或更新 plist 模板后） | `./deploy/install_launchd.sh install` |
| 重启服务 | `./deploy/install_launchd.sh restart` |
| 停止服务 | `./deploy/install_launchd.sh stop` |
| 查看运行状态、端口与健康指标 | `./deploy/install_launchd.sh status` |
| 卸载自启服务 | `./deploy/install_launchd.sh uninstall` |
| 单独执行健康检查 | `./deploy/healthcheck.sh` |
| 实时查看日志 | `tail -f data/logs/launchd.stdout.log data/logs/launchd.stderr.log` |

**常见排障提示**：
- 若端口 `8686` 被占用：运行 `lsof -nP -iTCP:8686 -sTCP:LISTEN` 核对进程 PID，切勿误杀其他端口服务。
- 若健康检查显示 `residentMemoryMb > 300`：执行 `./deploy/install_launchd.sh restart` 释放内存并核查 `data/logs/launchd.stderr.log`。
- 若健康检查显示 `kronosDevice=cpu`：服务刚启动的前数秒内后台正在异步探测 MPS，等待约 5~10 秒后重试 `./deploy/healthcheck.sh`。

---

## 6. 版本回滚步骤

如需回滚至上一稳定版本标签（例如 `v1.0.0-do-2026-0005`）：

```bash
cd /Users/lixingyu/hualai/code/personal/my_stock

# 1. 停止常驻服务
./deploy/install_launchd.sh stop

# 2. 切换或重置发布分支至目标稳定 Tag（按需保留当前分支备份）
git tag -l
git checkout -B rollback-stable <目标稳定Tag>

# 3. 重建锁定的后端虚拟环境与前端静态产物
cd backend && /opt/homebrew/bin/uv sync --frozen && cd ..
cd frontend && npm ci && npm run build && cd ..

# 4. 如涉及数据结构回退，按第 4.3 节恢复对应时间点的 SQLite 备份

# 5. 重新安装并启动服务，确认健康检查全绿
./deploy/install_launchd.sh install
./deploy/healthcheck.sh
```
