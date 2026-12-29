# Compatibility Matrix — Fracktal 0.1.0-beta.2

## Platforms and install types

| Platform | Install type | Status | Notes |
| --- | --- | --- | --- |
| Windows 10/11 x64 | Standalone executable (portable zip) | Built and smoke-tested in Windows CI | No Python required. Unsigned: SmartScreen warning expected. |
| Windows 10/11 x64 | Inno Setup installer (`Fracktal-Setup-0.1.0-beta.2.exe`) | Built and silent install/uninstall tested in Windows CI | Per-user install, Start menu shortcuts, optional PATH entry. Keep memory data across upgrades and uninstall. |
| Windows 10/11 x64 | Python 3.11/3.12 wheel or source | Full test suite + smoke in Windows CI | Needs Python installed. |
| Linux x64 | Python 3.11/3.12 wheel, source, `scripts/install.sh` | Full test suite + smoke locally and in Ubuntu CI | No Linux standalone binary in the beta. |
| Linux x64 | Portable Linux package (bundle zip / wheel + install script) | Available: `dist/` artifacts inside beta bundle | Requires Python 3.11/3.12. |
| macOS | Not supported or tested in the beta | Not verified | Should work from source in principle. |

## Agents

| Agent | MCP config written | Automatic session start | Automatic session end | Instructions | Tested here |
| --- | --- | --- | --- | --- | --- |
| Claude Code | `.mcp.json` | `SessionStart` hook | `SessionEnd` hook (deduped) | `CLAUDE.md` block | Config + MCP handshake + hook payloads; live app not installed |
| OpenAI Codex CLI | `.codex/config.toml` | `.codex/hooks.json` (needs trust review) | `SessionEnd` hook | `AGENTS.md` block | Config + MCP handshake + hook payloads; live app not installed |
| Cursor | `.cursor/mcp.json` | `.cursor/hooks.json` | `sessionEnd` hook | `.cursor/rules/fracktal.mdc` | Config + MCP handshake + hook payloads; live app not installed |
| Freebuff | `.agents/mcp.json` | Not available (client has no SessionStart hook) | Not available (no SessionEnd hook) | `AGENTS.md` block + `fracktal-memory` skill | Config + MCP handshake; tool-based workflow prepared |
| Generic MCP client | manual (`fracktal serve-mcp` or `python -m mcp_server.server`) | Call `session_start` tool | Call `session_end` tool | `FRACKTAL_AGENT_INSTRUCTIONS.md` | Real MCP handshake pass |

See `agent_compatibility.md` for details and limits.

## Features

| Feature | Windows | Linux | Notes |
| --- | --- | --- | --- |
| Local SQLite store (WAL) | Yes | Yes | Single file, SHA-256 verified reads |
| MCP server (35 tools) | Yes | Yes | stdio; optional Streamable HTTP on loopback |
| Fracktal Desktop | Yes | Yes | Loopback, per-run token, offline assets |
| Session hooks | Yes | Yes | Per client support in the table above |
| Onboarding wizard (`fracktal onboard`) | Yes | Yes | Interactive or `--yes` non-interactive |
| Document import (`onboard-project`) | Yes | Yes | Dry run first; duplicate detection |
| Background compaction job | Yes | Yes | Separate worker process |
| Backup / restore / export / import | Yes | Yes | Restore validates integrity before replacing |
| Optional codecs (`zstandard`, `brotli`) | Installer/exe bundle includes them when built by CI | Optional pip packages | Base works without them (zlib) |
| Telemetry / cloud account / payments | None | None | By design |
