# Fracktal Phase 16 performance report

Product: Fracktal (Larity Labs). Release: `0.1.0b3` (`0.1.0-beta.3`).

All numbers on this page are measured. Raw data:
`docs/beta/phase16_performance.json` (Phase 16) and
`docs/beta/performance_scalability.json` (frozen Phase 15 baseline).

## What changed

1. **Planned search instead of loading 5,000 full rows.**
   - Count each query token in the FTS5 index first.
   - Selective queries use an implicit-AND `bm25` query that returns only the
     top candidates. If it returns fewer than the candidate cap, the OR-ranked
     candidates are merged in. Tokens with no matches are ignored.
   - Candidate rows are fetched by primary key through a materialized
     subquery, then the normal filters (project, session, kind, tags, path,
     visibility, status) apply.
   - Structural symbol scoring runs on the candidate rows (plus a recent window
     when the query has symbols).
   - Result: search reads hundreds of rows instead of thousands, and it can now
     match records older than the latest 5,000 rows.
2. **In-process retrieval cache keyed by database write generation.**
   - Every committed memory write bumps `meta.write_generation`.
   - Cached results are returned only when the generation matches. Any write
     from any process invalidates old entries.
3. **New SQLite indexes** (created with `CREATE INDEX IF NOT EXISTS`, so old
   databases migrate on open):
   `(project_id, memory_type, status, created_at DESC)`,
   `(project_id, status, created_at DESC)`, `(status, created_at DESC)`,
   `(project_id, content_sha256)`,
   `(project_id, event_type, status, created_at DESC)`.
4. **Batched context retrieval.** `build_context` loads all relevant records
   with one `retrieve_memories` call instead of one connection per record.
5. **Lifecycle maintenance fast paths.**
   - `find_duplicates`: exact duplicates use SQL `GROUP BY`; near-duplicate
     comparison loads only the latest 400 records per project using the
     project/status/time index with one batched content read.
   - `find_stale`: candidate rows are filtered in SQL instead of scanning every
     active row and decoding every tag list.
   - `memory_health`: persistent `memory_health_cache` table keyed by
     `(project, policy hash)` and database write generation. A cache hit
     reports `cached: true`.
6. **Bounded streaming export.** `iter_export_records` uses keyset pagination
   by `rowid` (500-row batches). `write_export_json` writes the full
   `fracktal-export` JSON one record at a time. The desktop
   `/api/memories/export` writes to a temporary file and sends it in 64 KB
   chunks.
7. **Telemetry writes use a persistent WAL connection with
   `synchronous=NORMAL`.** Context stats and the `session_start` audit row no
   longer pay one fsync per close. Memory writes keep `synchronous=FULL`.

## 100,000 records (100,005 stored events) — main result

Measured in a fresh process; each size is seeded in its own subprocess. Cold =
retrieval cache cleared before the call; warm = repeated call in the same
process. Full values (min / median / p95 / p99 / max) are in the JSON file.

| Metric | Phase 15 baseline | Phase 16 cold | Phase 16 warm | Target | Status |
| --- | ---: | ---: | ---: | --- | --- |
| Search (median) | 61.61 ms | **14.18 ms** | **0.88 ms** | < 20 ms | Pass (median) |
| Search (p95) | 92.2 ms | 56.83 ms | 1.16 ms | < 20 ms | **Fail** (see below) |
| Standard context (median) | 367.9 ms | **27.99 ms** | 3.32 ms | < 50 ms | Pass |
| Fractal context (median) | 582.15 ms | **32.75 ms** | 9.71 ms | < 100 ms | Pass |
| Session restore (median) | 104.84 ms | **1.81 ms** | 1.85 ms | < 30 ms | Pass |
| Memory health (cold full recompute) | 1952.67 ms | 766.5 ms | — | — | Improved 2.5x |
| Memory health (cached / incremental) | — | — | **0.65 ms** | < 100 ms | Pass (cache hit) |
| Retention dry run | 564.37 ms | 98.9 ms | — | — | Improved 5.7x |
| Atlas | 15.53 ms | 18.12 ms | — | — | Same range |
| Export (100,005 records) | 2566.12 ms | 3970.72 ms | — | bounded memory | Pass (slower, bounded) |
| Peak RSS during export | 390.9 MB | **96.8 MB** | — | < 100 MB interactive | Pass (marginal) |
| Export RSS growth | +213.8 MB (177.1 → 390.9) | **0.0 MB** (96.8 → 96.8) | — | bounded | Pass |
| Database size | 185.8 MB | 223.6 MB | — | — | Larger (+20%) because of new indexes |

Cold search p95 is **56.83 ms** over 30 cold samples (6 queries × 5 samples).
Per query at 100k (median cold): `batched retrieval latency` 13.81 ms,
`failed automatic LAN sync` 14.10 ms, `constraint loopback desktop`
13.84 ms, `unique_12345` 9.36 ms (0 hits), `checkpoint scalability state`
37.09 ms, `latency` 50.65 ms. The slow queries are single-common-token queries
("latency" matches 18,000 rows); SQLite FTS5 must rank all of them. The
planner still returns the right records, but this case does not meet the
20 ms goal.

## 1,000 and 10,000 records

| Size | Search cold median | Search warm median | Standard context cold | Fractal context cold | Session restore cold | RSS after open |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | 7.97 ms | 0.74 ms | 10.97 ms | 24.51 ms | 1.98 ms | 84.8 MB |
| 10,000 | 10.79 ms | 0.95 ms | 33.49 ms | 35.17 ms | 4.48 ms | 87.4 MB |
| 100,000 | 14.18 ms | 0.88 ms | 27.99 ms | 32.75 ms | 1.81 ms | 96.8 MB |

RSS is peak RSS of the fresh measurement process, including interpreter and
the `fracktal` import.

## Retrieval quality note

- The old search only looked inside the latest 5,000 filtered rows and loaded
  all of them. The new planner queries the whole FTS index, so records older
  than the latest 5,000 rows can now be found (better recall).
- Because of that, top-10 lists on the 100k benchmark data differ from the
  Phase 15 top-10 lists on all six benchmark queries (overlap 0/10 on the
  benchmark queries). That is expected: the old lists came only from the recent
  window; the new lists come from the global bm25 ranking. This is a ranking
  change, not a like-for-like "same top-10" result.
- Ranking contract kept: score order is descending; structural and lexical
  weights are unchanged (0.45 / 0.55, plus 0.15 embedding when enabled);
  project, session, kind, event type, tag, path, visibility and archived
  filters behave the same; an unknown token still returns only low-score
  structural hash matches, as before.
- `tests/test_phase16_perf.py` checks filters, visibility, archive, cache
  invalidation, health cache, export equivalence and contract behavior.
- An embedding-enabled store (`FRACKTAL_ENABLE_EMBEDDINGS=1`) is not covered by
  these benchmarks. Embedding scoring now runs on candidate rows only.

## Caveats

- The VM disk has very slow and variable `fsync` (a single full-sync commit
  ranged from about 65 ms to several seconds). This makes cold maintenance
  times noisy. Numbers here are from one benchmark run; raw JSON holds all
  samples.
- Cold `memory_health` still takes ~0.77 s at 100k. Only the cached
  (incremental) path meets the < 100 ms goal.
- `docs/beta/phase16_performance.json` holds every sample for this run.
- Reproduce: `.venv/bin/python benchmarks/phase16_perf.py --sizes 1000,10000,100000`.
