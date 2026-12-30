# Progress ledger — FRACKTAL MCP revival

Each entry is evidence-based. Full detail: `docs/modernization_report.md`,
`docs/validation_report.md`, `docs/validation_results.json`.

## Phase 1 — Forensic audit

| Item | Status | Evidence |
|------|--------|----------|
| Repository cloned, full inspection | done | all 40 files read; original git history preserved |
| Original test suite | done | Python 3.12.3: 32 passed, 1 skipped (plotly missing) |
| Original deterministic benchmark | done | no lossless failures; 130.9 memories/s; MRR 0.833 vs BM25 0.75 on 5 records (too small for general claims) |
| Original stress test (100 records) | done | 0 integrity errors |
| Storage overhead of original MCP store | done | 20,652 raw bytes -> 8,848,536 codex bytes + 302,402 index = 428x expansion |
| MCP SDK compatibility | done | imports `mcp.server.fastmcp`, removed in SDK 2.4.1; server fails to start |
| Deterministic symbols | done | original `hash()`-based symbol IDs depend on `PYTHONHASHSEED` |
| CLI analyze crash | done | reads missing `structural_entropy` key |
| README claims vs reality | done | codex stores chunks verbatim; ratio was chars/rows, not bytes; no byte compression |
| Concurrency | done | unlocked read-modify-write of `index.json` loses concurrent writes |
| Packaging | done | `mcp_server` not a package; `fracktal-mcp` entry missing; example imported missing `frsoe` |

## Phase 2 — Modernization

| Item | Status | Evidence |
|------|--------|----------|
| MCP server on current SDK/spec | done | `MCPServer`, MCP SDK 2.4.1, protocol 2026-07-28; 20 tools, 3 resources, stdio + streamable HTTP; tool/resource test passes |
| SQLite WAL store (crash-safe, multi-process) | done | `fracktal/store.py`; concurrency + crash tests pass |
| Lossless byte compression + SHA-256 verification | done | zlib + SHA-256; 174/174 lossless; tamper test raises `IntegrityError` |
| Deterministic symbolic fingerprints | done | SHA-256 symbols, subprocess test with different hash seed passes |
| Reversible checkpoints + decision tracking + execution history | done | checkpoint chain, restore/rollback, supersede chain, tool/diff/test events; tests pass |
| Selective context retrieval | done | `build_context` hard token budget; tests verify `used_tokens <= budget` |
| Isolated + shared memory for concurrent agents | done | 4-process test: 120/120 records, 0 errors, private isolation ok |
| Legacy migration | done | `import_legacy_dir`, `fracktal migrate`; unit test passes |
| Optional embeddings | unfinished | Code path present; no model available, not verified. Off by default |

## Phase 3 — AIWG interoperability

| Item | Status | Evidence |
|------|--------|----------|
| AIWG investigation | done | public docs: `.aiwg/` artifact area, workflow/governance layer |
| Design + optional adapter | done | `fracktal/aiwg.py` + CLI; import/status/export tested on a temp `.aiwg/` tree; no AIWG dependency |
| Live run with real AIWG | unfinished | not run against the AIWG CLI in this environment |

## Phase 4 — Experimental validation

| Item | Status | Evidence |
|------|--------|----------|
| Realistic multi-session workload benchmark | done | `benchmarks/validation.py`: 174 events, 12 sessions, 5 tasks |
| Token consumption | done | full history 17,786 vs 799 tokens (budget 800, -95.5%); 1,144 file memory (-93.6%); 1,007 legacy (-94.3%) |
| Storage | done | new DB 475,136 bytes; legacy 19,599,315 bytes (41x smaller); raw JSON 80,091 bytes |
| Context recovery accuracy | done (limited) | fact coverage 1.00 for every strategy; workload too easy to separate strategies |
| Retrieval latency | done | build_context median 16.4 ms; retrieve event mean 0.58 ms |
| Agent task completion rates (real LLM) | unfinished | no local LLM in environment; harness option exists; not fabricated |
| Cross-session continuity | done | fresh process recovered checkpoint, decisions, root cause |
| Concurrent agent reliability | done | 0 lost writes, 0 errors, isolation ok |
| Compression/decompression overhead | done | zlib 0.027 ms compress / 0.007 ms decompress per event; store mean 12.84 ms, retrieve mean 0.58 ms |
| RAM | done (partial) | RSS dominated by numpy/pandas import (~107 MB all strategies); traced peak legacy 3.7 MB vs new 0.4 MB |

## Phase 5 — Production readiness

