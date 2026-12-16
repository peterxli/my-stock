#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${1:-${BASE_URL:-http://127.0.0.1:8686}}"
BASE_URL="${BASE_URL%/}"
MAX_RSS_MB="${MAX_RSS_MB:-300}"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

SPA_BODY="${TMP_DIR}/spa.html"
HEALTH_BODY="${TMP_DIR}/health.json"

# 1. 核验首页 SPA 静态托管
SPA_CODE="$(curl -sS --max-time 10 -o "${SPA_BODY}" -w '%{http_code}' "${BASE_URL}/")"
if [[ "${SPA_CODE}" != "200" ]]; then
  echo "FAIL: GET ${BASE_URL}/ 返回 HTTP ${SPA_CODE}（期望 200）" >&2
  exit 1
fi
if ! grep -qiE '<!doctype html>|<html|<div id="app"' "${SPA_BODY}"; then
  echo "FAIL: GET ${BASE_URL}/ 响应未包含前端 SPA HTML" >&2
  exit 1
fi

# 2. 核验 /api/v1/health 合约与关键 SLI 指标
HEALTH_CODE="$(curl -sS --max-time 10 -o "${HEALTH_BODY}" -w '%{http_code}' "${BASE_URL}/api/v1/health")"
if [[ "${HEALTH_CODE}" != "200" ]]; then
  echo "FAIL: GET ${BASE_URL}/api/v1/health 返回 HTTP ${HEALTH_CODE}（期望 200）" >&2
  exit 1
fi

python3 - "${HEALTH_BODY}" "${MAX_RSS_MB}" "${BASE_URL}" <<'PY'
import json
import sys
from pathlib import Path

health_path = Path(sys.argv[1])
max_rss_mb = float(sys.argv[2])
base_url = sys.argv[3]

try:
    payload = json.loads(health_path.read_text(encoding="utf-8"))
except Exception as exc:
    print(f"FAIL: /api/v1/health JSON 解析失败: {exc}", file=sys.stderr)
    sys.exit(1)

code = payload.get("code")
data = payload.get("data") or {}
status = data.get("status")
sqlite_status = data.get("sqliteStatus")
duckdb_status = data.get("duckdbStatus")
rss_mb = data.get("residentMemoryMb")
kronos_device = data.get("kronosDevice")
launchd_auto_start = data.get("launchdAutoStart")
quote_source_state = data.get("quoteSourceState")
llm_status = data.get("llmStatus")
version = data.get("version")
latest_sync = data.get("latestDailySyncAt")

errors = []
if code != "OK":
    errors.append(f"code={code!r} (expected 'OK')")
if status != "UP":
    errors.append(f"data.status={status!r} (expected 'UP')")
if sqlite_status != "UP":
    errors.append(f"data.sqliteStatus={sqlite_status!r} (expected 'UP')")
if duckdb_status != "UP":
    errors.append(f"data.duckdbStatus={duckdb_status!r} (expected 'UP')")
if not isinstance(rss_mb, (int, float)) or rss_mb > max_rss_mb:
    errors.append(f"data.residentMemoryMb={rss_mb!r} (expected <= {max_rss_mb})")

print(
    "HEALTHCHECK "
    + ("PASS" if not errors else "FAIL")
    + f" | url={base_url}"
    + f" | version={version}"
    + f" | status={status}"
    + f" | sqliteStatus={sqlite_status}"
    + f" | duckdbStatus={duckdb_status}"
    + f" | residentMemoryMb={rss_mb}"
    + f" | kronosDevice={kronos_device}"
    + f" | launchdAutoStart={launchd_auto_start}"
    + f" | quoteSourceState={quote_source_state}"
    + f" | llmStatus={llm_status}"
    + f" | latestDailySyncAt={latest_sync}"
)

if errors:
    for err in errors:
        print(f"FAIL: {err}", file=sys.stderr)
    sys.exit(1)
PY
