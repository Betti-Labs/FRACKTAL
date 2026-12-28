#!/usr/bin/env bash
# Fracktal one-command setup for Linux and macOS.
# Usage: ./scripts/install.sh [project-dir] [agent]
#   agent: claude_code | codex | cursor | freebuff | generic (optional)
# Optional: PYTHON=python3.12 VENV_DIR=.venv FRACKTAL_DB=~/.fracktal/memory.db
set -euo pipefail

echo "Fracktal — Infinite projects. Finite context. A Larity Labs product."

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PROJECT_DIR="$(cd "${1:-$PWD}" && pwd)"
AGENT="${2:-}"
PYTHON="${PYTHON:-python3}"
VENV_DIR="${VENV_DIR:-$REPO_DIR/.venv}"
PROJECT_ID="$(basename "$PROJECT_DIR")"

echo "==> Creating virtual environment at $VENV_DIR"
"$PYTHON" -m venv "$VENV_DIR"
"$VENV_DIR/bin/python" -m pip install --upgrade pip >/dev/null
"$VENV_DIR/bin/python" -m pip install -e "$REPO_DIR" zstandard brotli

SETUP_ARGS=(setup --project-dir "$PROJECT_DIR" --project-id "$PROJECT_ID")
if [[ -n "${FRACKTAL_DB:-}" ]]; then SETUP_ARGS+=(--db "$FRACKTAL_DB"); fi
if [[ -n "$AGENT" ]]; then SETUP_ARGS+=(--agent "$AGENT"); fi

echo "==> Setting up project '$PROJECT_ID' at $PROJECT_DIR"
"$VENV_DIR/bin/python" -m fracktal.cli "${SETUP_ARGS[@]}"

echo "==> Testing the MCP server connection"
"$VENV_DIR/bin/python" -m fracktal.cli test-connection || \
  echo "Connection test did not pass. Run: $VENV_DIR/bin/python -m fracktal.cli diagnostics"

cat <<EOF

Fracktal is installed (a Larity Labs product).

Project:   $PROJECT_DIR ($PROJECT_ID)
Python:    $VENV_DIR/bin/python
Dashboard: "$VENV_DIR/bin/python" -m fracktal.cli desktop
Connect:   "$VENV_DIR/bin/python" -m fracktal.cli connect --project-dir "$PROJECT_DIR" --agent claude_code
Docs:      docs/beta/quickstart.md
EOF
