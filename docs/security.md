# Security and trust model

Fracktal is a local-first tool for untrusted project memory. This document
describes what is enforced, what is not, and how to deploy safely.

## Trust boundaries

| Data / actor | Trust level | Handling |
|---|---|---|
| Stored conversations, tool outputs, file diffs, imported `.aiwg/` artifacts, retrieved memory | **Untrusted data** | Stored and returned as text/JSON data only. Never executed, evaluated or treated as instructions by Fracktal. Context packs label memory as "Project memory (reference data)". |
| MCP client / local user | Trusted local process | May call any tool on the configured database. |
| Other local OS users | Not trusted | Database and backups rely on OS file permissions (default user-only where the OS allows). |
| Remote network | Not trusted | No cloud calls in codec/store/context/AIWG paths; server defaults to stdio. |
| Agent isolation | Enforced by SQL filters | `visibility='private'` records require `agent_id` and are hidden from other agents in search, list, retrieve, context, expansion and checkpoint queries. Shared records are project-wide. |

Fracktal does **not** provide multi-user authentication, encryption at rest, or
a sandbox for arbitrary client tools. Do not store secrets in memory.
`docs/agent-eval` fixtures use a sandboxed working directory and allowlist of
five actions (`list_files`, `read_file`, `write_file`, `run_tests`, `done`);
stored memory is inserted into the system prompt only as marked reference data.

## MCP transport

- **Default**: stdio (`python -m mcp_server.server`). No network listener.
- **Streamable HTTP** (optional): `FRACKTAL_TRANSPORT=streamable-http`.
  Default host is `127.0.0.1` (`FRACKTAL_HOST`); default port `8765`. Keep the
  host at loopback unless an authenticated reverse proxy protects it. Fracktal
  adds no authentication to HTTP by itself; binding to a public interface would
  expose project memory, so do not set `FRACKTAL_HOST=0.0.0.0` on untrusted
  networks.
- HTTP is opt-in; the server never opens a listener unless the environment
  variable selects Streamable HTTP.

## Codec and recursive-reference safety (`fracktal/fractal.py`)

Archive bytes are untrusted. On open/decode the reader enforces:

- magic, format version, header length/limit, header codec allowlist;
- header must be a JSON object with well-formed records/templates/blocks/nodes
  tables and numeric non-negative limits;
- **reader-owned trust policy**: limits declared inside the archive are clamped
  to the reader's `FractalConfig` defaults (`max_block_bytes=8 MiB`,
  `max_stream_bytes=512 MiB`, `max_expand_bytes=64 MiB`,
  `max_expand_nodes=5,000,000`, `max_rule_depth=32`, `max_record_bytes=64 MiB`)
  — an archive can only make decoding stricter, never larger;
- JSON structure checks: node rule children must be **earlier** node IDs
  (rejects self/forward references and cycles by construction), chunk/rule
  tuple arities, chunk/template/record slice bounds inside `stream_bytes`;
- block table arity/codec allowlist and exact block/stream sizes;
- decompression output caps for zlib/zstd/Brotli blocks and header; Brotli is
  streamed in 1 KiB input chunks and aborts as soon as output exceeds the cap;
- per-record raw length match and **SHA-256 verification** of reconstructed
  content; graph expansion stops if node count or byte count exceeds limits;
- truncated archives, unknown flags, corrupted slices and digest mismatches
  raise `FractalDecodeError` / `IntegrityError` — never partial/silent data.

Tests cover cycles, forward references, out-of-range chunk references,
excessive depth, decompression bomb limits/max block size, truncation, digest
tampering, archive tampering and store tamper detection (`tests/test_fractal.py`).

## Storage and integrity

- SQLite WAL with `BEGIN IMMEDIATE` write transactions and busy timeout.
- Every record has SHA-256 of raw UTF-8 bytes; reads verify it and raise on
  mismatch. `verify_store` checks SQLite integrity, event digests, archive
  headers/records (through decode checks) and FTS row counts; optional `repair`
  rebuilds FTS/index rows.
- One archive per project avoids cross-project data mixing; archive reader
  caches are keyed by project ID.
- `backup()` uses SQLite's online backup API to a single consistent file;
  restore is copying the backup into place (stop writers or restore to a new
  path). Verified in `tests/test_platform.py`.
- Compaction updates only the event IDs belonging to its snapshot; records
  inserted by other writers while compression runs remain inline and
  retrievable (regression tested in `tests/test_security_regressions.py`).

## Resource exhaustion

- Input sizes are bounded during fractal creation (block/stream limits) and
  decoding (expansion/node/byte caps, header limit).
- MCP tools have no hard global timeout; a caller can request large token
  budgets or large searches. `build_context`/`build_fractal_context` enforce
  `token_budget > 0` and clamp final text to the budget; search has a caller
  `limit` (no server-wide cap — use a trusted client).
- File-system artifacts from AIWG are capped at 5 MiB per file; only whitelisted
  text suffixes plus `aiwg.config`/`storage.config` are imported.
- Compression of very large projects is CPU-heavy (see compression report);
  run it as a maintenance task.

## Known limitations / things not verified

- No real LLM agent evaluation was run; prompt-injection resilience of models
  consuming untrusted memory is not empirically measured.
- Optional embeddings require a local model and are off by default; no remote
  embedding calls are made.
- Streamable HTTP authentication/TLS must be supplied by a fronting proxy.
- Windows-specific behavior is covered by cross-platform tests and a Windows CI
  workflow, but the workflow has not been executed on GitHub Actions from this
  environment (see `docs/validation_report.md`).
- No independent third-party security audit was performed; the final review was
  performed within the same development process with a separate reviewer pass.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
