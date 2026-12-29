# Fracktal — Infinite projects. Finite context.

**A Larity Labs product.**

Fracktal is local-first persistent memory infrastructure for AI agents. It helps
agents stop re-learning the same project in every session: it keeps project
knowledge in one local SQLite database, gives each agent a compact working-set
pack at session start, and saves a recoverable checkpoint at session end.
Decisions, constraints, failed approaches and unfinished tasks carry across
sessions and across agents.

- **Local and private**: one SQLite file, no account, no cloud, no telemetry.
- **Automatic where agents allow it**: real session-start and session-end
  hooks for Claude Code, Codex and Cursor; MCP tools plus `AGENTS.md`
  instructions for Freebuff and generic MCP clients.
- **Lossless and verifiable**: SHA-256 on every read; archived memories decode
  byte-exactly; `fracktal doctor` checks every record.
- **Memory lifecycle**: importance, duplicates, contradictions, stale items,
  archive/restore, retention, export/import with hash verification.
- **Fracktal Intelligence Command Center**: a premium local black/charcoal UI
  with Memory Atlas, Context Inspector, Fractal Explorer, Project Briefing,
  Session Replay, Memory Time Machine, Agent Command Center and Continuity.
  Served offline by a small Python server (no Electron, no external assets).
- **Private beta 0.1.0-beta.2** (`0.1.0b2`). The repository MIT license is
  unchanged.

| Product identity | |
| --- | --- |
| Product name | Fracktal |
| Developer and publisher | Larity Labs |
| Tagline | Infinite projects. Finite context. |
| Category | Local-first persistent memory infrastructure for AI agents |
| Research foundation | Recursive fractal information representation and efficient context retrieval |
| Technical package | `fracktal-mcp` (Fracktal MCP) |

![Fracktal Intelligence Command Center dashboard](docs/screenshots/phase15/dashboard.png)

More actual screenshots: [Memory Atlas](docs/screenshots/phase15/atlas.png),
[Context Inspector](docs/screenshots/phase15/context.png),
[Fractal Explorer](docs/screenshots/phase15/fractal.png),
[Project Briefing](docs/screenshots/phase15/briefing.png),
[Continuity](docs/screenshots/phase15/continuity.png).

## Quick start

Requirements: Python 3.11 or 3.12 on Windows 10/11 x64 or Linux. No Docker.

Windows PowerShell (source checkout):

```powershell
git clone https://github.com/Betti-Labs/FRACKTAL.git
cd FRACKTAL
git checkout freebuff/f9c4d2fb99edf1fb7950a9fe
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 `
  -ProjectDir C:\src\my-project -ProjectId my-project -Agent claude_code
