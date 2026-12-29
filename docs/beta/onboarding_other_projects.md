# Onboarding notes for other Larity Labs projects

Phase 15 prepared these notes. No other project (LARI, GreyFrame, SymGo,
Fracktal OS) was modified or imported. Run the commands only after the owner
authorizes it, and review the files Fracktal would create first.

Fracktal keeps one isolated `project_id` per project. Memory is stored in the
local SQLite database (`~/.fracktal/memories.sqlite` by default). Nothing is
uploaded, and no cloud account is required.

## Common first step (dry check)

```bash
# From the Fracktal repository, with the package installed
fracktal version
fracktal diagnostics
```

During onboarding Fracktal writes or merges only these files inside the target
project directory (existing agent settings are backed up first):

- `.mcp.json` (Claude Code)
- `.codex/config.toml` (Codex)
- `.cursor/mcp.json` (Cursor)
- `.agents/mcp.json` and `AGENTS.md` (Freebuff / generic MCP clients)
- Agent lifecycle hooks only where the client supports them (for example
  `.claude/settings.json` for Claude Code). Fracktal never invents hooks for
  clients that do not support them.

## 1. LARI

```bash
cd /path/to/lari
fracktal onboard --project-dir . --project-id lari --agent freebuff --yes
# or non-interactive setup for a specific client:
fracktal setup --project-dir . --project-id lari --agent claude_code
fracktal test-connection
```

Suggested first memories: architecture constraints, active tasks, decisions
about routing or model policy, and known failed approaches. Use a fresh agent
session and call `session_start` (or the supported hook) to confirm recovery.

## 2. GreyFrame

```bash
cd /path/to/greyframe
fracktal onboard --project-dir . --project-id greyframe --agent codex --yes
fracktal test-connection
fracktal doctor
```

Then open the desktop Command Center (`fracktal desktop`) and check the Project
Briefing and Context Inspector for `greyframe` before relying on memory.
Record real decisions and failures; do not import files without authorization.

## 3. SymGo

```bash
cd /path/to/symgo
fracktal onboard --project-dir . --project-id symgo --agent cursor --yes
fracktal test-connection
```

Use explicit tags such as `verified`, `failed-approach`, `constraint` and keep
secrets and credentials out of stored content. Share long outputs by path or
summary; Fracktal is not a secret store.

## 4. Fracktal OS

```bash
cd /path/to/fracktal-os
fracktal onboard --project-dir . --project-id fracktal-os --agent generic --yes
fracktal transfer export --project-id fracktal-os --output fracktal-os-working-set.json
```

For Fracktal OS, treat transfer as an explicit release step: encrypt with a
passphrase (`--passphrase-file` or `FRACKTAL_TRANSFER_PASSPHRASE`), inspect on
the target machine, then import with `--on-conflict skip` first. Never expose a
memory server to the network. Keep one project_id per OS component if the
project has separate subsystems.

## Verification after onboarding (any project)

```bash
fracktal diagnostics
fracktal test-connection
fracktal health --project-id <id>
fracktal desktop   # inspect Overview, Project Briefing and Context Inspector
```

Ask the agent to call `session_start`, record one real decision, and call
`session_end`. Confirm the checkpoint appears in Memory Time Machine and that a
new session recovers it.

## Boundaries

- Do not modify or import LARI, GreyFrame, SymGo or Fracktal OS in this phase.
- Do not commit a real database or secrets. Keep transfer archives encrypted
  and move them only through a channel you control.
- Physical machine qualification results for CyberGeek and KAMRUI are still
  outstanding; see `docs/beta/physical_qualification.md`.
