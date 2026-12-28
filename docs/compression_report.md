# Fractal compression research report (Phases 7–8)

## 1. Summary

Fracktal's second compression layer is an **adaptive hybrid recursive archive**
(format `FRK3`, `fracktal/fractal.py`). It represents a project's records as a
multi-level structure:

1. **Content-defined chunks (CDC)** with Gear hashing (avg 256 B, min 64 B,
   max 1024 B). Identical chunks are stored once.
2. **Re-Pair grammar rules** over chunk-symbol sequences. Each rule expands to
   two earlier symbols, so the node graph is a DAG with no cycles or forward
   references; rules can reference other rules (recursive levels).
3. **Parameterized templates** (exact masked skeleton + residual values) for
   recurring record shapes (dates, times, UUIDs, hex strings, numbers).
4. **Adaptive per-record selection** between graph references, template +
   residual, and inline storage, using measured compressed-size estimates.
5. **Hybrid block storage**: the resulting data stream (chunks, templates,
   residuals, inline records) is split into 512 KB blocks and each block is
   compressed with zlib, zstd or Brotli (whichever is smallest). The JSON header
   is compressed with the same selector.

Every record ends with its own SHA-256 digest; the archive is deterministic and
lossless. Limits reject cycles, forward references, excessive depth, oversized
blocks/streams, excessive expansion, truncation and corrupt headers.

### Does it meet the research target?

The target was "at least a 20% reduction in total physical storage against the
strongest practical conventional baseline on realistic agent-memory workloads."
The answer depends on which conventional baseline is "practical":

| Baseline (1 MB `agent_memory`, 1,331 records) | Bytes | Fractal full | Difference |
|---|---:|---:|---:|
| gzip per record (random-access) | 542,907 | 133,833 | **−75.3%** |
| zstd with 64 KB trained dictionary (random-access) | 462,204 | 133,833 | **−71.0%** |
| Conventional CDC dedup + per-chunk best codec | 631,086 | 133,833 | **−78.8%** |
| Block-compressed archive, 512 KB blocks, record index (random-access, same model as fractal) | 211,785 | 133,833 | **−36.8%** |
| Whole-archive gzip | 169,523 | 133,833 | −21.1% |
| Whole-archive zstd level 19 | 138,984 | 133,833 | −3.7% |
| Whole-archive LZMA preset 6 | 134,700 | 133,833 | −0.6% |
| Whole-archive Brotli quality 11 | 130,927 | 133,833 | **+2.2% (larger)** |

* **Against practical random-access conventional baselines, the target is met
  on some workloads and missed on others**: on `agent_memory@1mb` fractal is
  36.8% smaller than the block archive with the same random-access model, and
  71–79% smaller than per-record/dictionary/dedup baselines; on `json_records`,
  `self_similar` and `docs` it is 37–49% smaller than the block archive. On
  `logs`, `low_similarity`, `random` and `aiwg_artifacts` the improvement over
  the block archive is only 1–7%, and on `source_code` it is 1.5% *larger*. At
  10 MB quick mode it is 27–49% smaller than the block archive on
  `json_records`/`self_similar`/`docs`, 1–5% smaller on four others, and 0.2%
  larger on `source_code`.
* **Against whole-archive Brotli/zstd/LZMA it is not met.** Whole-archive codecs
  have one global entropy stream and no random access (they need to decompress
  the entire archive; measured medians 1.3–37.0 ms at 1 MB and 37–233 ms at
  10 MB, growing with size). At 1 MB fractal beats Brotli on `self_similar`
  (−9.7%) and `docs` (−8.7%), beats LZMA slightly on `random` (−0.1%), is within
  ~1–6% on `agent_memory`, `logs`, `json_records`, `source_code`,
  `aiwg_artifacts`, and is 11.3% larger on `low_similarity`. At 10 MB quick
  mode it is **larger than the best whole codec on all 9 corpora** (+0.1% to
  +48.9%), with zstd-19+LDM or LZMA strongest.

