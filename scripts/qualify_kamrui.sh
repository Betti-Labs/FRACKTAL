#!/usr/bin/env bash
# Fracktal physical qualification runner for KAMRUI (independent Linux machine).
# Run this ON KAMRUI in the repository root (do not run it on CyberGeek):
#   bash scripts/qualify_kamrui.sh [--package <linux-tar-or-dir>] [--checksums dist/SHA256SUMS.txt]
# It inspects real hardware/OS, installs the Linux package independently into an
# isolated prefix, verifies checksums, tests MCP server, desktop UI, agent config,
# persistent memory, background maintenance and restart recovery, and measures
# startup time, RAM, CPU and storage. Results: docs/beta/physical_kamrui_result.json.
# Reboot recovery is checked across a full stop/start here; also reboot KAMRUI once
# manually and run the printed fresh-session recovery command (documented in the report).
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PACKAGE=""
CHECKSUMS="$REPO_DIR/dist/SHA256SUMS.txt"
OUT_FILE="$REPO_DIR/docs/beta/physical_kamrui_result.json"
WORK_DIR="${KAMRUI_WORK_DIR:-$HOME/.local/share/fracktal-kamrui-qualification}"
PORT="${KAMRUI_PORT:-8792}"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --package) PACKAGE="${2:-}"; shift 2 ;;
    --checksums) CHECKSUMS="${2:-}"; shift 2 ;;
    --output) OUT_FILE="${2:-}"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done
mkdir -p "$WORK_DIR" "$(dirname "$OUT_FILE")"
if [[ -z "$PACKAGE" ]]; then
  for candidate in "$REPO_DIR"/dist/Fracktal-*-linux-x64.tar.gz "$REPO_DIR"/dist/Fracktal-*-linux*.tar.gz "$REPO_DIR/dist"; do
    [[ -e "$candidate" ]] && PACKAGE="$candidate" && break
  done
fi

PYTHON="${PYTHON:-python3}"
STARTED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
CHECKS_FILE="$WORK_DIR/checks.tsv"; : > "$CHECKS_FILE"
check() {
  local name="$1" ok="$2" detail="${3:-}"
  local clean
  clean="$(printf '%s' "$detail" | tr '\t\n\r' '   ')"
  printf '%s\t%s\t%s\n' "$name" "$ok" "$clean" >> "$CHECKS_FILE"
  if [[ "$ok" == "1" ]]; then echo "[PASS] $name $clean"; else echo "[FAIL] $name $clean"; fi
}

echo "Fracktal physical qualification - KAMRUI (Linux) - a Larity Labs product"
HOSTNAME_VAL="$(hostname 2>/dev/null || echo unknown)"
KERNEL="$(uname -a)"
OS_NAME="$( (. /etc/os-release 2>/dev/null && echo "${PRETTY_NAME:-unknown}") || echo unknown)"
CPU_MODEL="$( (lscpu 2>/dev/null | awk -F: '/Model name/{gsub(/^ +/,"",$2); print $2; exit}') || echo unknown)"
CPU_CORES="$(nproc 2>/dev/null || echo unknown)"
RAM_MB="$(awk '/MemTotal/{printf "%d", $2/1024}' /proc/meminfo 2>/dev/null || echo 0)"
RAM_AVAIL_MB="$(awk '/MemAvailable/{printf "%d", $2/1024}' /proc/meminfo 2>/dev/null || echo 0)"
DISK_AVAIL_GB="$(df -Pk "$WORK_DIR" | awk 'NR==2{printf "%.2f", $4/1048576}')"
DISK_TOTAL_GB="$(df -Pk "$WORK_DIR" | awk 'NR==2{printf "%.2f", $2/1048576}')"
CONNECTIVITY="$( (ip -brief address 2>/dev/null | awk '{print $1":"$3}' | tr '\n' ' ') || echo unknown)"
PY_VERSION="$("$PYTHON" --version 2>&1 || true)"

# ---- Package discovery and checksums --------------------------------------
PKG_DIR=""
PKG_ARCHIVE=""
if [[ -n "$PACKAGE" && -f "$PACKAGE" && "$PACKAGE" == *.tar.gz ]]; then
  PKG_ARCHIVE="$PACKAGE"
  PKG_DIR="$WORK_DIR/package"
  rm -rf "$PKG_DIR"; mkdir -p "$PKG_DIR"
  tar -xzf "$PKG_ARCHIVE" -C "$PKG_DIR" --strip-components=1
  check "package_extracted" 1 "$PKG_ARCHIVE"
