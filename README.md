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
- **Private beta 0.1.0-beta.3** (`0.1.0b3`). The repository MIT license is
  unchanged.

| Product identity | |
| --- | --- |
| Product name | Fracktal |
| Developer and publisher | Larity Labs |
| Tagline | Infinite projects. Finite context. |
| Category | Local-first persistent memory infrastructure for AI agents |
| Research foundation | Recursive fractal information representation and efficient context retrieval |
| Technical package | `fracktal-mcp` (Fracktal MCP) |

![Fracktal Intelligence Command Center dashboard, Larity Labs palette (Phase 17)](docs/screenshots/phase17/dashboard.png)

Phase 17 screenshots (running app, seeded demo data, 15 views, 0 browser
errors): [Memory Atlas](docs/screenshots/phase17/atlas.png),
[Context Inspector](docs/screenshots/phase17/context.png),
[Fractal Explorer](docs/screenshots/phase17/fractal.png),
[Project Briefing](docs/screenshots/phase17/briefing.png),
[Diagnostics](docs/screenshots/phase17/diagnostics.png),
[Continuity](docs/screenshots/phase17/continuity.png),
[mobile dashboard](docs/screenshots/phase17/mobile-dashboard.png).

## Quick start

Requirements: Python 3.11 or 3.12 on Windows 10/11 x64 or Linux. No Docker.

Windows PowerShell (source checkout):

```powershell
git clone https://github.com/LarityLabs/FRACKTAL.git
cd FRACKTAL
git checkout freebuff/fracktal-mcp-production-revival-plan
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 `
  -ProjectDir C:\src\my-project -ProjectId my-project -Agent claude_code