The 20% target is therefore **met on some agent-memory/structured workloads
against practical random-access baselines, not universally, and missed against
whole-archive codecs**. We report both and do not claim whole-archive
superiority.

## 2. Architecture of format v3

| Component | Implementation | Safeguard |
|---|---|---|
| CDC | Gear rolling hash; boundaries at avg 256 B, min 64 B, max 1024 B | bounded chunk size |
| Dedup | SHA-256 content key during encoding | one copy of each chunk |
| Grammar | Re-Pair pair substitution, rules reference earlier IDs only | forward/self-reference rejected; `max_rules=4096`, `max_rule_depth=32` |
| Templates | Regex masking of ISO dates/times, UUIDs, hex ≥16 chars, numbers with `\x00` | template count bounded by groups; residual must reconstruct exactly |
| Adaptive choice | per-record compressed-size estimate: inline vs graph vs template+residual | archive skipped if not smaller than inline storage |
| Hybrid blocks | 512 KB data-stream blocks, best of zlib/zstd/Brotli per block | `max_block_bytes=8 MB`, `max_stream_bytes=512 MB` |
| Header | JSON + best of zlib/zstd/Brotli | `header_len` limit; unknown codec rejected |
| Verification | SHA-256 per record (stored in header); every decoded record is checked | fails closed with `FractalDecodeError` |
| Resource limits | `max_expand_bytes=64 MB`, `max_expand_nodes=5M`, decompression output caps | prevents decompression bombs |
| Random access | decode only the blocks covering the record's slices, LRU cache of 3 blocks | no full-archive decode |

Design note: per-chunk and per-template SHA-256 digests were removed from the
header after measurement showed they cost ~19 KB on a 1 MB archive; every byte
is still verified against the owning record's SHA-256 digest.

### Why a hybrid instead of pure recursive representation?

A pure structural archive (`fractal_pure`, no conventional block codec) reached
only **1.14×** on `agent_memory@1mb` (919,694 B) because chunk/residual bytes
are still high-entropy. The recursive representation removes structural
duplication; conventional block compression then removes statistical
redundancy. Both are required. Hybrid v3 improved `agent_memory@1mb` from
415,609 B (first design) to 133,833 B.

## 3. Results at 1 MB (full matrix, raw JSON: `docs/compression_results.json`)

`fractal_full` uses `level=19` (zstd 19; Brotli quality 11; zlib 9); whole
codecs use gzip 6, zstd 19 + long-distance matching above 8 MB, Brotli 11, LZMA
preset 6. All byte counts include headers, indexes, digests, dictionaries and
all other overhead.

| Corpus (1 MB target) | Raw framing | Fractal full | Ratio | Best whole codec | Δ vs whole | Block archive | Δ vs block | Encode s | Random access median |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| agent_memory | 1,177,921 | 133,833 | 7.84× | Brotli 130,927 | +2.2% | 211,785 | **−36.8%** | 7.7 | 0.009 ms |
| logs | 1,071,528 | 123,605 | 8.54× | Brotli 122,000 | +1.3% | 132,716 | −6.9% | 8.4 | 0.015 ms |
| json_records | 1,162,657 | 106,056 | 9.89× | Brotli 101,352 | +4.6% | 170,026 | **−37.6%** | 9.7 | 0.007 ms |
| self_similar | 1,139,823 | 66,136 | 15.86× | Brotli 73,270 | **−9.7%** | 130,621 | **−49.4%** | 9.0 | 0.036 ms |
| low_similarity | 1,102,449 | 538,929 | 1.95× | Brotli 484,417 | +11.3% | 569,919 | −5.4% | 7.2 | 0.008 ms |
| random | 1,076,519 | 1,062,866 | 0.99× | LZMA 1,064,184 | −0.1% | 1,076,588 | −1.3% | 6.9 | 0.014 ms |
| source_code | 1,081,815 | 202,410 | 5.32× | Brotli 192,804 | +5.0% | 199,470 | +1.5% | 9.5 | 0.033 ms |
| docs | 1,132,556 | 63,698 | 16.48× | Brotli 69,782 | **−8.7%** | 123,410 | **−48.4%** | 7.9 | 0.023 ms |
| aiwg_artifacts | 1,070,896 | 263,150 | 3.99× | Brotli 248,683 | +5.8% | 268,911 | −2.1% | 8.8 | 0.027 ms |

