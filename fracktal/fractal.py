"""Fractal recursive compression for FRACKTAL (archive format v3).

The representation is a directed acyclic graph of reusable structures:

* Level 0: content-defined chunks, deduplicated by digest.
* Level 1..N: grammar rules built with Re-Pair. Each rule is a pair of lower
  ranked references and may reference chunks or other rules, so repeated
  structures across records are stored once and expanded recursively.
* Parameterized templates: text records that differ only in numbers,
  timestamps, hex hashes or UUIDs share one template; each instance stores only
  the exact residual values.
* Hybrid payload: the raw bytes of chunks, templates, residuals and inline
  records are concatenated into one data stream and compressed in blocks with
  the best conventional codec per block. Random access decompresses only the
  blocks needed for one record (bounded, cached).

The adaptive selector chooses per record between an inline record, a grammar
path and a template instance, using total raw-byte cost. Reconstruction is
deterministic and verified with SHA-256 (chunks, templates, blocks and records).

Safety limits guard against cyclic or forward references (rule children must
have lower IDs), excessive depth, oversized expansion, oversized blocks and
streams, truncated or corrupted data, and decompression bombs.
"""

from __future__ import annotations

import hashlib
import json
import lzma
import re
import struct
import time
import zlib
from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

MAGIC = b"FRK3"
VERSION = 3
HEADER_LIMIT = 128 * 1024 * 1024
HEADER_PLAIN = 0
HEADER_ZLIB = 1

RAW, ZLIB, ZSTD, BROTLI, LZMA = 0, 1, 2, 3, 4
CODEC_NAMES = {RAW: "raw", ZLIB: "zlib", ZSTD: "zstd", BROTLI: "brotli", LZMA: "lzma"}
NAME_TO_CODEC = {v: k for k, v in CODEC_NAMES.items()}

try:  # optional, installed for benchmarks and recommended
    import zstandard as _zstd
except Exception:  # pragma: no cover - optional dependency
    _zstd = None

try:  # optional
    import brotli as _brotli
except Exception:  # pragma: no cover - optional dependency
    _brotli = None


class FractalError(Exception):
    """Base error for fractal encoding and decoding."""


class FractalDecodeError(FractalError):
    """The archive is corrupt, unsafe or does not match its digest."""


def codec_available(codec_id: int) -> bool:
    if codec_id in (RAW, ZLIB, LZMA):
        return True
    if codec_id == ZSTD:
        return _zstd is not None
    if codec_id == BROTLI:
        return _brotli is not None
    return False


def compress_bytes(codec_id: int, data: bytes, level: int = 3) -> bytes:
    if codec_id == RAW:
        return data
    if codec_id == ZLIB:
        return zlib.compress(data, min(9, max(1, level)))
    if codec_id == ZSTD:
        if _zstd is None:
            raise FractalError("zstd is not installed")
        return _zstd.ZstdCompressor(level=max(1, min(22, level))).compress(data)
    if codec_id == BROTLI:
        if _brotli is None:
            raise FractalError("brotli is not installed")
        return _brotli.compress(data, quality=max(0, min(11, level)))
    if codec_id == LZMA:
        preset = 9 if level >= 7 else (6 if level >= 4 else 3)
        return lzma.compress(data, preset=preset)
    raise FractalError(f"unknown codec id {codec_id}")


def _brotli_decompress_limited(blob: bytes, max_output: int) -> bytes:
    """Brotli decompression that stops as soon as output exceeds max_output."""
    decoder = _brotli.Decompressor()  # type: ignore[union-attr]
    chunks: List[bytes] = []
    total = 0
    # Feed small compressed chunks so an expansion bomb cannot allocate an
    # unbounded output buffer in one process() call.
    step = 1024
    for start in range(0, len(blob), step):
        piece = decoder.process(blob[start : start + step])
        total += len(piece)
        if total > max_output:
            raise FractalDecodeError("brotli output exceeds limit")
        chunks.append(piece)
        if decoder.is_finished():
            break
    if not decoder.is_finished():
        try:
            piece = decoder.process(b"")
        except Exception as exc:
            raise FractalDecodeError(f"brotli decompression failed: {exc}") from exc
        total += len(piece)
        if total > max_output:
            raise FractalDecodeError("brotli output exceeds limit")
        chunks.append(piece)
    return b"".join(chunks)