elif [[ -n "$PACKAGE" && -d "$PACKAGE" ]]; then
  PKG_DIR="$PACKAGE"
  check "package_directory" 1 "$PKG_DIR"
elif [[ -n "$PACKAGE" && -f "$PACKAGE" ]]; then
  PKG_ARCHIVE="$PACKAGE"
  PKG_DIR="$REPO_DIR"
  check "package_directory" 1 "repo with wheel $PKG_ARCHIVE"
else
  check "package_directory" 0 "No Linux package found. Build with scripts/build_release.py or pass --package."
fi

if [[ -n "$PKG_ARCHIVE" && -f "$CHECKSUMS" ]]; then
  base="$(basename "$PKG_ARCHIVE")"
  expected="$(grep -E "[[:space:]]${base}$|${base}$" "$CHECKSUMS" | head -1 | awk '{print $1}' || true)"
  actual="$(sha256sum "$PKG_ARCHIVE" | awk '{print $1}')"
  if [[ -n "$expected" && "$expected" == "$actual" ]]; then check "checksum_verified" 1 "$actual"; else check "checksum_verified" 0 "expected=${expected:-missing} actual=$actual"; fi
else
  check "checksum_verified" 0 "no tar.gz package or no SHA256SUMS.txt at $CHECKSUMS"
fi

if [[ -z "$PKG_DIR" ]]; then
  echo "Cannot continue without a package." >&2
  exit 2
fi

# ---- Independent install into an isolated prefix ---------------------------
VENV_DIR="$WORK_DIR/venv"
PROJECT_DIR="$WORK_DIR/project"
DB_PATH="$WORK_DIR/kamrui_memory.sqlite"
HOME_DIR="$WORK_DIR/fracktal_home"
rm -rf "$VENV_DIR" "$HOME_DIR"; mkdir -p "$PROJECT_DIR" "$HOME_DIR"
cat > "$PROJECT_DIR/README.md" <<'EOF'
# KAMRUI qualification project

Created for independent Linux physical qualification.
EOF
install_ok=0
install_detail=""
WHEEL="$(ls "$PKG_DIR"/fracktal_mcp-*.whl 2>/dev/null | head -1 || true)"
if [[ -n "$WHEEL" ]]; then
  if "$PYTHON" -m venv "$VENV_DIR" >/dev/null 2>&1 && \
     "$VENV_DIR/bin/python" -m pip install --quiet --upgrade pip >/dev/null 2>&1 && \
     "$VENV_DIR/bin/python" -m pip install --quiet "$WHEEL" brotli zstandard >/dev/null 2>&1; then
    install_ok=1; install_detail="wheel + venv at $VENV_DIR"
  else
    install_detail="wheel install failed"
  fi
elif [[ -x "$PKG_DIR/packaging/install_linux_package.sh" || -f "$PKG_DIR/packaging/install_linux_package.sh" ]]; then
  if PYTHON="$PYTHON" VENV_DIR="$VENV_DIR" FRACKTAL_DB="$DB_PATH" bash "$PKG_DIR/packaging/install_linux_package.sh" "$PROJECT_DIR" freebuff >"$WORK_DIR/install.log" 2>&1; then
    install_ok=1; install_detail="packaging/install_linux_package.sh"
  else
    install_detail="install_linux_package.sh failed: $(tail -2 "$WORK_DIR/install.log" | tr '\n' ' ')"
  fi
fi
check "independent_install" "$install_ok" "$install_detail"
if [[ "$install_ok" != "1" ]]; then
  echo "Install failed; stopping." >&2; exit 1
fi
FRACKTAL="$VENV_DIR/bin/python -m fracktal.cli"
export FRACKTAL_HOME="$HOME_DIR"
run() { FRACKTAL_HOME="$HOME_DIR" "$VENV_DIR/bin/python" -m fracktal.cli "$@"; }