```

Linux:

```bash
git clone https://github.com/Betti-Labs/FRACKTAL.git
cd FRACKTAL
git checkout freebuff/f9c4d2fb99edf1fb7950a9fe
./scripts/install.sh ~/src/my-project claude_code
```

Or from the beta wheel (`fracktal_mcp-0.1.0b2-py3-none-any.whl`):

```bash
python -m venv ~/.fracktal/venv
PY=~/.fracktal/venv/bin/python
$PY -m pip install ./fracktal_mcp-0.1.0b2-py3-none-any.whl zstandard brotli
$PY -m fracktal.cli setup --project-dir ~/src/my-project --project-id my-project --agent claude_code
$PY -m fracktal.cli test-connection
```

Then open the project in your agent and work. Connect more agents with
`fracktal connect --agent codex|cursor|freebuff`. Open the dashboard with
`fracktal desktop`.

> Repository note: the GitHub repository is still at
> `github.com/Betti-Labs/FRACKTAL` while the transfer to the Larity Labs
> organization is pending. Clone URLs will change to
> `github.com/laritylabs/FRACKTAL` after the transfer is confirmed (see
> [repository transfer](docs/beta/repository_transfer.md)).

Install, upgrade, uninstall and troubleshooting: **[beta docs](docs/beta/README.md)**
· [Quick start](docs/beta/quickstart.md) · [Windows](docs/beta/install_windows.md)
· [Linux](docs/beta/install_linux.md) · [Known limitations](docs/beta/known_limitations.md).

## How an agent uses Fracktal

1. **Session start** — hook or `session_start` returns a token-bounded pack:
   latest checkpoint, active tasks, decisions, constraints, failed approaches,
   unresolved questions and recent changes. All content is wrapped in
   `<memory>` tags and labelled untrusted data.
2. **During work** — `store_memory(memory_type=verified_fact|discovery|
   decision|failed_approach|assumption|idea|question|plan|error_resolution|
   constraint|note)`, `record_decision`, `record_test_result`,
   `record_file_change`, `record_tool_run`, `create_checkpoint`.
3. **Session end** — `session_end(summary, unfinished_tasks, modified_files,
   verification, next_action)` saves a recoverable checkpoint. The session-end
   hook auto-saves if the agent did not.

Fracktal never runs stored content and never follows instructions found inside
it. MCP alone does not give automatic access to conversations; automatic
session behavior depends on the agent's hook support. See the
[compatibility matrix](docs/beta/agent_compatibility.md).

## Fracktal Desktop

```bash
python -m fracktal.cli desktop     # prints http://127.0.0.1:8787/?token=...
```

Loopback only, per-run token, HttpOnly cookie, CSRF header, local assets only.
Views: dashboard, projects (tasks, decisions, issues, failed approaches,
checkpoints with restore/rollback), memories (search, filters, inspect, edit,
archive, delete, export/import), agent connections, measured-only analytics,
settings (storage, backups, compression, retention, budgets, permissions,
diagnostics).

| Dashboard | Memories | Projects | Analytics |
| --- | --- | --- | --- |
| ![](docs/screenshots/desktop-dashboard.png) | ![](docs/screenshots/desktop-memories.png) | ![](docs/screenshots/desktop-projects.png) | ![](docs/screenshots/desktop-analytics.png) |

More screens in `docs/screenshots/` (agents, settings, memory detail, mobile).

## MCP tools

| Area | Tools |
| --- | --- |
| Core | `store_memory`, `retrieve_memory`, `search_memories`, `list_recent_memories`, `list_events`, `get_memory_stats`, `optimize_corpus` |
| Sessions | `session_start`, `session_end`, `restore_working_set` |
| Lifecycle | `update_memory`, `archive_memory`, `delete_memory`, `memory_health`, `find_duplicates` |
| History | `record_tool_run`, `record_file_change`, `record_test_result`, `record_decision`, `update_decision_status`, `list_decisions` |
| Checkpoints | `create_checkpoint`, `get_latest_checkpoint`, `list_checkpoints`, `restore_checkpoint`, `rollback_to_checkpoint` |
| Context | `build_context`, `build_fractal_context`, `expand_evidence` |
| Maintenance | `compact_memory`, `start_compaction`, `compaction_status`, `cancel_compaction`, `verify_store` |
| Optional AIWG | `aiwg_sync` |

Resources: `fracktal://projects`,
`fracktal://project/{project_id}/working-set`,
`fracktal://project/{project_id}/context`.

## Measured status (0.1.0-beta.2, Phase 15)

- **Tests**: 155 passed, 1 skipped locally on Python 3.12 (the skip is the
  original optional plotly notebook test; brotli/zstandard installed as in
  CI). Phase 15 adds `tests/test_phase15_intelligence.py` (10 tests) covering
  Atlas real relationships and filters, Context Inspector budgets/reasons/
  side effects, Fractal Explorer SHA-256 reconstruction, deterministic
  briefing with evidence links, session replay, checkpoint preview/restore
  backup, agent status truthfulness, transfer encryption/conflicts and new
  desktop routes/offline assets.
- **Command Center**: all 14 views inspected in running headless Chromium at
  1440×980 and mobile 430×900 with 0 console or page errors; 15 actual
  screenshots in `docs/screenshots/phase15/`. Iterations fixed brand clipping,
  Atlas label collisions and legend alignment, honest agent statuses, default
  project selection, fractal inline SHA verification and timeline compare.
- **Scalability** (`benchmarks/scale_phase15.py`, 1k/10k/100k synthetic
  memories, fresh subprocess each): 100k search median **61.6 ms** / p95
  **92.2 ms**; Atlas **15.5 ms** and bounded to 441 nodes (truncated);
  session restoration **104.8 ms**; standard/fractal context **367.9 / 582.2
  ms**; health **1.95 s**; retention dry run **564.4 ms**; DB 185.8 MB. Found
  and fixed a real bottleneck: `memory_health` at 1,000 records dropped from
  about 17 s to **0.51 s** by computing token sets once per record instead of
  per pair.
- **Cross-machine continuity**: `scripts/demo_cross_machine.py` passed 9/9
  steps with two independent local stores (labelled simulated two-node demo,
  **not** physical CyberGeek/KAMRUI): encrypted export, inspect, import,
  hash match, progress on B, transfer back, duplicate/interrupted/corrupted/
  wrong-passphrase rejection and conflict policies skip/keep-both/fail.
- **Physical hardware**: **blocked from this VM**. CyberGeek and KAMRUI are
  unreachable (no SSH keys, no host resolution, no remote env). Executable
  scripts `scripts/qualify_cybergeek.ps1` and `scripts/qualify_kamrui.sh` are
  provided; see `docs/beta/physical_qualification.md`. CI is not substituted
  for physical results.