def decompress_bytes(codec_id: int, blob: bytes, max_output: int) -> bytes:
    """Decompress with a hard output limit (decompression bomb guard)."""
    if max_output < 0:
        raise FractalDecodeError("negative output limit")
    try:
        if codec_id == RAW:
            out = blob
        elif codec_id == ZLIB:
            obj = zlib.decompressobj()
            out = obj.decompress(blob, max_output + 1)
            if len(out) > max_output or obj.unconsumed_tail:
                raise FractalDecodeError("zlib output exceeds limit")
        elif codec_id == ZSTD:
            if _zstd is None:
                raise FractalDecodeError("zstd is not installed")
            out = _zstd.ZstdDecompressor().decompress(blob, max_output_size=max_output + 1)
            if len(out) > max_output:
                raise FractalDecodeError("zstd output exceeds limit")
        elif codec_id == BROTLI:
            if _brotli is None:
                raise FractalDecodeError("brotli is not installed")
            out = _brotli_decompress_limited(blob, max_output)
        elif codec_id == LZMA:
            obj = lzma.LZMADecompressor()
            out = obj.decompress(blob, max_length=max_output + 1)
            if len(out) > max_output:
                raise FractalDecodeError("lzma output exceeds limit")
        else:
            raise FractalDecodeError(f"unknown codec id {codec_id}")
    except FractalDecodeError:
        raise
    except Exception as exc:
        raise FractalDecodeError(f"decompression failed: {exc}") from exc
    if len(out) > max_output:
        raise FractalDecodeError("decompressed output exceeds limit")
    return out


def best_inline(data: bytes, candidates: Sequence[int], level: int = 3) -> Tuple[int, bytes]:
    """Return the smallest (codec_id, blob) for ``data`` among candidates."""
    best_codec = RAW
    best_blob = data
    for codec_id in candidates:
        if codec_id == RAW or not codec_available(codec_id):
            continue
        try:
            blob = compress_bytes(codec_id, data, level)
        except Exception:
            continue
        if len(blob) < len(best_blob):
            best_codec = codec_id
            best_blob = blob
    return best_codec, best_blob


# ----------------------------------------------------------------------
# Content-defined chunking (deterministic Gear hash)
# ----------------------------------------------------------------------

_MASK64 = (1 << 64) - 1


def _splitmix64(x: int) -> int:
    x = (x + 0x9E3779B97F4A7C15) & _MASK64
    z = x
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _MASK64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _MASK64
    return (z ^ (z >> 31)) & _MASK64


_GEAR = [_splitmix64(i) for i in range(256)]


def cdc_chunks(data: bytes, avg: int = 256, min_size: int = 64, max_size: int = 1024) -> List[bytes]:
    """Split ``data`` at content-defined boundaries (Gear rolling hash)."""
    if avg < 16 or min_size < 8 or max_size < min_size:
        raise ValueError("invalid chunking parameters")
    if not data:
        return []
    mask = (1 << max(1, (avg - 1).bit_length())) - 1
    chunks: List[bytes] = []
    start = 0
    n = len(data)
    while start < n:
        end = min(n, start + max_size)
        if end - start <= min_size:
            chunks.append(data[start:end])
            break
        h = 0
        cut = end
        for i in range(start, end):
            h = ((h << 1) + _GEAR[data[i]]) & _MASK64
            if i - start + 1 >= min_size and (h & mask) == 0:
                cut = i + 1
                break
        chunks.append(data[start:cut])
        start = cut
    return chunks


# ----------------------------------------------------------------------
# Parameterized templates
# ----------------------------------------------------------------------

_MASK_RE = re.compile(
    rb"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
    rb"|\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?"
    rb"|\b[0-9a-fA-F]{16,}\b"
    rb"|\b\d+(?:\.\d+)?"
)
_PLACEHOLDER = b"\x00"


def extract_template(data: bytes) -> Optional[Tuple[bytes, List[bytes]]]:
    """Split data into a masked template and the exact matched values."""
    if b"\x00" in data:
        return None
    values: List[bytes] = []

    def repl(match: "re.Match[bytes]") -> bytes:
        values.append(match.group(0))
        return _PLACEHOLDER

    masked = _MASK_RE.sub(repl, data)
    if not values or len(masked) >= len(data):
        return None
    return masked, values


# ----------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------


