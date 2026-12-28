#!/usr/bin/env bash
# Fracktal one-command setup for Linux and macOS.
# Usage: ./scripts/install.sh [project-id]
# Optional: PYTHON=python3.12 VENV_DIR=.venv DB_PATH=~/.fracktal/memory.db
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"
PYTHON="${PYTHON:-python3}"
VENV_DIR="${VENV_DIR:-$REPO_DIR/.venv}"
DB_PATH="${DB_PATH:-$HOME/.fracktal/memory.db}"
PROJECT_ID="${1:-$(basename "$PWD")}"

echo "==> Creating virtual environment at $VENV_DIR"
"$PYTHON" -m venv "$VENV_DIR"
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"
python -m pip install --upgrade pip >/dev/null
python -m pip install -e . pytest zstandard brotli

echo "==> Initializing project '$PROJECT_ID' at $DB_PATH"
mkdir -p "$(dirname "$DB_PATH")"
python -m fracktal.cli init --project-id "$PROJECT_ID" --db "$DB_PATH"

cat <<EOF

Fracktal is installed.

Database:  $DB_PATH
Python:    $VENV_DIR/bin/python
Server:    FRACKTAL_DB="$DB_PATH" "$VENV_DIR/bin/python" -m mcp_server.server

Add this server to your MCP client (see examples/clients/ for Claude Code,
Codex, Cursor and Freebuff configurations), then call:
  restore_working_set(project_id="$PROJECT_ID")

Quick verification:
  "$VENV_DIR/bin/python" -m pytest -q
  "$VENV_DIR/bin/python" -m fracktal.cli doctor --db "$DB_PATH"
EOF
