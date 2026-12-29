# Installing Fracktal on Linux (and macOS)

Fracktal needs Python 3.11+ (tests run on 3.12), a local filesystem, and ~1 GB
of disk for a virtual environment. No cloud account, API key or network service
is required at runtime.

## One-command setup (recommended)

```bash
git clone https://github.com/LarityLabs/FRACKTAL.git
cd FRACKTAL
chmod +x scripts/install.sh
./scripts/install.sh my-project
```

The script creates `.venv`, installs Fracktal with `zstandard` and `brotli`,
creates the database (default `~/.fracktal/memory.db`) and runs
`fracktal init --project-id my-project`.

Options via environment: `PYTHON=python3.12 VENV_DIR=.venv DB_PATH=~/.fracktal/memory.db`.

## Manual setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e . zstandard brotli
python -m fracktal.cli init --project-id my-project --db ~/.fracktal/memory.db
python -m pytest -q                       # 70+ tests, 1 optional skip
python -m fracktal.cli doctor --db ~/.fracktal/memory.db
```

## Connect an MCP client

Copy one of the configs in `examples/clients/` and replace
`/absolute/path/to/FRACKTAL` and the database path:

```json
{
  "mcpServers": {
    "fracktal-memory": {
      "command": "/absolute/path/to/FRACKTAL/.venv/bin/python",
      "args": ["-m", "mcp_server.server"],
      "env": { "FRACKTAL_DB": "/home/you/.fracktal/memory.db" }
    }
  }
}
```

Claude Code CLI example:

```bash
claude mcp add fracktal-memory \
  -e FRACKTAL_DB="$HOME/.fracktal/memory.db" \
  -- /absolute/path/to/FRACKTAL/.venv/bin/python -m mcp_server.server
```

Start a session by asking the agent to call
`restore_working_set(project_id="my-project")`.

## Optional Streamable HTTP

```bash
FRACKTAL_TRANSPORT=streamable-http FRACKTAL_HOST=127.0.0.1 FRACKTAL_PORT=8765 \
  .venv/bin/python -m mcp_server.server
```

Keep the default loopback binding. Fracktal does not add authentication; use a
local reverse proxy for any non-loopback deployment.

## Maintenance

```bash
# Verify integrity (read-only)
.venv/bin/python -m fracktal.cli doctor --db ~/.fracktal/memory.db

# Compact one project with the fractal codec (offline, CPU-heavy)
.venv/bin/python -m fracktal.cli compact --project-id my-project --db ~/.fracktal/memory.db --level 9

# Backup (SQLite online backup API) via Python
.venv/bin/python - <<'PY'
from fracktal.store import FracktalStore
print(FracktalStore("~/.fracktal/memory.db".replace("~", "/home/you")).backup("/backup/memory-backup.sqlite"))
PY
```

Restore: stop clients, copy the backup over the database path (remove stale
`-wal`/`-shm` files next to it), restart, run `doctor`. For backups use the
store's `backup()` API rather than copying a live WAL file.

## Legacy migration and AIWG

- Old JSON codex directory: `fracktal migrate <dir> --db <path>`
- Optional AIWG: `fracktal aiwg import --project-id my-project --aiwg-dir .aiwg`

See `docs/migration_guide.md` and `docs/aiwg_integration.md`.

## Verification status

Linux execution is verified in this environment and in CI (see
`docs/validation_report.md` and `docs/beta/acceptance_report.md`). Windows CI
(3.11 and 3.12) now passes the full suite, product smoke and validation
harness. For the 0.1.0-beta.1 product install see
`docs/beta/install_linux.md` and `docs/beta/quickstart.md`.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
