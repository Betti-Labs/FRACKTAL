# Experimental validation report

Date: 2026-12-28. Raw data: [`docs/validation_results.json`](validation_results.json).
Reproduce with:

```bash
python benchmarks/validation.py --work-dir .validation_work --output docs/validation_results.json
```

Environment: shared Linux cloud VM, Python 3.12.3, SQLite 3.45.1, MCP Python
SDK 2.4.1. These numbers are from this machine only. They are not a guarantee
for other hardware.

## Workload

One realistic multi-session software and research project:

- 12 sessions, 174 events, 7 event types (code diffs, CI/tool logs, test
  results, experiment notes, plan updates, one decision, 12 checkpoints).
- Raw content: 47,117 bytes. Raw JSON metadata + content: 80,091 bytes.
- 5 tasks ask for facts recorded early in the history or in the latest
  checkpoint (root cause of a failing auth test, a storage decision, a cache
  flag condition, next steps, a migration script name).

The data is generated synthetically from realistic templates. It is not copied
from a real user's history. See "Limits" below.

## Storage

| Storage form | Bytes | Size vs raw JSON |
|--------------|------:|-----------------:|
| Raw JSON (metadata + content) | 80,091 | 1.00x |
| Conventional markdown files + index | 72,333 | 0.90x |
| Legacy FRACKTAL JSON codex store | 19,599,315 | 244.71x |
| New FRACKTAL SQLite store | 475,136 | 5.93x |

- New store content compression (zlib, level 6): **1.518x** on real text with
  many unique identifiers. The old codex did not compress content at all.
- The new database is **41x smaller** than the legacy codex store on the same
  data. It is still larger than raw JSON because it also holds a full-text
  index, the symbolic fingerprints, metadata, and SQLite page overhead.
- Lossless check: 174 of 174 records matched SHA-256 after storage
  (`lossless_failures: []`).

## Context size and recovery accuracy

Tokens are estimated as `ceil(chars / 4)` (method in `fracktal/codec.py`).
Accuracy means: does the context contain all required facts for the task
(case-insensitive). Latency is the median time to build the context.

| Strategy | Avg tokens | Saving vs full history | Avg fact coverage | Full recovery | Median latency |
|----------|-----------:|-----------------------:|------------------:|--------------:|---------------:|
| Full history in prompt | 17,786 | 0% | 1.00 | 5/5 | 0.2 ms |
| Conventional file memory (recent + grep) | 1,144 | 93.6% | 1.00 | 5/5 | 0.3 ms |
| Legacy FRACKTAL store (working set + search) | 1,007 | 94.3% | 1.00 | 5/5 | 15.7 ms |
| New store: working set + search | 634 | 96.4% | 1.00 | 5/5 | 15.3 ms |
| New store: `build_context` (budget 800) | 799 | 95.5% | 1.00 | 5/5 | 16.4 ms |
| New store: `build_context` (budget 1500) | 1,417 | 92.0% | 1.00 | 5/5 | 16.7 ms |

Search quality on 5 needle queries (top 5 results must contain the fact):

| System | Recall@5 | MRR |
|--------|---------:|----:|
| New store (symbolic + FTS BM25) | 1.00 | 1.00 |
| Legacy store | 1.00 | 1.00 |
| File grep | 1.00 | 1.00 |

### What these numbers mean

- Selective retrieval used about **92-96% fewer estimated tokens** than sending
  the whole history, and it kept full fact coverage on this workload.
- The new store used fewer tokens than the legacy store for the same task
  because `build_context` stops at a budget and drops low-value tagged noise.
- Handling 174 events is small. A 17.8k-token full history is still inside the
  context window of many models. The token saving matters more as history
  grows; this run does not measure larger histories.
- Accuracy was saturated (all strategies found every fact). This workload does
  not show an accuracy difference between strategies. A harder workload with
  more noise or longer history is needed to separate them.

## Compression and retrieval overhead

| Operation | Legacy store | New store |
|-----------|-------------:|----------:|
| Store one event (mean) | 32.35 ms | 12.84 ms |
| Store one event (median) | 25.76 ms | 8.97 ms |
| Retrieve one event (mean) | 2.13 ms | 0.58 ms |
| Retrieve one event (median) | 1.43 ms | 0.39 ms |

- zlib alone: 0.027 ms to compress and 0.007 ms to decompress one event.
- Most of the new store's write time is SQLite commit with `synchronous=FULL`
  and the full-text index update. This cost is small for interactive agent use
  and buys crash durability.

