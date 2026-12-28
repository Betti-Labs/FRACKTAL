"""Compression research benchmark for FRACKTAL.

Compares raw storage, conventional codecs, dictionary compression, conventional
content-defined deduplication, fractal-only, hybrid fractal and ablations.

Everything reported is the physical archive size in bytes, including headers,
indexes, dictionaries, grammar rules and templates. Verification decompresses
every record and compares SHA-256.

Usage examples:
  python benchmarks/compression_bench.py --sizes 1mb --corpora agent_memory,random
  python benchmarks/compression_bench.py --sizes 1mb,10mb --output docs/compression_results.json
  python benchmarks/compression_bench.py --sizes 100mb --corpora agent_memory,random \
      --methods zstd_whole,gzip_whole,zstd_dict,dict_dedup,fractal_full
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import lzma
import os
import statistics
import struct
import sys
import time
import tracemalloc
import zlib
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks import corpora
from fracktal.fractal import (
    BROTLI,
    FractalConfig,
    FractalDecodeError,
    FractalReader,
    FractalWriter,
    RAW,
    ZLIB,
    ZSTD,
    best_inline,
    cdc_chunks,
    decompress_bytes,
)

try:
    import zstandard as _zstd
except Exception:  # pragma: no cover
    _zstd = None

try:
    import brotli as _brotli
except Exception:  # pragma: no cover
    _brotli = None

SIZE_UNITS = {"kb": 1024, "mb": 1024**2, "gb": 1024**3}

ALL_METHODS = [
    "raw",
    "block_archive",
    "gzip_whole",
    "zstd_whole",
    "brotli_whole",
    "lzma_whole",
    "gzip_per_record",
    "zstd_dict",
    "dict_dedup",
    "fractal_pure",
    "fractal_no_repair",
    "fractal_no_templates",
    "fractal_no_adaptive",
    "fractal_dedup_only",
    "fractal_full",
]

FRACTAL_VARIANTS = {
    "fractal_pure": dict(use_conventional=False),
    "fractal_no_repair": dict(use_repair=False),
    "fractal_no_templates": dict(use_templates=False),
    "fractal_no_adaptive": dict(adaptive=False),
    "fractal_dedup_only": dict(use_repair=False, use_templates=False),
    "fractal_full": dict(),
}


def parse_size(text: str) -> int:
    text = text.strip().lower()
    for unit, multiplier in SIZE_UNITS.items():
        if text.endswith(unit):
            return int(float(text[: -len(unit)]) * multiplier)
    return int(text)


def parse_size_label(label: str) -> str:
    return label.strip().lower()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def measure(fn: Callable[[], Any]) -> Tuple[Any, float, float]:
    """Run fn, return (result, seconds, peak_tracemalloc_kb)."""
    tracemalloc.start()
    started = time.perf_counter()
    result = fn()
    elapsed = time.perf_counter() - started
    _current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return result, elapsed, peak / 1024.0


def sort_ids(records: Dict[str, bytes]) -> List[str]:
    return sorted(records)


# ----------------------------------------------------------------------
# Archive helpers
# ----------------------------------------------------------------------


def frame_records(records: Dict[str, bytes]) -> bytes:
    """Logical container: JSON index (id, len, sha256) + raw record bytes."""
    ids = sort_ids(records)
    header = []
    offset = 0
    body_parts = []
    for rid in ids:
        data = records[rid]
        header.append([rid, offset, len(data), sha256_bytes(data)])
        body_parts.append(data)
        offset += len(data)
    header_bytes = json.dumps(header, separators=(",", ":")).encode("utf-8")
    return struct.pack("<I", len(header_bytes)) + header_bytes + b"".join(body_parts)


def unframe_records(container: bytes) -> Dict[str, bytes]:
    (header_len,) = struct.unpack("<I", container[:4])
    header = json.loads(container[4 : 4 + header_len].decode("utf-8"))
    body = container[4 + header_len :]
    out = {}
    for rid, offset, length, digest in header:
        data = body[offset : offset + length]
        if sha256_bytes(data) != digest:
            raise ValueError(f"record {rid} digest mismatch")
        out[rid] = data
    return out


class WholeArtifact:
    def __init__(self, kind: str, blob: bytes, raw_container_len: int):
        self.kind = kind
        self.blob = blob
        self.raw_container_len = raw_container_len

    def size(self) -> int:
        return len(self.blob)

    def decompress_all(self) -> Dict[str, bytes]:
        kind = self.kind
        if kind == "gzip":
            container = gzip.decompress(self.blob)
        elif kind == "zstd":
            container = _zstd.ZstdDecompressor().decompress(self.blob)
        elif kind == "brotli":
            container = _brotli.decompress(self.blob)
        elif kind == "lzma":
            container = lzma.decompress(self.blob)
        else:
            container = self.blob
        return unframe_records(container)

    def random_access(self, rid: str, records_index: Optional[Dict[str, Any]] = None) -> bytes:
        # Whole-archive codecs must decompress everything for one record.
        return self.decompress_all()[rid]


class PerRecordArtifact:
    def __init__(self, kind: str, blobs: Dict[str, bytes], index: bytes, dict_blob: bytes = b""):
        self.kind = kind
        self.blobs = blobs
        self.index = index
        self.dict_blob = dict_blob

    def size(self) -> int:
        return sum(len(b) for b in self.blobs.values()) + len(self.index) + len(self.dict_blob)

    def decompress_all(self) -> Dict[str, bytes]:
        if self.kind == "gzip_per_record":
            return {rid: gzip.decompress(b) for rid, b in self.blobs.items()}
        if self.kind == "zstd_dict":
            dctx = (
                _zstd.ZstdDecompressor(
                    dict_data=_zstd.ZstdCompressionDict(self.dict_blob)
                )
                if self.dict_blob
                else _zstd.ZstdDecompressor()
            )
            return {rid: dctx.decompress(b) for rid, b in self.blobs.items()}
        raise ValueError(self.kind)

    def random_access(self, rid: str, records_index: Optional[Dict[str, Any]] = None) -> bytes:
        blob = self.blobs[rid]
        if self.kind == "gzip_per_record":
            return gzip.decompress(blob)
        dctx = (
            _zstd.ZstdDecompressor(dict_data=_zstd.ZstdCompressionDict(self.dict_blob))
            if self.dict_blob
            else _zstd.ZstdDecompressor()
        )
        return dctx.decompress(blob)


class BlockArtifact:
    """Practical conventional baseline: record index + block-compressed body."""

    BLOCK_SIZE = 512 * 1024

    def __init__(self, index: bytes, blobs: List[bytes]):
        self.index = index
        self.blobs = blobs
        self.meta = json.loads(index.decode("utf-8"))
        self.records = {entry[0]: entry for entry in self.meta["records"]}
        self.blocks = self.meta["blocks"]
        self._cache: Dict[int, bytes] = {}

    def size(self) -> int:
        return len(self.index) + sum(len(b) for b in self.blobs)

    def _block(self, idx: int) -> bytes:
        if idx not in self._cache:
            if len(self._cache) >= 3:
                self._cache.pop(next(iter(self._cache)))
            codec_id, raw_len = self.blocks[idx][0], self.blocks[idx][2]
            self._cache[idx] = decompress_bytes(codec_id, self.blobs[idx], raw_len)
        return self._cache[idx]

    def _read(self, offset: int, length: int) -> bytes:
        if length == 0:
            return b""
        first_block = offset // self.BLOCK_SIZE
        last_block = (offset + length - 1) // self.BLOCK_SIZE
        out = bytearray()
        for idx in range(first_block, last_block + 1):
            data = self._block(idx)
            block_start = idx * self.BLOCK_SIZE
            take_start = max(offset, block_start) - block_start
            take_end = min(offset + length, block_start + len(data)) - block_start
            out.extend(data[take_start:take_end])
        return bytes(out)

    def decompress_all(self) -> Dict[str, bytes]:
        out = {}
        for rid, entry in self.records.items():
            data = self._read(int(entry[1]), int(entry[2]))
            if sha256_bytes(data) != entry[3]:
                raise ValueError(f"record {rid} digest mismatch")
            out[rid] = data
        return out

    def random_access(self, rid: str, records_index: Optional[Dict[str, Any]] = None) -> bytes:
        entry = self.records[rid]
        return self._read(int(entry[1]), int(entry[2]))


class DedupArtifact:
    def __init__(self, header: bytes, blobs: List[bytes], records: Dict[str, List[int]],
                 expected: Dict[str, bytes]):
        self.header = header
        self.blobs = blobs
        self.records = records
        self.expected = expected

    def size(self) -> int:
        return len(self.header) + sum(len(b) for b in self.blobs)

    def _decode_chunk(self, nid: int) -> bytes:
        codec_id = self.chunk_codecs[nid]
        raw_len = self.chunk_raw_len[nid]
        return decompress_bytes(codec_id, self.blobs[nid], raw_len)

    def decompress_all(self) -> Dict[str, bytes]:
        out = {}
        for rid, ids in self.records.items():
            out[rid] = b"".join(self._decode_chunk(i) for i in ids)
        return out

    def random_access(self, rid: str, records_index: Optional[Dict[str, Any]] = None) -> bytes:
        return b"".join(self._decode_chunk(i) for i in self.records[rid])

    chunk_codecs: List[int]
    chunk_raw_len: List[int]


class FractalArtifact:
    def __init__(self, archive: bytes, stats: Dict[str, Any]):
        self.archive = archive
        self.stats = stats
        self.reader = FractalReader(archive)

    def size(self) -> int:
        return len(self.archive)

    def decompress_all(self) -> Dict[str, bytes]:
        return self.reader.decode_all()

    def random_access(self, rid: str, records_index: Optional[Dict[str, Any]] = None) -> bytes:
        return self.reader.decode_record(rid)


# ----------------------------------------------------------------------
# Method implementations
# ----------------------------------------------------------------------


def compress_method(method: str, records: Dict[str, bytes], quick: bool):
    if method == "raw":
        container = frame_records(records)
        return WholeArtifact("raw", container, len(container))

    if method == "block_archive":
        ids = sort_ids(records)
        header = []
        parts = []
        offset = 0
        for rid in ids:
            data = records[rid]
            header.append([rid, offset, len(data), sha256_bytes(data)])
            parts.append(data)
            offset += len(data)
        body = b"".join(parts)
        block_size = BlockArtifact.BLOCK_SIZE
        candidates = (ZLIB, ZSTD, BROTLI) if not quick else (ZLIB, ZSTD)
        level = 19 if not quick else 9
        blocks_meta = []
        block_blobs = []
        for start in range(0, len(body), block_size):
            raw_block = body[start : start + block_size]
            codec_id, blob = best_inline(raw_block, (RAW,) + candidates, level)
            blocks_meta.append([codec_id, len(blob), len(raw_block)])
            block_blobs.append(blob)
        index = json.dumps(
            {"records": header, "blocks": blocks_meta}, separators=(",", ":")
        ).encode("utf-8")
        return BlockArtifact(index, block_blobs)

    if method in {"gzip_whole", "zstd_whole", "brotli_whole", "lzma_whole"}:
        container = frame_records(records)
        if method == "gzip_whole":
            blob = gzip.compress(container, compresslevel=6)
            return WholeArtifact("gzip", blob, len(container))
        if method == "zstd_whole":
            if _zstd is None:
                raise RuntimeError("zstandard is not installed")
            if len(container) > 8 * 1024 * 1024:
                params = _zstd.ZstdCompressionParameters.from_level(
                    19, enable_ldm=True, window_log=27
                )
                compressor = _zstd.ZstdCompressor(compression_params=params)
            else:
                compressor = _zstd.ZstdCompressor(level=19)
            blob = compressor.compress(container)
            return WholeArtifact("zstd", blob, len(container))
        if method == "brotli_whole":
            if _brotli is None:
                raise RuntimeError("brotli is not installed")
            quality = 9 if (quick and len(container) > 2 * 1024 * 1024) else 11
            blob = _brotli.compress(container, quality=quality)
            return WholeArtifact("brotli", blob, len(container))
        if method == "lzma_whole":
            preset = 3 if (quick and len(container) > 4 * 1024 * 1024) else 6
            blob = lzma.compress(container, preset=preset)
            return WholeArtifact("lzma", blob, len(container))

    if method == "gzip_per_record":
        blobs = {rid: gzip.compress(data, compresslevel=6) for rid, data in records.items()}
        index = json.dumps(
            {rid: [len(b), len(records[rid]), sha256_bytes(records[rid])] for rid, b in blobs.items()},
            separators=(",", ":"),
        ).encode("utf-8")
        return PerRecordArtifact("gzip_per_record", blobs, index)

    if method == "zstd_dict":
        if _zstd is None:
            raise RuntimeError("zstandard is not installed")
        ids = sort_ids(records)
        samples = [records[rid] for rid in ids[: min(256, len(ids))]]
        dict_blob = b""
        try:
            trained = _zstd.train_dictionary(64 * 1024, samples)
            dict_blob = bytes(trained.as_bytes())
        except Exception:
            dict_blob = b""
        cctx = (
            _zstd.ZstdCompressor(level=19, dict_data=_zstd.ZstdCompressionDict(dict_blob))
            if dict_blob
            else _zstd.ZstdCompressor(level=19)
        )
        blobs = {rid: cctx.compress(records[rid]) for rid in ids}
        index = json.dumps(
            {rid: [len(b), len(records[rid]), sha256_bytes(records[rid])] for rid, b in blobs.items()},
            separators=(",", ":"),
        ).encode("utf-8")
        return PerRecordArtifact("zstd_dict", blobs, index, dict_blob)

    if method == "dict_dedup":
        # Conventional content-defined deduplication with zstd per unique chunk.
        chunk_index: Dict[str, int] = {}
        blobs: List[bytes] = []
        codecs: List[int] = []
        raw_lens: List[int] = []
        seq_map: Dict[str, List[int]] = {}
        for rid in sort_ids(records):
            seq = []
            for chunk in cdc_chunks(records[rid]):
                digest = sha256_bytes(chunk)
                nid = chunk_index.get(digest)
                if nid is None:
                    codec_id, blob = best_inline(chunk, (RAW, ZLIB, ZSTD), level=3)
                    nid = len(blobs)
                    blobs.append(blob)
                    codecs.append(codec_id)
                    raw_lens.append(len(chunk))
                    chunk_index[digest] = nid
                seq.append(nid)
            seq_map[rid] = seq
        header = json.dumps(
            {
                "chunks": [[codecs[i], raw_lens[i]] for i in range(len(blobs))],
                "records": [[rid, seq_map[rid], len(records[rid]), sha256_bytes(records[rid])] for rid in sort_ids(records)],
            },
            separators=(",", ":"),
        ).encode("utf-8")
        artifact = DedupArtifact(header, blobs, seq_map, records)
        artifact.chunk_codecs = codecs
        artifact.chunk_raw_len = raw_lens
        return artifact

    if method in FRACTAL_VARIANTS:
        level = 6 if quick else 19
        config = FractalConfig(level=level, **FRACTAL_VARIANTS[method])
        archive, stats = FractalWriter(config).encode(records)
        return FractalArtifact(archive, stats)

    raise ValueError(f"unknown method {method}")


def run_method(method: str, records: Dict[str, bytes], latency_samples: int = 25,
               quick: bool = False) -> Dict[str, Any]:
    raw_bytes = sum(len(v) for v in records.values())
    record_count = len(records)
    result: Dict[str, Any] = {
        "method": method,
        "raw_bytes": raw_bytes,
        "records": record_count,
    }
    try:
        artifact, compress_s, compress_peak = measure(
            lambda: compress_method(method, records, quick)
        )
    except Exception as exc:
        result["error"] = str(exc)
        return result
    size = artifact.size()
    result.update(
        {
            "archive_bytes": size,
            "ratio": round(raw_bytes / size, 4) if size else 1.0,
            "compress_seconds": round(compress_s, 4),
            "compress_mb_s": round(raw_bytes / 1e6 / compress_s, 2) if compress_s else 0.0,
            "compress_peak_ram_kb": round(compress_peak, 1),
        }
    )
    if isinstance(artifact, FractalArtifact):
        stats = dict(artifact.stats)
        stats.pop("encode_seconds", None)
        result["fractal_stats"] = stats
    if isinstance(artifact, DedupArtifact):
        result["dedup_stats"] = {
            "unique_chunks": len(artifact.blobs),
            "chunk_refs": sum(len(v) for v in artifact.records.values()),
        }

    # Full decompression + verification.
    try:
        decoded, decompress_s, decompress_peak = measure(artifact.decompress_all)
    except Exception as exc:
        result["error"] = f"decompress failed: {exc}"
        return result
    failures = 0
    for rid, data in records.items():
        if rid not in decoded or sha256_bytes(decoded[rid]) != sha256_bytes(data):
            failures += 1
    result.update(
        {
            "decompress_seconds": round(decompress_s, 4),
            "decompress_mb_s": round(raw_bytes / 1e6 / decompress_s, 2) if decompress_s else 0.0,
            "decompress_peak_ram_kb": round(decompress_peak, 1),
            "verified_records": record_count - failures,
            "verification_failures": failures,
        }
    )

    # Random-access latency.
    ids = sort_ids(records)
    sample_ids = ids[: latency_samples] if len(ids) <= latency_samples else [
        ids[(i * 7919) % len(ids)] for i in range(latency_samples)
    ]
    latencies = []
    ra_failures = 0
    for rid in sample_ids:
        started = time.perf_counter()
        try:
            data = artifact.random_access(rid)
            ok = sha256_bytes(data) == sha256_bytes(records[rid])
        except Exception:
            ok = False
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        latencies.append(elapsed_ms)
        if not ok:
            ra_failures += 1
    result.update(
        {
            "random_access_samples": len(sample_ids),
            "random_access_median_ms": round(statistics.median(latencies), 3) if latencies else 0.0,
            "random_access_p95_ms": round(
                sorted(latencies)[int(0.95 * (len(latencies) - 1))], 3
            ) if latencies else 0.0,
            "random_access_failures": ra_failures,
        }
    )
    return result


def load_results(path: Path) -> Dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {"runs": {}, "meta": {}}


def main() -> None:
    parser = argparse.ArgumentParser(description="FRACKTAL compression research benchmark")
    parser.add_argument("--sizes", default="1mb", help="Comma-separated sizes, for example 1mb,10mb,100mb")
    parser.add_argument("--corpora", default="agent_memory,logs,json_records,self_similar,low_similarity,random,source_code,docs,aiwg_artifacts")
    parser.add_argument("--methods", default=",".join(ALL_METHODS))
    parser.add_argument("--latency-samples", type=int, default=25)
    parser.add_argument("--quick", action="store_true", help="Use faster settings for slow codecs on large inputs")
    parser.add_argument("--output", default=str(ROOT / "docs" / "compression_results.json"))
    args = parser.parse_args()

    output = Path(args.output)
    all_results = load_results(output)
    all_results["meta"] = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "zstandard": getattr(_zstd, "__version__", None),
        "brotli": bool(_brotli),
        "size_note": "archive_bytes includes all headers, indexes, dictionaries, rules and templates; raw_bytes is record content only",
        "token_estimator_note": "not applicable to storage benchmark",
    }
    methods = [m.strip() for m in args.methods.split(",") if m.strip()]
    size_labels = [s.strip() for s in args.sizes.split(",") if s.strip()]

    for size_label in size_labels:
        target = parse_size(size_label)
        for corpus_name in [c.strip() for c in args.corpora.split(",") if c.strip()]:
            started = time.perf_counter()
            records, meta = corpora.build(corpus_name, target)
            actual_bytes = sum(len(v) for v in records.values())
            dataset_hash = hashlib.sha256(
                "".join(f"{rid}:{sha256_bytes(records[rid])}" for rid in sorted(records)).encode()
            ).hexdigest()
            key_prefix = f"{corpus_name}@{parse_size_label(size_label)}"
            print(f"\n=== {key_prefix}: {len(records)} records, {actual_bytes/1e6:.2f} MB raw "
                  f"(target {size_label}) ===", flush=True)
            corpus_entry = all_results["runs"].setdefault(key_prefix, {
                "corpus": corpus_name,
                "size_label": parse_size_label(size_label),
                "target_bytes": target,
                "meta": meta,
                "actual_bytes": actual_bytes,
                "records": len(records),
                "dataset_sha256": dataset_hash,
                "methods": {},
            })
            for method in methods:
                t0 = time.perf_counter()
                res = run_method(method, records, args.latency_samples, args.quick)
                corpus_entry["methods"][method] = res
                if "error" in res:
                    print(f"  {method:<22} ERROR {res['error']}", flush=True)
                else:
                    extra = ""
                    if "fractal_stats" in res:
                        st = res["fractal_stats"]
                        extra = f" rules={st['rules']} depth={st['max_rule_depth']} templates={st['templates']} {st.get('representations')}"
                    print(
                        f"  {method:<22} {res['archive_bytes']:>12,} B  ratio={res['ratio']:>7.2f}  "
                        f"c={res['compress_seconds']:.2f}s d={res['decompress_seconds']:.2f}s "
                        f"ra={res['random_access_median_ms']:.2f}ms fail={res['verification_failures']}"
                        f"{extra}",
                        flush=True,
                    )
            corpus_entry["total_elapsed_seconds"] = round(time.perf_counter() - started, 2)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(all_results, indent=2), encoding="utf-8")
    print(f"\nResults written to {output}")


if __name__ == "__main__":
    main()
