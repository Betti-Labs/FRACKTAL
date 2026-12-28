# Dogfooding Workflow

Use Fracktal as the memory infrastructure for your daily projects:

- LARI
- GreyFrame
- SymGo
- Fracktal OS
- Fracktal MCP

Each project gets its own project id and its own default project scope, so
memory never leaks between projects. Shared storage is one SQLite database
unless you choose one database per project with `FRACKTAL_DB` or `--db`.

## Onboarding wizard (recommended)

On Windows, run **Fracktal - Agent setup wizard** from the Start menu (or
`fracktal onboard`). Other platforms: `python -m fracktal.cli onboard`.

The wizard runs seven steps: install, select project, select agent, import
project knowledge (dry-run first), connect agent, verify connection, begin
work. Use `--yes` for a non-interactive run:

```bash
# Fracktal itself first
python -m fracktal.cli onboard --project-dir . --project-id fracktal-mcp --agent freebuff --yes

# Then each project explicitly (nothing is changed without this command)
python -m fracktal.cli onboard --project-dir ~/src/LARI --project-id lari --agent claude_code --yes
```

## Onboard one existing project (manual steps)

Run these commands from the Fracktal checkout (replace paths and ids):

```bash
PY=~/.fracktal/venv/bin/python    # or FRACKTAL/.venv/bin/python on Windows

# 1. Create storage, register the directory, connect the agent(s)
$PY -m fracktal.cli setup --project-dir ~/src/LARI --project-id lari --agent claude_code

# 2. Preview what documentation would be imported (nothing is written)
$PY -m fracktal.cli onboard-project --project-id lari --path ~/src/LARI --dry-run

# 3. Import (Markdown/text only, split by heading, duplicates skipped)
$PY -m fracktal.cli onboard-project --project-id lari --path ~/src/LARI

# 4. Review health and what was imported
$PY -m fracktal.cli health --project-id lari
```

Windows PowerShell:

```powershell
$py = "$HOME\.fracktal\venv\Scripts\python.exe"
& $py -m fracktal.cli setup --project-dir C:\src\LARI --project-id lari --agent claude_code
& $py -m fracktal.cli onboard-project --project-id lari --path C:\src\LARI --dry-run
& $py -m fracktal.cli onboard-project --project-id lari --path C:\src\LARI
& $py -m fracktal.cli health --project-id lari
```

Repeat for:

| Project | Suggested project id | Directory (example) |
| --- | --- | --- |
| LARI | `lari` | `~/src/LARI` |
| GreyFrame | `greyframe` | `~/src/GreyFrame` |
| SymGo | `symgo` | `~/src/SymGo` |
| Fracktal OS | `fracktal-os` | `~/src/fracktal-os` |
| Fracktal MCP | `fracktal-mcp` | `~/src/FRACKTAL` |

Optional: import only chosen document types, for example reports and ledgers:

```bash
$PY -m fracktal.cli onboard-project --project-id symgo --path ~/src/SymGo \
  --patterns "README.md,docs/*.md,PROGRESS_LEDGER.md,CHANGELOG.md,research/**/*.md" --dry-run
```

The importer also accepts only files matching the patterns; the default is
`*.md,*.markdown,*.txt,*.rst` with build/cache/VCS folders skipped, files over
1 MB skipped, max 200 files per run, and sections under 24 characters skipped.

## What the importer does with your docs

- **Splits by heading** (`#`, `##`, `###`) into separate memories, each with
  provenance: relative path, heading, chunk index and section SHA-256.
- **Classifies** sections into memory types using keywords:
  decisions/architecture/constraints → `decision`; failures/limitations/
  blockers → `failed_approach`; progress/ledger/plan → `plan`; research/results
  → `discovery`; verified/benchmark statements → `verified_fact`; else `note`.
  Classification is heuristic; review with `--dry-run` first.
- **Skips duplicates** by content hash and section hash; re-running imports 0.
- **Marks everything untrusted** (`extra.untrusted = true`) and tags it
  `imported`. Never executes or follows imported text.
- Does not import whole repositories, code files, binaries or massive
  conversation histories.

## What was run here

LARI, GreyFrame, SymGo and Fracktal OS were not present in this build
environment, so they were not onboarded. Fracktal MCP itself was onboarded as
a safe dry run and real import into a temporary database:

- 43 documentation files scanned, 395 sections planned and imported
  (`note` 193, `discovery` 95, `decision` 45, `plan` 35, `failed_approach` 24,
  `verified_fact` 3).
- A second run imported 0 and skipped 395 duplicates.
- Raw result: `docs/dogfooding_fracktal_mcp.json`.

## Daily workflow

1. Start the agent in the project. Claude Code, Codex and Cursor inject the
   session pack automatically; other agents call `session_start`.
2. Work normally. The agent records decisions, verified facts, failed
   approaches, constraints and questions with `memory_type`.
3. Before stopping, the agent calls `session_end` (or the hook auto-saves a
   recovery checkpoint if it did not).
4. Open `fracktal desktop` to review projects, search evidence, restore a
   checkpoint, run retention, or check analytics.

For Fracktal MCP development itself, point the agent at project
`fracktal-mcp` and record decisions about this repository in the same store.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
