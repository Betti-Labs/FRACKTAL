# Repository Migration to Larity Labs

Fracktal is a Larity Labs product. The repository transfer from
`Betti-Labs/FRACKTAL` to `LarityLabs/FRACKTAL` is complete.

## Verified state (Phase 17)

| Check | Result |
| --- | --- |
| `gh api repos/LarityLabs/FRACKTAL` | `full_name: LarityLabs/FRACKTAL`, repository ID **1030332947** |
| `gh api repos/Betti-Labs/FRACKTAL` | Redirects to `LarityLabs/FRACKTAL`, same repository ID **1030332947** |
| Local remote `origin` | `https://github.com/LarityLabs/FRACKTAL.git` |
| Duplicate repository created | No |
| Git history, branches, license | Preserved (transfer keeps history). No history rewrite. |

Canonical URL: `https://github.com/LarityLabs/FRACKTAL`.

## What changed in the repository

Active references were updated from `Betti-Labs/FRACKTAL` to
`LarityLabs/FRACKTAL` in:

- `README.md`, `setup.py`, `.github/ISSUE_TEMPLATE/config.yml`
- `packaging/fracktal.iss` (installer support URL)
- `docs/install.md`, `docs/install_windows.md`, `docs/install_linux.md`,
  `docs/release_notes.md`
- `docs/beta/quickstart.md`, `docs/beta/install_windows.md`,
  `docs/beta/install_linux.md`, `docs/beta/install_windows.md`,
  `docs/beta/known_limitations.md`, `docs/beta/release_notes.md`,
  `docs/beta/real_agent_qualification.md`, `docs/beta/branding.md`
- Scripts and examples that mention the clone URL.

The default branch for active development links changed to
`freebuff/fracktal-mcp-production-revival-plan`.

## Historical attribution preserved

- `LICENSE` (MIT, Copyright (c) 2024 Gregory Betti - Betti Labs) is unchanged.
- `FRSOE_Paper_BettiLabs.md` keeps its name, author and historic affiliation.
- `NOTICE` records the product transition.
- `CHANGELOG.md` and earlier phase acceptance reports keep their historical
  text, including links that existed at the time.
- Git history and contributor credits are unchanged.

## Remaining manual check

GitHub repository description, topics and social preview are repository
settings. Apply after push:

- Description: `Fracktal — local-first persistent memory infrastructure for AI
  agents. Infinite projects. Finite context. A Larity Labs product.`
- Topics: `fracktal`, `mcp`, `agent-memory`, `local-first`, `sqlite`,
  `context-engineering`, `ai-infrastructure`, `larity-labs`.
- Social preview: upload `branding/fracktal-social-preview.png`.

For local clones created before the transfer:

```bash
git remote set-url origin https://github.com/LarityLabs/FRACKTAL.git
git fetch origin
```