Other observations:

- **Random/incompressible data**: fractal selects an uncompressed block
  (`RAW`) and stores ~1.06 MB, no blow-up beyond ~1.3% (header + framing);
  whole LZMA is slightly smaller by 0.1%.
- **Compression throughput** is the main weakness: 7–10 s per MB at level 19
  in pure Python (0.11–0.15 MB/s), versus 0.1–1 s for whole zstd/Brotli. At
  10 MB in quick mode `fractal_full` took **61 s** (~0.17 MB/s) on
  `agent_memory`. Fractal compaction is an offline/administrative step; normal
  writes stay zlib inline.
- **Decompression** of all records: 0.006–0.40 s per MB (self_similar is
  slowest).
- **Peak Python-traced RAM during encode**: 4.4–6.4 MB at 1 MB (plus
  interpreter/library RSS).
- **Random access**: fractal 0.007–0.036 ms median (0.011–0.7 ms p95) at 1 MB
  because only the covering 512 KB block(s) are decompressed and cached;
  0.02–1.23 ms at 10 MB. Whole-archive codecs needed 1.3–37.0 ms per access at
  1 MB and 37–233 ms at 10 MB (they decode the whole archive per access).
- **Verification**: 0 digest/verification failures for every method/corpus;
  all records reconstructed byte-identically.

### 10 MB results (quick mode)

Raw data files: `docs/compression_results_10mb.json` (8 corpora) and
`docs/compression_results_10mb_agent_memory.json` (`agent_memory`).
Quick mode uses Brotli quality 9, LZMA preset 3, and fractal `level=6`
(zstd level 6 / Brotli quality 6 blocks). Whole zstd still used level 19 with
long-distance matching.

`agent_memory` (13,091 records, 10.49 MB raw):

| Method | Bytes | Ratio | Encode s | Random access median |
|---|---:|---:|---:|---:|
| raw | 11,759,001 | 0.89× | 0.18 | 37.2 ms |
| block_archive | 2,219,366 | 4.72× | 0.86 | 0.26 ms |
| gzip_whole | 1,610,986 | 6.51× | 0.39 | 76.3 ms |
| zstd_whole (19 + LDM) | 1,269,007 | 8.26× | 8.46 | 40.5 ms |
| brotli_whole (q9) | 1,448,334 | 7.24× | 1.09 | 62.5 ms |
| lzma_whole (preset 3) | 1,502,772 | 6.98× | 2.12 | 145.8 ms |
| zstd_dict | 5,011,411 | 2.09× | 1.98 | 0.01 ms |
| fractal_full | 1,503,669 | 6.97× | 61.08 | 0.53 ms |

At 10 MB the fractal archive is **32.2% smaller than the block archive**, but
**18.5% larger than whole zstd-19+LDM** and 3.8% larger than Brotli q9.
Fractal's structural counts grew with history: 4,692 unique chunks, 86 grammar
rules (depth 3, 1 rule referencing another rule) and 199 templates with 3,975
template instances across 13,091 records — structural reuse across records and
recursive levels is present and increases with history. `source_code@10mb`
produced 80 rules at depth 17; `aiwg_artifacts@10mb` 13 rules at depth 4.
Whole zstd-19 with long-distance matching is very strong at 10 MB: the header
is 560 KB for `agent_memory` (record SHA-256 digests dominate) while the
compressed data blocks are 943 KB, less than any whole-archive codec total.

Quick-mode summary for the other eight 10 MB corpora (`fractal_full` vs best
whole codec vs block archive):

