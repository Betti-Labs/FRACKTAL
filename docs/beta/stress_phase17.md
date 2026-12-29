# Fracktal Phase 17 Concurrency and Million-Record Qualification

**Product:** Fracktal, a Larity Labs product.
**Release:** `0.1.0b3` / `0.1.0-beta.3`.
**Data files:** `docs/beta/stress_phase17.json` (raw results) and
`docs/beta/phase17_million_measure.json` (million-record run).
**Rules:** every number is measured. Simulated clients are threads or
processes calling the real Fracktal Store API; they are **not** LLM agents.

## 1. Hardware and software

| Item | Concurrency run | Million-record run |
| --- | --- | --- |
| Host | Windows, AMD64, 16 logical CPUs | same |
| RAM | 29.6 GB total | 29.6 GB total |
| Disk | 953 GB, 23–27 GB free | same (seed needs 3.4 GB) |
| Python | 3.13.2 | 3.13.2 |
| SQLite | WAL, `synchronous=FULL` for memory writes, `NORMAL` for telemetry | same |
| Schema | v6 | v6 |
| Source revision | Phase 17 branch `freebuff/fracktal-mcp-production-revival-plan` | same |

## 2. Write contention: cause and fix

Phase 16 ran 1,000 client **threads in one process**. It produced 219 errors
(215 `database is locked`) and p95 latency 136.9 s. Profiling in Phase 17 found
two different causes:

1. **Thread contention in the harness, not the store.** A read-only probe on a
   fixed database gave 4.6 ms per search with 1 thread and 62 ms with 64
   threads. The Python GIL serializes CPU work in one process. Real agent
   clients are separate processes, so Phase 17 measures independent client
   processes (up to 16 processes; higher client counts add threads per
   process).
2. **SQLite lock polling.** Each writer opened a new connection and called
   `BEGIN IMMEDIATE` with a 30 s busy timeout and a fixed 50 ms retry sleep.
   1,000 threads caused a retry storm and long waits.

Changes in `fracktal/store.py`:

- A **process-wide FIFO write gate per database path**. One writer runs at a
  time; waiters are served in ticket order. The wait is bounded by
  `busy_timeout`.
- **Explicit overload**: if the queue wait exceeds `busy_timeout`,
  `StoreBusyError` is raised. The error is retryable, and no write is
  acknowledged or left behind.
- **Connection reuse** for write and telemetry connections. Memory writes
  stay `synchronous=FULL`; telemetry uses `NORMAL`. A write is acknowledged
  only after `COMMIT`.
- **Fast schema startup**: when `meta.schema_version` and the required tables
  match, the store skips DDL (store open at 1M: 19 ms after migration).
- `write_stats()` reports queue depth, max queue depth, acquired and rejected
  counts.

## 3. Concurrency results (mixed workload, bounded by 25 s per level)

Each level uses a fresh database with 1,500 records. The mixed workload runs
search, context, session, write and private-memory permission checks beside
shared maintenance (backup, checkpoint, transfer snapshot, memory health).
`ops/client = 6`; levels can end at the 25 s deadline before all operations
finish. Throughput counts completed operations only. Rejected operations are
counted separately and are never counted as successful.

