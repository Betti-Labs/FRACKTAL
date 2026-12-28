# Quick Start (5 minutes)

You need Python 3.11 or 3.12 on Windows 10/11 x64 or Linux. No Docker, no
cloud account. A local disk with ~1 GB free is enough (the virtual environment
plus dependencies).

## 1. Install Fracktal

### Option A: beta wheel (fastest)

Get the wheel from `dist/` of the beta bundle (`fracktal_mcp-0.1.0b1-py3-none-any.whl`)
and verify its checksum first:

```powershell
# Windows PowerShell
Get-FileHash .\fracktal_mcp-0.1.0b1-py3-none-any.whl -Algorithm SHA256
# compare with SHA256SUMS.txt
py -3.12 -m venv $HOME\.fracktal\venv
$py = "$HOME\.fracktal\venv\Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install .\fracktal_mcp-0.1.0b1-py3-none-any.whl zstandard brotli
```

```bash
# Linux
sha256sum fracktal_mcp-0.1.0b1-py3-none-any.whl   # compare with SHA256SUMS.txt
python3 -m venv ~/.fracktal/venv
~/.fracktal/venv/bin/python -m pip install --upgrade pip
~/.fracktal/venv/bin/python -m pip install ./fracktal_mcp-0.1.0b1-py3-none-any.whl zstandard brotli
```

### Option B: source checkout

```powershell
# Windows PowerShell
git clone https://github.com/Betti-Labs/FRACKTAL.git
cd FRACKTAL
git checkout freebuff/f9c4d2fb99edf1fb7950a9fe
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 -ProjectDir C:\src\my-project -Agent claude_code
```

```bash
# Linux
git clone https://github.com/Betti-Labs/FRACKTAL.git
cd FRACKTAL
git checkout freebuff/f9c4d2fb99edf1fb7950a9fe
./scripts/install.sh ~/src/my-project claude_code
```

The script creates an isolated `.venv`, installs Fracktal, runs `setup` for the
project and runs a real MCP handshake test.

## 2. Select a project and connect an agent

With the wheel install (replace the Python path with yours):

```powershell
# Windows: use the full path to your venv python
$py = "$HOME\.fracktal\venv\Scripts\python.exe"
& $py -m fracktal.cli setup --project-dir C:\src\my-project --project-id my-project --agent claude_code
& $py -m fracktal.cli test-connection
```

```bash
# Linux
PY=~/.fracktal/venv/bin/python
$PY -m fracktal.cli setup --project-dir ~/src/my-project --project-id my-project --agent claude_code
$PY -m fracktal.cli test-connection
```

`setup` does all of this:

1. Creates `~/.fracktal/config.json` and the SQLite database `~/.fracktal/memory.db`.
2. Registers the project directory to the project id.
3. Backs up and merges the agent config (`.mcp.json`, hooks and `CLAUDE.md`),
   without touching unrelated settings.
4. Prints the next steps.

Connect more agents with the same command:

```bash
$PY -m fracktal.cli connect --project-dir ~/src/my-project --agent codex
$PY -m fracktal.cli connect --project-dir ~/src/my-project --agent cursor
$PY -m fracktal.cli connect --project-dir ~/src/my-project --agent freebuff
```

Agents: `claude_code`, `codex`, `cursor`, `freebuff`, `generic`.

## 3. Start working

Open the project in your agent and start a session.

- Claude Code, Codex and Cursor get the memory pack automatically from the
  session-start hook. They also get instructions to call `session_start` and
  `session_end` tools.
- Freebuff has no usable session-start hook today. Add this to the start of
  your first prompt: "Call `session_start` for project `my-project`". The
  instructions in `AGENTS.md` tell the agent to do the rest.

Ask the agent to record a decision, then check that it was saved:

```
Record a project decision with Fracktal: "Use SQLite WAL as the only storage backend".
```

Open the local dashboard to inspect everything:

```bash
$PY -m fracktal.cli desktop
```

The terminal prints a local URL with a one-time token, for example
`http://127.0.0.1:8787/?token=...`. The browser opens automatically. The
server listens on loopback only and stops when you press Ctrl+C.

## 4. Import existing project docs (optional)

```bash
$PY -m fracktal.cli onboard-project --project-id my-project --path ~/src/my-project --dry-run
$PY -m fracktal.cli onboard-project --project-id my-project --path ~/src/my-project
```

This imports Markdown/text documentation only, split by heading, with
provenance and duplicate detection. It skips build output, code trees and
files over 1 MB. Run with `--dry-run` first.

## 5. Check your install

```bash
$PY -m fracktal.cli diagnostics
$PY -m fracktal.cli doctor --repair
$PY -m fracktal.cli health --project-id my-project
```

## Command reference

| Command | Purpose |
| --- | --- |
| `fracktal setup` | Create storage/config, register project, connect agents |
| `fracktal connect --agent X` | Write/merge agent MCP config, hooks and instructions |
| `fracktal disconnect --agent X` | Remove only Fracktal entries |
| `fracktal test-connection` | Real MCP stdio handshake + tool list |
| `fracktal diagnostics` | Environment, DB integrity, config, agents, port, disk |
| `fracktal doctor [--repair]` | Verify record hashes; optionally repair indexes |
| `fracktal desktop` | Start the local management UI |
| `fracktal onboard-project` | Import project docs safely |
| `fracktal export` / `import` | JSON backup of one project |
| `fracktal backup` / `restore` | Consistent SQLite backup and restore |
| `fracktal health` / `retain` | Duplicates, contradictions, stale items; archive policy |
| `fracktal jobs list\|start\|status\|cancel\|recover` | Background compaction jobs |
| `fracktal upgrade` | Back up and migrate the database schema |
| `fracktal hooks session-start\|session-end` | Hook bridge used by agent configs |

All commands accept `--db <path>` or use `FRACKTAL_DB` / `~/.fracktal/memory.db`.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
