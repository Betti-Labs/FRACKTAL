"""
FRACKTAL: Fractal Recursive Symbolic Ontology Engine

Lossless symbolic compression with perfect reconstruction, plus a local-first
persistent memory store for AI agents (``FracktalStore``).
"""

from .core import FRSOE, SymbolicEngine
from .models import CodexMap, SymbolicTree, FractalHash

# Optional imports for visualization and analysis
try:
    from .utils import entropy_analysis, visualize_tree, generate_codex
    _has_utils = True
except ImportError:
    _has_utils = False

__version__ = "0.1.0b1"
__product__ = "Fracktal"
__publisher__ = "Larity Labs"
__tagline__ = "Infinite projects. Finite context."
__category__ = "Local-first persistent memory infrastructure for AI agents."
__author__ = "Larity Labs"
__maintainer__ = "Larity Labs"
__credits__ = "Gregory Betti (original author and research)"
__email__ = "gorygrey@protonmail.com"

__all__ = [
    "FRSOE",
    "SymbolicEngine",
    "CodexMap",
    "SymbolicTree",
    "FractalHash",
]

# Add utils functions if available
if _has_utils:
    __all__.extend(["entropy_analysis", "visualize_tree", "generate_codex"])

# Add recursive compression if available
try:
    from .recursive_compression import RecursiveFRSOE, RecursiveCompressor
    __all__.extend(["RecursiveFRSOE", "RecursiveCompressor"])
except ImportError:
    pass

# Persistent memory store
try:
    from .store import FracktalStore, SearchResult, StoreError, IntegrityError
    __all__.extend(["FracktalStore", "SearchResult", "StoreError", "IntegrityError"])
except ImportError:  # pragma: no cover
    pass