## Cross-session continuity

A fresh Python process opened the database and called `restore_working_set`
and `build_context`:

- Latest checkpoint recovered: **yes** (`Checkpoint after auth investigation`)
- Open decisions recovered: **1**
- Integrity check: **ok**
- Root-cause fact recovered in a 800-token context pack: **yes**

## Concurrent agents

4 separate processes wrote at the same time to one database: 20 shared and 10
private records each (120 records total), with interleaved searches.

- Records expected / actual: 120 / 120
- Lost writes: **0**, errors: **0**
- Private memory isolation: **ok** (each agent saw only its own 10 private records)
- Integrity: **ok**
- Throughput: 34.9 writes/s on this VM (including process start-up)

## Crash recovery

A child process wrote records in a loop and was killed with SIGTERM.

- Records committed before the kill: 23
- Database reopened and passed `PRAGMA integrity_check`: **ok**
- All 23 committed records verified by SHA-256: **ok**
- The event being written at the moment of the kill was not left half-written
  (SQLite rolls it back).

## RAM

Each probe ran in its own child process. Peak RSS was about **106.8 MB for
every strategy**. That number is dominated by importing numpy/pandas, so it
does not separate the strategies. Peak traced allocations during the five
tasks:

| Strategy | Peak traced MB |
|----------|---------------:|
| Full history | 0.2 |
| File memory | 0.0 |
| Legacy store | 3.7 |
| New store context | 0.4 |

The new store needs no full history in memory. These numbers are far below the
16 GB target.

## Task completion rate with a real LLM

**Not measured in this run.** No local LLM runtime was available here. The
optional Ollama benchmark (`benchmarks/run_ollama_context_benchmark.py`) and
the `--ollama-model` option of the validation script exist for machines with
Ollama installed. The earlier report in `docs/ollama_benchmark_report.md`
belongs to the legacy store and its synthetic 3-task workload; it was not
re-run.

## Limits

- The workload is synthetic. Facts were recovered by every strategy on this
  size. Do not read the accuracy table as proof that one strategy recovers
  more facts than another.
- Token counts use a character-based estimate, not a specific model tokenizer.
  `tiktoken` was not installed in this environment; install it to get
  `tiktoken_available: true` in a new run.
- RAM separation between strategies is limited by the shared import baseline.
- The optional embeddings path was not tested.
- Results come from one shared Linux VM, not from a 16 GB Windows laptop.

## Phase 6–12 verification update

### Phase 6 — independently re-verified baseline (frozen at `596db42`)

Frozen record: `benchmarks/baselines/phase6_baseline.json` (dataset SHA-256
`e23f69afd2815c4a5eb3a64f3fb065f3ec3f44757d4ea760ee9623bddc605955`).

| Check | Result |
|---|---|
| Existing tests | 47 passed, 1 skipped at Phase 6 freeze (current suite: **81 passed, 1 skipped**, see below) |
| New SQLite store vs raw JSON | 475,136 B vs 80,091 B raw JSON (5.93× vs JSON); vs legacy codex 19,578,195 B → **41.2× smaller** |
| Legacy codex vs raw JSON | 19,578,195 B (244.45× expansion) |
| Content compression | 1.518× (zlib, 47,029 raw / 30,975 stored bytes excluding DB overhead) |
| Context tokens | full history 17,786 → new context 799 (budget 800) = **−95.5%**; legacy working set 1,007; new working set 634 |
| Lossless recovery | 174/174 records byte-identical, SHA-256 verified |
| Concurrency | 120/120 writes, 0 errors, agent isolation ok |
| Crash recovery | 130 records recovered after simulated crash; integrity ok |
| Checkpoint restore | restored state matches earlier checkpoint; parent chain preserved |
| MCP compatibility | MCP SDK 2.4.1 server test passes (tools + resources) |

### Fresh Phase 12 validation run vs frozen baseline

`docs/validation_results.json` was regenerated on the final code. The frozen
Phase 6 baseline file remains unchanged; the two runs are distinct and
timing-dependent values differ:

