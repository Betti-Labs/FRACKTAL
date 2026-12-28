# Benchmark methodology

This document defines how every number in `docs/compression_report.md`,
`docs/validation_report.md` and `docs/context_bench_results.json` was produced.
No result in this repository is hand-entered: the JSON files in `docs/` are
the outputs of the scripts below.

## Environment used for qualification

- Linux cloud VM, Python 3.12.3 (`.venv`), SQLite 3.45.1, MCP Python SDK 2.4.1,
  zstandard 0.26.0, brotli (`Brotli` Python package).
- Source revision frozen for Phase 6 baseline: `596db42` (see
  `benchmarks/baselines/phase6_baseline.json`); Phases 7–12 are measured on
  later commits of the development branch.
- 16 GB consumer-hardware memory target; all measured peaked below 1 GB RSS
  (fractal 1 MB traced peak ≤ 6.4 MB; 10 MB benchmark RSS ~146 MB).

## 1. Compression benchmark (`benchmarks/compression_bench.py`)

### Corpora (`benchmarks/corpora.py`, deterministic)

| Corpus | Contents |
|---|---|
| `agent_memory` | Synthetic realistic agent session history: repeated system prompts, tool runs, file diffs, test results, checkpoints, decisions, templated logs with timestamps/UFIDs/checksums. |
| `logs` | Repeated build/worker log lines with timestamps, PIDs, numbers, status tokens. |
| `json_records` | Structured JSON records with shared keys and varied values. |
| `self_similar` | Deliberately self-similar nested/template records with parameters. |
| `low_similarity` | Mostly unique sentences/records with little repetition. |
| `random` | Cryptographically random bytes (incompressible control). |
| `source_code` | Python standard-library source files (real code). |
| `docs` | Repository documentation + generated markdown sections. |
| `aiwg_artifacts` | AIWG repository artifacts when `/tmp/aiwg` is present, otherwise a documented synthetic fallback. |

Sizes: 1 MB and 10 MB generated at exact byte targets by truncating/concatenating
deterministic record streams; the generator reports the actual bytes and the
SHA-256 of the record dataset (`dataset_sha256` in each result). 100 MB and 1 GB
were not completed in this environment (see Status of sizes below). Every
measurement includes a framing cost that accounts for record IDs, offsets,
lengths and SHA-256 digests so raw/whole baselines are not artificially small.

### Methods

- `raw`: framing only (no compression) — records + JSON index with SHA-256.
- `block_archive`: conventional practical baseline with the same 512 KB
  random-access block model as fractal: record index + body split into 512 KB
  blocks, each block best-of {raw, zlib 9, zstd (19 or 6 quick), Brotli (11 or
  quality per quick)}. No dedup, no grammar, no templates.
- `gzip_whole`: gzip level 6 over the complete framed archive.
- `zstd_whole`: zstd level 19; for containers > 8 MB, level 19 with
  long-distance matching enabled and `window_log=27` via
  `ZstdCompressionParameters.from_level(19, enable_ldm=True, window_log=27)`
  (zstandard 0.26 API; the earlier `ZstdCompressor(enable_ldm=...)` call was a
  bug fixed before the 10 MB run).
- `brotli_whole`: Brotli quality 11 (quality 9 for >2 MB in `--quick`).
- `lzma_whole`: LZMA preset 6 (preset 3 for >4 MB in `--quick`).
- `gzip_per_record`: independent gzip per record + JSON index.
- `zstd_dict`: 64 KB zstd dictionary trained on a deterministic sample, each
  record compressed with zstd level 19 using the dictionary; dictionary counted
  in archive size.
- `dict_dedup`: CDC chunks + unique chunk store, each chunk compressed with best
  of raw/zlib/zstd per chunk, plus index/chunk table.
- Fractal methods: `fractal_full`, `fractal_pure` (`use_conventional=False`),
  `fractal_no_repair`, `fractal_no_templates`, `fractal_no_adaptive` (forced
  graph instead of inline), `fractal_dedup_only`.

### Metrics

- **Physical storage bytes**: `archive_bytes` includes every header, index,
  dictionary, digest, reference table and data block. No overhead is excluded.
- **Ratio**: raw framing bytes / archive bytes.
- **Throughput**: wall time with `time.perf_counter`; MB/s uses decimal MB of
  raw input bytes.
- **Peak RAM**: `tracemalloc.get_traced_memory()` peak during compress and
  decompress; interpreter/library RSS is separate and reported in validation.
- **Random-access latency**: deterministic sample of record IDs; time to
  return one record's bytes (with a 3-block LRU cache for block-based formats,
  full decompression for whole archives, direct slice for raw). Median and p95
  in milliseconds; failures counted.
- **Recovery accuracy**: every method decodes all records and compares
  byte-for-byte; any mismatch increments `verification_failures` (observed 0
  everywhere).
- **Structural reuse**: fractal stats record unique chunks, rules, max rule
  depth, rules referencing rules, templates, template instances and
  representation counts.

