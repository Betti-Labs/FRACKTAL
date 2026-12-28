# FRACKTAL MCP revival — final report

Date: 2026-12-28. Branch: `freebuff/f9c4d2fb99edf1fb7950a9fe`. The original
implementation is kept in git history and in the working tree (see
"Preserved for comparison").

## 1. What was verified about the original project

All checks ran on Python 3.12.3 in a fresh virtual environment.

- Original test suite: **32 passed, 1 skipped** (plotly not installed).
- Original benchmark (`benchmarks/run_benchmarks.py`): no lossless failures,
  130.9 memories/s on a 5-record dataset, FRACKTAL Recall@5 1.0 / MRR 0.833 vs
  BM25-only 1.0 / 0.75. The dataset is too small to support general claims.
- Original stress test (100 synthetic records): 0 integrity errors.
- Measured storage: 20,652 bytes of content became **8,848,536 bytes** of codex
  JSON plus 302,402 bytes of index - **428x expansion**. The claimed
  compression ratios in the README describe characters per symbol, not stored
  bytes. The codex stored every 2-character chunk plus symbol and hash
  columns, so it grows the data.
- The MCP server imported `mcp.server.fastmcp`. That module was removed in the
  MCP Python SDK 2.x (`MCPServer` replaces `FastMCP`). With the current SDK
  (2.4.1) the original server **fails to start**.
- `SymbolicEngine.extract_symbols` used Python's `hash()`. Symbol IDs change
  on every process start (`PYTHONHASHSEED`), so structural search was not
  stable across restarts.
- `fracktal analyze` crashed: it read `entropy['structural_entropy']`, but
  `analyze_entropy` returns `original_entropy`.
- Concurrency: every agent process read and rewrote `index.json` without
  locking. Two agents writing at the same time lose records.
- Crash safety: index writes used a temp file and replace (good), but a crash
  between the codex file and the index write leaves an unindexed record. The
  index was rebuilt only when missing or corrupt.
- Packaging: `mcp_server/` had no `__init__.py` and was not in
  `find_packages()`. `examples/basic_usage.py` imported a module that does not
  exist (`frsoe`). README and setup URLs pointed at an old repository.
- Optional features: embeddings were off by default and unverified.

## 2. What was improved

### Storage and correctness

- New SQLite store in `fracktal/store.py`: one database file, WAL mode,
  `synchronous=FULL`, `BEGIN IMMEDIATE` transactions with retry on lock
  contention, per-call connections.
- Content is stored as zlib-compressed UTF-8 and verified by SHA-256 on every
  read. A mismatch raises `IntegrityError` instead of returning bad data.
- Deterministic symbolic fingerprints in `fracktal/codec.py` use SHA-256 and
  are packed as 2 bytes per symbol. Symbol IDs are stable across processes.
- Hybrid search: symbolic Jaccard similarity + SQLite FTS5 BM25. Optional
  sentence-transformer embeddings remain available but were not verified.
- `verify_integrity`, `rebuild_indexes`, `backup` (SQLite backup API),
  `optimize_corpus` (real ANALYZE / optimize plus stats), and CLI `doctor`.
- Legacy import: `FracktalStore.import_legacy_dir` and `fracktal migrate`.

### Features added for long-running agent work

- Project-scoped memory (`project_id`) with optional `session_id` and
  `agent_id`.
- Shared and private memory: `visibility="private"` records are visible only
  to the same `agent_id`, so parallel agents can share project memory and keep
  scratch work isolated.
- Standard event types plus structured helpers: `record_tool_run`,
  `record_file_change`, `record_test_result`.
- Decision tracking: `record_decision` with status, `supersedes` /
  `superseded_by` chain, `update_decision_status`, `list_decisions`.
- Reversible checkpoints: `create_checkpoint` stores content, plan and
  structured state, with `parent_id`. `restore_checkpoint` returns an exact
  earlier checkpoint and logs the restore. `rollback_to_checkpoint` creates a
  new checkpoint that reverts the working set (history stays append-only).
- Selective context: `build_context(project_id, query, token_budget)` packs the
  latest checkpoint, open decisions, targeted search hits and recent
  non-noise events under a hard token budget (estimated as chars/4). It
  reports what it included, omitted and truncated.
