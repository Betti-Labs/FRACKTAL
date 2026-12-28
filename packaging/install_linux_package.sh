#!/usr/bin/env bash
# Fracktal Linux package installer (no Git needed, pure-Python wheel).
# Usage: ./install.sh [project-dir] [agent]
#   agent: claude_code | codex | cursor | freebuff | generic (optional)
# Optional: PYTHON=python3.12 FRACKTAL_HOME=~/.fracktal FRACKTAL_DB=... VENV_DIR=~/.fracktal/venv
set -euo pipefail

echo "Fracktal — Infinite projects. Finite context. A Larity Labs product."
PACKAGE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${1:-$PWD}" && pwd)"
AGENT="${2:-}"
PYTHON="${PYTHON:-python3}"
VENV_DIR="${VENV_DIR:-$HOME/.fracktal/venv}"
WHEEL="$(ls "$PACKAGE_DIR"/fracktal_mcp-*.whl | head -1)"

if [[ ! -f "$WHEEL" ]]; then
  echo "No wheel found in $PACKAGE_DIR" >&2
  exit 1
fi
echo "==> Creating virtual environment at $VENV_DIR"
mkdir -p "$(dirname "$VENV_DIR")"
"$PYTHON" -m venv "$VENV_DIR"
"$VENV_DIR/bin/python" -m pip install --upgrade pip >/dev/null
"$VENV_DIR/bin/python" -m pip install "$WHEEL" zstandard brotli

PROJECT_ID="$(basename "$PROJECT_DIR")"
SETUP_ARGS=(setup --project-dir "$PROJECT_DIR" --project-id "$PROJECT_ID")
if [[ -n "${FRACKTAL_DB:-}" ]]; then SETUP_ARGS+=(--db "$FRACKTAL_DB"); fi
if [[ -n "$AGENT" ]]; then SETUP_ARGS+=(--agent "$AGENT"); fi

echo "==> Onboarding project '$PROJECT_ID' at $PROJECT_DIR"
"$VENV_DIR/bin/python" -m fracktal.cli "${SETUP_ARGS[@]}"
echo "==> Testing the MCP server connection"
if ! "$VENV_DIR/bin/python" -m fracktal.cli test-connection; then
  echo "Connection test did not pass. Run: $VENV_DIR/bin/python -m fracktal.cli diagnostics"
fi
"$VENV_DIR/bin/python" -m fracktal.cli onboard \
  --project-dir "$PROJECT_DIR" --project-id "$PROJECT_ID" ${AGENT:+--agent "$AGENT"} --yes --no-verify >/dev/null || true

cat <<EOF

Fracktal is installed (a Larity Labs product).

Project:   $PROJECT_DIR ($PROJECT_ID)
Python:    $VENV_DIR/bin/python
Dashboard: "$VENV_DIR/bin/python" -m fracktal.cli desktop
Wizard:    "$VENV_DIR/bin/python" -m fracktal.cli onboard
Docs:      $PACKAGE_DIR/docs/quickstart.md
Uninstall: remove "$VENV_DIR" (memory in ~/.fracktal is kept).
EOF
