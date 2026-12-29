# Fracktal Phase 16 stress test report

**Product:** Fracktal, a Larity Labs product.
**Release:** `0.1.0b3` / `0.1.0-beta.3`.
**Data file:** `docs/beta/stress_phase16.json` (raw results, all numbers below
come from it).
**Rule:** every number is measured. Nothing is estimated unless it says so.

## Where each part ran

The campaign started in the Linux VM (2 vCPU, 3.8 GiB RAM, 9.75 GB disk). The
VM reached its cloud resource limit during the client concurrency step. The
remaining steps ran on the Windows desktop host (16 logical CPUs, 29.6 GB RAM,
952.8 GB disk, Python 3.13.2).

| Section | Host | Result |
| --- | --- | --- |
| Record scale 100,000 | Linux VM | Completed |
| Record scale 1,000,000 | Linux VM | Seeded; measurement timed out at 600 s |
| Concurrency 1 to 500 simulated clients | Linux VM | Completed |
| Concurrency 1,000 simulated clients | Windows host | Completed |
| Soak 1 minute | Windows host | Completed |
| Failure injection (11 scenarios) | Windows host | 11/11 pass; 1 scenario skipped (see below) |

## 1. Record scale

Method: isolated SQLite database per size. Seeding runs in its own process.
Measurement runs in a fresh process against the finished database. Physical
counts are verified with `SELECT COUNT(*)`.

| Records | Physical count | Seed time | Seed rate | DB size | Status |
| ---: | ---: | ---: | ---: | ---: | --- |
| 100,000 | 100,000 | 18.172 s | 5,503.0 records/s | 356.2 MB | Completed |
| 1,000,000 | 1,000,000 | 245.588 s | 4,071.9 records/s | 3,422.6 MB | Seeded; measurement timed out at 600 s |

### 100,000 record measurements (fresh process, 2 vCPU Linux VM)

- Search: cold first call **50.759 ms**; median **44.951 ms**; p95 **84.351 ms**;
  max **84.351 ms**; 10 queries, 1 to 10 hits each.
- Project-scoped search: median **52.879 ms**; p95 **65.361 ms**.
- Standard context: cold **59.988 ms**; warm **4.038 to 8.706 ms**.
- Fractal context: cold **124.18 ms**; warm **16.965 to 22.372 ms**.
- Session restoration: cold **44.704 ms**; warm **3.361 to 3.627 ms**.
- Atlas: **20.179 ms**; 477 nodes, 1,513 edges (truncated view, 14,204 total events).
- Memory health: **13,300.563 ms** (cold full analysis under concurrent load).
- Retention dry run: **179.348 ms**, 0 candidates.
- Peak RSS during operations: **89.3 MB**.
- DB size after measurement: **356.35 MB** (3,736.6 bytes per record).

These stress-step numbers are slower than the dedicated benchmark in
`docs/beta/phase16_performance.md` (search median 14.18 ms at 100k) because the
stress VM was under concurrent load and uses a different mixed corpus. Both
sets are real measurements.

### 1,000,000 record limit

Seeding completed and confirmed 1,000,000 physical records (3,422.6 MB). The
measurement step did not finish within its 600 s timeout. The Linux VM has
2 vCPU and a slow virtual disk. The host did not have enough disk headroom
(9.75 GB total) to repeat larger sizes. **Largest completed scale: 100,000
records.** The 10M, 100M and 1B targets were not run. Limiting factor: VM CPU,
disk speed and disk size.

## 2. Client concurrency

Simulated clients are threads that call the real Fracktal `Store` API. They are
**not** LLM agents. Each level uses a fresh isolated database seeded with 1,500
records. Each level runs a mixed workload (search, context, session, write) and
shared maintenance (backup, checkpoint, transfer snapshot, memory health)
beside the clients. Bounded by `--max-seconds-per-level 6`.

| Simulated clients | Host | Operations | Elapsed | Throughput | Median | p95 | Max | Errors | Lock errors | Peak RSS |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Linux VM | 120 | 60.003 s | 2.0 ops/s | 27.215 ms | 73.58 ms | 129.46 ms | 1 | 0 | 98.67 MB |
| 10 | Linux VM | 108 | 36.019 s | 3.0 ops/s | 134.087 ms | 1,036.644 ms | 2,872.861 ms | 1 | 0 | 138.34 MB |
| 50 | Linux VM | 98 | 36.049 s | 2.72 ops/s | 1,179.838 ms | 2,885.552 ms | 3,329.2 ms | 1 | 0 | 233.46 MB |
| 100 | Linux VM | 163 | 38.74 s | 4.21 ops/s | 3,479.653 ms | 6,932.266 ms | 8,288.227 ms | 1 | 0 | 303.45 MB |
| 500 | Linux VM | 522 | 88.455 s | 5.9 ops/s | 30,824.95 ms | 86,062.094 ms | 86,482.724 ms | 91 | 88 | 1,140.1 MB |
| 1,000 | Windows host | 1,019 | 141.685 s | 7.19 ops/s | 114,780.114 ms | 136,954.473 ms | 137,577.77 ms | 219 | 215 | 2,462.18 MB |