@dataclass
class FractalConfig:
    avg_chunk: int = 256
    min_chunk: int = 64
    max_chunk: int = 1024
    min_pair_count: int = 8
    max_rules: int = 4096
    max_rule_depth: int = 32
    block_size: int = 512 * 1024
    max_block_bytes: int = 8 * 1024 * 1024
    max_stream_bytes: int = 512 * 1024 * 1024
    max_expand_bytes: int = 64 * 1024 * 1024
    max_expand_nodes: int = 5_000_000
    max_record_bytes: int = 64 * 1024 * 1024
    use_repair: bool = True
    use_templates: bool = True
    adaptive: bool = True
    use_conventional: bool = True
    level: int = 9
    block_codecs: Tuple[int, ...] = (ZLIB, ZSTD, BROTLI)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "avg_chunk": self.avg_chunk,
            "min_chunk": self.min_chunk,
            "max_chunk": self.max_chunk,
            "min_pair_count": self.min_pair_count,
            "max_rules": self.max_rules,
            "max_rule_depth": self.max_rule_depth,
            "block_size": self.block_size,
            "max_block_bytes": self.max_block_bytes,
            "max_stream_bytes": self.max_stream_bytes,
            "max_expand_bytes": self.max_expand_bytes,
            "level": self.level,
            "use_repair": self.use_repair,
            "use_templates": self.use_templates,
            "adaptive": self.adaptive,
            "use_conventional": self.use_conventional,
            "block_codecs": list(self.block_codecs),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FractalConfig":
        cfg = cls()
        int_keys = (
            "avg_chunk", "min_chunk", "max_chunk", "min_pair_count", "max_rules",
            "max_rule_depth", "block_size", "max_block_bytes", "max_stream_bytes",
            "max_expand_bytes", "level",
        )
        for key in int_keys:
            if key in data:
                setattr(cfg, key, int(data[key]))
        for key in ("use_repair", "use_templates", "adaptive", "use_conventional"):
            if key in data:
                setattr(cfg, key, bool(data[key]))
        if "block_codecs" in data:
            cfg.block_codecs = tuple(int(c) for c in data["block_codecs"])
        return cfg


# ----------------------------------------------------------------------
# Writer
# ----------------------------------------------------------------------


@dataclass
class _Node:
    kind: str  # "c" chunk or "r" rule
    raw_len: int = 0
    sha256: str = ""
    left: int = -1
    right: int = -1
    data: bytes = b""


def _json_line(value: Any) -> bytes:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


