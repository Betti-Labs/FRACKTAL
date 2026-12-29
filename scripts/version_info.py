#!/usr/bin/env python3
"""Single source of version strings.

The canonical version is ``fracktal.__version__`` (for example ``0.1.0b3``).
All packaging steps derive display and numeric versions from it.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def package_version() -> str:
    from fracktal import __version__

    return __version__.strip()


def display_version(version: str | None = None) -> str:
    """0.1.0b3 -> 0.1.0-beta.3 (also accepts 0.1.0-beta.3)."""
    text = (version or package_version()).strip()
    match = re.match(r"^(\d+\.\d+\.\d+)([abr])(\d+)$", text)
    if match:
        label = {"a": "alpha", "b": "beta", "r": "rc"}[match.group(2)]
        return f"{match.group(1)}-{label}.{int(match.group(3))}"
    return text


def numeric_version(version: str | None = None) -> str:
    """0.1.0b3 -> 0.1.0.3 (Windows VersionInfo fields)."""
    text = (version or package_version()).strip()
    match = re.match(r"^(\d+\.\d+\.\d+)([abr])?(\d+)?$", text)
    if not match:
        raise ValueError(f"Cannot derive numeric version from {text!r}")
    base = match.group(1)
    patch = match.group(3) or "0"
    return f"{base}.{int(patch)}"


if __name__ == "__main__":
    print(f"package={package_version()}")
    print(f"display={display_version()}")
    print(f"numeric={numeric_version()}")