# ---- Version, diagnostics, MCP, agent config -------------------------------
VERSION="$(run version 2>&1 | tail -1 | tr -d '\r')"
check "version" "$([[ "$VERSION" == "0.1.0b3" ]] && echo 1 || echo 0)" "version=$VERSION"
if run doctor --db "$DB_PATH" >"$WORK_DIR/doctor.log" 2>&1; then check "doctor" 1 "ok"; else check "doctor" 0 "$(tail -2 "$WORK_DIR/doctor.log" | tr '\n' ' ')"; fi
if run setup --project-dir "$PROJECT_DIR" --project-id kamrui --agent freebuff --db "$DB_PATH" >"$WORK_DIR/setup.log" 2>&1; then check "setup_agent_config" 1 "project=kamrui agent=freebuff"; else check "setup_agent_config" 0 "$(tail -3 "$WORK_DIR/setup.log" | tr '\n' ' ')"; fi
AGENT_CFG="$PROJECT_DIR/.agents/mcp.json"
if [[ -f "$AGENT_CFG" ]] && grep -q fracktal "$AGENT_CFG"; then check "agent_config_written" 1 "$AGENT_CFG"; else check "agent_config_written" 0 "missing $AGENT_CFG"; fi
if run test-connection --db "$DB_PATH" >"$WORK_DIR/connection.log" 2>&1; then check "mcp_connection_test" 1 "real stdio handshake passed"; else check "mcp_connection_test" 0 "$(tail -3 "$WORK_DIR/connection.log" | tr '\n' ' ')"; fi
if run diagnostics --db "$DB_PATH" >"$WORK_DIR/diagnostics.log" 2>&1; then check "diagnostics" 1 "exit 0"; else check "diagnostics" 0 "$(tail -3 "$WORK_DIR/diagnostics.log" | tr '\n' ' ')"; fi

# ---- Desktop, startup, RAM/CPU, responsiveness -----------------------------
DESKTOP_LOG="$WORK_DIR/desktop.log"
: > "$DESKTOP_LOG"
START_NS="$(date +%s%N)"
FRACKTAL_HOME="$HOME_DIR" nohup "$VENV_DIR/bin/python" -m fracktal.cli desktop --no-browser --port "$PORT" --db "$DB_PATH" >"$DESKTOP_LOG" 2>&1 &
DESKTOP_PID=$!
TOKEN_URL=""
for _ in $(seq 1 150); do
  sleep 0.1
  TOKEN_URL="$(grep -oE "http://127\.0\.0\.1:${PORT}/\?token=[A-Za-z0-9_-]+" "$DESKTOP_LOG" | head -1 || true)"
  [[ -n "$TOKEN_URL" ]] && break
  kill -0 "$DESKTOP_PID" 2>/dev/null || break
done
COOKIE_JAR="$WORK_DIR/cookies.txt"; rm -f "$COOKIE_JAR"
STARTUP_MS=""
UI_OK="0"; LATENCIES=(); MEMORIES_BEFORE=""
if [[ -n "$TOKEN_URL" ]]; then
  curl -sS -c "$COOKIE_JAR" -b "$COOKIE_JAR" -L --max-time 20 "$TOKEN_URL" -o "$WORK_DIR/index.html"
  STARTUP_MS="$(( ($(date +%s%N) - START_NS) / 1000000 ))"
  for i in $(seq 1 8); do
    t0="$(date +%s%N)"
    curl -sS -b "$COOKIE_JAR" --max-time 20 "http://127.0.0.1:${PORT}/api/overview" -o "$WORK_DIR/overview.json"
    t1="$(date +%s%N)"
    LATENCIES+=( "$(( (t1 - t0) / 1000000 ))" )
  done
  MEMORIES_BEFORE="$( "$PYTHON" -c 'import json,sys; print(json.load(open(sys.argv[1])).get("total_memories",0))' "$WORK_DIR/overview.json" 2>/dev/null || echo 0)"
  assets_ok=1
  for asset in core.js views-ops.js views-intel.js app.js style.css; do
    code="$(curl -s -o /dev/null -w '%{http_code}' -b "$COOKIE_JAR" --max-time 20 "http://127.0.0.1:${PORT}/assets/$asset")"
    [[ "$code" == "200" ]] || assets_ok=0
  done
  if grep -q "Intelligence Command Center" "$WORK_DIR/index.html" && ! grep -qE "https?://" "$WORK_DIR/index.html" && [[ "$assets_ok" == "1" ]]; then UI_OK="1"; fi
  RSS_KB="$(ps -o rss= -p "$DESKTOP_PID" 2>/dev/null | tr -d ' ' || echo 0)"
  CPU_SEC="$(ps -o cputimes= -p "$DESKTOP_PID" 2>/dev/null | tr -d ' ' || echo 0)"
