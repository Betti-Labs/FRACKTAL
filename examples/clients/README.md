# MCP client configuration examples

All clients use the same local stdio server:

```
<PYTHON> -m mcp_server.server
```

with environment variable `FRACKTAL_DB` pointing at your SQLite database
(default `~/.fracktal/memory.db` on Linux/macOS,
`%USERPROFILE%\.fracktal\memory.db` on Windows).

Replace `/absolute/path/to/FRACKTAL` with the repository checkout path and set
`FRACKTAL_DB` to your database path.

| File | Client |
|---|---|
| `freebuff.json` | Freebuff project MCP settings (`mcpServers` JSON) |
| `claude_code.json` | Claude Code / Claude Desktop style `.mcp.json` |
| `cursor.json` | Cursor MCP settings |
| `codex.toml` | Codex `config.toml` `[mcp_servers.*]` block |
| `windows_config.json` | Generic Windows JSON config |

Notes:
- On Windows use `.venv\\Scripts\\python.exe` (forward slashes work in JSON:
  `C:/Users/you/FRACKTAL/.venv/Scripts/python.exe`).
- Claude Code CLI shortcut:
  `claude mcp add fracktal-memory -e FRACKTAL_DB=/home/you/.fracktal/memory.db -- /absolute/path/to/FRACKTAL/.venv/bin/python -m mcp_server.server`
- Codex users can add the TOML block to `~/.codex/config.toml` (or per-project
  config) and restart Codex.
- Freebuff: paste the `mcpServers` block into the project's MCP server settings.
- Cursor: put `cursor.json` content in `.cursor/mcp.json` (project) or the
  global MCP settings.
- The `mcp` Python package must be installed in the chosen interpreter;
  `scripts/install.sh` / `scripts/install.ps1` install all requirements.
- Only stdio is shown here. Optional Streamable HTTP (`FRACKTAL_TRANSPORT=streamable-http`)
  binds to `127.0.0.1:8765` by default and has no built-in authentication;
  keep it on loopback.
