#!/usr/bin/env python3
"""Generate packaging/version.iss from the canonical package version."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.version_info import display_version, numeric_version, package_version  # noqa: E402


def main() -> int:
    output = ROOT / "packaging" / "version.iss"
    text = "\n".join(
        [
            f'#define MyAppVersion "{display_version()}"',
            f'#define MyAppFileVersion "{numeric_version()}"',
            f'#define MyAppPackageVersion "{package_version()}"',
            "",
        ]
    )
    output.write_text(text, encoding="utf-8")
    print(f"Wrote {output}: {display_version()} ({numeric_version()})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
