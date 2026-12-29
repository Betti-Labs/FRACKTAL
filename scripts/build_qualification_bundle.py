#!/usr/bin/env python3
"""Build a release-ready physical qualification bundle for CyberGeek and KAMRUI.

The bundle contains the built artifacts from ``dist/`` (installer, portable zip,
Linux package, ``SHA256SUMS.txt``), the two near-one-click qualification
scripts, the qualification docs and a ``README_QUALIFY.md`` with the exact
commands. It fails with a clear error when ``dist/`` or the artifacts are
missing. It never invents results: the JSON result files are produced on the
physical machines by the scripts.
"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _default_version() -> str:
    try:
        from fracktal import __version__  # noqa: WPS433

        return __version__
    except Exception:
        return "0.1.0b3"


def display_version(version: str) -> str:
    """0.1.0b3 -> 0.1.0-beta.3 (also accepts 0.1.0-beta.3 or 0.1.0b2)."""
    import re

    text = version.strip()
    match = re.match(r"^(\d+\.\d+\.\d+)([abr])(\d+)$", text)
    if match:
        label = {"a": "alpha", "b": "beta", "r": "rc"}[match.group(2)]
        return f"{match.group(1)}-{label}.{int(match.group(3))}"
    return text


def artifact_names(version: str) -> List[str]:
    disp = display_version(version)
    return [
        f"Fracktal-Setup-{disp}.exe",
        f"Fracktal-{disp}-windows-x64-portable.zip",
        f"fracktal-{disp}-linux-x86_64.tar.gz",
        "SHA256SUMS.txt",
    ]


def _readme(version: str, artifacts: List[str], checksums_present: bool) -> str:
    disp = display_version(version)
    has_win = any(a.endswith(".exe") for a in artifacts)
    has_linux = any(a.endswith(".tar.gz") for a in artifacts)
    lines = [
        f"# Fracktal {version} ({disp}) — physical qualification bundle",
        "",
        "Product of Larity Labs. Run the scripts on the physical machines only.",
        "No physical result is included in this bundle. Each script writes its own",
        "result JSON on the machine that actually ran it.",
        "",
        "## Files",
        "",
    ]
    for a in artifacts:
        lines.append(f"- `dist/{a}`")
    lines += [
        "- `scripts/qualify_cybergeek.ps1` (Windows, CyberGeek)",
        "- `scripts/qualify_kamrui.sh` (Linux, KAMRUI)",
        "- `docs/beta/physical_qualification.md`",
        "- `docs/beta/real_agent_qualification.md`",
        "",
        "## CyberGeek (Windows) — near one-click",
        "",
        "Unzip this bundle, then in PowerShell from the bundle folder:",
        "",
        "```powershell",
        "powershell -ExecutionPolicy Bypass -File .\\scripts\\qualify_cybergeek.ps1 `",
    ]
    if has_win:
        lines.append(f"  -InstallerPath .\\dist\\Fracktal-Setup-{disp}.exe `")
    else:
        lines.append("  -InstallerPath .\\dist\\Fracktal-Setup-" + disp + ".exe `")
    lines += [
        "  -ChecksumsPath .\\dist\\SHA256SUMS.txt `",
        f"  -Version {version}",
        "```",
        "",
        "The script checks the installer, installs without Python, runs CLI, MCP,",
        "desktop UI and AES-GCM transfer round-trip, checks upgrade keeps memory,",
        "measures startup/RAM/CPU/storage and uninstalls.",
        "Result: `docs/beta/physical_cybergeek_result.json`.",
        "",
        "## KAMRUI (Linux) — near one-click",
        "",
        "```bash",
    ]
    if has_linux:
        lines.append(f"bash scripts/qualify_kamrui.sh --version {version} --package dist/fracktal-{disp}-linux-x86_64.tar.gz --checksums dist/SHA256SUMS.txt")
    else:
        lines.append(f"bash scripts/qualify_kamrui.sh --version {version} --checksums dist/SHA256SUMS.txt")
    lines += [
        "```",
        "",
        "Result: `docs/beta/physical_kamrui_result.json`.",
        "",
        "## Checksums",
        "",
        "`dist/SHA256SUMS.txt` is included." if checksums_present
        else "WARNING: SHA256SUMS.txt was not found in dist/. The scripts will report the checksum check as failed.",
        "",
        "## Real agents",
        "",
        "On a machine with a real agent or provider key, run:",
        "",
        "```bash",
        "python scripts/run_real_agent_eval.py --execute --output docs/beta/real_agent_eval_report.json",
        "```",
        "",
        "Without an agent or key it writes a report with `status: blocked` and a prompt pack.",
        "",
    ]
    return "\n".join(lines)


def build_bundle(
    *,
    dist_dir: Path,
    output: Path,
    version: str,
    require_artifacts: bool = True,
) -> dict:
    if not dist_dir.is_dir():
        raise FileNotFoundError(f"dist directory not found: {dist_dir}. Build it first with scripts/build_release.py.")
    names = artifact_names(version)
    found: List[Path] = [dist_dir / name for name in names if (dist_dir / name).is_file()]
    missing = [name for name in names if name != "SHA256SUMS.txt" and not (dist_dir / name).is_file()]
    if require_artifacts and not any(p.suffix in {".exe", ".zip", ".gz"} for p in found):
        raise FileNotFoundError(
            f"No release artifacts for version {version} in {dist_dir}. Missing: {', '.join(missing)}. "
            "Build them first with scripts/build_release.py (Windows artifacts come from the Windows CI job)."
        )
    checksums_present = (dist_dir / "SHA256SUMS.txt").is_file()
    include: List[tuple[Path, str]] = [(p, f"dist/{p.name}") for p in found]
    extras = [
        (ROOT / "scripts" / "qualify_cybergeek.ps1", "scripts/qualify_cybergeek.ps1"),
        (ROOT / "scripts" / "qualify_kamrui.sh", "scripts/qualify_kamrui.sh"),
        (ROOT / "scripts" / "build_qualification_bundle.py", "scripts/build_qualification_bundle.py"),
        (ROOT / "scripts" / "run_real_agent_eval.py", "scripts/run_real_agent_eval.py"),
        (ROOT / "docs" / "beta" / "physical_qualification.md", "docs/beta/physical_qualification.md"),
        (ROOT / "docs" / "beta" / "real_agent_qualification.md", "docs/beta/real_agent_qualification.md"),
        (ROOT / "docs" / "beta" / "security_phase16.md", "docs/beta/security_phase16.md"),
    ]
    for src, arc in extras:
        if src.is_file():
            include.append((src, arc))
    output.parent.mkdir(parents=True, exist_ok=True)
    readme = _readme(version, [p.name for p in found], checksums_present)
    tmp = output.with_name(output.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for src, arc in include:
            zf.write(src, arc)
        zf.writestr("README_QUALIFY.md", readme)
    tmp.replace(output)
    manifest = {
        "version": version,
        "display_version": display_version(version),
        "output": str(output),
        "bytes": output.stat().st_size,
        "files": [arc for _, arc in include] + ["README_QUALIFY.md"],
        "artifacts_found": [p.name for p in found],
        "artifacts_missing": missing,
        "checksums_present": checksums_present,
        "physical_results_included": False,
        "note": "Run the scripts on the physical machines. Results are written there, not in this bundle.",
    }
    output.with_suffix(output.suffix + ".manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default=_default_version())
    parser.add_argument("--dist", default=str(ROOT / "dist"))
    parser.add_argument("--output", default=None)
    parser.add_argument("--allow-missing-artifacts", action="store_true",
                        help="Build a scripts-and-docs bundle even when no binaries exist.")
    args = parser.parse_args()
    output = Path(args.output) if args.output else Path(args.dist) / (
        f"fracktal-qualification-bundle-{display_version(args.version)}.zip"
    )
    try:
        manifest = build_bundle(
            dist_dir=Path(args.dist), output=output, version=args.version,
            require_artifacts=not args.allow_missing_artifacts,
        )
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote {manifest['output']} ({manifest['bytes']} bytes)")
    if manifest["artifacts_missing"]:
        print("Missing artifacts: " + ", ".join(manifest["artifacts_missing"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
