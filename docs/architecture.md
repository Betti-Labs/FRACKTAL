# Architecture (Fracktal MCP v2.1)

Fracktal is a local-first memory and context infrastructure for AI agents. It
is built from three layers and preserves the original FRACKTAL engine for
comparison and migration.

```
MCP clients (Claude Code, Codex, Cursor, Freebuff, ...)
        │  stdio or authenticated-by-loopback Streamable HTTP
        ▼
mcp_server/server.py  (MCP SDK 2.x, protocol 2026-07-28)
  tools: memory, search, execution history, decisions, checkpoints,
         build_context, build_fractal_context, expand_evidence,
         compact_memory, aiwg_sync, verify_store, ...
        ▼
fracktal/
  store.py     SQLite WAL single-file store, FTS5 + symbolic search
  codec.py     zlib/SHA-256/fingerprints/token estimate
  fractal.py   adaptive hybrid recursive archive (FRK3)
  context.py   fractal context builder (Phase 9)
  aiwg.py      optional AIWG .aiwg/ interoperability
  cli.py       init, migrate, compact, doctor, aiwg, legacy utilities
  core.py, models.py, recursive_compression.py  original engine (preserved)
        ▼
SQLite database file (WAL) + optional .aiwg/ artifacts + optional backups
```

## Store

- **Single SQLite file in WAL mode** (`busy_timeout`, foreign keys, per-write
  `BEGIN IMMEDIATE`). Safe for concurrent processes; crash recovery via WAL.
- **Schema**: `events` (content blob, `codec` zlib|raw|fractal, SHA-256, raw
  and stored bytes, symbolic fingerprint, FTS text, project/session/agent
  scope, visibility shared|private, tags, metadata `extra`), `decisions`
  (status open|accepted|rejected|superseded, supersedes/superseded_by chain),
  `checkpoints` (parent chain, plan, JSON state, content event id),
  `fractal_archives` (one archive per project, SHA-256, stats), FTS5 virtual
  table, optional embeddings column (disabled unless explicitly enabled).
- **Visibility**: every query applies visibility SQL. Private records require
  an `agent_id` and are hidden from other agents; shared records are visible to
  all agents in the same project. Projects are isolated by `project_id` for
  search, context, compaction and archives.
- **Integrity**: every read decodes and checks SHA-256 against the stored
  digest. `verify_integrity()` checks SQLite integrity, row digests, FTS row
  counts and can repair FTS/indexes. Tampered content raises `IntegrityError`.
- **Checkpoints**: creating a checkpoint stores an event plus a checkpoint row;
  `restore_checkpoint` / `rollback_to_checkpoint` create a new working state
  from an earlier checkpoint without deleting history. State can hold
  `open_tasks`, `next_steps`, `files`, `active_decisions`, `evidence_ids`.
- **Search**: FTS5 BM25 plus deterministic SHA-256 symbolic Jaccard
  fingerprints; optional embeddings only if explicitly enabled with a local
  model.

## Fractal codec (FRK3)

See `docs/compression_report.md` for measurements and format details. Key
properties:
- deterministic encoding, lossless reconstruction, per-record SHA-256;
- content-defined chunks → SHA-256 dedup → Re-Pair DAG rules (earlier IDs
  only) → parameterized templates → adaptive per-record representation →
  512 KB best-codec blocks → compressed JSON header;
- bounds: `max_rules`, `max_rule_depth`, `max_block_bytes`, `max_stream_bytes`,
  `max_expand_bytes`, `max_expand_nodes`, header/block limits;
- validation on open rejects cycles, forward/out-of-range references, malformed
  entries, truncation, oversized headers/blocks and digest mismatches;
- random access decodes only the needed block(s) with a small LRU cache;
- store compaction writes the archive only if it is smaller than inline
  storage, then in one transaction marks **only the snapshot's event IDs** as
  `codec='fractal'` and clears their inline blobs/bytes; records inserted
  concurrently while compressing stay inline and are never lost. Archive
  SHA-256 is recorded in `fractal_archives`.
- reader policy: limits declared in an archive header are clamped to the
  reader's own `FractalConfig` maxima (they can only tighten, never raise),
  headers must be JSON objects with valid numeric limits, and Brotli output is
  decompressed in small input chunks with a hard output cap.

## Context construction

- **`build_context`** (v2.0): checkpoint → open decisions → query search →
  recent events, clipped to `token_budget` using `ceil(chars/4)`.
- **`build_fractal_context`** (Phase 9, `fracktal/context.py`):
  - collects cards: latest checkpoint, active decisions (with superseded
    predecessor rationale embedded), superseded decisions matching the query
    marked `[superseded]`, critical events (failed tests/tool runs, tags
    constraint/unresolved/blocker/failure/etc.), search hits, recent events;
  - duplicate elimination by normalized content skeleton (numbers/UUIDs
    masked) with occurrence lists — near-duplicate failures merge into one
    card without losing IDs;
  - priority order + evidence IDs on every item; dependency references point
    to the superseded decision's *event* ID (expandable with
    `expand_evidence`); raw decision events are excluded from the generic
    evidence pool so superseded decisions are never presented as current;
    detail omitted due to budget remains as an explicitly listed reference
    with a reason (`budget`, `budget-truncated`, `outline`);
  - critical items are guaranteed at least a summary line while budget allows;
    items that truly cannot fit are listed under
    `critical.represented_by_reference` / `critical.overflow`;
  - `mode="outline"` returns only the compact reference working set;
  - **`expand_evidence(ids, token_budget=...)`** retrieves exact full content
    (SHA-256 verified), respecting project/agent visibility and reporting
    `missing_ids` and `deferred_ids` rather than dropping them;
  - output is model-readable text plus structured metadata; all tokens are
    counted.

## Optional AIWG interoperability

`fracktal/aiwg.py` reads `.aiwg/` artifacts (markdown/text/json/yaml and real
`aiwg.config`/`storage.config`), imports new/changed files incrementally as
`event_type="artifact"` with source path and SHA-256, reports status, and writes
a working-set snapshot to `.aiwg/fracktal/working-set.md` without modifying
AIWG-owned files. Fracktal works fully without AIWG. Validated against real
AIWG repository fixtures and the built AIWG CLI 2026.12.6
(`docs/aiwg_validation_results.json`).

## Security boundaries

- Local-first: no network calls from the store, codec or context builder.
- MCP transport: stdio by default; Streamable HTTP binds to `127.0.0.1` by
  default (see `docs/security.md`).
- Stored content is untrusted data. The MCP server instructions and context
  labels mark memory as reference data; retrieval never executes stored text.
- Resource limits in codec decode/expand; SQL parameterization; path checks in
  the agent eval harness; private/agent isolation enforced in SQL filters.

## Preserved legacy code

Original `fracktal/core.py`, `models.py`, `recursive_compression.py`,
`mcp_server/memory_store.py`, `mcp_server/legacy_server.py`, original tests and
benchmarks remain unchanged for comparison and migration via
`fracktal migrate`.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