- `restore_working_set` now includes open decisions and full checkpoint state.
- MCP server on the current SDK: `MCPServer` from MCP Python SDK 2.x, protocol
  2026-07-28. It exposes 20 tools, server instructions, and three resources:
  `fracktal://projects`, `fracktal://project/{id}/working-set`,
  `fracktal://project/{id}/context`. Transports: stdio (default) and
  Streamable HTTP.
- Optional AIWG adapter in `fracktal/aiwg.py` (see
  `docs/aiwg_integration.md`).
- CLI additions: `migrate`, `doctor`, `aiwg import|status|export`.
- Packaging: `mcp_server` is now a package, version 2.0.0, `fracktal-mcp`
  console entry point, requirements point at `mcp>=2,<3`.

### Evidence from the validation run

Full detail: `docs/validation_report.md` and `docs/validation_results.json`.
On a 174-event, 12-session realistic workload:

- New database: 475,136 bytes vs 80,091 raw JSON (5.93x) and vs 19,599,315 for
  the legacy codex store (41x smaller).
- Content compression: 1.518x with zlib on this text.
- Estimated context tokens: 17,786 for full history; 799 for `build_context`
  with budget 800 (-95.5%); 634 for working set + search (-96.4%). Fact
  coverage was 1.00 for every strategy, so this workload shows token savings
  but does not separate strategies on accuracy.
- Latency: median 16.4 ms to build an 800-token context pack; 0.58 ms mean to
  retrieve one event.
- Concurrency: 4 processes, 120 records, 0 lost writes, 0 errors, isolation
  and integrity ok.
- Crash test: process killed with SIGTERM; all committed records survived and
  integrity check passed.
- Cross-session continuity: fresh process recovered the latest checkpoint,
  open decisions, and the root-cause fact.

## 3. What is unfinished or not verified

- **Real-LLM task completion rate**: not measured. No local LLM was present.
  Harness support exists (`--ollama-model`, `run_ollama_context_benchmark.py`).
- **Optional embeddings**: the code path exists in the new store but no model
  was installed or tested. The default is off, and the store works without it.
- **AIWG live run**: the adapter was tested against a temporary `.aiwg/` tree
  in unit tests. It was not run together with the real AIWG CLI or workflows.
- **Windows**: install steps and config are documented; the test suite was run
  on Linux only in this environment.
- **Accuracy comparison**: the validation workload is too easy. All strategies
  recovered all facts. A harder benchmark with much longer history is needed
  to measure accuracy differences.
- **Token counts**: character-based estimate only (no tiktoken installed).
- **RAM separation**: RSS probes were dominated by the numpy/pandas import
  baseline; only traced allocation peaks separate the strategies.
- **Legacy store search after restart**: the original engine still uses
  Python `hash()` symbols. The new store fixes this; the legacy code is kept
  unchanged for comparison.

## 4. What did not work or was rejected

- Keeping the JSON codex as the primary storage format was rejected: measured
  244-428x expansion and unsafe concurrent writes.
- The original `compression_ratio` (characters / symbol rows) was not carried
  into the new store's claims. The new store reports real byte ratios.
- Keeping `rank-bm25` as the primary lexical index was rejected in favour of
  SQLite FTS5: fewer duplicated structures, no O(n^2) index rebuild on each
  insert. `rank-bm25` stays as a dependency for the legacy store and old
  benchmark.
- The original `optimize_corpus` returned a static message; the new version
  runs real maintenance.

## 5. Preserved for comparison

| Original item | Where it lives now |
|---------------|--------------------|
| Original JSON memory store | `mcp_server/memory_store.py` (unchanged) |
| Original MCP server | `mcp_server/legacy_server.py` (needs `mcp<2` to run) |
| Original FRSOE engine, models, recursive compression | `fracktal/core.py`, `models.py`, `recursive_compression.py` (unchanged) |
| Original benchmark | `benchmarks/run_benchmarks.py` (unchanged; still uses the legacy store) |
| Original stress test | `stress_test_demo.py` (unchanged; needs `rich`) |
| Original tests | `tests/test_frsoe.py`, `tests/test_mcp_integration.py` (unchanged, still pass) |

## 6. How to check the work

```bash
python -m pip install -e ".[dev]"
python -m pytest
python benchmarks/validation.py --work-dir .validation_work --output docs/validation_results.json
fracktal doctor
```

Test result in this environment: **47 passed, 1 skipped** (the plotly
visualization test, optional dependency).

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