| Item | Status | Evidence |
|------|--------|----------|
| Install docs (Windows/Linux), config examples | done | `docs/install.md`, `examples/mcp_config*.json` |
| Documentation | done | README, mcp_usage, aiwg_integration, validation report, final report |
| Automated tests | done at Phase 5 | `python -m pytest`: 47 passed, 1 skipped (Phase 6 freeze; 81 passed, 1 skipped after Phase 7–12 and audit fixes) |
| Reproducible benchmarks | done | `python benchmarks/validation.py`; raw JSON results saved |
| Preserved original implementation | done | legacy store, legacy server, original engine and tests unchanged |
| Final report | done | `docs/modernization_report.md` |

## Phase 6 — Independent audit and frozen baseline

| Item | Status | Evidence |
|------|--------|----------|
| Re-run all tests | done | 47 passed, 1 skipped at freeze; baseline saved |
| 41x legacy storage reduction | verified | new SQLite 475,136 B vs legacy 19,578,195 B = 41.2x; raw JSON 80,091 B |
| 1.518x content compression | verified | 47,029 raw / 30,975 zlib stored bytes |
| 95.5% context token reduction | verified | full history 17,786 -> context 799 at budget 800 |
| Lossless recovery / concurrency / crash / checkpoint / isolation / latency / MCP | verified | 174/174 records, 120/120 writes 0 errors, 130 records recovered, MCP SDK 2.4.1 tests pass |
| Frozen baseline | done | `benchmarks/baselines/phase6_baseline.json`, dataset sha256 in file, revision 596db42 |
| Git checkpoint | done | commit `4d62f0b` on dev branch, frozen baseline committed |

## Phase 7 — Genuine fractal compression

| Item | Status | Evidence |
|------|--------|----------|
| Research + implementation | done | `fracktal/fractal.py` FRK3: CDC, SHA-256 dedup, Re-Pair DAG rules, templates, adaptive selection, hybrid blocks, compressed header |
| Safety safeguards | done | cycles/forward refs/depth/slice bounds/block+stream+expand limits/truncation/digest tamper tests in `tests/test_fractal.py` (14 tests) |
| Deterministic SHA-256 reconstruction | done | per-record SHA-256 checked on every decode; determinism test; 0 verification failures across all benchmark methods/corpora |
| Adaptive selector (raw/conv/dedup/delta/fractal/hybrid) | partial/implemented as raw/inline/graph/template + block codec selector; delta encoding not implemented | selector code + ablations; delta encoding listed as not built |
| Store integration + overhead accounting | done | `compact_project` skips if not smaller; all bytes counted in benchmark; CLI `compact`, MCP `compact_memory` |
| Structural reuse across levels | measured, modest | 1 MB: 580 chunks, 7 rules depth 2, 11 templates; 10 MB agent_memory: 4,692 chunks, 86 rules depth 3, 199 templates / 3,975 instances |

## Phase 8 — Compression research and benchmarking

| Item | Status | Evidence |
|------|--------|----------|
| Corpora + benchmark suite | done | `benchmarks/corpora.py`, `benchmarks/compression_bench.py`; 9 corpora, 15 methods, ablations |
| 1 MB full matrix | done | all corpora/methods; `docs/compression_results.json` |
| 10 MB | complete (quick mode) | all 9 corpora; `docs/compression_results_10mb.json` + `agent_memory` file; fractal loses to best whole codec on all 9 (+0.1% to +48.9%), beats block archive on 7/8 (27–49% on json/self_similar/docs; 0.2% larger on source_code) |
| 100 MB / 1 GB | not run | documented time/RAM limits; CLI supports sizes |
| 20% target vs strongest practical baseline | met vs practical block/per-record/dictionary baselines (36.8% vs block archive on agent_memory@1mb); NOT met vs whole-archive Brotli (+2.2%) | `docs/compression_report.md` |
| Ablations | done | adaptive selection saves 3-17 KB; templates drive self_similar/docs gains (+11–15% when disabled); Re-Pair rules within ±62 bytes on most 1 MB corpora; pure structural loses badly |
| Throughput/RAM/random access | measured; encode slow | 7-10 s/MB level 19, 61 s/10 MB quick; traced peak 4.4-6.4 MB/MB; random access 0.007-0.53 ms |

## Phase 9 — Fractal context intelligence

| Item | Status | Evidence |
|------|--------|----------|
| Hierarchical retrieval + recursive expansion | done | `fracktal/context.py`: cards + references + `expand_evidence` exact retrieval |
| Structural relevance / dependency / supersession | done | card roles, dependency_ids, supersedes chains, superseded history markers |
| Project/task/session/continuity, shared/private | done | store filters + agent isolation test; checkpoint prioritized |
| Duplicate elimination | done | normalized skeleton grouping with occurrence lists (3 merged in benchmark) |
| Token-budget aware, outline/expanded, evidence trace | done | `build_fractal_context` modes, critical overflow reporting, evidence IDs; 8 tests pass |
| Model-readable content + exact token accounting | done | all included content expanded as text; tokens `ceil(chars/4)`; never opaque bytes |
| Critical items not silently discarded | done | critical reserve + `represented_by_reference`/`overflow` fields; test at budget 60 |
| Evaluation | partial | context_bench: no token reduction vs old builder measured; real agent evaluation unrun |