| Metric | Frozen Phase 6 baseline (`596db42`) | Fresh Phase 12 run |
|---|---:|---:|
| New SQLite DB bytes | 475,136 | 483,328 |
| Legacy codex dir bytes | 19,578,195 | 19,570,831 |
| New vs raw JSON | 5.93× | 6.035× |
| Legacy vs raw JSON | 244.45× | 244.36× |
| Legacy ÷ new SQLite | 41.2× | 40.5× |
| Content zlib compression | 1.518× | 1.518× (raw 47,117 / stored 31,043) |
| Context at budget 800 | 799 tokens (−95.5%) | 799 tokens (−95.5%) |
| Concurrency | 120/120, 0 errors | 120/120, 0 errors, 37.9 writes/s |
| Crash recovery committed records | 130 | 85 (timing-dependent kill point) |
| Lossless recovery | 174/174 | 174/174 |
| Search recall@5 / MRR | 1.00 / 1.00 | 1.00 / 1.00 |

### Phases 7–12 verification

| Area | Result | Evidence |
|---|---|---|
| Fractal codec correctness/safety | 14 tests pass: roundtrip, determinism, rules, templates, CDC bounds, cycle/forward/out-of-range/depth/bomb/truncation/digest/archive tamper rejection, store compaction/backup/integrity | `tests/test_fractal.py` |
| Fractal compression vs baselines | 1 MB full matrix complete (9 corpora); 10 MB `agent_memory` complete + quick run for other corpora; beats practical block archive by 36.8% on `agent_memory@1mb`, but is 2.2% larger than whole-archive Brotli | `docs/compression_report.md`, `docs/compression_results*.json` |
| Ablations | Adaptive selection saves 3–17 KB; Re-Pair/templates help self_similar (−10.2%) and docs (−13.1%) but are neutral/negative on several corpora; pure structural storage loses badly | `docs/compression_report.md` §4 |
| Fractal context builder | 8 tests pass: structure/budget, duplicate merging, supersession history, exact evidence expansion, agent isolation, critical overflow reporting, invalid input, context after compaction | `tests/test_context.py` |
| Context builder benchmark | 100-event fixture, budgets 300–3000: at 800+ both builders preserve 5/5 critical semantics; fractal merges 3 near-duplicate failures, exposes 24–42 references, expands exactly; no token advantage over current builder measured | `docs/context_bench_results.json` |
| Agent evaluation harness | 4 tasks (1 held out), 6 conditions A–F; dry run confirms acceptance tests fail pre-fix and pass with reference solution for all 4 tasks, all condition contexts non-empty, C/D within budget | `docs/agent_eval_dryrun.json` (`status: not_run_no_model`), `benchmarks/agent_eval/` |
| Real LLM task completion | **Not run** — no local LLM/Ollama in environment | blocked; harness + instructions provided |
| AIWG real integration | Validated with real AIWG repo fixtures (13 files), real repo docs/schema, and a real `aiwg init` project from built AIWG CLI 2026.12.6; found and fixed missing import of extensionless `.aiwg/aiwg.config`; incremental sync/status/export verified; real hash checks confirm unchanged originals and swapped-file change; firewall artifact returned verbatim as data | `docs/aiwg_validation_results.json` |
| Platform tests (Linux, cross-platform code) | 5 tests pass: Unicode/space paths, WAL mode + reopen, backup/restore, 3-process concurrent writes, CLI init idempotent | `tests/test_platform.py` |
| Windows execution | **Pending** — CI matrix added (`.github/workflows/ci.yml`, ubuntu + windows) but no Windows runner was available locally and the workflow has not run yet | pending CI |
| 100 MB / 1 GB compression | **Not run** — encode time/RAM limits; CLI supports sizes; documented as unverified | `docs/benchmark_methodology.md` |
| Full test suite | 81 passed, 1 skipped (optional plotly visualization test); includes 7 security/regression tests | `.venv/bin/python -m pytest -q` |
| Independent final review | Separate auditor pass found 6 defect groups (concurrent compaction loss, untrusted reader limits/Brotli cap, context dependency IDs/stale decision leakage, harness metrics, install scripts, tautological AIWG checks); all fixed with 7 regression tests | `tests/test_security_regressions.py`, `docs/release_notes.md` §8b |

### Remaining verification gaps

- Real LLM agent evaluation (Phase 10) is unmeasured; no claim of improved
  agent success or token savings in real tasks is made.
- Windows CI has not run; PowerShell installer not executed on Windows here.
- AIWG CLI `use`/deployment flows were not exercised beyond the validated
  `aiwg init` project; Fracktal only reads `.aiwg/` and writes
  `.aiwg/fracktal/`.
- Fractal encode is slow (61 s / 10 MB quick mode); not suitable for hot-path
  writes; compaction is an offline maintenance step.
- The 20% whole-archive-target is not met against whole-archive Brotli; only the
  practical random-access/block baselines are beaten by >20% on agent-memory
  corpora.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
