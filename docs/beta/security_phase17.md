# Phase 17 Security and Reliability Review

This is an internal review of the Phase 17 changes and the existing product
surfaces. It is not an external audit.

## Scope

- New write coordination, overload errors and connection reuse in
  `fracktal/store.py`.
- Schema-initialisation fast path.
- Repository and version metadata changes (no runtime trust change).
- Regression checks for isolation, permissions, transfer security, crash
  recovery and compaction.

## Reviewed properties and evidence

| Property | Result | Evidence |
| --- | --- | --- |
| Acknowledged write reaches COMMIT before return | Verified by code review and tests | `_write` returns only after `COMMIT` with `synchronous=FULL`; tests in `tests/test_phase17_concurrency.py`, `tests/test_store.py` |
| Overload rejects before any write | Verified by test | `StoreBusyError` is raised before `BEGIN IMMEDIATE`; rejected content is not found by search |
| No silent loss of acknowledged writes under load | Verified by stress run | Every acknowledged id was read back after the load at all concurrency levels: 0 missing |
| Fairness and bounded wait | Verified by code and tests | FIFO ticket gate per resolved database path; wait is bounded by `busy_timeout`; rejected count is reported |
| Data integrity after heavy concurrent load | Verified by stress run | `verify_integrity(repair=False)` OK at every level in `stress_phase17.json` |
| Project and agent isolation | Preserved | No change to visibility SQL; `permission` workload checks private reads under load |
| Agent permissions and private memory | Preserved | Existing tests pass |
| Transfer encryption and archive validation | Preserved | `tests/test_phase16_transfer_security.py`, archive mutation tests pass |
| Untrusted retrieved content | Preserved | Context wrapper unchanged; content is never executed |
| Prompt-injection handling | Preserved | Existing tests in `tests/test_context.py` and regression tests pass |
| Local-only desktop and HTTP | Preserved | Loopback host check, per-run token, CSRF header unchanged |
| Secrets in capture | Preserved | No new capture path; redaction tests unchanged |
| Resource exhaustion | Improved | Bounded write queue, bounded wait, no unbounded retry storm; per-call timeouts stop multi-minute hangs |

## Residual risks and limits

- Cross-process contention can still produce an occasional
  `database is locked` error at very high client counts (1 error at 256
  clients; more at 500 and 1,000). These operations are rejected, not lost.
- `busy_timeout` defaults to 30 seconds. A caller that waits behind a long
  queue can wait up to that limit before receiving `StoreBusyError`. Tests use
  short timeouts to check the overload path.
- The persistent write connection uses `check_same_thread=False` because a
  single thread owns each connection at a time under the FIFO gate. Closing a
  store closes all owned connections.
- Schema fast path trusts `meta.schema_version` plus the required table set.
  If a database is manually altered while keeping that marker, the fast path
  can skip `CREATE INDEX IF NOT EXISTS`; `fracktal doctor` and
  `verify_integrity` detect corruption, and deleting the marker restores the
  full migration path.
- Windows binaries are unsigned. Transfer cryptography and agent integrations
  keep the Phase 16 limits; see `known_limitations.md`.