## Phase 10 — Real agentic coding validation

| Item | Status | Evidence |
|------|--------|----------|
| Harness conditions A-F | done | `benchmarks/agent_eval/run_agent_eval.py`, 6 conditions |
| Realistic + held-out tasks, objective tests | done | 4 tasks (bug fix, superseded decision, failed approach, interrupted resume held out); dry run confirms tests fail pre-fix/pass with reference |
| Metrics | implemented | completion, tokens, tool calls, wall time, repeated failing test signatures, interruption recovery, acceptance test names, cost |
| Real LLM measurements | **not run** | no LLM/Ollama in environment; `docs/agent_eval_dryrun.json` status `not_run_no_model`; instructions provided |

## Phase 11 — AIWG, Windows and production integration

| Item | Status | Evidence |
|------|--------|----------|
| Real AIWG validation | done against repo fixtures + built CLI `aiwg init` (2026.12.6) | 13 artifacts lossless import, incremental sync, status, export not reimported, Unicode path; fixed `.aiwg/aiwg.config` gap; `docs/aiwg_validation_results.json` |
| Decision/evidence/checkpoint/handoff/export | done | export working-set contains active decision + checkpoint; fractal context after AIWG import |
| Fracktal usable without AIWG | done | adapter optional; tests run without AIWG package |
| Client config examples | done | `examples/clients/` (Freebuff, Claude Code, Codex, Cursor, Windows) |
| Windows compatibility | configured, **pending CI run** | `tests/test_platform.py` (Unicode paths, WAL, backup/restore, concurrent processes), `scripts/install.ps1`, `.github/workflows/ci.yml` ubuntu+windows matrix; not executed on Windows here |
| Onboarding | done | `fracktal init`, install scripts, README quick start |

## Phase 12 — Production qualification and release preparation

| Item | Status | Evidence |
|------|--------|----------|
| Independent final review | done (separate reviewer pass + fixes) | found/fixed concurrent compaction data loss, untrusted header limit escalation/Brotli cap, context dependency IDs/stale decision leakage, harness metrics, install scripts, AIWG tautologies; 7 regression tests in `tests/test_security_regressions.py`; `docs/release_notes.md` §8b |
| Integrity/isolation/concurrency/malformed/resource safety/recursive refs | done | `tests/test_fractal.py`, `tests/test_store.py`, `tests/test_platform.py`, `tests/test_context.py` |
| Backup/restore, migration, MCP compat | done | platform tests, migration guide, MCP integration test |
| Local HTTP secure default | done | default stdio; HTTP binds 127.0.0.1; documented in security.md |
| Docs updated | done | README, PROGRESS_LEDGER, architecture, security, compression report, benchmark methodology, validation report, Windows/Linux install, AIWG guide, mcp usage, migration guide, release notes |
| Raw machine-readable results | done | `docs/compression_results*.json`, `context_bench_results.json`, `agent_eval_dryrun.json`, `aiwg_validation_results.json`, `validation_results.json`, `benchmarks/baselines/phase6_baseline.json` |
| Comparison table + reproduce commands | done | `docs/release_notes.md`, README, compression report |
| Push to main | **not done (blocked)** | real LLM eval unavailable, Windows CI pending, 100 MB/1 GB unrun; dev branch retained per instructions |

## Phase 13 — Productization and private beta (0.1.0-beta.1)

Experimental compression research deprioritized; FRK3 engine and all Phase 6–12
artifacts preserved. Branch `freebuff/f9c4d2fb99edf1fb7950a9fe`; `main` untouched.

