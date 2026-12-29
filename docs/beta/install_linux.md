# Linux Installation Guide

Supported: Linux x64 with Python 3.11 or 3.12. Everything below also works on
macOS in principle, but macOS was not tested.

## Linux installation package (no Git needed)

`dist/fracktal-0.1.0-beta.3-linux-x86_64.tar.gz` contains the wheel, an
`install.sh`, the license/NOTICE and the key beta docs. It is pure Python, so
it runs on x64 and arm64 Linux with Python 3.11/3.12.

```bash
sha256sum fracktal-0.1.0-beta.3-linux-x86_64.tar.gz   # compare with SHA256SUMS.txt
tar -xzf fracktal-0.1.0-beta.3-linux-x86_64.tar.gz
cd fracktal-0.1.0-beta.3-linux-x86_64
./install.sh ~/src/my-project claude_code
```

`install.sh` creates `~/.fracktal/venv`, installs the wheel with `zstandard`
and `brotli`, onboards the project, tests the MCP connection and runs the
onboarding wizard non-interactively. Remove `~/.fracktal/venv` to uninstall;
memory in `~/.fracktal` is kept.

## One-command install (source checkout)

```bash
git clone https://github.com/LarityLabs/FRACKTAL.git
cd FRACKTAL
git checkout freebuff/fracktal-mcp-production-revival-plan
./scripts/install.sh ~/src/my-project claude_code
```

The script creates `FRACKTAL/.venv`, installs Fracktal with `zstandard` and
`brotli`, runs `fracktal setup` for the project and runs a real MCP handshake
test. Set `PYTHON=python3.12`, `VENV_DIR`, or `FRACKTAL_DB` to override.

## Wheel install

```bash
sha256sum fracktal_mcp-0.1.0b3-py3-none-any.whl   # compare with SHA256SUMS.txt
python3 -m venv ~/.fracktal/venv
PY=~/.fracktal/venv/bin/python
$PY -m pip install --upgrade pip
$PY -m pip install ./fracktal_mcp-0.1.0b3-py3-none-any.whl zstandard brotli
$PY -m fracktal.cli setup --project-dir ~/src/my-project --project-id my-project --agent claude_code
$PY -m fracktal.cli test-connection
```

## Manual install from source

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e . zstandard brotli
.venv/bin/python -m fracktal.cli setup --project-dir ~/src/my-project --project-id my-project --agent claude_code
.venv/bin/python -m fracktal.cli diagnostics
```

## Default paths

```text
~/.fracktal/config.json
~/.fracktal/memory.db          (override: FRACKTAL_DB or config storage.db_path)
~/.fracktal/backups/
```

Inside the project: `.mcp.json`, `.claude/settings.json`, `CLAUDE.md` for
Claude Code; `.codex/config.toml`, `.codex/hooks.json`, `AGENTS.md` for Codex;
`.cursor/mcp.json`, `.cursor/hooks.json`, `.cursor/rules/fracktal.mdc` for
Cursor; `.agents/mcp.json`, `AGENTS.md` for Freebuff.

## Start the dashboard

```bash
.venv/bin/python -m fracktal.cli desktop
# http://127.0.0.1:8787/?token=...  (also: fracktal desktop via console script)
```

The server binds to 127.0.0.1 only. Requests need the per-run token; state
changes need the `X-Fracktal-Token` header. Press Ctrl+C to stop.

## Upgrade

```bash
.venv/bin/python -m pip install --upgrade ./fracktal_mcp-<new>-py3-none-any.whl
.venv/bin/python -m fracktal.cli upgrade      # pre-upgrade backup + schema migration
.venv/bin/python -m fracktal.cli diagnostics
```

## Uninstall

```bash
.venv/bin/python -m fracktal.cli disconnect --project-dir ~/src/my-project --agent claude_code
rm -rf .venv                                  # removes runtime only
# rm -rf ~/.fracktal                          # removes memory and settings; back up first
```

## Optional Streamable HTTP MCP transport

```bash
FRACKTAL_TRANSPORT=streamable-http FRACKTAL_HOST=127.0.0.1 FRACKTAL_PORT=8765 \
  .venv/bin/python -m mcp_server.server
```

The transport has no built-in authentication. Keep it on loopback.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