| Clients | Processes × threads | Ops | Elapsed | Ops/s | Median | p95 | p99 | Max | Errors | Rejected overload | Other busies | Acked writes verified | Integrity |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 1 × 1 | 6 | 0.19 s | 32.2 | 13.9 ms | 60.4 ms | 60.4 ms | 60.4 ms | 0 | 0 | 0 | 1/1 | OK |
| 4 | 4 × 1 | 24 | 2.71 s | 8.9 | 47.9 ms | 122.9 ms | 162.3 ms | 162.3 ms | 0 | 0 | 0 | 7/7 | OK |
| 8 | 8 × 1 | 48 | 4.05 s | 11.9 | 99.1 ms | 173.3 ms | 196.2 ms | 196.2 ms | 0 | 0 | 0 | 14/14 | OK |
| 16 | 16 × 1 | 96 | 9.43 s | 10.2 | 111.3 ms | 260.0 ms | 372.0 ms | 376.0 ms | 0 | 0 | 0 | 32/32 | OK |
| 32 | 16 × 2 | 192 | 9.79 s | 19.6 | 156.1 ms | 331.5 ms | 432.2 ms | 494.3 ms | 0 | 0 | 0 | 61/61 | OK |
| 64 | 16 × 4 | 384 | 9.33 s | 41.1 | 217.7 ms | 579.2 ms | 767.3 ms | 841.6 ms | 0 | 0 | 0 | 143/143 | OK |
| 128 | 16 × 8 | 768 | 13.78 s | 55.7 | 489.2 ms | 2,418.8 ms | 5,105.3 ms | 6,065.8 ms | 0 | 0 | 0 | 305/305 | OK |
| 256 | 16 × 16 | 1,536 | 21.98 s | 69.9 | 941.6 ms | 7,463.0 ms | 9,142.0 ms | 10,114.6 ms | 1 | 0 | 1 | 603/603 | OK |
| 500 | 16 × 32 | 2,149 | 28.92 s | 74.3 | 2,987.2 ms | 10,196.3 ms | 11,019.4 ms | 12,253.2 ms | 157 | 81 | 76 | 630/630 | OK |
| 1,000 | 16 × 63 | 1,680 | 37.50 s | 44.8 | 10,340.1 ms | 18,153.7 ms | 19,688.7 ms | 20,642.4 ms | 551 | 489 | 61 | 122/122 | OK |

- **Lost acknowledged writes:** 0 at every level.
- **Integrity check (`verify_integrity`, no repair):** OK at every level.
- **Supported envelope (0 errors):** up to **128 simulated clients** with
  this workload on this host. Up to 16 clients is a comfortable interactive
  range with p95 below 0.4 s.
- At 256 clients there is 1 cross-process busy error. At 500 and 1,000 the
  store returns fast explicit `StoreBusyError` rejections plus some busy
  errors. There are no multi-minute hangs: waits are capped at the client's
  `busy_timeout` (10 s in this benchmark).
- **Phase 16 versus Phase 17 at 1,000 clients is not a like-for-like
  comparison.** Phase 16 used 1,000 threads in one process (141.7 s,
  1,019 ops, 7.2 ops/s, 219 errors, RSS 2,462 MB). Phase 17 uses 16
  processes × 63 threads (37.5 s, 1,680 ops, 44.8 ops/s, 551 errors of which
  489 are explicit overload rejections, RSS about 100 MB in the measured
  process). The client model, offered load and timeout differ.

## 4. Million-record benchmark

The database was seeded on the Windows host in a separate process, then
measured in a fresh process without reseeding.

- Physical rows: **1,000,000** (verified by `SELECT COUNT(*)`), 7 projects,
  seed 1600.
- Seed time: **675.216 s** (1,481 records/s), seed host Windows, DB after seed
  **3,422.6 MB**.
- Database after schema v6 indexes: **3,628.3 MB** (3,804.5 bytes/record).
- Measure wall time (all steps): **14.46 s** (one warm OS page-cache run after
  migration; search numbers below are from that fresh measurement process).

### Per-operation results