| Item | Status | Evidence |
|------|--------|----------|
| CI audit of previous commit | done | `5b3d9e5` CI: Linux jobs passed; Windows jobs passed all tests but failed validation smoke because the RAM probe imported POSIX-only `resource`. Fixed with portable peak-RSS probe. |
| Session continuity | done | `fracktal/session.py`, MCP `session_start`/`session_end`, `fracktal/hooks.py`; pack restores checkpoint/tasks/decisions/constraints/failed approaches/questions/recent changes; untrusted `<memory>` wrapper with breakout escaping. |
| Agent compatibility | done for config/hooks (app flows unverified) | Claude Code `.mcp.json` + `.claude/settings.json` hooks + `CLAUDE.md`; Codex `.codex/config.toml` + `.codex/hooks.json` + `AGENTS.md`; Cursor `.cursor/mcp.json` + `.cursor/hooks.json` + `.cursor/rules/fracktal.mdc`; Freebuff `.agents/mcp.json` + `AGENTS.md` (no session hooks by client design). Real MCP handshake: 35 tools. |
| Windows-first install | done (Linux timed; Windows CI verified) | `fracktal setup/connect/disconnect/diagnostics/upgrade/test-connection`; backups + merge without clobbering; `scripts/install.ps1`/`install.sh` updated. Linux fresh install → setup → connection 64.5 s. Windows CI smoke passes. |
| Memory lifecycle | done | `fracktal/lifecycle.py`: types, importance heuristic, exact/near duplicates, contradiction candidates, stale detection, archive/restore, audited delete, archive-only retention, JSON export/import with SHA-256, permissions. 24 product tests. |
| Background compaction | done | separate worker process, progress, cancel, interrupted recovery; concurrent writes continue; tested. |
| Fracktal Desktop | done (Linux headless verified) | stdlib local server, loopback + token + CSRF + CSP; 6 views; offline assets; 16 tests; 9 screenshots; headless Chromium 0 errors. Windows browser not viewed. |
| Agent evaluation suite | expanded, real LLM **not run** | 24 scenarios (13 calibration, 11 held-out), conditions A–F, tokenizer-aware counting, write/retrieval/expansion overhead, recovery accuracy, repeated mistakes, two-agent handoff; dry run status `not_run_no_model`; exact commands in README. |
| Dogfooding | workflow + Fracktal MCP run | `docs/dogfooding.md`; this repo dry-run + import: 43 files, 395 sections, re-run 0 imported / 395 duplicates (`docs/dogfooding_fracktal_mcp.json`). LARI/GreyFrame/SymGo/Fracktal OS not present here. |
| Security review | done (automated + tests) | concurrency/crash/compaction, integrity, isolation, permissions, malformed inputs, prompt-injection wrapper, desktop auth/Host/Origin/CSRF/path checks, backup validation, safe uninstall/upgrade. Independent audit pending/see final review note. |
| Beta packaging | done | wheel + sdist + docs bundle + `SHA256SUMS.txt` + manifest via `scripts/build_release.py`; standalone PyInstaller spec present, executable **not built** (build VM lacks shared libpython); Windows build instructions documented. |
| Docs | done | `docs/beta/*` (quickstart, Windows/Linux install, compatibility, troubleshooting, limitations, backup, build, licenses, acceptance report, release notes, feedback/bug templates); README, CHANGELOG, ledger, `docs/dogfooding.md`. |
| Tests | done | **124 passed, 1 skipped** locally (81 previous preserved; 19 new product + 16 desktop + 12 eval suite). |
| CI | **passed** | Run 52335785617 on `b0081b5`: all 4 jobs success — ubuntu-latest and windows-latest, Python 3.11 and 3.12 — full tests, CLI smoke, eval dry run, product smoke (setup/hooks/import/MCP handshake), validation harness. |
| Acceptance outcomes | measured | See `docs/beta/acceptance_report.md`: 120/120 writes, crash integrity ok, `build_context` median 30–32 ms / p95 49 ms; `build_fractal_context` median 199 ms exceeds 100 ms target; token reduction and task success remain unmeasured without an LLM. |
| Push to main / public release | **not done** | dev branch retained; private beta readiness depends on real-agent evaluation and physical Windows verification. |

## Phase 14 — Larity Labs rebranding and private beta qualification

Branch `freebuff/f9c4d2fb99edf1fb7950a9fe`; `main` untouched.

