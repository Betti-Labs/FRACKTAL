"""Lossless storage codec and deterministic symbolic fingerprints.

The original FRSOE codex stores the original 2-character chunks verbatim in a
JSON data frame. That is lossless, but it expands data instead of compressing
it. This module keeps the FRSOE symbolic idea (overlapping 2-character chunks
mapped to deterministic symbol IDs and a recursive SHA-256 fingerprint) and
adds a real byte-level lossless envelope:

1. The original text is stored as zlib-compressed UTF-8 bytes.
2. A SHA-256 digest of the UTF-8 text proves exact reconstruction.
3. A deterministic symbolic fingerprint of the text is stored for structural
   search. It uses SHA-256, not Python's built-in ``hash()``, so symbol IDs
   are stable across processes and restarts.
"""

from __future__ import annotations

import hashlib
import math
import re
import zlib
from collections import Counter
from typing import Dict, List, Tuple

SYMBOL_RANGE = 10000
MAX_SYMBOL_CHARS = 200_000
MAX_STORED_SYMBOLS = 128
ZLIB_LEVEL = 6

_WORD_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def symbol_for_chunk(chunk: str, symbol_range: int = SYMBOL_RANGE) -> str:
    """Map a chunk to a deterministic symbol ID (stable across processes)."""
    digest = hashlib.sha256(chunk.encode("utf-8")).digest()
    # Deterministic instead of Python's randomized ``hash()``.
    value = int.from_bytes(digest[:4], "big") % symbol_range
    return f"S_{value:04d}"


def symbol_sequence(text: str, symbol_range: int = SYMBOL_RANGE) -> List[str]:
    """Return the deterministic FRSOE symbol sequence for ``text``.

    Overlapping 2-character chunks are used, capped to ``MAX_SYMBOL_CHARS``
    input characters to keep fingerprinting linear and cheap on large files.
    """
    if not text:
        return []
    sample = text[:MAX_SYMBOL_CHARS]
    if len(sample) == 1:
        return [symbol_for_chunk(sample, symbol_range)]
    return [
        symbol_for_chunk(sample[i : i + 2], symbol_range)
        for i in range(len(sample) - 1)
    ]


def symbol_profile(text: str, max_symbols: int = MAX_STORED_SYMBOLS) -> Tuple[List[str], str]:
    """Return (unique symbols, fingerprint) for structural indexing.

    The fingerprint is a SHA-256 over the full symbol sequence. The symbol
    list keeps the most frequent symbols (bounded) so index rows stay small.
    """
    sequence = symbol_sequence(text)
    if not sequence:
        fingerprint = hashlib.sha256(b"").hexdigest()
        return [], fingerprint
    fingerprint = hashlib.sha256("".join(sequence).encode("utf-8")).hexdigest()
    counts = Counter(sequence)
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:max_symbols]
    return sorted(symbol for symbol, _ in ranked), fingerprint


def symbol_set(text: str) -> set:
    symbols, _ = symbol_profile(text)
    return set(symbols)


def compress_text(text: str, level: int = ZLIB_LEVEL) -> bytes:
    return zlib.compress(text.encode("utf-8"), level)


def decompress_text(blob: bytes) -> str:
    return zlib.decompress(blob).decode("utf-8")


def estimate_tokens(text: str) -> int:
    """Cheap, deterministic token estimate (about 4 characters per token).

    This is an estimate, not a model tokenizer. Benchmarks report the exact
    method they use. Use ``estimate_tokens_tiktoken`` when tiktoken is
    installed for a closer count.
    """
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


def estimate_tokens_word(text: str) -> int:
    """Word/punctuation token estimate. Useful as a second sanity metric."""
    if not text:
        return 0
    return len(_WORD_RE.findall(text))


try:  # pragma: no cover - optional dependency
    import tiktoken as _tiktoken

    _TIKTOKEN_ENC = _tiktoken.get_encoding("cl100k_base")

    def estimate_tokens_tiktoken(text: str) -> int:
        if not text:
            return 0
        return len(_TIKTOKEN_ENC.encode(text))

except Exception:  # pragma: no cover - optional dependency
    estimate_tokens_tiktoken = None


def compression_stats(text: str, blob: bytes) -> Dict[str, float]:
    raw = len(text.encode("utf-8"))
    stored = len(blob)
    return {
        "raw_bytes": raw,
        "stored_bytes": stored,
        "ratio": (raw / stored) if stored else 1.0,
    }
