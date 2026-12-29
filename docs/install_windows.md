# Installing Fracktal on Windows

> For the 0.1.0-beta.1 product install (`fracktal setup`, agent hooks,
> dashboard), use the beta guide: [docs/beta/install_windows.md](beta/install_windows.md)
> and [docs/beta/quickstart.md](beta/quickstart.md). This page keeps the
> detailed manual and legacy notes.

Fracktal targets Python 3.11+ on Windows 10/11 x64 and uses only
cross-platform libraries (SQLite WAL, pathlib, stdio MCP). GitHub Actions
`windows-latest` (Python 3.11 and 3.12) passes the full test suite, CLI smoke,
product smoke and the validation harness — see
[docs/beta/acceptance_report.md](beta/acceptance_report.md). The interactive
dashboard and installer script were not run on a physical Windows desktop
from the build environment.

## PowerShell setup (recommended)

```powershell
git clone https://github.com/LarityLabs/FRACKTAL.git
cd FRACKTAL
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 -ProjectId my-project
```

The script creates `.venv`, installs Fracktal with `zstandard` and `brotli`,
creates `$env:USERPROFILE\.fracktal\memory.db` and runs
`fracktal init`. Optional environment variables: `PYTHON=py`, `VENV_DIR`,
`FRACKTAL_DB`.

## Manual setup

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e . zstandard brotli
python -m fracktal.cli init --project-id my-project --db "$env:USERPROFILE\.fracktal\memory.db"
python -m pytest -q
python -m fracktal.cli doctor --db "$env:USERPROFILE\.fracktal\memory.db"
```

If `Activate.ps1` is blocked by execution policy, either run
`Set-ExecutionPolicy -Scope Process RemoteSigned` or call
`.\.venv\Scripts\python.exe` directly without activation.

## MCP client configuration (stdio)

Use forward slashes or escaped backslashes in JSON. Replace `C:/Users/you/FRACKTAL`:

```json
{
  "mcpServers": {
    "fracktal-memory": {
      "command": "C:/Users/you/FRACKTAL/.venv/Scripts/python.exe",
      "args": ["-m", "mcp_server.server"],
      "env": {
        "FRACKTAL_DB": "C:/Users/you/.fracktal/memory.db"
      }
    }
  }
}
```

Claude Code PowerShell:

```powershell
claude mcp add fracktal-memory -e FRACKTAL_DB="C:/Users/you/.fracktal/memory.db" -- C:/Users/you/FRACKTAL/.venv/Scripts/python.exe -m mcp_server.server
```

The server communicates over stdio by default; it writes JSON-RPC only to
stdio and logs nothing to stdout, so MCP clients work normally. For Streamable
HTTP use `$env:FRACKTAL_TRANSPORT="streamable-http"`; it binds to `127.0.0.1`
by default.

## Windows-specific behavior covered by tests/CI

- **Paths with spaces and Unicode** (`Fracktal Prüfung — проект`) are tested in
  `tests/test_platform.py` via pathlib and UTF-8 encodings.
- **SQLite WAL**: `PRAGMA journal_mode=WAL` is verified; WAL works on local
  NTFS volumes. Do not place the database on network shares; SQLite locking is
  unreliable there.
- **Concurrent processes**: three independent Python processes writing 15
  records each to the same DB are verified (`test_concurrent_processes_writes`);
  busy timeout handles lock contention.
- **File locking / backup**: `FracktalStore.backup()` uses SQLite's online
  backup API; restore by copying the backup while clients are stopped. Remove
  leftover `-wal` / `-shm` files when replacing a database.
- **Clean shutdown / crash recovery**: each operation opens and closes its
  connection; uncommitted transactions roll back through WAL. Backup/restore
  round-trip is tested.
- **Line endings**: content is stored as bytes (UTF-8 encoded text); CRLF is
  preserved and verified losslessly.

## Maintenance

```powershell
# Verify integrity
.\.venv\Scripts\python.exe -m fracktal.cli doctor --db "$env:USERPROFILE\.fracktal\memory.db"

# Compact (offline, CPU-heavy)
.\.venv\Scripts\python.exe -m fracktal.cli compact --project-id my-project --level 9

# Backup
.\.venv\Scripts\python.exe -c "from fracktal.store import FracktalStore; import os; print(FracktalStore(os.path.expandvars(r'%USERPROFILE%\.fracktal\memory.db')).backup(r'D:\backup\fracktal.sqlite'))"
```

Legacy migration (`fracktal migrate <dir>`) and optional AIWG
(`fracktal aiwg import --project-id my-project --aiwg-dir .aiwg`) use the same
cross-platform code paths. Run `fracktal init` once to get started, then ask
your MCP client to call `restore_working_set(project_id="my-project")`.

## Pending checks

- PowerShell installer was syntax-reviewed but not executed on a Windows
  desktop here (CI runs the equivalent CLI steps directly).
- Windows desktop dashboard rendering and agent app integration were not
  exercised on a physical Windows machine here.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
