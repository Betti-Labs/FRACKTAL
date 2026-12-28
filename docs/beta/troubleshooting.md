# Troubleshooting

Run this first and include its output in bug reports:

```bash
python -m fracktal.cli diagnostics
python -m fracktal.cli doctor
```

## Install and setup

**`py` or `python` is not found** — Install Python 3.11 or 3.12 from
python.org and tick "Add Python to PATH". On Windows `py -3.12` is the safest
launcher. Then rerun the installer.

**`pip install` fails with SSL or proxy errors** — Fracktal runtime is fully
offline, but installation downloads `mcp`, `pydantic`, `numpy`, `pandas` once.
Use a wheelhouse (`pip download` on a connected machine, then
`pip install --no-index --find-links <wheelhouse> ...`).

**`Refusing to overwrite` or "Cannot parse existing config"** — An existing
`.mcp.json` or `.claude/settings.json` is not valid JSON. Fix it, or move it
aside, then run `fracktal connect` again. Fracktal will not destroy a file it
cannot parse. No changes are made when this error appears.

**PowerShell says "running scripts is disabled"** — Use
`powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 ...` or call
`Set-ExecutionPolicy -Scope Process RemoteSigned` for the current window only.

## Agent connection

**The agent does not show Fracktal tools** — Check `fracktal test-connection`.
If that passes, compare the MCP config path with the matrix in
`agent_compatibility.md`:
- Claude Code: `.mcp.json` in the project root. Approve the server if asked.
- Codex: `.codex/config.toml`, and trust the project; run `/hooks` to approve
  hooks.
- Cursor: `.cursor/mcp.json`; restart Cursor after changing it.
- Freebuff: `.agents/mcp.json` in the project root or a parent; the CLI
  requires trusting the project directory the first time.

**No session context appears automatically** — The client may not run the
hook, or the project id differs. Check:
1. `fracktal hooks session-start --client claude --project-id <id> --strict`
   prints JSON on stdin `{"cwd":"...","session_id":"test"}`.
2. The project directory is registered: `fracktal setup` maps folder → project
   id in `~/.fracktal/config.json`.
3. For Freebuff, automatic start does not exist. Ask the agent to call
   `session_start`.

**The hook shows an error or times out** — Hooks fail open by default and
print nothing. Use `--strict` to debug. Reduce the context budget in settings
or pass `--token-budget 800`.

## Storage and performance

**`IntegrityError: Memory ... failed SHA-256 verification`** — A record was
modified or corrupted on disk. Run `fracktal doctor --repair` to rebuild
search indexes. Do not delete the database; restore the last backup
(`fracktal restore --backup <file> --force`). Include the record id in a bug
report.

**Locked / busy errors** — Close other processes using the same database, or
increase the busy timeout. Do not place the DB on a network or synced folder.
One local database can serve many agent processes (WAL mode, retry on lock).

**Database feels slow** — Run `fracktal health` and `fracktal retain` to see
duplicates and archivable noise. Compaction is CPU heavy; start it in the
background from the dashboard or with `fracktal jobs start --project-id X`;
normal writes continue. Cancellation: `fracktal jobs cancel --job-id <id>`.

**Dashboard does not open** — Run `fracktal desktop --no-browser` and open the
printed URL exactly (it contains the token). The port may be busy; pass
`--port 8790`. Only loopback hosts are accepted by design.

**Desktop returns 401/403** — The token is per run. Restart the CLI and use
the new URL. State changes need the browser session cookie set by the token
redirect; refresh the page.

## Session and memory

**I recorded something, but `session_start` does not show it** — Check it was
stored in the same project (`fracktal health --project-id <id>`, dashboard →
Memories), and use the right `memory_type` (for example `failed_approach`,
`constraint`, `question`). Old or archived items can be restored from the
dashboard. Very old low-importance records can be archived by retention.

**Deleted a memory by mistake** — Permanent delete removes content. Restore
from a backup or a project export. Archive/restore is reversible and never
removes content. Prefer archiving when unsure.

## Recovery

**Interrupted compaction** — Open the dashboard maintenance panel or run
`fracktal jobs recover`. Jobs whose worker died become `interrupted`; stored
data is unchanged. Start compaction again to retry.

**Need a clean database** — Back up first, then point `FRACKTAL_DB` at a new
path (or `fracktal restore` from a backup). The old file stays untouched until
you delete it.

**AIWG** — `.aiwg/` is optional. If it is missing, Fracktal works normally.
Run `fracktal aiwg status --project-id X` to check the adapter.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
