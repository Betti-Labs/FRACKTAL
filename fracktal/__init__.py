"""
FRACKTAL: Fractal Recursive Symbolic Ontology Engine

Lossless symbolic compression with perfect reconstruction, plus a local-first
persistent memory store for AI agents (``FracktalStore``).

The legacy FRSOE engine (pandas/numpy based) is imported lazily so the
product CLI, MCP server and standalone executable work without those heavy
dependencies.
"""

import importlib

__version__ = "0.1.0b3"
__product__ = "Fracktal"
__publisher__ = "Larity Labs"
__tagline__ = "Infinite projects. Finite context."
__category__ = "Local-first persistent memory infrastructure for AI agents."
__author__ = "Larity Labs"
__maintainer__ = "Larity Labs"
__credits__ = "Gregory Betti (original author and research)"
__email__ = "gorygrey@protonmail.com"

_LAZY_ATTRIBUTES = {
    "FRSOE": (".core", "FRSOE"),
    "SymbolicEngine": (".core", "SymbolicEngine"),
    "CodexMap": (".models", "CodexMap"),
    "SymbolicTree": (".models", "SymbolicTree"),
    "FractalHash": (".models", "FractalHash"),
    "RecursiveFRSOE": (".recursive_compression", "RecursiveFRSOE"),
    "RecursiveCompressor": (".recursive_compression", "RecursiveCompressor"),
    "entropy_analysis": (".utils", "entropy_analysis"),
    "visualize_tree": (".utils", "visualize_tree"),
    "generate_codex": (".utils", "generate_codex"),
}

__all__ = [
    "FRSOE",
    "SymbolicEngine",
    "CodexMap",
    "SymbolicTree",
    "FractalHash",
    "RecursiveFRSOE",
    "RecursiveCompressor",
]


def __getattr__(name):
    target = _LAZY_ATTRIBUTES.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute = target
    module = importlib.import_module(module_name, __name__)
    value = getattr(module, attribute)
    globals()[name] = value
    return value


# Optional visualization helpers (need numpy/pandas; not available in the
# standalone executable).
try:
    from .utils import entropy_analysis, visualize_tree, generate_codex  # noqa: F401

    _has_utils = True
    __all__.extend(["entropy_analysis", "visualize_tree", "generate_codex"])
except ImportError:
    _has_utils = False

# Persistent memory store (standard library + optional codecs only).
try:
    from .store import FracktalStore, SearchResult, StoreError, IntegrityError

    __all__.extend(["FracktalStore", "SearchResult", "StoreError", "IntegrityError"])
except ImportError:  # pragma: no cover
    pass