else
  RSS_KB=0; CPU_SEC=0
fi
kill "$DESKTOP_PID" 2>/dev/null || true; wait "$DESKTOP_PID" 2>/dev/null || true
MEDIAN_MS="$(printf '%s\n' "${LATENCIES[@]:-0}" | sort -n | awk '{a[NR]=$1} END{print (NR? a[int((NR+1)/2)] : 0)}')"
MAX_MS="$(printf '%s\n' "${LATENCIES[@]:-0}" | sort -n | tail -1)"
check "desktop_ui_serves_offline_assets" "$UI_OK" "startup=${STARTUP_MS:-fail} ms; median API=${MEDIAN_MS} ms; RSS=${RSS_KB:-0} KB"
check "desktop_responsive" "$([[ "${MEDIAN_MS:-99999}" -lt 1500 ]] && echo 1 || echo 0)" "median overview ${MEDIAN_MS} ms, max ${MAX_MS} ms"

# ---- Background maintenance job -------------------------------------------
if run jobs start --project-id kamrui --level 3 --db "$DB_PATH" >"$WORK_DIR/jobs_start.log" 2>&1; then
  check "background_maintenance_start" 1 "$(tail -1 "$WORK_DIR/jobs_start.log" | cut -c1-120)"
else
  check "background_maintenance_start" 0 "$(tail -2 "$WORK_DIR/jobs_start.log" | tr '\n' ' ' | cut -c1-160)"
fi
run jobs list --db "$DB_PATH" >"$WORK_DIR/jobs_list.log" 2>&1 || true

# ---- Restart / reboot recovery ---------------------------------------------
# Full stop/start recovery: restart desktop and verify persistent memory remains.
: > "$DESKTOP_LOG"; rm -f "$COOKIE_JAR"
START2_NS="$(date +%s%N)"
FRACKTAL_HOME="$HOME_DIR" nohup "$VENV_DIR/bin/python" -m fracktal.cli desktop --no-browser --port "$PORT" --db "$DB_PATH" >"$DESKTOP_LOG" 2>&1 &
DESKTOP_PID2=$!
TOKEN2=""
for _ in $(seq 1 150); do sleep 0.1; TOKEN2="$(grep -oE "http://127\.0\.0\.1:${PORT}/\?token=[A-Za-z0-9_-]+" "$DESKTOP_LOG" | head -1 || true)"; [[ -n "$TOKEN2" ]] && break; done
MEMORIES_AFTER=""
RESTART_MS=""
if [[ -n "$TOKEN2" ]]; then
  curl -sS -c "$COOKIE_JAR" -b "$COOKIE_JAR" -L --max-time 20 "$TOKEN2" -o /dev/null
  RESTART_MS="$(( ($(date +%s%N) - START2_NS) / 1000000 ))"
  curl -sS -b "$COOKIE_JAR" --max-time 20 "http://127.0.0.1:${PORT}/api/overview" -o "$WORK_DIR/overview2.json"
  MEMORIES_AFTER="$( "$PYTHON" -c 'import json,sys; print(json.load(open(sys.argv[1])).get("total_memories",0))' "$WORK_DIR/overview2.json" 2>/dev/null || echo 0)"
fi
kill "$DESKTOP_PID2" 2>/dev/null || true; wait "$DESKTOP_PID2" 2>/dev/null || true
if [[ -n "$MEMORIES_AFTER" && "$MEMORIES_AFTER" == "$MEMORIES_BEFORE" ]]; then
  check "restart_recovery_preserves_memory" 1 "memories before=$MEMORIES_BEFORE after=$MEMORIES_AFTER; startup=${RESTART_MS:-fail} ms"
else
  check "restart_recovery_preserves_memory" 0 "before=${MEMORIES_BEFORE:-?} after=${MEMORIES_AFTER:-?}"
fi
DB_BYTES="$(stat -c %s "$DB_PATH" 2>/dev/null || echo 0)"
APP_BYTES="$(du -sb "$VENV_DIR" 2>/dev/null | awk '{print $1}' || echo 0)"

