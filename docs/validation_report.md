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