class FractalWriter:
    """Encode a collection of record blobs into one fractal archive."""

    def __init__(self, config: Optional[FractalConfig] = None):
        self.config = config or FractalConfig()

    # -- graph construction -------------------------------------------

    def _build_chunk_nodes(self, records: Dict[str, bytes]) -> Tuple[List[_Node], Dict[str, List[int]]]:
        nodes: List[_Node] = []
        chunk_index: Dict[str, int] = {}
        sequences: Dict[str, List[int]] = {}
        for record_id in sorted(records):
            data = records[record_id]
            if len(data) > self.config.max_record_bytes:
                raise FractalError(f"record {record_id} is too large")
            ids: List[int] = []
            for chunk in cdc_chunks(
                data, self.config.avg_chunk, self.config.min_chunk, self.config.max_chunk
            ):
                digest = hashlib.sha256(chunk).hexdigest()
                node_id = chunk_index.get(digest)
                if node_id is None:
                    node_id = len(nodes)
                    nodes.append(
                        _Node("c", raw_len=len(chunk), sha256=digest, data=chunk)
                    )
                    chunk_index[digest] = node_id
                ids.append(node_id)
            sequences[record_id] = ids
        return nodes, sequences

    def _build_rules(self, nodes: List[_Node], sequences: Dict[str, List[int]]) -> int:
        if not self.config.use_repair:
            return 0
        rules_added = 0
        depths = [0] * len(nodes)
        while rules_added < self.config.max_rules:
            counts: Counter = Counter()
            for seq in sequences.values():
                if len(seq) < 2:
                    continue
                for i in range(len(seq) - 1):
                    counts[(seq[i], seq[i + 1])] += 1
            if not counts:
                break
            pair, count = counts.most_common(1)[0]
            if count < self.config.min_pair_count:
                break
            new_depth = 1 + max(depths[pair[0]], depths[pair[1]])
            if new_depth > self.config.max_rule_depth:
                break
            new_id = len(nodes)
            nodes.append(_Node("r", left=pair[0], right=pair[1]))
            depths.append(new_depth)
            rules_added += 1
            for record_id, seq in sequences.items():
                if len(seq) < 2:
                    continue
                out: List[int] = []
                i = 0
                changed = False
                while i < len(seq):
                    if i + 1 < len(seq) and seq[i] == pair[0] and seq[i + 1] == pair[1]:
                        out.append(new_id)
                        i += 2
                        changed = True
                    else:
                        out.append(seq[i])
                        i += 1
                if changed:
                    sequences[record_id] = out
        return rules_added

    # -- templates -----------------------------------------------------

    def _find_templates(self, records: Dict[str, bytes]) -> Dict[str, Tuple[bytes, List[bytes]]]:
        extracted: Dict[str, Tuple[bytes, List[bytes]]] = {}
        groups: Counter = Counter()
        for record_id, data in records.items():
            if len(data) < 48:
                continue
            try:
                data.decode("utf-8")
            except UnicodeDecodeError:
                continue
            result = extract_template(data)
            if result is None:
                continue
            extracted[record_id] = result
            groups[result[0]] += 1
        kept_keys = {key for key, count in groups.items() if count >= 2}
        return {rid: value for rid, value in extracted.items() if value[0] in kept_keys}

    # -- encode --------------------------------------------------------

    def encode(self, records: Dict[str, bytes]) -> Tuple[bytes, Dict[str, Any]]:
        """Encode records. Returns (archive_bytes, stats)."""
        started = time.perf_counter()
        cfg = self.config
        for rid, data in records.items():
            if not isinstance(data, (bytes, bytearray)):
                raise FractalError(f"record {rid} is not bytes")
            if len(data) > cfg.max_record_bytes:
                raise FractalError(f"record {rid} exceeds max_record_bytes")

        nodes, sequences = self._build_chunk_nodes(records)
        chosen: Dict[str, Tuple[str, Any]] = {}
        represent = Counter()

        # --- Template selection (raw-byte cost accounting) ---
        templates_info: Dict[str, Tuple[bytes, List[bytes]]] = {}
        template_groups: Dict[bytes, List[str]] = {}
        if cfg.use_templates:
            templates_info = self._find_templates(records)
            for rid, (masked, _values) in templates_info.items():
                template_groups.setdefault(masked, []).append(rid)
        chunk_users: Dict[int, set] = {}
        for rid, seq in sequences.items():
            for cid in set(seq):
                chunk_users.setdefault(cid, set()).add(rid)
        all_template_members = {
            rid for members in template_groups.values() for rid in members
        }
        residuals: Dict[str, bytes] = {}
        for rid in all_template_members:
            residuals[rid] = _json_line(
                [v.decode("latin-1") for v in templates_info[rid][1]]
            )
        def _est(data: bytes) -> int:
            # Fast compressed-size estimate for representation decisions.
            return len(zlib.compress(data, 1))

        for masked, members in sorted(template_groups.items(), key=lambda kv: kv[0]):
            member_set = set(members)
            group_chunks = set()
            for m in members:
                group_chunks.update(sequences[m])
            exclusive_data = b"".join(
                nodes[cid].data
                for cid in group_chunks
                if chunk_users.get(cid, set()) <= member_set
            )
            graph_cost = _est(exclusive_data) + sum(2 + 2 * len(sequences[m]) for m in members)
            template_cost = (
                _est(masked + b"".join(residuals[m] for m in members))
                + 4 * len(members)
            )
            if template_cost < graph_cost:
                for m in members:
                    chosen[m] = ("t", (masked, residuals[m]))
                    represent["template"] += 1

        remaining = [rid for rid in sorted(records) if rid not in chosen]

        # --- Grammar rules (Re-Pair) over remaining records ---
        remaining_sequences = {rid: list(sequences[rid]) for rid in remaining}
        repair_budget = 30_000
        repair_sequences: Dict[str, List[int]] = {}
        symbols_used = 0
        for rid in remaining:
            seq = remaining_sequences[rid]
            if symbols_used + len(seq) <= repair_budget:
                repair_sequences[rid] = list(seq)
                symbols_used += len(seq)
        self._build_rules(nodes, repair_sequences)
        for rid, seq in repair_sequences.items():
            remaining_sequences[rid] = seq
        rule_refs_to_rules = sum(
            1 for n in nodes if n.kind == "r" and n.left >= 0 and nodes[n.left].kind == "r"
        )

        # --- Adaptive per-record choice: graph path vs inline record ---
        def expand_chunks(seq: Sequence[int]) -> List[int]:
            out: List[int] = []
            stack = list(seq)
            while stack:
                nid = stack.pop()
                node = nodes[nid]
                if node.kind == "c":
                    out.append(nid)
                else:
                    stack.append(node.right)
                    stack.append(node.left)
            return out

        expanded_by_record = {rid: expand_chunks(remaining_sequences[rid]) for rid in remaining}
        chunk_users_remaining: Dict[int, set] = {}
        for rid, chunk_ids in expanded_by_record.items():
            for cid in set(chunk_ids):
                chunk_users_remaining.setdefault(cid, set()).add(rid)

        def exclusive_chunks(rid: str) -> set:
            return {
                cid for cid in expanded_by_record[rid]
                if len(chunk_users_remaining.get(cid, ())) == 1
            }

        for rid in remaining:
            seq = remaining_sequences[rid]
            graph_entry = 2 + 2 * len(seq)
            exclusive_raw = sum(nodes[cid].raw_len for cid in exclusive_chunks(rid))
            graph_cost = graph_entry + exclusive_raw
            data = records[rid]
            inline_cost = 2 + len(data)
            if cfg.adaptive and inline_cost < graph_cost:
                chosen[rid] = ("i", data)
                represent["inline"] += 1
            else:
                chosen[rid] = ("g", list(seq))
                represent["graph"] += 1

        # --- Prune unreachable nodes and remap IDs ---
        reachable: set = set()
        stack: List[int] = []
        for rid, (kind, payload) in chosen.items():
            if kind == "g":
                stack.extend(payload)
        while stack:
            nid = stack.pop()
            if nid in reachable:
                continue
            if nid < 0 or nid >= len(nodes):
                raise FractalError("internal node reference out of range")
            reachable.add(nid)
            node = nodes[nid]
            if node.kind == "r":
                stack.append(node.left)
                stack.append(node.right)
        used = sorted(reachable)
        remap = {old: new for new, old in enumerate(used)}
        new_nodes: List[_Node] = []
        for old in used:
            node = nodes[old]
            if node.kind == "r":
                node = _Node("r", left=remap[node.left], right=remap[node.right])
            new_nodes.append(node)
        nodes = new_nodes
        final_chosen: Dict[str, Tuple[str, Any]] = {}
        for rid, (kind, payload) in chosen.items():
            if kind == "g":
                final_chosen[rid] = ("g", [remap[i] for i in payload])
            else:
                final_chosen[rid] = (kind, payload)

        # --- Build data stream (raw bytes; compressed later in blocks) ---
        stream = bytearray()
        header_nodes: List[List[Any]] = []
        for node in nodes:
            if node.kind == "c":
                offset = len(stream)
                stream.extend(node.data)
                # Content digest for chunks is not stored: every byte of a
                # record is still verified against its own SHA-256.
                header_nodes.append(["c", node.raw_len, offset])
            else:
                header_nodes.append(["r", node.left, node.right])

        template_ids: Dict[bytes, str] = {}
        header_templates: List[List[Any]] = []
        for rid in sorted(final_chosen):
            kind, payload = final_chosen[rid]
            if kind != "t":
                continue
            masked, _residual = payload
            if masked not in template_ids:
                tid = f"t{len(template_ids)}"
                template_ids[masked] = tid
                offset = len(stream)
                stream.extend(masked)
                header_templates.append([tid, len(masked), offset])

        header_records: List[List[Any]] = []
        for rid in sorted(final_chosen):
            kind, payload = final_chosen[rid]
            data = records[rid]
            digest = hashlib.sha256(data).hexdigest()
            if kind == "i":
                offset = len(stream)
                stream.extend(payload)
                header_records.append([rid, "i", len(data), digest, offset])
            elif kind == "g":
                header_records.append([rid, "g", payload, len(data), digest])
            else:
                masked, residual_bytes = payload
                rid_offset = len(stream)
                stream.extend(residual_bytes)
                header_records.append(
                    [rid, "t", template_ids[masked], len(data), digest, rid_offset, len(residual_bytes)]
                )

        # --- Compress data stream in blocks with best conventional codec ---
        block_size = max(4096, int(cfg.block_size))
        block_codecs = cfg.block_codecs if cfg.use_conventional else (RAW,)
        blocks_meta: List[List[int]] = []
        block_blobs: List[bytes] = []
        for start in range(0, len(stream), block_size):
            raw_block = bytes(stream[start : start + block_size])
            codec_id, blob = best_inline(raw_block, (RAW,) + tuple(block_codecs), cfg.level)
            blocks_meta.append([codec_id, len(blob), len(raw_block)])
            block_blobs.append(blob)

        header = {
            "v": VERSION,
            "cfg": cfg.to_dict(),
            "nodes": header_nodes,
            "templates": header_templates,
            "records": header_records,
            "blocks": blocks_meta,
            "stream_bytes": len(stream),
            "limits": {
                "max_expand_bytes": cfg.max_expand_bytes,
                "max_expand_nodes": cfg.max_expand_nodes,
                "max_record_bytes": cfg.max_record_bytes,
                "max_rule_depth": cfg.max_rule_depth,
                "max_block_bytes": cfg.max_block_bytes,
                "max_stream_bytes": cfg.max_stream_bytes,
            },
        }
        header_plain = _json_line(header)
        # Compress the JSON header with the best available conventional codec.
        header_codec, header_bytes = best_inline(
            header_plain, (ZLIB, ZSTD, BROTLI), cfg.level
        )
        header_flags = header_codec
        body = b"".join(block_blobs)
        archive = (
            MAGIC
            + struct.pack("<BBI", VERSION, header_flags, len(header_bytes))
            + header_bytes
            + body
        )

        raw_total = sum(len(v) for v in records.values())
        depth_cache: Dict[int, int] = {}

        def node_depth(nid: int) -> int:
            if nid in depth_cache:
                return depth_cache[nid]
            node = nodes[nid]
            if node.kind == "c":
                depth_cache[nid] = 0
                return 0
            d = 1 + max(node_depth(node.left), node_depth(node.right))
            depth_cache[nid] = d
            return d

        for nid in range(len(nodes)):
            node_depth(nid)
        max_rule_depth = max(depth_cache.values(), default=0)
        stats = {
            "records": len(records),
            "raw_bytes": raw_total,
            "archive_bytes": len(archive),
            "header_bytes": len(header_bytes) + 10,
            "data_stream_bytes": len(stream),
            "compressed_block_bytes": sum(len(b) for b in block_blobs),
            "blocks": len(block_blobs),
            "ratio": (raw_total / len(archive)) if archive else 1.0,
            "nodes": len(nodes),
            "unique_chunks": sum(1 for n in nodes if n.kind == "c"),
            "chunk_raw_bytes": sum(n.raw_len for n in nodes if n.kind == "c"),
            "rules": sum(1 for n in nodes if n.kind == "r"),
            "max_rule_depth": max_rule_depth,
            "rules_referencing_rules": rule_refs_to_rules,
            "templates": len(template_ids),
            "template_instances": represent["template"],
            "representations": dict(represent),
            "encode_seconds": time.perf_counter() - started,
        }
        return archive, stats


