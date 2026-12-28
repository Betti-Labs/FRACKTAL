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
