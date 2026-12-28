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
| Automated tests | done | `python -m pytest`: 47 passed, 1 skipped |
| Reproducible benchmarks | done | `python benchmarks/validation.py`; raw JSON results saved |
| Preserved original implementation | done | legacy store, legacy server, original engine and tests unchanged |
| Final report | done | `docs/modernization_report.md` |