| Item | Status | Evidence |
|------|--------|----------|
| Product identity / brand migration | done | Larity Labs metadata (`setup.py`, `fracktal/__init__.py`), desktop titles, About card, installer, README, docs, GitHub templates, `SECURITY.md`, `NOTICE`; historical Betti Labs attribution and MIT license preserved; `branding/` assets generated by `scripts/generate_brand_assets.py`; screenshots regenerated incl. `desktop-about.png`. |
| Repository transfer | **blocked (admin)** | `github.com/laritylabs` verified as the Larity Labs organization; `laritylabs/FRACKTAL` does not exist yet; exact steps and checklist in `docs/beta/repository_transfer.md`; URLs kept as `Betti-Labs/FRACKTAL` until transfer is confirmed. |
| CI reliability | root cause fixed | Intermittent compaction failure reproduced: CAS loser re-read current inline bytes after encoding and returned "archive is not smaller" instead of retry conflict. Fixed in `store.compact_project` with snapshot rows; deterministic regression test; active-job dedupe inside `BEGIN IMMEDIATE`; guarded cancel/status transitions; randomized concurrency/backup/lifecycle/permission tests in `tests/test_reliability_phase14.py`; 10x focused race loop passed. |
| Interactive performance | done | `build_fractal_context` 198.9/506.1 ms → **35.8/56.2 ms** median/p95; `session_start` with query 101.4/218.0 ms → **35.3/71.1 ms**; no-query 7.5/27.5 ms; `build_context_800` 24.8/44.6 ms. `benchmarks/interactive_perf.py`, `docs/beta/interactive_perf_results.json`. |
| Windows standalone | built in CI; see acceptance report | PyInstaller exe + Inno Setup installer + portable zip + `SHA256SUMS-windows.txt` in CI job `windows-standalone`; exe smoke tests (version/setup/diagnostics/test-connection) pass; silent install/uninstall tested; unsigned (SmartScreen documented). FRSOE imports are lazy so the exe needs no pandas/numpy. |
| Onboarding wizard | done | `fracktal onboard` 7 steps (install, project, agent, import, connect, verify, begin); tests in `tests/test_phase14_product.py`; Fracktal first in `docs/dogfooding.md`; other repos not modified. |
| Real-agent qualification | **not run (blocked: no agents/model here)** | 24 scenarios (11 held-out) harness preserved; Freebuff skill/instructions in `agent_packs/freebuff/`; Windows runner `scripts/qualify_windows.ps1`; guide `docs/beta/real_agent_qualification.md`. No real task-success or token-savings numbers claimed. |
| Private beta artifacts | done | `dist/`: wheel, sdist, docs bundle, Linux package (`fracktal-0.1.0-beta.1-linux-x86_64.tar.gz`), `SHA256SUMS.txt`, `release_manifest.json`; fresh venv wheel install verified; Windows artifacts come from CI `fracktal-windows-standalone`. |
| Tests | done | Full suite + new regression tests; see acceptance report for the final count. |
| Push to main / public release | **not done** | real-agent qualification, physical Windows check and code signing remain; beta branch only. |

## Phase 15 — Intelligence Command Center, physical qualification, daily-driver beta

Branch `freebuff/f9c4d2fb99edf1fb7950a9fe`; `main` untouched. Package `0.1.0b2`.

| Item | Status | Evidence |
|------|--------|----------|
| Command Center redesign | done | New offline UI (`index.html`, `style.css`, `core.js`, `views-intel.js`, `views-ops.js`, `app.js`); black/charcoal + cool blue, recursive motif, responsive, reduced motion; all 14 views inspected in headless Chromium at 1440×980 and 430×900 with 0 console/page errors. |
| Memory Atlas | done | `fracktal/intelligence.py`; only stored records and explicit relationships; filters/search/zoom/pan/inspector/evidence links; bounded node budget (441 nodes, truncated at 1k/10k/100k). Fixed label collisions and removed nonexistent project node. |
| Context Inspector | done | Budget/mode/agent controls, selected items with reasons/relevance/evidence, excluded/deferred, overflow warning, duplicate elimination, latency, fractal vs conventional comparison; estimates explicitly separated from measured agent token savings; previews record no stats. |
| Fractal Explorer | done | Real FRK3 header, structure counts, templates, chunks, archive health, per-record reconstruction with SHA-256 verification; fixed inline verification comparing offset instead of digest. |
| Project Intelligence Briefing | done | Deterministic, no LLM; 11 evidence-linked sections; facts vs inferred next actions; missing evidence and stale review candidates; Markdown export. |
| Session Replay + Memory Time Machine | done | Reported activity only; checkpoint preview/compare/restore/rollback; backup before restore/rollback; append-only history; fixed preview to use latest overall checkpoint and exclude its own content event. |
| Agent Command Center | done | Configured vs verified vs active status, assigned projects, session activity, recent operations, checkpoints, context requests, private/shared counts, errors, diagnostics, backup-preserving one-click configuration; real MCP stdio handshake verified (35 tools). |
| Cross-machine continuity | done (simulated two-node demo) | `fracktal/transfer.py` + `fracktal transfer` CLI + Continuity view; PBKDF2/HMAC-SHA256 encrypt-then-MAC or manifest-only; versioned records; duplicate/fast-forward/conflict (`skip`/`keep-both`/`fail`); 9/9 demo steps passed in `docs/beta/cross_machine_demo.json`; physical machines blocked and not claimed. |
| Physical CyberGeek / KAMRUI qualification | **blocked** | No SSH keys/hosts/env in VM. Executable `scripts/qualify_cybergeek.ps1` and `scripts/qualify_kamrui.sh`; blocker and required results in `docs/beta/physical_qualification.md`. CI is not physical evidence. |
| Real-agent qualification | **blocked** | No Freebuff/Codex/Claude Code/Cursor/Ollama/model keys in VM. 24-scenario suite (11 held-out) ready; no task success or measured token savings claimed. |
| Daily-driver integration | done | `scripts/demo_daily_driver.py` → `docs/beta/daily_driver_demo.json`: actual Phase 15 decisions/progress/failures/benchmarks/tests/checkpoint recorded; fresh separate process recovered them (`recovery_ok: true`). Onboarding notes in `docs/beta/onboarding_other_projects.md`; other projects untouched. |
| Performance and scalability | done (optimized) | 1k/10k/100k benchmark in `docs/beta/performance_scalability.json`; 100k search median 61.6 ms / p95 92.2 ms, session restore 104.8 ms, Atlas 15.5 ms bounded; `memory_health` bottleneck fixed (about 17 s → 0.51 s at 1k) via token-set Jaccard; full-history export memory caveat documented. |
| Repository migration | **blocked** | 2026-12-29 API check: `laritylabs/FRACKTAL` 404 (no duplicate), `Betti-Labs/FRACKTAL` 200, no admin auth. Steps in `docs/beta/repository_transfer.md`; URLs unchanged. |
| Demo recording | not produced | No screen recorder in VM; actual screenshots provided; limitation stated. |
| Beta.2 packages | done (local) | `dist/`: wheel, sdist, docs bundle, Linux package, `release_manifest.json`, `SHA256SUMS.txt` verified; Windows exe/installer/portable zip from CI `windows-standalone`. |
| Tests | done | **155 passed, 1 skipped**; 10 new Phase 15 tests in `tests/test_phase15_intelligence.py`; desktop assets syntax-checked. |
| Final report | done | Highlights-first `docs/beta/phase15_acceptance_report.md` with actual screenshots, results, blockers. |
| Push to main / public release | **not done** | Physical hardware and real-agent qualification remain; beta branch only. |

