#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
TEMPLATE_PATH="${SCRIPT_DIR}/com.mystock.server.plist.template"
HEALTHCHECK_SCRIPT="${SCRIPT_DIR}/healthcheck.sh"

LABEL="com.mystock.server"
COMPAT_LABEL="com.my_stock.server.compat"
UID_NUM="$(id -u)"
DOMAIN_TARGET="gui/${UID_NUM}"
SERVICE_TARGET="${DOMAIN_TARGET}/${LABEL}"

LAUNCH_AGENTS_DIR="${HOME}/Library/LaunchAgents"
PLIST_PATH="${LAUNCH_AGENTS_DIR}/${LABEL}.plist"
COMPAT_PLIST_PATH="${LAUNCH_AGENTS_DIR}/${COMPAT_LABEL}.plist"

UVICORN_BIN="${REPO_ROOT}/backend/.venv/bin/uvicorn"
PYTHON_BIN="${REPO_ROOT}/backend/.venv/bin/python"
FRONTEND_INDEX="${REPO_ROOT}/frontend/dist/index.html"
LOG_DIR="${REPO_ROOT}/data/logs"
BASE_URL="${BASE_URL:-http://127.0.0.1:8686}"

usage() {
  cat <<'EOF'
Usage: ./deploy/install_launchd.sh <install|restart|stop|status|uninstall>

Subcommands:
  install    校验构建产物、渲染 plist 到 ~/Library/LaunchAgents、加载 launchd 并等待健康检查通过
  restart    重启已安装的 com.mystock.server 服务并等待健康检查通过
  stop       停止并卸载当前运行的 com.mystock.server 任务（保留 plist 文件）
  status     查看 launchd 任务状态、8686 端口监听与健康检查结果
  uninstall  停止服务并删除 ~/Library/LaunchAgents 下对应 plist 文件
EOF
}

escape_sed() {
  printf '%s' "$1" | sed -e 's/[\/&]/\\&/g'
}

ensure_prerequisites() {
  if [[ ! -f "${TEMPLATE_PATH}" ]]; then
    echo "ERROR: plist 模板不存在: ${TEMPLATE_PATH}" >&2
    exit 1
  fi
  if [[ ! -x "${UVICORN_BIN}" ]]; then
    echo "ERROR: 未找到后端 uvicorn: ${UVICORN_BIN}" >&2
    echo "请先执行: cd ${REPO_ROOT}/backend && /opt/homebrew/bin/uv sync --frozen" >&2
    exit 1
  fi
  if [[ ! -f "${FRONTEND_INDEX}" ]]; then
    echo "ERROR: 未找到前端构建产物: ${FRONTEND_INDEX}" >&2
    echo "请先执行: cd ${REPO_ROOT}/frontend && npm ci && npm run build" >&2
    exit 1
  fi
}

ensure_master_key() {
  mkdir -p "${HOME}/.config/my_stock"
  chmod 700 "${HOME}/.config/my_stock"
  (
    cd "${REPO_ROOT}/backend"
    MY_STOCK_MASTER_KEY_PATH="${HOME}/.config/my_stock/master.key" \
      "${PYTHON_BIN}" -c "from app.config import cipher; cipher()"
  )
  chmod 600 "${HOME}/.config/my_stock/master.key"
}

render_plists() {
  mkdir -p "${LOG_DIR}" "${LAUNCH_AGENTS_DIR}"

  local escaped_repo escaped_home
  escaped_repo="$(escape_sed "${REPO_ROOT}")"
  escaped_home="$(escape_sed "${HOME}")"

  sed \
    -e "s/{{REPO_ROOT}}/${escaped_repo}/g" \
    -e "s/{{HOME}}/${escaped_home}/g" \
    "${TEMPLATE_PATH}" > "${PLIST_PATH}"
  chmod 644 "${PLIST_PATH}"
  plutil -lint "${PLIST_PATH}" >/dev/null

  # 兼容冻结后端 main.py 对 ~/Library/LaunchAgents/*my_stock*.plist 的只读探针；
  # 该标记文件永久 Disabled=true / RunAtLoad=false，不会被 launchd 执行。
  cat > "${COMPAT_PLIST_PATH}" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${COMPAT_LABEL}</string>
  <key>Disabled</key>
  <true/>
  <key>RunAtLoad</key>
  <false/>
  <key>KeepAlive</key>
  <false/>
</dict>
</plist>
EOF
  chmod 644 "${COMPAT_PLIST_PATH}"
  plutil -lint "${COMPAT_PLIST_PATH}" >/dev/null
}