| Corpus | Fractal bytes | Ratio | Best whole codec bytes | Δ vs whole | Block archive bytes | Δ vs block | Encode s | Random access median |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| logs | 1,481,833 | 7.08× | zstd 1,210,782 | +22.4% | 1,526,952 | −3.0% | 53.9 | 0.70 ms |
| json_records | 1,311,440 | 8.00× | zstd 1,030,545 | +27.3% | 1,796,064 | −27.0% | 62.8 | 0.86 ms |
| self_similar | 879,222 | 11.93× | zstd 758,783 | +15.9% | 1,388,425 | −36.7% | 66.5 | 0.03 ms |
| low_similarity | 5,550,863 | 1.89× | zstd 3,728,617 | +48.9% | 5,811,520 | −4.5% | 69.0 | 0.47 ms |
| random | 10,608,561 | 0.99× | zstd 10,603,161 | +0.1% | 10,738,612 | −1.2% | 55.9 | 0.05 ms |
| source_code | 2,221,337 | 4.73× | zstd 1,769,814 | +25.5% | 2,216,358 | +0.2% | 60.5 | 1.15 ms |
| docs | 562,705 | 18.64× | lzma 474,196 | +18.7% | 1,111,938 | −49.4% | 53.4 | 0.02 ms |
| aiwg_artifacts | 2,979,949 | 3.53× | zstd 2,431,255 | +22.6% | 3,093,632 | −3.7% | 55.0 | 1.23 ms |

Encoding at 10 MB quick mode took 53–69 s per corpus (~0.15–0.20 MB/s),
confirming that fractal compaction is an offline maintenance step. Whole-archive
codecs needed 37–233 ms per random access at 10 MB; fractal needed 0.02–1.23 ms.

No 100 MB or 1 GB run was completed (fractal encode scales linearly at roughly
10 min per 100 MB in quick mode; time limits of the qualification environment);
`--sizes 100mb` and `--sizes 1gb` exist in the benchmark CLI. See
`docs/benchmark_methodology.md` for the exact status of each size. Not measured:
incremental-update cost, storage growth over time, separate CPU-time metric
(wall time and traced memory are reported), and a real git-history corpus.

## 4. Ablations (1 MB, bytes; full JSON in `docs/compression_results.json`)

`fractal_pure` = structural representation only (no block codec).
`dedup_only` = CDC dedup + hybrid blocks, no Re-Pair, no templates.
`no_adaptive` = everything forced through the graph path instead of inline.

| Corpus | pure | dedup_only | no_repair | no_templates | no_adaptive | full |
|---|---:|---:|---:|---:|---:|---:|
| agent_memory | 919,694 | 133,667 | 133,895 | 133,525 | 139,745 | 133,833 |
| logs | 1,064,672 | 123,615 | 123,611 | 123,608 | 134,520 | 123,605 |
| json_records | 1,062,487 | 104,133 | 106,065 | 104,120 | 110,454 | 106,056 |
| self_similar | — | 73,609 | 66,141 | 73,608 | 66,141 | 66,136 |
| low_similarity | — | 538,959 | 538,959 | 538,933 | 555,830 | 538,929 |
| random | — | 1,062,872 | 1,062,872 | 1,062,866 | 1,078,412 | 1,062,866 |
| source_code | — | 202,953 | 202,419 | 202,962 | 210,182 | 202,410 |
| docs | — | 73,272 | 63,704 | 73,237 | 66,843 | 63,698 |
| aiwg_artifacts | — | 263,122 | 263,157 | 263,180 | 266,186 | 263,150 |

Findings:

- **Hybrid conventional blocks are essential**: pure structural storage is
  5–7× larger on text corpora.
- **CDC dedup is the main storage win** over a block archive without dedup.
- **Adaptive inline/graph selection** consistently saves 3–17 KB (largest
  relative effect on logs/random/low-similarity where graph encoding would add
  overhead).