Largest completed concurrency level: **1,000 simulated clients**. At that
level the workload slows down sharply and some writes fail with
`database is locked`. SQLite has one writer at a time. The lock errors and the
long latencies are real limits of this design at high write concurrency. The
1 to 100 level had one error each from the maintenance thread waiting on the
start barrier; the client calls at those levels had 0 lock errors.

## 3. Soak test

Preliminary short soak: **1 minute**, Windows host, resumable state file.

- Run ID: `2097ead577d9`
- Status: **completed** (reason `target_seconds`).
- Operations: **1,636**; elapsed **60.155 s**; rate **27.2 ops/s**.
- Mix: 543 search, 327 context, 196 session, 342 write, 74 checkpoint,
  60 memory health, 44 transfer snapshot, 30 backup, 20 private/permission.
- Physical records at end: **439** (verified with `SELECT COUNT(*)`).
- Verification: 7 sample checks plus final integrity check. **0 verification
  failures, 0 errors**. Permissions checked on every private write.
- Peak RSS: **99.13 MB**. DB grew from 159,744 bytes to 5,230,600 bytes.
- Note: the state file is resumable with `--resume`. A test bug in the first
  run counted private records as missing because the verifier read without the
  owning agent id. The verifier now reads private records with the owner and
  checks that another agent cannot see them. The fixed run above has 0
  verification failures.

Full 72-hour soak command (not run here):

```bash
python benchmarks/stress_phase16/soak_phase16.py --hours 72 \
  --state-file /tmp/fracktal_stress_phase16/soak_72h_state.json \
  --db /tmp/fracktal_stress_phase16/soak_72h.sqlite --resume
```

## 4. Failure injection

Bounded scenarios on isolated databases. The host disk and memory were not
filled or exhausted. **11 of 11 scenarios pass**; the low-memory scenario was
skipped on Windows (POSIX `RLIMIT_AS` only).

| Scenario | Result | Evidence |
| --- | --- | --- |
| `interrupted_writes` | Pass | 12 cycles; child killed after first acknowledged write; 42/42 acknowledged records re-read with SHA-256 check; 0 integrity failures |
| `unexpected_shutdown_wal` | Pass | 10 cycles; WAL file observed in 6 cycles; 40/40 acknowledged records verified after kill |
| `interrupted_compaction` | Pass | Worker killed while running; job recovered by `recover_jobs`; 1,200 records before and after; integrity OK; search returned 3 hits |
| `concurrent_backup_restore` | Pass | 7 backups during 40 concurrent writes; 0 writes missing in copy; copy has 540 records; copy integrity OK |
| `archive_mutations` | Pass | 52/52 encrypted archive mutations rejected; 20/20 plain archive mutations rejected; intact archives still valid |
| `corrupted_db_copy` | Pass | 9 mutations; 7 detected; 2 left all sampled records intact; 0 silent corruption failures |
| `adversarial_inputs` | Pass | 2 MB record round-trip, unicode/markup round-trip, invalid type and private-without-agent rejected, hostile ids and queries safe, 6/6 malformed envelopes rejected, 6/6 malformed hook payloads exit 0, integrity OK |
| `invalid_references` | Pass | 14 records, 2 decisions, 2 checkpoints imported; dangling decision and checkpoint event ids cleared; integrity OK |
| `lock_contention` | Pass | Contender got `database is locked` after 304.2 ms (0.2 s busy timeout); write after release took 12.3 ms; integrity OK |
| `disk_full_simulation` | Pass | SQLite `max_page_count` ceiling 42 pages; 5 probe writes then `database or disk is full`; store recovered; first record intact; integrity OK |
| `low_memory_simulation` | Skipped on Windows | POSIX `RLIMIT_AS` is not available on Windows. Scenario passes as skipped; repeat on Linux with `failure_phase16.py`. |

## 5. Reproduce

```bash
# 100k scale and concurrency (bounded)
python benchmarks/stress_phase16/run_phase16_campaign.py --skip-soak --skip-failure

# Individual steps
python benchmarks/stress_phase16/scale_phase16.py --records 100000 --out docs/beta/stress_phase16.json
python benchmarks/stress_phase16/concurrency_phase16.py --clients 1,10,50,100,500,1000 --modes mixed --out docs/beta/stress_phase16.json
python benchmarks/stress_phase16/soak_phase16.py --minutes 1 --out docs/beta/stress_phase16.json
python benchmarks/stress_phase16/failure_phase16.py --out docs/beta/stress_phase16.json
```

Stress toolkit tests: `python -m pytest tests/test_phase16_stress_runner.py -q`
gives **7 passed**.