## Phase 16 — Performance, Diagnostics Center, transfer security and beta.3

Branch `freebuff/f9c4d2fb99edf1fb7950a9fe`; `main` untouched. Package `0.1.0b3`.

| Item | Status | Evidence |
|------|--------|----------|
| Larity Labs identity | done (screens not re-reviewed by a human) | `style.css` rewritten to `#050908` / `#00FF66` / `#F0F0E6` / `#344039`; Aptos/Segoe UI, Georgia headings, Cascadia Code labels; blue JS/chart colors replaced; branding assets and installer wizard bitmaps regenerated; `docs/beta/branding.md`; tests `test_desktop.py`, `test_phase14_product.py` pass. |
| Repository transfer | **blocked (admin)** | 2026-12-29 re-check: `laritylabs/FRACKTAL` 404 (no duplicate), `Betti-Labs/FRACKTAL` 200, `gh` missing, no admin auth. Steps in `docs/beta/repository_transfer.md`. |
| Performance freeze + optimization | done (partial targets) | Baseline reproduced in `docs/beta/phase16_baseline_reproduced.json`; optimized results in `docs/beta/phase16_performance.json` and `docs/beta/phase16_performance.md`: 100k search cold median 14.18 ms (p95 56.83 ms, **fail** on common single token), warm 0.88 ms; standard context 27.99 ms; fractal 32.75 ms; session restore 1.81 ms; cached health 0.65 ms (cold 766.5 ms, **not <100 ms**); interactive RSS 96.8 MB; streaming export RSS delta 0.0 MB. |
| Performance tests | done | `tests/test_phase16_perf.py` (9 tests): indexes, planner behavior, filters/visibility/archive, cache generation invalidation, no-FTS fallback, health cache, duplicate/stale contract, export equivalence. |
| Extreme stress testing | in progress / see `stress_phase16.md` | Toolkit `benchmarks/stress_phase16/` + `tests/test_phase16_stress_runner.py`; campaign output `docs/beta/stress_phase16.json`. |
| Physical hardware qualification | **blocked** | No SSH/DNS/remote env in VM. Version bump to `0.1.0b3` in both scripts; `scripts/build_qualification_bundle.py`; no physical result JSON exists or is claimed. |
| Real-agent qualification | **blocked** | `scripts/run_real_agent_eval.py` wrote `docs/beta/real_agent_eval_phase16.json` with `status: blocked` + 96-prompt pack; `scripts/agent_pack/` with secret redaction; no measured task success or tokens claimed. |
| Transfer security audit | done (internal) | AES-256-GCM + scrypt v2 envelope, legacy v1 read path, bounds, AAD, atomic writes; `tests/test_phase16_transfer_security.py` (12 tests); `docs/beta/security_phase16.md`; cross-machine demo 9/9. |
| Diagnostics Center | done | `fracktal/diagnostics.py`, `views-diag.js`, `diag.css`, desktop routes; Quick/Standard/Advanced presets, confirmation for heavy run, cancel, history, report; `tests/test_phase16_diagnostics.py` (9 tests). Browser review pending. |
| Daily-driver / screenshots / acceptance report | see `docs/beta/phase16_acceptance_report.md` | Final status recorded there. |
| Push to main / public release | **not done** | Physical hardware, real-agent and repo transfer remain; beta branch only. |

## Phase 17 — Production hardening, million-memory qualification, private beta

Branch `freebuff/fracktal-mcp-production-revival-plan`; `main` untouched. Package `0.1.0b3`.

