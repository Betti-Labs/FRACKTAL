# Reproducible Build and Release Artifacts

## Build the beta artifacts

From the repository root in a virtual environment with `build` installed:

```bash
python -m pip install --upgrade build
python scripts/build_release.py
```

This produces under `dist/`:

| Artifact | Contents |
| --- | --- |
| `fracktal_mcp-0.1.0b1-py3-none-any.whl` | installable package (includes desktop assets) |
| `fracktal_mcp-0.1.0b1.tar.gz` | source distribution |
| `fracktal-mcp-0.1.0-beta.1-bundle.zip` | docs (beta guides, screenshots), scripts, examples, packaging spec, README, LICENSE, CHANGELOG |
| `SHA256SUMS.txt` | SHA-256 for every artifact in `dist/` |
| `release_manifest.json` | sizes, hashes, build platform, Python version |

`sources` timestamps in the bundle are fixed (2026-01-01) and
`SOURCE_DATE_EPOCH=0` is set for `python -m build` to keep builds reproducible
where the underlying tools support it.

Verify on the receiving machine:

```powershell
# Windows PowerShell
Get-FileHash .\fracktal_mcp-0.1.0b1-py3-none-any.whl -Algorithm SHA256
Get-Content .\SHA256SUMS.txt
```

```bash
# Linux
cd dist && sha256sum -c SHA256SUMS.txt
```

## Standalone Windows executable and installer

The `windows-standalone` CI job (`.github/workflows/ci.yml`) builds the Windows
app on a real `windows-latest` runner and smoke-tests it. Verified green in
run `52360010833`: every step below passed, including the silent install and
uninstall check (artifact `fracktal-windows-standalone`):

1. `python scripts/build_release.py --with-exe` builds the wheel, sdist,
   bundle and a single-file PyInstaller executable `dist\\fracktal.exe` with
   the CLI, MCP server, Fracktal Desktop assets, the Fracktal icon and Windows
   version metadata (`packaging/version_info.txt`).
2. Smoke tests run `fracktal.exe version`, `setup`, `diagnostics` and
   `test-connection` (a real MCP stdio handshake started by the exe itself via
   the `serve-mcp` route).
3. `ISCC.exe packaging\\fracktal.iss` builds
   `Fracktal-Setup-0.1.0-beta.1.exe` (Inno Setup; per-user install under
   `%LOCALAPPDATA%\\Programs\\Fracktal`, Start menu shortcuts, optional PATH
   entry, docs in `%LOCALAPPDATA%\\Programs\\Fracktal\\docs`).
4. A silent install test checks the installed exe version and docs, runs
   diagnostics, then runs the uninstaller and checks that `fracktal.exe` is
   removed. Memory data in `%USERPROFILE%\\.fracktal` is never touched by the
   installer or uninstaller.
5. Artifacts uploaded as `fracktal-windows-standalone`:
   `fracktal.exe`, `Fracktal-Setup-0.1.0-beta.1.exe`,
   `Fracktal-0.1.0-beta.1-windows-x64-portable.zip` (exe, docs, license,
   `install_portable.ps1`) and `SHA256SUMS-windows.txt`.

Reproduce locally on Windows 10/11 with Python 3.12 and Inno Setup 6:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt pyinstaller build zstandard brotli
.venv\Scripts\python.exe scripts\build_release.py --with-exe
Copy-Item -Force LICENSE packaging\LICENSE.txt   # Inno Setup needs a .txt license
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" packaging\fracktal.iss
Get-FileHash dist\fracktal.exe, packaging\output\Fracktal-Setup-0.1.0-beta.1.exe -Algorithm SHA256
```

### Signing and SmartScreen

The beta executable and installer are **not code-signed**. No legitimate
Windows code-signing certificate is available. Windows SmartScreen can show
"Windows protected your PC" for unsigned downloads. Verify the SHA-256 against
`SHA256SUMS-windows.txt`, then choose **More info → Run anyway** if you trust
the source. Do not disable SmartScreen globally. Signed builds can be produced
later by adding a certificate to the CI secret store and signing with
`signtool` before the Inno Setup step.

### Manual upgrade and uninstall (standalone app)

- Upgrade: run the new installer over the old one. It replaces the app files
  and keeps `%USERPROFILE%\\.fracktal` (memory, config, backups). If the
  database schema changed, `fracktal upgrade` or the first open creates a
  pre-upgrade backup.
- Uninstall: Windows Settings → Apps → Fracktal, or run
  `unins000.exe` in the install folder. This removes app files and shortcuts.
  It does not delete your memory; delete `%USERPROFILE%\\.fracktal` separately
  only after making a backup.

### Linux

A Linux standalone single-file binary is not part of the beta (the build VM's
Python lacks the shared `libpython` that PyInstaller needs). Use the Linux
installation package `dist/fracktal-0.1.0-beta.1-linux-x86_64.tar.gz` (wheel,
`install.sh`, docs), or the wheel + virtual
environment, or `scripts/install.sh`.

## Reproducibility notes

- Dependencies are pinned only by minimum versions in `requirements.txt`;
  install exactly the versions from the beta test machine if you need
  byte-identical environments (`pip freeze` from the builder).
- Built wheel/sdist hashes are recorded in `dist/release_manifest.json` and
  `dist/SHA256SUMS.txt`.
- Source commit for this beta is recorded in `docs/beta/acceptance_report.md`.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
