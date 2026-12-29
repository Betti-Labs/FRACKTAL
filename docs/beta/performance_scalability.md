# Performance and scalability — Phase 15

Measured by `benchmarks/scale_phase15.py` on the qualification VM (Linux,
2 vCPU, 3.8 GiB RAM; Python 3.12). Full JSON:
`docs/beta/performance_scalability.json`. Each size ran in a fresh subprocess.
Synthetic project has 1,000 / 10,000 / 100,000 records plus 12 decisions and 5
checkpoints. Token counts are Fracktal estimates (`ceil(chars/4)`), not provider
usage. No physical CyberGeek/KAMRUI numbers are included here.

| Metric | 1,000 | 10,000 | 100,000 |
|--------|------:|-------:|--------:|
| Seed bulk insert (s) | 0.11 | 0.52 | 5.53 |
| Search median / p95 (ms) | 10.7 / 21.7 | 51.1 / 60.4 | 61.6 / 92.2 |
| Standard context build (ms) | 17.9 | 110.0 | 367.9 |
| Fractal context build (ms) | 37.2 | 214.4 | 582.2 |
| Session restoration `session_start` (ms) | 7.1 | 33.1 | 104.8 |
| Memory Atlas payload (ms) | 14.2 | 18.5 | 15.5 |
| Atlas nodes returned / truncated | 441 / yes | 441 / yes | 441 / yes |
| Sessions list (ms) | 3.7 | 18.9 | 103.7 |
| Checkpoint preview (ms) | 3.0 | 9.3 | 57.1 |
| Memory health (ms) | 513.6 | 812.3 | 1,952.7 |
| Retention dry run (ms) | 7.8 | 57.3 | 564.4 |
| Full-history export (ms, reference only) | 23.6 | 423.8 | 2,566.1 |
| Database + WAL size | 2.0 MB | 18.6 MB | 185.8 MB |
| Peak RSS before full export (MB) | 84.6 | 95.2 | 177.1 |
| Peak RSS including full export (MB) | 86.3 | 114.2 | 390.9 |

## Bottleneck found and fixed

The first run showed `memory_health` taking about 17 seconds even at 1,000
records. Cause: near-duplicate detection re-tokenized both texts for every pair
and ran `difflib.SequenceMatcher` on candidates (up to 400 items per project,
about 80,000 pairs). `find_duplicates` now computes token sets once per record
and uses token-set Jaccard directly (`fracktal/lifecycle.py`). At 1,000 records
`memory_health` dropped from about 17 s to **0.51 s**; 100,000 records take
1.95 s. A focused regression test still finds exact and near duplicates.

## Memory behavior

- Atlas is bounded by `max_nodes` / `max_events`: 441 nodes were returned at all
  sizes with `truncated: true`, never loading the full event history.
- Search, context, session restoration, Atlas, health and retention stayed
  between 85 MB and 177 MB peak RSS before the optional full-history export.
- The legacy full-history JSON export is an explicit user action and loads the
  project into memory (391 MB peak at 100k); the desktop Memories UI uses
  paginated requests instead. This export is not used by interactive flows.
- Context builders return token-bounded packs (1,498–1,500 estimated tokens
  for the 1,500 budget in the standard builder; fractal packs 578–588 tokens at
  the budget used in the benchmark).
- Fragmented fractal compaction was not run on the 100k benchmark because the
  synthetic records were inserted inline; Phase 14 compaction and interactive
  performance tests remain preserved.

## Status of targets

- 100k search under 100 ms p95 and Atlas under 20 ms are met on this VM.
- Fractal context build at 100k (582 ms) is slower than the standard builder
  (368 ms) in this synthetic workload; keep budgets and project sizes in mind.
- Real-machine numbers must be measured by `scripts/qualify_cybergeek.ps1` and
  `scripts/qualify_kamrui.sh` on CyberGeek and KAMRUI.