| Item | Status | Evidence |
|------|--------|----------|
| Repository migration | done | `LarityLabs/FRACKTAL` (ID 1030332947); old URL redirects to same ID; `origin` set; active docs, metadata, installer URL and issue templates updated; history and Betti Labs attribution preserved; `docs/beta/repository_transfer.md` |
| CI version checks | fixed locally | `.github/workflows/ci.yml` derives package and display versions from `fracktal.__version__` via `scripts/version_info.py`; installer version generated by `scripts/write_iss_version.py`; no hardcoded beta version in workflow. Push pending an authorized `workflow`-scope credential. |
| Write contention | fixed and measured | FIFO per-database write gate, bounded overload (`StoreBusyError`), connection reuse, fast schema startup; 0 errors through 128 independent client processes; 0 lost acknowledged writes and integrity OK at all levels 1–1,000; `docs/beta/stress_phase17.md` |
| Million-record qualification | completed | 1,000,000 physical rows seeded (675 s, 3,422.6 MB); measured in fresh process in 14.46 s total: search median 318.6 ms (target <100 ms not met), standard context 25.3 ms warm / 656 ms cold, fractal 59.4 ms warm / 1,331 ms cold, session 20.6 ms, health 2,612 ms cold, peak RSS 121.6 MB; `docs/beta/phase17_million_measure.json` |
| Health bottleneck | found and fixed | Phase 16 timeout cause: full-row duplicate/stale scans. Schema v6 covering indexes and targeted queries cut duplicates 0.9 s, stale 1.0 s, contradictions 0.6 s; 10M skipped (3.6 GB DB, 27 GB free disk) |
| UI review and screenshots | done | Ran desktop on Windows host with seeded demo data; 15 views captured with 0 console/page errors in `docs/screenshots/phase17/`; palette, typography, mobile layout and diagnostics controls reviewed |
| Security/reliability review | internal, done | `docs/beta/security_phase17.md`; regression tests pass |
| Physical KAMRUI, real-agent evaluation, 72 h soak | not done in this session | No KAMRUI access; no agent CLI/API keys; resumable soak runners prepared; no results claimed |
| CI for Phase 17 | passed | Run `52536394592` on `d50a041`: ubuntu 3.11/3.12 and windows 3.11/3.12 each 203 passed, 1 skipped; Windows standalone job success (exe smoke, Inno Setup installer, silent install `[0.1.0b3]`, diagnostics 0, uninstaller 0, portable ZIP, SHA-256) |
| Push to main | not done | Beta branch only; gates remain open |

## Phase 18 — Development Convergence Engine

Branch `freebuff/fracktal-mcp-production-revival-plan`; `main` untouched. Package `0.1.0b3`. Phase 17 head: `99a1a94`; feature commit `663343f`.

| Item | Status | Evidence |
|------|--------|----------|
| AIWG integration | done, reversible | `fracktal integrate aiwg` (dry-run/export/status/disable); discovery handles Windows `aiwg.cmd` + npm-global; writes only `.aiwg/fracktal/`; real AIWG 2026.11.0 `aiwg init` onboarding + import + working set + config unchanged + clean removal in `docs/beta/phase18_results.json` |
| Schema v7 and convergence engine | done | `fracktal/convergence.py`, `project_missions`, `capabilities`, append-only `evidence`, `project_snapshots`, `snapshot_history`, `failed_approaches`, `loop_interventions`; states, mission, scope, completion; `fracktal convergence` CLI (17 actions), 8 MCP tools |
| Evidence invalidation + incremental plan | done, measured | File/dependency/config/environment/removed-file/explicit invalidation + conservative revalidation for missing inputs and unknown files; fixture 13/13 checks (accuracy 1.0); 6-test fixture, 2 files changed: 2 affected tests recommended, 4 avoided (66.7%), affected-test recall 1.0; release/security and unknown files force full campaign |
| Failed approach and loop detection | done, advisory | `record_failed_approach`/`find_failed_approaches`; deterministic loop rules; labeled fixture precision 1.0 recall 1.0, 4 TP / 0 FP / 0 FN, 5 negative scenarios + 6 template notes 0 flags; fixed template-note false positive found during UI seeding; overrides recorded |
| Task-aware context compiler | done, controlled comparison | Mission/constraints/verified work/failed approaches/changes/unresolved/loop warnings/next action + provenance; fixture 181 estimated tokens, 74.8 ms median, 5/5 critical items vs standard 581 tokens/14.4 ms/0 and fractal 149/27.3/0 (fixture-specific; slower than existing builders) |
| Context efficiency metrics | partial | No estimated savings displayed as measured; token fields unavailable without telemetry; real-agent task completion/tokens/time not run (no supported agent CLI/model key) |
| Desktop Convergence Center | done, reviewed | Existing app extended with 7 tabs and `/api/convergence` + `/api/convergence/override`; 25 screenshots in `docs/screenshots/phase18/`, 0 console/page errors; Mission Control and Loop Inspector visually reviewed |
| Security/correctness | internal review, done | `docs/beta/security_phase18.md`; evidence cannot be self-declared; conservative invalidation; AIWG config untouched; human overrides/scope authority; project isolation; no external calls |
| Self-use | partial | Real development-session usage record in `docs/beta/phase18_self_use.json`; engine used on its own development; Freebuff was not connected to a running MCP server here because local Python lacks `mcp` |
| Physical KAMRUI / CyberGeek qualification | not done | KAMRUI unreachable; no physical result JSON; not claimed |
| Tests | done | `tests/test_phase18_convergence.py`: 14 passed locally; CI run `52598586518` on `663343f`: all 5 jobs success, Ubuntu/Windows 3.11/3.12 each 217 passed, 1 skipped; Windows standalone smoke/install/uninstall/checksums success |
| Report and results | done | `docs/beta/phase18_acceptance_report.md`, `docs/beta/phase18_results.json`, `docs/beta/security_phase18.md`, `docs/aiwg_integration.md`, known limitations updated |
| Push to main / Phase 19 | not done / not proposed | Gates: real-agent experiments and physical qualification remain; no unnecessary next phase proposed |

