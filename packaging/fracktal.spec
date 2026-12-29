# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for a single-file Fracktal executable.

Build on each target OS (a Windows exe must be built on Windows):

    pyinstaller packaging/fracktal.spec --noconfirm --clean

The executable supports all CLI commands (`fracktal setup`, `fracktal desktop`,
`fracktal test-connection`, ...) plus `fracktal serve-mcp` for MCP clients.
"""

from pathlib import Path

import sys

project_root = Path(SPECPATH).parent
assets = project_root / "fracktal" / "desktop_assets"
icon_path = project_root / "branding" / "fracktal-icon.ico"
version_file = project_root / "packaging" / "version_info.txt"

exe_options = {
    "icon": str(icon_path) if icon_path.exists() else None,
    "version": str(version_file) if (sys.platform == "win32" and version_file.exists()) else None,
}

a = Analysis(
    [str(project_root / "packaging" / "fracktal_entry.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=[(str(assets), "fracktal/desktop_assets")],
    hiddenimports=[
        "mcp_server.server",
        "mcp_server.legacy_server",
        "fracktal.fractal",
        "fracktal.context",
        "fracktal.hooks",
        "fracktal.desktop",
        "fracktal.aiwg",
        "fracktal.lifecycle",
        "fracktal.session",
        "fracktal.onboarding",
        "fracktal.importer",
        "fracktal.background",
        "fracktal.maintenance",
        "fracktal.product_cli",
        "fracktal.intelligence",
        "fracktal.transfer",
        "fracktal.diagnostics",
        "cryptography",
        "cryptography.hazmat.primitives.ciphers.aead",
        "cryptography.hazmat.primitives.kdf.scrypt",
        "cryptography.hazmat.primitives.kdf.pbkdf2",
        "cryptography.hazmat.primitives.hashes",
        "cryptography.hazmat.backends",
        "cryptography.hazmat.bindings._rust",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "IPython", "jupyter"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="fracktal",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=exe_options["icon"],
    version=exe_options["version"],
)