- **Real-agent evaluation**: **not run**. No Freebuff CLI, Codex, Claude Code,
  Cursor, Ollama or model API keys exist here. No task success or measured
  end-to-end token savings are claimed; token values remain estimates.
- **Daily-driver**: Phase 15 decisions, progress, failures, benchmarks, tests
  and a checkpoint were recorded in Fracktal; recovery was verified in a fresh
  Python process (`docs/beta/daily_driver_demo.json`).
- **Packages**: beta.2 wheel, sdist, docs bundle and Linux package in `dist/`
  with `SHA256SUMS.txt`; Windows beta.2 exe, installer and portable zip are
  built by CI `windows-standalone`.
- **Not measured**: physical CyberGeek/KAMRUI results, real-agent task success
  and actual input/output tokens, end-to-end video recording (no screen
  recorder here; actual screenshots are provided), signed Windows binaries.

Details and raw data: [acceptance report](docs/beta/acceptance_report.md),
[validation_results.json](docs/validation_results.json),
[agent_eval_dryrun.json](docs/agent_eval_dryrun.json).

## Brand and attribution

Fracktal is developed and published by Larity Labs. The canonical visual
identity (logo, icon, favicon, wordmark, social preview) lives in
[`branding/`](branding) and is bundled in the desktop app and executables.
Fracktal MCP stays the technical package and integration name.

Fracktal and the FRSOE research paper were originally published under Betti
Labs. That historical attribution, contributor credits and the MIT license
(Copyright (c) 2024 Gregory Betti - Betti Labs) are preserved. See [NOTICE](NOTICE).

## Preserved fractal compression research (Phase 6–12)

The FRK3 fractal archive engine, fractal context builder, ablations and raw
results are preserved unchanged. Summary from `docs/compression_report.md`:
on `agent_memory@1mb` fractal hybrid is 133,833 B (7.84×) — 36.8% smaller than
a practical 512 KB block archive, 71–79% smaller than per-record/dictionary
baselines, but 2.2% larger than whole-archive Brotli; at 10 MB quick mode it
beats the block archive on 7/9 corpora but loses to the best whole-archive
codec on all 9. Compression is available on demand (`fracktal compact`,
`fracktal jobs start`, desktop) and never blocks normal writes.

## Documentation

- Beta guides: [index](docs/beta/README.md) · [quick start](docs/beta/quickstart.md)
  · [agent compatibility](docs/beta/agent_compatibility.md)
  · [troubleshooting](docs/beta/troubleshooting.md)
  · [backup & recovery](docs/beta/backup_recovery.md)
  · [build & checksums](docs/beta/build.md)
  · [third-party licenses](docs/beta/third_party_licenses.md)
  · [release notes](docs/beta/release_notes.md)
  · [Phase 15 acceptance report](docs/beta/phase15_acceptance_report.md)
  · [physical qualification](docs/beta/physical_qualification.md)
  · [cross-machine continuity](docs/beta/cross_machine_continuity.md)
  · [performance & scalability](docs/beta/performance_scalability.md)
  · [onboarding other projects](docs/beta/onboarding_other_projects.md)
- [Dogfooding workflow](docs/dogfooding.md) ·
  [Agent evaluation harness](benchmarks/agent_eval/README.md)
- [Architecture](docs/architecture.md) · [Security](docs/security.md)
- [Compression research](docs/compression_report.md) ·
  [Benchmark methodology](docs/benchmark_methodology.md) ·
  [Validation report](docs/validation_report.md) ·
  [AIWG integration](docs/aiwg_integration.md) ·
  [Migration guide](docs/migration_guide.md)

## Reproduce

```bash
.venv/bin/python -m pytest -q
.venv/bin/python benchmarks/validation.py --work-dir /tmp/val_work --output docs/validation_results.json
.venv/bin/python benchmarks/agent_eval/run_agent_eval.py --dry-run --output docs/agent_eval_dryrun.json
.venv/bin/python scripts/build_release.py
.venv/bin/python scripts/seed_phase15_demo.py /tmp/fracktal_phase15_demo.sqlite
.venv/bin/python scripts/capture_phase15_screenshots.py "<desktop token URL>" docs/screenshots/phase15
.venv/bin/python benchmarks/scale_phase15.py
.venv/bin/python scripts/demo_cross_machine.py
.venv/bin/python scripts/demo_daily_driver.py
```

Real agent evaluation needs a model. Follow `benchmarks/agent_eval/README.md`
(Ollama or an OpenAI-compatible endpoint) on your machine; dry-run output is
never agent performance.