## Phase 18B — Universal Persistent Intelligence & Development Convergence

Branch `freebuff/fracktal-mcp-production-revival-plan`; `main` untouched. Package `0.1.0b3`. Base Phase 18 head: `52c9697`; implementation `5f157d0`; CI fix `ff82a7f`; documentation/evidence commit follows on the branch.

| Item | Status | Evidence |
|------|--------|----------|
| Universal integration layer | done, safe preview/confirm | `fracktal/integrations.py`; discovery/status/doctor/repair/disconnect/integrate-all; verified writers only; additional clients discovery-only; Muse explicitly unsupported; tests in `tests/test_phase18b_universal.py` |
| Project identity | done | `fracktal/identity.py` Git remote/root revision, worktrees, path normalization, explicit mappings, opt-in branch isolation wired through lifecycle CLI/MCP/hooks; tests pass |
| Consolidated lifecycle contract | done | 8 operations in `fracktal/lifecycle_contract.py`, 8 MCP tools, CLI `fracktal lifecycle`; input-hash idempotency, decision recording, cross-agent restore |
| AIWG deep integration | done | Root `AIWG.md`/`WORKSPACE.md` read-only import with provenance; changed/deleted/renamed status; dry-run disable fixed; installed AIWG 2026.11.0 remains tested target; latest online unchecked |
| Convergence/context | done, measured | Warm cache median 1.65 ms (<25 ms target met), cold 74.8 ms, 5/5 critical items; write invalidation; criteria drift invalidation; docs/config fallback fix; severity/cooldown; predictive prefetch deferred (0.5 accuracy simulated) |
| Evaluations | done, synthetic caveat | 112 invalidation scenarios (98 necessary/14 controls, dev+held-out) accuracy 1.0, missed 0; 124 loop scenarios (62/62) precision/recall 1.0; single synthetic generator limit recorded |
| Desktop | done, reviewed | Integration Center + Convergence enhancements; 8 screenshots desktop/narrow, 0 console/page errors; key views visually reviewed |
| Self-use and independent review | done | `phase18b_self_use.json`; 2 pre-work consultations, 1 read-only subagent review using `restore_session`; 10 substantive findings fixed with regression tests (`security_phase18b.md`) |
| Packaging and upgrade | local built; Windows via CI | Local wheel/sdist/Linux/bundle/qualification bundle built; schema remains v7; upgrade backup test passed locally; Windows exe/installer/portable built and smoke-tested in CI standalone job |
| Tests / CI | passed | Local targeted 28 passed + upgrade test passed; run `52678076624` on `5f157d0`: standalone build success, test jobs failed one new config-state test; fixed in `ff82a7f`; run `52678642140` on `ff82a7f`: all 5 jobs success, 231 passed / 1 skipped per test config, Windows exe/installer/portable smoke success (docs-only follow-up run follows) |
| Not verified | open blockers | Controlled real-agent A/B/C/D + token telemetry, live Codex/Claude Code/Freebuff CLI/Cursor sessions, real Muse integration, physical KAMRUI/CyberGeek qualification; no Phase 19 proposed |
| Report and evidence | done | `docs/beta/phase18b_acceptance_report.md` (38 sections), `compatibility_matrix.md`, `security_phase18b.md`, `phase18b_results.json`, `phase18b_benchmarks.json`, `phase18b_self_use.json`, `phase18b_historical_replay.json`, `docs/screenshots/phase18b/` |
| Push to main | not done | Beta branch only; gate remains open |

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