wait_for_health() {
  local max_wait="${1:-30}"
  local elapsed=0
  echo "等待服务健康就绪 (${BASE_URL})..."
  while (( elapsed < max_wait )); do
    if "${HEALTHCHECK_SCRIPT}" "${BASE_URL}" >/dev/null 2>&1; then
      echo "服务已健康就绪："
      "${HEALTHCHECK_SCRIPT}" "${BASE_URL}"
      return 0
    fi
    sleep 1
    elapsed=$((elapsed + 1))
  done

  echo "ERROR: 服务在 ${max_wait}s 内未通过健康检查，最近日志如下：" >&2
  tail -n 30 "${LOG_DIR}/launchd.stderr.log" 2>/dev/null || true
  "${HEALTHCHECK_SCRIPT}" "${BASE_URL}" || true
  exit 1
}

cmd_install() {
  ensure_prerequisites
  ensure_master_key
  render_plists

  launchctl bootout "${SERVICE_TARGET}" >/dev/null 2>&1 || true
  sleep 1
  launchctl bootstrap "${DOMAIN_TARGET}" "${PLIST_PATH}"
  echo "已安装并加载 LaunchAgent: ${SERVICE_TARGET}"
  echo "Plist 路径: ${PLIST_PATH}"
  wait_for_health 30
}

cmd_restart() {
  if [[ ! -f "${PLIST_PATH}" ]]; then
    echo "未检测到已安装 plist，转执行 install..."
    cmd_install
    return 0
  fi
  if launchctl print "${SERVICE_TARGET}" >/dev/null 2>&1; then
    launchctl kickstart -k "${SERVICE_TARGET}"
  else
    launchctl bootstrap "${DOMAIN_TARGET}" "${PLIST_PATH}"
  fi
  echo "已触发重启: ${SERVICE_TARGET}"
  wait_for_health 30
}

cmd_stop() {
  if launchctl bootout "${SERVICE_TARGET}" >/dev/null 2>&1; then
    echo "已停止服务: ${SERVICE_TARGET}"
  else
    echo "服务当前未加载: ${SERVICE_TARGET}"
  fi
}

cmd_status() {
  echo "=== launchctl 状态 (${SERVICE_TARGET}) ==="
  if launchctl print "${SERVICE_TARGET}" >/dev/null 2>&1; then
    launchctl print "${SERVICE_TARGET}" | awk '/state =|pid =|last exit code =|path =|working directory =/'
  else
    echo "状态: 未加载"
  fi

  echo "=== 8686 端口监听 ==="
  lsof -nP -iTCP:8686 -sTCP:LISTEN || echo "未检测到 8686 监听进程"

  echo "=== 健康检查 ==="
  "${HEALTHCHECK_SCRIPT}" "${BASE_URL}"
}

cmd_uninstall() {
  launchctl bootout "${SERVICE_TARGET}" >/dev/null 2>&1 || true
  rm -f "${PLIST_PATH}" "${COMPAT_PLIST_PATH}"
  echo "已停止并移除 LaunchAgent: ${PLIST_PATH}"
}

ACTION="${1:-}"
case "${ACTION}" in
  install)
    cmd_install
    ;;
  restart)
    cmd_restart
    ;;
  stop)
    cmd_stop
    ;;
  status)
    cmd_status
    ;;
  uninstall)
    cmd_uninstall
    ;;
  *)
    usage >&2
    exit 1
    ;;
esac
