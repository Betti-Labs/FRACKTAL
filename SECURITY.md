# Security Policy

Fracktal is a Larity Labs product.

## Report a vulnerability

Do not open a public issue for a security problem. Use GitHub private
vulnerability reporting (Security tab → Report a vulnerability) on the
Fracktal repository, or contact the maintainers through the repository's
security contact. Include the affected version, a reproduction, and the
impact. We aim to acknowledge reports within 3 working days.

## Scope

In scope:

- Fracktal MCP server (`mcp_server/`) and CLI (`fracktal/`).
- Fracktal Desktop (`fracktal/desktop.py` and `fracktal/desktop_assets/`).
- Install, upgrade, backup and restore scripts.
- Stored-memory handling: prompt injection, cross-project leakage, private
  memory access, path traversal, archive decoding limits and backup handling.

Out of scope:

- Vulnerabilities in the user's agent application or operating system.
- Attacks that already require full local access to the user's account.
- Reports about the unsigned beta Windows executable showing a SmartScreen
  warning (documented limitation, not a vulnerability).

## Design summary

- Local-only: loopback bind, no telemetry, no cloud account, no network calls
  at runtime.
- Desktop authentication: per-run random token, HttpOnly SameSite=Strict
  cookie, `X-Fracktal-Token` CSRF header, Host and Origin checks, CSP
  `default-src 'self'`, 8 MB body limit.
- Stored content is untrusted data: it is never executed, is escaped in the UI,
  and is wrapped in `<memory>` tags with an untrusted-data header in context
  and session packs.
- Every read verifies SHA-256. Writes use SQLite WAL with `synchronous=FULL`.

Full details: [docs/security.md](docs/security.md).
