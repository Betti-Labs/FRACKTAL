#!/usr/bin/env python3
"""Build reproducible Fracktal beta artifacts and checksums.

    python scripts/build_release.py [--skip-build] [--with-exe]

Outputs (under dist/):
  * fracktal_mcp-<version>-py3-none-any.whl
  * fracktal_mcp-<version>.tar.gz
  * fracktal-mcp-<display-version>-bundle.zip   (docs, scripts, examples, license)
  * SHA256SUMS.txt                               (sha256 for every artifact)
  * release_manifest.json                        (paths, sizes, hashes, build info)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fracktal import __version__  # noqa: E402


def display_version(pkg_version: str) -> str:
    """0.1.0b2 -> 0.1.0-beta.2"""
    if "b" in pkg_version:
        base, beta = pkg_version.split("b", 1)
        return f"{base}-beta.{beta}"
    return pkg_version


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def bundle_files() -> list[tuple[Path, str]]:
    items: list[tuple[Path, str]] = []
    fixed = [
        "README.md", "LICENSE", "NOTICE", "SECURITY.md", "CHANGELOG.md", "requirements.txt", "setup.py",
        "PROGRESS_LEDGER.md", "docs/release_notes.md",
    ]
    for rel in fixed:
        path = ROOT / rel
        if path.exists():
            items.append((path, rel))
    folders = ["docs/beta", "docs/screenshots", "branding", "scripts", "examples", "packaging"]
    for folder in folders:
        base = ROOT / folder
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                items.append((path, str(path.relative_to(ROOT))))
    return items


def build_wheel_and_sdist(dist: Path) -> list[Path]:
    env = dict(os.environ)
    env.setdefault("SOURCE_DATE_EPOCH", "0")
    cmd = [sys.executable, "-m", "build", "--no-isolation", "--outdir", str(dist)]
    print("Running:", " ".join(cmd))
    subprocess.run(cmd, cwd=ROOT, env=env, check=True)
    return sorted(
        p for p in dist.iterdir()
        if p.is_file() and (p.suffix == ".whl" or p.name.endswith(".tar.gz"))
    )


def build_bundle(dist: Path, version: str) -> Path:
    stamp = time.strftime("%Y%m%d", time.gmtime())
    bundle = dist / f"fracktal-mcp-{display_version(version)}-bundle.zip"
    with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path, rel in bundle_files():
            info = zipfile.ZipInfo(f"fracktal-mcp-{display_version(version)}/{rel}", date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
    return bundle


def build_linux_package(dist: Path, version: str) -> Path:
    """Portable Linux package: wheel + installer + license + key docs."""
    wheel = next(iter(sorted(dist.glob("fracktal_mcp-*.whl"))), None)
    if wheel is None:
        raise RuntimeError("Wheel is required to build the Linux package")
    prefix = f"fracktal-{display_version(version)}-linux-x86_64"
    package = dist / f"{prefix}.tar.gz"
    members: list[tuple[Path, str]] = [
        (wheel, f"{prefix}/{wheel.name}"),
        (ROOT / "packaging" / "install_linux_package.sh", f"{prefix}/install.sh"),
        (ROOT / "LICENSE", f"{prefix}/LICENSE"),
        (ROOT / "NOTICE", f"{prefix}/NOTICE"),
        (ROOT / "SECURITY.md", f"{prefix}/SECURITY.md"),
        (ROOT / "README.md", f"{prefix}/README.md"),
    ]
    for name in (
        "quickstart.md", "install_linux.md", "known_limitations.md", "backup_recovery.md",
        "compatibility_matrix.md", "branding.md", "real_agent_qualification.md",
        "physical_qualification.md", "cross_machine_continuity.md", "performance_scalability.md",
        "onboarding_other_projects.md", "troubleshooting.md",
    ):
        path = ROOT / "docs" / "beta" / name
        if path.exists():
            members.append((path, f"{prefix}/docs/{name}"))
    with tarfile.open(package, "w:gz", format=tarfile.PAX_FORMAT) as archive:
        for path, arcname in members:
            info = tarfile.TarInfo(arcname)
            info.size = path.stat().st_size
            info.mtime = 1767225600  # 2026-01-01, deterministic
            info.mode = 0o755 if arcname.endswith("install.sh") else 0o644
            with path.open("rb") as handle:
                archive.addfile(info, handle)
    return package


def maybe_build_exe(dist: Path) -> Path | None:
    pyinstaller = shutil.which("pyinstaller") or str(Path(sys.executable).parent / ("pyinstaller.exe" if os.name == "nt" else "pyinstaller"))
    if not Path(pyinstaller).exists() and not shutil.which("pyinstaller"):
        print("PyInstaller is not installed; skipping standalone executable (pip install pyinstaller).")
        return None
    exe_name = "fracktal.exe" if os.name == "nt" else "fracktal"
    work = dist / "_pyinstaller"
    result = subprocess.run(
        [pyinstaller, str(ROOT / "packaging" / "fracktal.spec"), "--noconfirm", "--clean",
         "--distpath", str(dist), "--workpath", str(work)],
        cwd=ROOT,
    )
    shutil.rmtree(work, ignore_errors=True)
    exe = dist / exe_name
    if result.returncode != 0 or not exe.exists():
        print("Standalone executable build failed on this machine; wheel + bundle are still valid.")
        return None
    return exe


def write_checksums(dist: Path) -> tuple[Path, list[dict]]:
    entries = []
    lines = []
    for path in sorted(dist.iterdir()):
        if not path.is_file() or path.name in {"SHA256SUMS.txt", "release_manifest.json"}:
            continue
        digest = sha256_file(path)
        entries.append({"file": path.name, "bytes": path.stat().st_size, "sha256": digest})
        lines.append(f"{digest}  {path.name}")
    sums = dist / "SHA256SUMS.txt"
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return sums, entries


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Fracktal beta release artifacts")
    parser.add_argument("--skip-build", action="store_true", help="Reuse existing dist wheel/sdist")
    parser.add_argument("--with-exe", action="store_true", help="Also build the standalone PyInstaller executable")
    parser.add_argument("--dist", default=str(ROOT / "dist"))
    args = parser.parse_args()

    dist = Path(args.dist).resolve()
    dist.mkdir(parents=True, exist_ok=True)
    version = __version__
    if not args.skip_build:
        build_wheel_and_sdist(dist)
    bundle = build_bundle(dist, version)
    linux_package = build_linux_package(dist, version)
    exe = maybe_build_exe(dist) if args.with_exe else None
    sums, entries = write_checksums(dist)
    manifest = {
        "product": "Fracktal",
        "publisher": "Larity Labs",
        "tagline": "Infinite projects. Finite context.",
        "category": "Local-first persistent memory infrastructure for AI agents.",
        "package": "fracktal-mcp",
        "version": version,
        "display_version": display_version(version),
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "bundle": str(bundle),
        "linux_package": str(linux_package),
        "standalone_executable": str(exe) if exe else None,
        "checksums_file": str(sums),
        "artifacts": entries,
    }
    (dist / "release_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
