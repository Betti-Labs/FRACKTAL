# Supported Agent Compatibility Matrix

Status legend:

- **Configured + tested here**: Fracktal writes the client's documented files
  and a real MCP stdio handshake passes (`fracktal test-connection`,
  `tests/test_product.py`). The hooks are tested by feeding the documented
  hook JSON payloads into `fracktal.hooks`.
- **Not tested here**: the named agent application was not installed in this
  build environment, so the end-to-end UI flow must be confirmed on your
  machine.

| Agent | MCP config written | Session-start injection | Session-end save | Instructions file | Status |
| --- | --- | --- | --- | --- | --- |
| Claude Code | `.mcp.json` (`mcpServers.fracktal`) | `SessionStart` command hook → `additionalContext` | `SessionEnd` command hook (skips if agent already saved) | `CLAUDE.md` marked block | Config + handshake tested; app flow not tested here |
| OpenAI Codex CLI | `.codex/config.toml` (`[mcp_servers.fracktal]`) | `.codex/hooks.json` `SessionStart` (needs project trust review) | `SessionEnd` command hook (3 s budget) | `AGENTS.md` marked block | Config + handshake tested; app flow not tested here |
| Cursor | `.cursor/mcp.json` | `.cursor/hooks.json` `sessionStart` → `additional_context` | `sessionEnd` command hook | `.cursor/rules/fracktal.mdc` (`alwaysApply: true`) | Config + handshake tested; app flow not tested here |
| Freebuff | `.agents/mcp.json` | **Not available**: Freebuff runs only `PreToolUse`/`PostToolUse` hooks | **Not available**: no session-end hook event | `AGENTS.md` marked block | Config + handshake tested; automatic session hooks not possible today |
| Generic MCP client | print/JSON via `examples/` | Call MCP tool `session_start` | Call MCP tool `session_end` | `FRACKTAL_AGENT_INSTRUCTIONS.md` | Handshake tested |

Sources for the file formats and hook events: Claude Code docs
(`mcp`, `hooks`, `memory`), OpenAI Codex docs (`mcp`, `hooks`, `config`,
`guides/agents-md`), Cursor docs (`mcp`, `hooks`, `customizing/rules`),
Freebuff docs (`mcp-servers`, `project-rules`, `skills`) and issue #1834.
Formats change; check the client docs if an agent ignores the config.

## Live verification provenance

`fracktal integrate doctor` reports discovery, configuration, approval, launch
preflight, generic MCP probe, direct CLI or claimed `agent_id` activity and real
client calls separately. A claimed `agent_id`, direct CLI record, imported legacy
record or generic MCP probe never sets `verified_end_to_end=true`. Only a
successful MCP server request whose initialize `clientInfo` matches the client
family for the exact project counts; that `clientInfo` is self-declared, not
authenticated. See `docs/beta/beta3_live_client_verification.md` for the exact
project-scoped Codex setup and interactive approval steps on Windows and Linux.

## What each hook command does

The generated hook command is:

```text
<path-to-python> -m fracktal.hooks session-start --client <claude|codex|cursor>
<path-to-python> -m fracktal.hooks session-end
```

- `session-start` reads the hook JSON from stdin (`session_id`, `cwd`,
  `source`), builds the session memory pack and prints JSON in the client's
  format: `hookSpecificOutput.additionalContext` for Claude Code and Codex, or
  `additional_context` for Cursor.
- `session-end` writes a recovery checkpoint only if the agent did not call
  `session_end` for that session. It exits 0 on all errors (fail-open) so a
  memory problem never blocks your agent. Use `--strict` to see errors.
- Every hook payload is treated as data. Stored memory is wrapped in
  `<memory>` tags and labelled untrusted.

## Manual integration test (reproducible)

```bash
# 1. Real MCP handshake and tool list
python -m fracktal.cli test-connection --db ~/.fracktal/memory.db

# 2. Simulate a Claude Code SessionStart hook
echo '{"session_id":"t1","cwd":"/path/to/project","source":"startup"}' | \
  python -m fracktal.hooks session-start --client claude --project-id my-project

# 3. Simulate a Cursor sessionStart hook
echo '{"session_id":"t2","cwd":"/path/to/project"}' | \
  python -m fracktal.hooks session-start --client cursor --project-id my-project

# 4. Simulate session end (auto-save path)
echo '{"session_id":"t2","cwd":"/path/to/project","reason":"user_close"}' | \
  python -m fracktal.hooks session-end --project-id my-project --strict

# 5. In your client: open the project, send "say hello", then check that the
#    session memory pack appeared (or call session_start manually) and that
#    the client lists the Fracktal tools.
```

## Known client limitations

- **Freebuff**: today only tool hooks run. Use the MCP tools directly; the
  `AGENTS.md` block tells the agent to call `session_start` first and
  `session_end` before finishing. The `session-end` hook is not registered for
  Freebuff.
- **Codex**: hook files need trust approval (`/hooks`); `.codex/config.toml`
  in a project is loaded only for trusted projects. The SessionEnd hook has a
  short timeout; agents should call the `session_end` tool during work.
- **Claude Code**: the SessionEnd hook has a short default timeout (1.5 s),
  so the checkpoint save must stay fast (it is a single SQLite write).
- **Cursor**: cloud agents do not run `sessionStart`/`sessionEnd` hooks.
  Hook commands on Windows run through PowerShell.
- MCP alone never gives automatic access to conversations or tool execution.
  Automatic behavior depends on the client's hooks and instruction support.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