| Operation | Cold (first in process) | Warm repeats | Target | Result |
| --- | ---: | ---: | ---: | --- |
| Search, all projects | 466.1 ms first call | median 318.6 ms across 10 queries; p95/max 608.7 ms | <100 ms median | **Not met** |
| Search, project scope (9 queries) | — | median 496.2 ms; p95 684.5 ms | <100 ms median | **Not met** |
| Standard context | 656.1 ms | 25.3 ms (24.6–25.3) | <150 ms median | Cold not met; warm met |
| Fractal context | 1,330.7 ms | 59.4 ms (57.5–60.2) | <200 ms median | Cold not met; warm met |
| Session restoration | 26.5 ms | 20.6 ms (20.4–20.6) | <100 ms median | **Met** |
| Memory Atlas | 73.1 ms | — | — | Bounded (486 nodes, 1,542 edges, 143,393 total events) |
| Memory health (cold full analysis) | 2,612.1 ms | cached path in Phase 16 was 0.65 ms at 100k | <100 ms | Cold not met; cached incremental path meets |
| Retention dry run | 989.0 ms | — | — | Background only |
| Peak RSS | 121.6 MB | — | <256 MB | **Met** |

All prior Phase 16 measurements at 100,000 records are preserved in
`phase16_performance.json`; this run uses a stronger schema v6 with four extra
indexes and a different host, so it is not a direct before/after at the same
size.

### Phase 16 timeout cause and fix

The Phase 16 million-record run timed out at 600 s during the measurement
process. Phase 17 added per-step progress (`--out` partial file, stderr lines)
and found the cause: `memory_health` ran duplicate and stale queries that used
a narrow index and then read full event rows for the whole table (about
1 million random row reads from a 3.4 GB table). A single `find_duplicates`
call did not finish in 295 s.

Fixes in `fracktal/lifecycle.py` and `fracktal/store.py` (schema v6):

- Exact duplicates use a covering index
  `(project_id, content_sha256, status, created_at)` and an index-only grouped
  scan.
- Stale detection uses four targeted index-range queries instead of one OR over
  the table, and fetches summaries only for the 500 findings it returns.
- Importance buckets use a covering index.
- Project list for near-duplicates uses a covering index scan.

After the fix on the same 1M database: `find_duplicates` 0.9 s,
`find_stale` 1.0 s, `find_contradictions` 0.6 s (was over 10 minutes for
duplicates alone). The full measurement then completed with all steps above.

### Why search misses the 1M target

Search latency is dominated by FTS5 candidate lookup and row decoding at one
million records for common tokens (10 hits each). The median is 318.6 ms cold
on this host. Repeated identical queries hit the generation-keyed retrieval
cache (under 1 ms at 100k in Phase 16). A quality-preserving speedup would
need a candidate-index redesign; this phase did not truncate candidates.

### Larger sizes

10,000,000 physical records were not attempted: the 1M database after indexes
is 3.63 GB, and the host has about 27 GB free with a 1 GB reserve. 10M would
need roughly 36 GB plus WAL. 100M and 1B were not attempted. **Largest
completed workload: 1,000,000 records.**

## 5. Sustained soak

No new long soak was run in this session. The resumable runners exist and the
Phase 16 one-minute soak is unchanged (1,636 ops, 27.2 ops/s, 0 errors,
0 verification failures, peak RSS 99.13 MB):

```bash
python benchmarks/stress_phase16/soak_phase16.py --hours 6 \
  --state-file /tmp/fracktal_stress_phase16/soak_6h_state.json \
  --db /tmp/fracktal_stress_phase16/soak_6h.sqlite --resume
```

## 6. Reproduce

```bash
# Concurrency (Windows host, independent client processes)
python benchmarks/stress_phase17/concurrency_phase17.py \
  --clients 1,4,8,16,32,64,128,256,500,1000 --mode mixed \
  --max-seconds-per-level 25 --ops-per-client 6 \
  --out docs/beta/stress_phase17.json

# Million-record seed and measure with per-step progress
python benchmarks/stress_phase16/scale_phase16.py --records 1000000 \
  --keep --measure-timeout 600 --out docs/beta/stress_phase17.json

# Measure an existing 1M database again without reseeding
python benchmarks/stress_phase16/scale_phase16.py --mode measure \
  --single-size 1000000 --db <scale_1000000.sqlite> --out <partial.json>
```

Tests: `python -m pytest -q tests/test_phase17_concurrency.py` gives 7 passed.
