# Windows Installation Guide

**Fracktal — A Larity Labs product.**

Supported target: Windows 10 or Windows 11 x64. You can use the standalone app
(no Python needed) or Python 3.11/3.12. No Docker. No administrator rights are
needed for the per-user install.

## Standalone app (no Python needed)

The CI run for the beta branch publishes the `fracktal-windows-standalone`
artifact with:

- `Fracktal-Setup-0.1.0-beta.1.exe` — installer (per-user).
- `Fracktal-0.1.0-beta.1-windows-x64-portable.zip` — portable folder with
  `fracktal.exe`, docs and `install_portable.ps1`.
- `fracktal.exe` — single executable.
- `SHA256SUMS-windows.txt`.

```powershell
# 1. Verify the download before running it
Get-FileHash .\Fracktal-Setup-0.1.0-beta.1.exe -Algorithm SHA256
Get-Content .\SHA256SUMS-windows.txt

# 2. Run the installer (double-click or silent)
Start-Process -Wait .\Fracktal-Setup-0.1.0-beta.1.exe

# 3. Start the onboarding wizard from the Start menu, or run it directly
& "$env:LOCALAPPDATA\Programs\Fracktal\fracktal.exe" onboard `
  --project-dir C:\src\my-project --project-id my-project --agent freebuff --import-docs
```

The installer creates Start menu shortcuts for the agent setup wizard,
Fracktal Desktop, Diagnostics and the quick-start guide. The optional path
task adds `fracktal` to your user PATH so agents and terminals can start the
executable directly.

**Unsigned beta build:** the exe and installer have no code-signing signature.
Windows SmartScreen may show "Windows protected your PC". Check the SHA-256,
then choose **More info → Run anyway** if you trust the source. Do not disable
SmartScreen globally.

**Upgrade:** run the new installer. App files are replaced; memory in
`%USERPROFILE%\.fracktal` is kept. **Uninstall:** Windows Settings → Apps →
Fracktal. Your memory is kept; delete `%USERPROFILE%\.fracktal` only after a
backup.

## One-command install (source checkout)

```powershell
git clone https://github.com/LarityLabs/FRACKTAL.git
cd FRACKTAL
git checkout freebuff/fracktal-mcp-production-revival-plan
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 `
  -ProjectDir C:\src\my-project -ProjectId my-project -Agent claude_code
```

`install.ps1` does these steps:

1. Finds Python (`PYTHON` env var, then `py -3`, then `python`).
2. Creates an isolated virtual environment at `FRACKTAL\ .venv`
   (override with `VENV_DIR`).
3. Installs Fracktal plus the optional `zstandard` and `brotli` codecs.
4. Runs `fracktal setup`: creates `%USERPROFILE%\.fracktal\config.json` and
   `%USERPROFILE%\.fracktal\memory.db`, registers the project and merges the
   agent config.
5. Runs `fracktal test-connection` (real MCP stdio handshake).

## Wheel install (no Git needed)

```powershell
Get-FileHash .\fracktal_mcp-0.1.0b1-py3-none-any.whl -Algorithm SHA256
# Compare with SHA256SUMS.txt from the beta bundle.

py -3.12 -m venv $HOME\.fracktal\venv
$py = "$HOME\.fracktal\venv\Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install .\fracktal_mcp-0.1.0b1-py3-none-any.whl zstandard brotli

& $py -m fracktal.cli setup --project-dir C:\src\my-project --project-id my-project --agent claude_code
& $py -m fracktal.cli test-connection
```

If PowerShell blocks scripts, run
`Set-ExecutionPolicy -Scope Process RemoteSigned` in the current window, or
call the venv `python.exe` directly as shown above.

## What `setup` changes on disk

Per-user storage (outside your project):

```text
%USERPROFILE%\.fracktal\
  config.json            local settings (storage, retention, permissions)
  memory.db              SQLite database (WAL mode)
  memory.db-wal, -shm    SQLite side files while open
  backups\               optional pre-upgrade and manual backups
```

Inside the project directory (only the files for the agents you select):

| Agent | Files |
| --- | --- |
| Claude Code | `.mcp.json`, `.claude\settings.json`, `CLAUDE.md` |
| Codex | `.codex\config.toml`, `.codex\hooks.json`, `AGENTS.md` |
| Cursor | `.cursor\mcp.json`, `.cursor\hooks.json`, `.cursor\rules\fracktal.mdc` |
| Freebuff | `.agents\mcp.json`, `AGENTS.md` |

Existing files are copied to `<name>.fracktal-backup-<timestamp>` before any
change. Unrelated keys and text are preserved. Re-running `setup` or `connect`
updates the Fracktal block instead of duplicating it.

## Upgrade

```powershell
$py = "$HOME\.fracktal\venv\Scripts\python.exe"
& $py -m pip install --upgrade .\fracktal_mcp-<new-version>-py3-none-any.whl
& $py -m fracktal.cli upgrade      # backs up the database, then migrates schema
& $py -m fracktal.cli diagnostics
```

Memory is preserved: migrations only add columns/tables. A backup is written
to `%USERPROFILE%\.fracktal\backups\pre-upgrade-<timestamp>.sqlite` before the
first open of an older database.

## Uninstall

```powershell
# 1. Remove Fracktal entries from project agent configs (keeps memory):
$py = "$HOME\.fracktal\venv\Scripts\python.exe"
& $py -m fracktal.cli disconnect --project-dir C:\src\my-project --agent claude_code

# 2. Optional: delete the runtime environment (memory stays):
Remove-Item -Recurse -Force "$HOME\.fracktal\venv"

# 3. Optional: delete all memory and settings (this deletes data):
#    Make a backup first: & $py -m fracktal.cli backup
Remove-Item -Recurse -Force "$HOME\.fracktal"
```

## Windows verification status

- GitHub Actions `windows-latest` runs the full test suite, CLI smoke,
  product smoke (setup, hooks, onboarding import, MCP handshake) and the
  validation harness. See `docs/beta/acceptance_report.md` for the exact run.
- The interactive browser UI and the PowerShell installer were not executed
  on a physical Windows desktop from this build environment. Follow
  `docs/beta/quickstart.md` and report any issue with the bug template.
- Do not put the database on a network share or synced folder; SQLite locking
  is unreliable there.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