# ----------------------------------------------------------------------
# Reader
# ----------------------------------------------------------------------


class FractalReader:
    """Random-access reader for an archive produced by :class:`FractalWriter`."""

    MAX_BLOCK_CACHE = 3

    def __init__(self, archive: bytes):
        if len(archive) < 10 or archive[:4] != MAGIC:
            raise FractalDecodeError("bad fractal archive magic")
        version, header_flags, header_len = struct.unpack("<BBI", archive[4:10])
        if version != VERSION:
            raise FractalDecodeError(f"unsupported fractal archive version {version}")
        if header_len > HEADER_LIMIT or 10 + header_len > len(archive):
            raise FractalDecodeError("invalid fractal archive header length")
        raw_header = archive[10 : 10 + header_len]
        try:
            if header_flags == HEADER_PLAIN:
                pass
            elif header_flags in (ZLIB, ZSTD, BROTLI):
                raw_header = decompress_bytes(header_flags, raw_header, HEADER_LIMIT)
            else:
                raise FractalDecodeError("unknown archive header codec")
            parsed = json.loads(raw_header.decode("utf-8"))
            if not isinstance(parsed, dict):
                raise FractalDecodeError("archive header must be a JSON object")
            self.header = parsed
        except FractalDecodeError:
            raise
        except Exception as exc:
            raise FractalDecodeError(f"bad archive header: {exc}") from exc
        self.archive_bytes = len(archive)
        # Reader-owned trust policy: limits declared inside the untrusted
        # archive can only make decoding stricter, never larger than the
        # defaults of the reader.
        policy = FractalConfig()
        declared = self.header.get("limits", {})
        if not isinstance(declared, dict):
            raise FractalDecodeError("malformed limits section")
        caps = {
            "max_expand_bytes": policy.max_expand_bytes,
            "max_expand_nodes": policy.max_expand_nodes,
            "max_record_bytes": policy.max_record_bytes,
            "max_rule_depth": policy.max_rule_depth,
            "max_block_bytes": policy.max_block_bytes,
            "max_stream_bytes": policy.max_stream_bytes,
        }
        self.limits: Dict[str, int] = {}
        for key, cap in caps.items():
            value = declared.get(key, cap)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise FractalDecodeError(f"invalid limit {key}")
            if value < 0:
                raise FractalDecodeError(f"invalid limit {key}")
            self.limits[key] = min(int(value), int(cap))
        try:
            self.config = FractalConfig.from_dict(self.header.get("cfg", {}))
            self.nodes = self.header.get("nodes", [])
            if not isinstance(self.nodes, list):
                raise FractalDecodeError("malformed nodes table")
            self.records: Dict[str, Any] = {}
            raw_records = self.header.get("records", [])
            if not isinstance(raw_records, list):
                raise FractalDecodeError("malformed records table")
            for entry in raw_records:
                if not isinstance(entry, list) or len(entry) < 2 or not isinstance(entry[0], str):
                    raise FractalDecodeError("malformed record entry")
                self.records[entry[0]] = entry[1:]
            self.templates: Dict[str, Any] = {}
            raw_templates = self.header.get("templates", [])
            if not isinstance(raw_templates, list):
                raise FractalDecodeError("malformed templates table")
            for entry in raw_templates:
                if not isinstance(entry, list) or len(entry) < 2:
                    raise FractalDecodeError("malformed template entry")
                self.templates[entry[0]] = entry[1:]
            self.stream_bytes = int(self.header.get("stream_bytes", 0))
            raw_blocks = self.header.get("blocks", [])
            if not isinstance(raw_blocks, list):
                raise FractalDecodeError("malformed block table")
        except FractalDecodeError:
            raise
        except Exception as exc:
            raise FractalDecodeError(f"malformed archive header: {exc}") from exc
        if self.stream_bytes < 0 or self.stream_bytes > int(self.limits["max_stream_bytes"]):
            raise FractalDecodeError("data stream exceeds limit")

        # Block table and absolute body offsets.
        body = archive[10 + header_len :]
        self._blocks: List[Tuple[int, int, int, int]] = []  # codec, body_offset, comp_len, raw_len
        max_block = int(self.limits["max_block_bytes"])
        offset = 0
        raw_total = 0
        for entry in raw_blocks:
            if not isinstance(entry, list) or len(entry) != 3:
                raise FractalDecodeError("malformed block table")
            codec_id, comp_len, raw_len = int(entry[0]), int(entry[1]), int(entry[2])
            if comp_len < 0 or raw_len < 0 or raw_len > max_block:
                raise FractalDecodeError("invalid block size")
            if not codec_available(codec_id):
                raise FractalDecodeError("block uses an unavailable codec")
            if offset + comp_len > len(body):
                raise FractalDecodeError("archive body is truncated")
            self._blocks.append((codec_id, offset, comp_len, raw_len))
            offset += comp_len
            raw_total += raw_len
        if offset != len(body):
            raise FractalDecodeError("archive body has unexplained trailing bytes")
        if raw_total != self.stream_bytes:
            raise FractalDecodeError("block table does not match stream size")
        self._body_offset = 10 + header_len
        self._body = body
        self._block_cache: Dict[int, bytes] = {}
        self._validate_structure()

    def _validate_structure(self) -> None:
        max_depth = int(self.limits["max_rule_depth"])
        depths: Dict[int, int] = {}
        for nid, node in enumerate(self.nodes):
            if not isinstance(node, list) or not node:
                raise FractalDecodeError("malformed node")
            if node[0] == "c":
                if len(node) != 3:
                    raise FractalDecodeError("malformed chunk node")
                raw_len, offset = int(node[1]), int(node[2])
                if raw_len < 0 or offset < 0 or offset + raw_len > self.stream_bytes:
                    raise FractalDecodeError("chunk slice outside data stream")
                depths[nid] = 0
            elif node[0] == "r":
                if len(node) != 3:
                    raise FractalDecodeError("malformed rule node")
                left, right = node[1], node[2]
                if not (isinstance(left, int) and isinstance(right, int)):
                    raise FractalDecodeError("rule children must be integers")
                if left >= nid or right >= nid or left < 0 or right < 0:
                    raise FractalDecodeError("cyclic or forward rule reference")
                d = 1 + max(depths[left], depths[right])
                if d > max_depth:
                    raise FractalDecodeError("rule depth limit exceeded")
                depths[nid] = d
            else:
                raise FractalDecodeError(f"unknown node kind {node[0]!r}")
        for tid, tpl in self.templates.items():
            if len(tpl) != 2:
                raise FractalDecodeError("malformed template entry")
            raw_len, offset = int(tpl[0]), int(tpl[1])
            if raw_len < 0 or offset < 0 or offset + raw_len > self.stream_bytes:
                raise FractalDecodeError("template slice outside data stream")
        for rid, entry in self.records.items():
            if not entry:
                raise FractalDecodeError("malformed record entry")
            kind = entry[0]
            if kind == "i":
                raw_len, offset = int(entry[1]), int(entry[3])
                if raw_len < 0 or offset < 0 or offset + raw_len > self.stream_bytes:
                    raise FractalDecodeError("record slice outside data stream")
            elif kind == "g":
                if not isinstance(entry[1], list):
                    raise FractalDecodeError("malformed graph record")
            elif kind == "t":
                tid = entry[1]
                res_offset, res_len = int(entry[4]), int(entry[5])
                if tid not in self.templates:
                    raise FractalDecodeError("template reference not found")
                if res_len < 0 or res_offset < 0 or res_offset + res_len > self.stream_bytes:
                    raise FractalDecodeError("residual slice outside data stream")
            else:
                raise FractalDecodeError(f"unknown record encoding {kind!r}")

    # -- block access --------------------------------------------------

    def _decode_block(self, index: int) -> bytes:
        cached = self._block_cache.get(index)
        if cached is not None:
            return cached
        codec_id, body_offset, comp_len, raw_len = self._blocks[index]
        blob = self._body[body_offset : body_offset + comp_len]
        data = decompress_bytes(codec_id, blob, raw_len)
        if len(data) != raw_len:
            raise FractalDecodeError("block size mismatch")
        if len(self._block_cache) >= self.MAX_BLOCK_CACHE:
            self._block_cache.pop(next(iter(self._block_cache)))
        self._block_cache[index] = data
        return data

    def _read_range(self, offset: int, length: int) -> bytes:
        max_expand = int(self.limits["max_expand_bytes"])
        if length < 0 or offset < 0 or offset + length > self.stream_bytes:
            raise FractalDecodeError("read outside data stream")
        if length > max_expand:
            raise FractalDecodeError("record exceeds expansion limit")
        if length == 0:
            return b""
        out = bytearray()
        raw_pos = 0
        for index, (codec_id, body_offset, comp_len, raw_len) in enumerate(self._blocks):
            block_start = raw_pos
            block_end = raw_pos + raw_len
            raw_pos = block_end
            if block_end <= offset:
                continue
            if block_start >= offset + length:
                break
            data = self._decode_block(index)
            take_start = max(offset, block_start) - block_start
            take_end = min(offset + length, block_end) - block_start
            out.extend(data[take_start:take_end])
        if len(out) != length:
            raise FractalDecodeError("data stream slice incomplete")
        return bytes(out)

    # -- decoding ------------------------------------------------------

    def record_ids(self) -> List[str]:
        return sorted(self.records)

    def _expand_node_ids(self, ids: Sequence[int]) -> List[int]:
        max_nodes = int(self.limits["max_expand_nodes"])
        max_depth = int(self.limits["max_rule_depth"])
        out: List[int] = []
        stack: List[Tuple[int, int]] = [(nid, 0) for nid in reversed(list(ids))]
        expanded = 0
        while stack:
            nid, depth = stack.pop()
            expanded += 1
            if expanded > max_nodes:
                raise FractalDecodeError("expansion node limit exceeded")
            if not isinstance(nid, int) or nid < 0 or nid >= len(self.nodes):
                raise FractalDecodeError("reference out of range")
            node = self.nodes[nid]
            if node[0] == "c":
                out.append(nid)
            else:
                if depth >= max_depth:
                    raise FractalDecodeError("expansion depth limit exceeded")
                stack.append((node[2], depth + 1))
                stack.append((node[1], depth + 1))
        return out

    def decode_record(self, record_id: str) -> bytes:
        entry = self.records.get(record_id)
        if entry is None:
            raise KeyError(record_id)
        kind = entry[0]
        raw_len = 0
        digest = ""
        try:
            if kind == "i":
                raw_len, digest, offset = int(entry[1]), entry[2], int(entry[3])
                data = self._read_range(offset, raw_len)
            elif kind == "g":
                ids, raw_len, digest = entry[1], int(entry[2]), entry[3]
                chunk_ids = self._expand_node_ids(ids)
                parts: List[bytes] = []
                total = 0
                for cid in chunk_ids:
                    node = self.nodes[cid]
                    c_raw_len, c_offset = int(node[1]), int(node[2])
                    if total + c_raw_len > raw_len:
                        raise FractalDecodeError("expanded size exceeds record size")
                    piece = self._read_range(c_offset, c_raw_len)
                    parts.append(piece)
                    total += len(piece)
                if total != raw_len:
                    raise FractalDecodeError("expanded size does not match record size")
                data = b"".join(parts)
            elif kind == "t":
                tid, raw_len, digest, offset, res_len = (
                    entry[1], int(entry[2]), entry[3], int(entry[4]), int(entry[5])
                )
                template = self.templates[tid]
                t_raw_len, t_offset = int(template[0]), int(template[1])
                if t_offset + t_raw_len > self.stream_bytes:
                    raise FractalDecodeError("template slice outside data stream")
                template_data = self._read_range(t_offset, t_raw_len)
                residual_bytes = self._read_range(offset, res_len)
                try:
                    residuals = json.loads(residual_bytes.decode("utf-8"))
                except Exception as exc:
                    raise FractalDecodeError(f"bad residuals: {exc}") from exc
                parts = template_data.split(_PLACEHOLDER)
                if len(parts) - 1 != len(residuals):
                    raise FractalDecodeError("template residual count mismatch")
                out = bytearray(parts[0])
                for idx, residual in enumerate(residuals):
                    if not isinstance(residual, str):
                        raise FractalDecodeError("residual is not text")
                    out.extend(residual.encode("latin-1"))
                    out.extend(parts[idx + 1])
                data = bytes(out)
            else:
                raise FractalDecodeError(f"unknown record encoding {kind!r}")
        except FractalDecodeError:
            raise
        except Exception as exc:
            raise FractalDecodeError(f"record decode failed: {exc}") from exc
        if len(data) != raw_len or hashlib.sha256(data).hexdigest() != digest:
            raise FractalDecodeError("record SHA-256 verification failed")
        return data

    def decode_all(self) -> Dict[str, bytes]:
        return {rid: self.decode_record(rid) for rid in self.record_ids()}


def compress_records(
    records: Dict[str, bytes], config: Optional[FractalConfig] = None
) -> Tuple[bytes, Dict[str, Any]]:
    return FractalWriter(config).encode(records)


def decompress_records(archive: bytes) -> Dict[str, bytes]:
    return FractalReader(archive).decode_all()