```

Linux:

```bash
git clone https://github.com/LarityLabs/FRACKTAL.git
cd FRACKTAL
git checkout freebuff/fracktal-mcp-production-revival-plan
./scripts/install.sh ~/src/my-project claude_code
```

Or from the beta wheel (`fracktal_mcp-0.1.0b3-py3-none-any.whl`):

```bash
python -m venv ~/.fracktal/venv
PY=~/.fracktal/venv/bin/python
$PY -m pip install ./fracktal_mcp-0.1.0b3-py3-none-any.whl zstandard brotli
$PY -m fracktal.cli setup --project-dir ~/src/my-project --project-id my-project --agent claude_code
$PY -m fracktal.cli test-connection
```

Then open the project in your agent and work. Connect more agents with
`fracktal connect --agent codex|cursor|freebuff`. Open the dashboard with
`fracktal desktop`.

> Repository note: Fracktal now lives at `github.com/LarityLabs/FRACKTAL`.
> The old `Betti-Labs/FRACKTAL` URL redirects to the same repository ID
> (`1030332947`). See [repository migration](docs/beta/repository_transfer.md).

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

## Measured status (0.1.0-beta.3, Phase 16–17)

- **Repository migration**: `LarityLabs/FRACKTAL` (ID 1030332947) is canonical.
  Active links, package metadata, installer URL and issue templates now use it.
- **Concurrency (Phase 17, Windows 16 CPU / 29.6 GB RAM)**: with one OS process
  per simulated client, **1 to 128 clients had 0 errors, 0 database-lock
  errors and 0 lost acknowledged writes**. At 128 clients: 768 operations,
  55.7 ops/s, median 489 ms, p95 2.42 s. At 256 clients: 69.9 ops/s, p95
  7.46 s, 1 busy error. At 500 and 1,000 clients the store returns explicit
  retryable `StoreBusyError` rejections and some busy errors instead of
  hanging; 0 acknowledged writes were lost. Phase 16's single-process thread
  harness spent most of its time on Python GIL contention; see
  `docs/beta/stress_phase17.md` for both datasets.
- **Million-record qualification**: see `docs/beta/stress_phase17.md` for the
  measured per-operation timings and status.
- **CI**: run `52536394592` on `d50a041` passed all jobs: Linux and Windows
  Python 3.11/3.12 tests (203 passed, 1 skipped each) and the Windows
  standalone build (wheel, exe smoke test, installer, silent install,
  uninstall, portable ZIP, SHA-256 checksums). Windows binaries are unsigned.
- **Phase 18B Universal Persistent Intelligence**: `fracktal integrate discover|status|doctor|repair|all` and per-client `integrate codex|claude|freebuff|cursor|aiwg|muse` manage safe, reversible configuration; `fracktal lifecycle` and 8 MCP tools provide the consolidated task lifecycle; AIWG root `AIWG.md`/`WORKSPACE.md` import with provenance; stable project identity with optional branch isolation; cached context compiler (warm median ~1.65 ms); desktop Integration Center; 112 invalidation + 124 loop evaluation scenarios. Report: `docs/beta/phase18b_acceptance_report.md`; compatibility: `docs/beta/compatibility_matrix.md`. Controlled real-agent experiments, real Muse integration and physical hardware qualification remain unverified.
- **Phase 18 Development Convergence Engine**: `fracktal convergence` CLI actions and MCP tools cover mission, verified capabilities, evidence invalidation, incremental verification, failed approaches, loop detection, completion readiness and task-aware context. `fracktal integrate aiwg` enables safe reversible AIWG onboarding. The desktop app has a new **Convergence** view. Controlled experiment results: `docs/beta/phase18_results.json`; report: `docs/beta/phase18_acceptance_report.md`. Real-agent experiments and physical KAMRUI qualification are still unrun and are not claimed.
- **Screenshots**: Phase 17 and Phase 18 Larity Labs screenshots are in `docs/screenshots/phase17/` and `docs/screenshots/phase18/` (25 images in Phase 18, 0 console/page errors; Convergence Center captured from the running app).

- **Performance** (`benchmarks/phase16_perf.py`, 1k/10k/100k synthetic
  records, fresh process per size; raw data in
  `docs/beta/phase16_performance.json`, report in
  `docs/beta/phase16_performance.md`): at 100k, search median **14.18 ms**
  cold / **0.88 ms** warm (p95 56.83 ms — misses the 20 ms goal on common
  single-token queries); standard context **27.99 ms**; fractal context
  **32.75 ms**; session restore **1.81 ms**; cached memory health **0.65 ms**
  (cold 766.5 ms — misses the 100 ms goal); retention dry run 98.9 ms;
  interactive RSS **96.8 MB**; streaming export 100,005 records with **0.0 MB**
  RSS growth (3.97 s, slower than the old 2.57 s in-memory export).
  Phase 15 baseline in `docs/beta/performance_scalability.json`.
- **Transfer security**: format v2 encrypts with AES-256-GCM + scrypt
  (PBKDF2 option), random 96-bit nonce, header AAD, no plaintext metadata in
  encrypted envelopes; legacy v1 files still decrypt; see
  `docs/beta/security_phase16.md` and `tests/test_phase16_transfer_security.py`.
- **Diagnostics Center**: Quick / Standard / Advanced presets, explicit
  confirmation for heavy tests, resource estimates, cancel, history and
  report export (`fracktal/diagnostics.py`, `tests/test_phase16_diagnostics.py`).
- **Stress testing**: `benchmarks/stress_phase16/` toolkit and
  `docs/beta/stress_phase16.md` (largest completed scale and limits are listed
  there; 10M records did not fit on this VM disk).
- **Branding**: Larity Labs palette and typography in `style.css`, charts and
  assets. Phase 16 browser screenshots were **not recaptured** in this VM
  because the headless Chromium system libraries were unavailable; the
  screenshots in `docs/screenshots/phase15/` show the Phase 15 (blue) theme.
- **Physical hardware and real agents**: still **blocked** from this VM. No
  physical CyberGeek/KAMRUI results and no measured real-agent task success or
  token counts are claimed. `scripts/run_real_agent_eval.py` wrote
  `docs/beta/real_agent_eval_phase16.json` with `status: blocked`.
- **Repository transfer**: still under `LarityLabs/FRACKTAL`;
  `laritylabs/FRACKTAL` returns 404 and no admin authorization is available.
- **Packages**: beta.3 wheel, sdist, docs bundle, Linux package and
  qualification bundle in `dist/` with `SHA256SUMS.txt`; Windows beta.3
  installer and portable zip are built by CI `windows-standalone`.

Details and raw data: [Phase 16 acceptance report](docs/beta/phase16_acceptance_report.md),
[performance_scalability.json](docs/beta/performance_scalability.json),
[phase16_performance.json](docs/beta/phase16_performance.json).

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
  · [Phase 18B acceptance report](docs/beta/phase18b_acceptance_report.md)
  · [compatibility matrix](docs/beta/compatibility_matrix.md)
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
