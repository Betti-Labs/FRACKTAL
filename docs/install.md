# Install and configure FRACKTAL MCP

FRACKTAL MCP runs fully on your machine. It needs Python 3.8 or newer. No
account, API key or network service is required.

## Linux / macOS

```bash
git clone https://github.com/Betti-Labs/FRACKTAL.git
cd FRACKTAL
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
```

Optional development and benchmark tools:

```bash
python -m pip install -e ".[dev]"
```

## Windows (PowerShell)

```powershell
git clone https://github.com/Betti-Labs/FRACKTAL.git
cd FRACKTAL
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
```

If PowerShell blocks the activation script, run this once in the same window:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Then activate the environment again.

## Check the install

```bash
python -m pytest
fracktal --help
fracktal doctor
```

`fracktal doctor` prints the storage integrity report and the database path.
It should show `"ok": true`.

## Configure your MCP client

The server speaks the current MCP protocol (2026-07-28) through the MCP Python
SDK 2.x. It runs over stdio by default.

Claude Desktop, Cursor and other MCP clients use a JSON config like this:

```json
{
  "mcpServers": {
    "fracktal-memory": {
      "command": "/home/you/FRACKTAL/.venv/bin/python",
      "args": ["-m", "mcp_server.server"],
      "env": {
        "FRACKTAL_DB": "/home/you/.fracktal/memory.db"
      }
    }
  }
}
```

Windows example (note the double backslashes in JSON):

```json
{
  "mcpServers": {
    "fracktal-memory": {
      "command": "C:\\Users\\you\\FRACKTAL\\.venv\\Scripts\\python.exe",
      "args": ["-m", "mcp_server.server"],
      "env": {
        "FRACKTAL_DB": "C:\\Users\\you\\fracktal\\memory.db"
      }
    }
  }
}
```

Ready-made copies are in `examples/mcp_config.json` and
`examples/mcp_config_windows.json`. If you installed with `pip install -e .`,
you can also use the console command `fracktal-mcp` as `command`.

## Environment variables

| Variable | Default | Meaning |
|----------|---------|---------|
| `FRACKTAL_DB` | `~/.fracktal/memory.db` | SQLite database file. |
| `FRACKTAL_STORAGE_DIR` | unused | Used only when `FRACKTAL_DB` is not set: database becomes `<dir>/fracktal.db`. |
| `FRACKTAL_TRANSPORT` | `stdio` | `stdio` or `streamable-http`. |
| `FRACKTAL_HOST` | `127.0.0.1` | Bind address for Streamable HTTP. |
| `FRACKTAL_PORT` | `8765` | Port for Streamable HTTP. |
| `FRACKTAL_ENABLE_EMBEDDINGS` | `0` | Optional. Requires `pip install -e ".[embeddings]"`. Not needed for normal use. |
| `FRACKTAL_EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Model name when embeddings are enabled. |

## Optional: run over Streamable HTTP

```bash
# Linux / macOS
FRACKTAL_TRANSPORT=streamable-http FRACKTAL_PORT=8765 python -m mcp_server.server
```

```powershell
# Windows PowerShell
$env:FRACKTAL_TRANSPORT="streamable-http"; $env:FRACKTAL_PORT="8765"; python -m mcp_server.server
```

The endpoint is `http://127.0.0.1:8765/mcp`. Keep the default bind address on
`127.0.0.1` unless you understand the risk: the server has no authentication.

## Move memories from the original version

The original version wrote one JSON codex file per memory into
`fracktal_memories/` (or another folder). Import those files into the new
database:

```bash
fracktal migrate ./fracktal_memories --db ~/.fracktal/memory.db
```

The command keeps the original memory IDs and metadata. Already imported
records are skipped on a second run. Check the result with `fracktal doctor`.

## Backup and recovery

The whole store is one SQLite file plus a temporary `-wal` file. For a safe
copy while the server is running, use SQLite's backup API (or stop the server
and copy the `.db` file together with the `-wal` and `-shm` files, if they
exist).

The database uses WAL mode with full synchronous writes. If the process
crashes, SQLite replays the log on the next open. `verify_store` (or
`fracktal doctor`) checks the SHA-256 digest of every stored record.

## Disk and memory needs

The database grows by roughly 2 to 3 KB per record for normal coding notes.
A project with 10,000 records stays in the range of tens of megabytes. RAM use
is mostly Python and the libraries; the store keeps no full history in memory.
It runs well on a 16 GB laptop.

## Troubleshooting

- **`No module named 'mcp_server'`** - run the server from the repository
  folder, or install with `pip install -e .` before pointing the client to the
  venv Python.
- **Client cannot start the server** - use the absolute path to the venv
  Python in `command`, as in the examples above.
- **`fracktal doctor` shows integrity failures** - run
  `verify_store(repair=True)` or `fracktal doctor` to rebuild indexes. Records
  whose content hash no longer matches are reported and not silently changed.
- **Old JSON memories are missing** - run `fracktal migrate` as shown above.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