# ---- JSON report -----------------------------------------------------------
export K_HOSTNAME="$HOSTNAME_VAL" K_CPU_MODEL="$CPU_MODEL" K_CPU_CORES="$CPU_CORES" K_RAM_MB="$RAM_MB" K_RAM_AVAIL_MB="$RAM_AVAIL_MB"
export K_DISK_TOTAL="$DISK_TOTAL_GB" K_DISK_AVAIL="$DISK_AVAIL_GB" K_CONNECTIVITY="$CONNECTIVITY" K_OS_NAME="$OS_NAME" K_KERNEL="$KERNEL" K_PY_VERSION="$PY_VERSION"
export K_PKG_ARCHIVE="$PKG_ARCHIVE" K_PKG_DIR="$PKG_DIR" K_STARTED_AT="$STARTED_AT"
export K_STARTUP_MS="$STARTUP_MS" K_MEDIAN_MS="$MEDIAN_MS" K_MAX_MS="$MAX_MS" K_RSS_KB="$RSS_KB" K_CPU_SEC="$CPU_SEC" K_UI_OK="$UI_OK" K_RESTART_MS="$RESTART_MS"
export K_LATENCIES="${LATENCIES[*]:-}" K_DB_BYTES="$DB_BYTES" K_APP_BYTES="$APP_BYTES" K_VENV_DIR="$VENV_DIR" K_DB_PATH="$DB_PATH"
"$PYTHON" - "$OUT_FILE" "$CHECKS_FILE" <<'PYEOF'
import json, os, sys, time
out, checks_file = sys.argv[1], sys.argv[2]
env = os.environ
checks = {}
with open(checks_file, encoding="utf-8") as fh:
    for line in fh:
        parts = line.rstrip("\n").split("\t", 2)
        if len(parts) >= 2:
            checks[parts[0]] = {"ok": parts[1] == "1", "detail": parts[2] if len(parts) > 2 else ""}
def num(v):
    try:
        return int(v)
    except Exception:
        return None
lat = [int(x) for x in env.get("K_LATENCIES", "").split() if x.strip().isdigit()]
report = {
    "product": "Fracktal",
    "publisher": "Larity Labs",
    "machine_role": "KAMRUI (independent Linux physical testing machine)",
    "started_at": env.get("K_STARTED_AT", ""),
    "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "hardware": {
        "hostname": env.get("K_HOSTNAME"), "cpu_model": env.get("K_CPU_MODEL"), "cpu_cores": env.get("K_CPU_CORES"),
        "ram_total_mb": num(env.get("K_RAM_MB")), "ram_available_mb": num(env.get("K_RAM_AVAIL_MB")),
        "disk_total_gb": env.get("K_DISK_TOTAL"), "disk_available_gb": env.get("K_DISK_AVAIL"),
        "connectivity": env.get("K_CONNECTIVITY"),
    },
    "os": {"name": env.get("K_OS_NAME"), "kernel": env.get("K_KERNEL"), "python": env.get("K_PY_VERSION")},
    "package": {"path": env.get("K_PKG_ARCHIVE"), "package_dir": env.get("K_PKG_DIR")},
    "checks": checks,
    "metrics": {
        "desktop": {
            "startup_ms_until_authenticated": num(env.get("K_STARTUP_MS")),
            "api_latency_ms": lat,
            "api_latency_median_ms": num(env.get("K_MEDIAN_MS")),
            "api_latency_max_ms": num(env.get("K_MAX_MS")),
            "process_rss_kb": num(env.get("K_RSS_KB")),
            "process_cpu_seconds": float(env.get("K_CPU_SEC") or 0),
            "ui_and_assets_ok": env.get("K_UI_OK") == "1",
        },
        "restart_startup_ms": num(env.get("K_RESTART_MS")),
        "storage": {"database_bytes": num(env.get("K_DB_BYTES")), "installed_venv_bytes": num(env.get("K_APP_BYTES"))},
    },
    "reboot_recovery_note": (
        "Automatic checks cover full process stop/start. A real machine reboot must be done manually on KAMRUI; "
        "then run: " + env.get("K_VENV_DIR", "") + "/bin/python -m fracktal.cli diagnostics --db " + env.get("K_DB_PATH", "") +
        " and open the desktop URL to confirm memory and jobs recover. Never claim a reboot that was not performed."
    ),
    "all_ok": bool(checks) and all(c["ok"] for c in checks.values()),
}
with open(out, "w", encoding="utf-8") as fh:
    json.dump(report, fh, indent=2)
print("Report written:", out, "all_ok:", report["all_ok"])
PYEOF
if grep -q '"all_ok": false' "$OUT_FILE"; then exit 1; fi