- **Templates are the main structural win on self-similar/document corpora**:
  disabling templates raises `self_similar` from 66,136 to 73,608 B (+11.3%),
  `docs` from 63,698 to 73,237 B (+15.0%) and `source_code` from 202,410 to
  202,962 B (+0.3%). They are slightly negative on `json_records` (+1.9 KB) and
  neutral elsewhere at 1 MB.
- **Re-Pair grammar rules contribute little at 1 MB**: disabling rules gives
  133,895 vs 133,833 on `agent_memory` (+0.05%), 123,611 vs 123,605 on logs,
  106,065 vs 106,056 on `json_records`, 66,141 vs 66,136 on `self_similar` and
  63,704 vs 63,698 on `docs` — all within 62 bytes. Rule metadata costs about as
  much as the block compression already saves on repeated sequences at this
  size. The `json_records` +1.9 KB penalty comes from templates, not rules.
  At 10 MB, rules are more active on real source code (80 rules, depth 17) and
  `agent_memory` (86 rules, depth 3), but quick mode did not measure a 10 MB
  ablation matrix, so their individual 10 MB byte contribution is unmeasured.
- Rules referencing rules existed up to depth 17 (`source_code@10mb`); at 1 MB
  max depth was 2. The 20%+ whole-archive target is not reached by recursion
  alone.

This is a negative result for "recursion alone beats conventional codecs": the
fractal mechanism is valuable as a **structural deduplicator in front of block
codecs** and as a **random-access-friendly archive**, not as a replacement for
whole-archive compression.

## 5. Store integration and safeguards

- `FracktalStore.compact_project()` creates one archive per project, verifies
  every original record can be reconstructed, and replaces inline blobs only if
  the archive (header + blocks + SQLite row overhead) is smaller. Events stay
  searchable (FTS text is kept); `retrieve_memory`, `verify_integrity`,
  backup/migration and context builders transparently decode `codec='fractal'`.
- New writes after compaction remain inline zlib; repeated compaction rewrites
  the project archive. Archive reader instances are cached (max 2) per store.
- **Cross-project isolation**: archives are keyed by `project_id`; a store
  instance never decodes another project's archive for a record.
- Compaction was verified lossless and tamper-evident (modified archive byte,
  truncated archive, corrupted digest, cycle/forward reference, excessive
  depth, bomb limits) in `tests/test_fractal.py` (14 tests).
- On projects with little redundancy or small histories, compaction is skipped
  with `reason: archive is not smaller than inline storage`; tests show
  structured log projects compact by ~9.5% in SQLite accounting.

## 6. Reproduce

```bash
# 1 MB full matrix (all corpora, all ablations, ~12 min):
.venv/bin/python benchmarks/compression_bench.py --sizes 1mb \
  --output docs/compression_results.json

# 10 MB quick matrix:
.venv/bin/python benchmarks/compression_bench.py --sizes 10mb --quick \
  --output docs/compression_results_10mb.json

# Store compaction tests:
.venv/bin/python -m pytest -q tests/test_fractal.py
```

Raw machine-readable results: `docs/compression_results.json`,
`docs/compression_results_10mb.json`,
`docs/compression_results_10mb_agent_memory.json`.

## 7. Recommended next steps

1. Speed up encoding (currently pure-Python CDC/Re-Pair/template passes dominate
   the 61 s/10 MB time); candidate: cache pair statistics incrementally, use
   vectorized/compiled helpers, or cap Re-Pair work per run.
2. Add larger-scale tests with a streaming encoder (100 MB / 1 GB), measuring
   where zstd window limits and header overhead change the balance.
3. Explore a compact binary header (record SHA-256 digests are 42 KB per 1 MB of
   ~1 KB records) and store chunk identity as a short hash.
4. Test Brotli quality 11 blocks with a larger block size on text corpora; the
   quick-mode 10 MB numbers show zstd-19+LDM remains the strongest archival
   baseline.
5. Keep the adaptive selector: do not force Re-Pair/templates when the
   compressed-size estimate shows no win (e.g. `json_records` at 1 MB).

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