### Quick mode

`--quick` is used for 10 MB to fit the session time budget. It lowers Brotli
quality/block level, LZMA preset and fractal level to 6. zstd whole is still
level 19 + LDM. Whole-archive baselines therefore keep their strongest zstd
competitor; quick-mode results are labeled accordingly and are not directly
comparable byte-for-byte with the 1 MB full matrix.

### Status of sizes

| Target size | Status | Result file |
|---|---|---|
| 1 MB | **complete**, all 9 corpora × 15 methods | `docs/compression_results.json` |
| 10 MB | **complete** (quick mode) for all 9 corpora | `docs/compression_results_10mb.json` (8 corpora), `docs/compression_results_10mb_agent_memory.json` (`agent_memory`) |
| 100 MB | **not run** (fractal encode ~10 min/100 MB in quick pure Python; session time limit) | — |
| 1 GB | **not run** (time/RAM limits); CLI supports `--sizes 1gb`; streaming encoder not implemented | — |

Do not interpret unrun sizes as wins or losses.

## 2. Store validation benchmark (`benchmarks/validation.py`)

Deterministic 12-session, 174-event project workload (`seed=42`) with realistic
tasks: bug root cause, code change, decision conflict, session recovery, file
memory. Measures:
- new SQLite store size vs legacy codex store and raw JSON,
- lossless recovery (all records byte-identical, SHA-256 verified),
- `build_context` tokens vs full history vs legacy working set,
- fact coverage per strategy against ground-truth facts,
- context build latency, retrieval latency, store latency,
- concurrency (4 writers × 30 records), crash recovery, checkpoint restore,
- agent isolation (shared/private visibility, cross-agent lookup).
Original legacy code is preserved under `mcp_server/memory_store.py`,
`mcp_server/legacy_server.py`, `fracktal/core.py`, `models.py`,
`recursive_compression.py` and original tests are untouched.

Frozen Phase 6 baseline: `benchmarks/baselines/phase6_baseline.json`
(revision `596db42`, dataset SHA-256 recorded there). Raw validation output:
`docs/validation_results.json`. See `docs/validation_report.md` for the table.

## 3. Context builder benchmark (`benchmarks/context_bench.py`)

Seeded 100-event project (checkpoint, 2 constraints, 1 unresolved issue, 4
failed tests where 3 are near-duplicate templates, 2 active/rejected decisions
with a supersession confound, 90 varied events, 1 private event). For budgets
300, 800, 1500, 3000 tokens it compares:
- current `build_context` (token use, items, critical IDs/semantics present),
- `build_fractal_context` expanded (same plus duplicate merges, partial/full
  items, references, expandability),
- `build_fractal_context` outline mode.

Token accounting: `estimate_tokens = ceil(chars/4)` everywhere (no tokenizer
installed; tiktoken unavailable). These are **context construction
measurements**, not agent task-success results.

## 4. Agent evaluation (`benchmarks/agent_eval/`)

Controlled conditions A–F with identical model/tasks/tests; objective tests
fail before a fix and pass with a reference solution (verified by `--dry-run`).
**No LLM was available in this environment**, so `docs/agent_eval_dryrun.json`
is marked `"status": "not_run_no_model"` and contains no task-completion
numbers. Run instructions are in `benchmarks/agent_eval/README.md`.

## 5. AIWG validation (`benchmarks/aiwg_validation.py`)

Uses real AIWG artifact trees from the cloned AIWG repository
(`test/fixtures/mcp-test-project/.aiwg`, `test/fixtures/context-memory-firewall/.aiwg`)
plus real repository files (README.md, AIWG.md, setup.aiwg.yaml, a JSON schema)
and a real `aiwg init` project created by the built AIWG CLI
(`aiwg 2026.12.6`). Validates incremental import, hashes, Unicode/space paths,
export not re-imported, decision/checkpoint continuity and store integrity. Raw
output: `docs/aiwg_validation_results.json`.

### Metrics from the brief not measured

The suite reports physical bytes, ratio, compress/decompress wall time and
throughput, traced peak RAM, random-access median/p95, verification failures,
structural reuse stats and per-method ablations. It does **not** separately
report CPU time (wall time and peak traced RAM are reported), incremental-update
cost, storage growth over time, or a real git-history corpus (the corpora
include real Python stdlib source, repository docs and AIWG artifacts but no
generated git commit history). These remain unmeasured and are listed as gaps.

## Honesty and limitations

- Only the metrics above were measured; nothing is extrapolated to unrun sizes
  or models.
- `--quick` 10 MB numbers are lower-effort and labeled.
- Context token counts are deterministic estimates (ceil(chars/4)), not
  tokenizer-exact; model token consumption depends on the tokenizer.
- The 1 MB and 10 MB corpora are synthetic/generated (except source_code/docs/
  aiwg), deterministic and reproducible; real project histories vary.
- Wall-clock times include Python overhead in this VM only; no speedup claims
  are made beyond measured numbers.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
