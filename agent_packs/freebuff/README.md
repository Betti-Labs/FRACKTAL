# Freebuff Integration Pack (Fracktal)

Freebuff does not currently fire `SessionStart` or `SessionEnd` hooks (only
`PreToolUse` / `PostToolUse`). Fracktal therefore integrates with Freebuff
through three supported mechanisms:

1. **MCP tools**: `.agents/mcp.json` (written by `fracktal setup --agent freebuff`
   or `fracktal onboard`) starts the Fracktal MCP server over stdio.
2. **Project rules / instructions**: the `AGENTS.md` marked block (written by
   the same commands) tells the agent to call `session_start` first, record
   knowledge during work, and call `session_end` before finishing.
3. **Freebuff skill**: `fracktal-memory/SKILL.md` in this folder. Save it as a
   Freebuff account skill named `fracktal-memory` (Freebuff Settings → Skills →
   Add skill) or paste the same instructions into your Freebuff project rules.
   It makes the workflow consistent when `AGENTS.md` is not in context.

## Setup

```powershell
# With the standalone executable (no Python needed)
& "$env:LOCALAPPDATA\Programs\Fracktal\fracktal.exe" onboard `
  --project-dir C:\src\my-project --project-id my-project --agent freebuff --import-docs

# Or with the Python package
python -m fracktal.cli onboard --project-dir C:\src\my-project --project-id my-project --agent freebuff
```

Then open the project in Freebuff, check that the Fracktal MCP server is
connected (35 tools), and in your first message ask: "Call `session_start` for
project `my-project`". `AGENTS.md` and the skill tell the agent to keep the
memory updated.

## What is not supported

- No automatic session-start context injection.
- No automatic session-end checkpoint. If the agent forgets to call
  `session_end`, the last explicit checkpoint and all recorded decisions remain
  recoverable. Call `session_start` / `session_end` tools manually when needed.

Do not claim hook support that Freebuff does not have. See
`docs/beta/agent_compatibility.md` for the full matrix.
