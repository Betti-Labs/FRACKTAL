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

## Standalone executable (investigation result)

Goal: let users skip Python environment management.

`packaging/fracktal.spec` builds a single-file PyInstaller executable with the
CLI, MCP server entry (`fracktal serve-mcp`) and desktop assets bundled:

```bash
python -m pip install pyinstaller
python scripts/build_release.py --with-exe     # builds on the current OS
# or directly:
pyinstaller packaging/fracktal.spec --noconfirm --clean
```

Result in this build environment (Linux cloud VM): **not built**. PyInstaller
failed with `Python shared library ('libpython3.12.so.1.0') was not found` —
the VM's Python has no shared `libpython` (needs the distro `libpython3.12`
package or a python.org build). No Windows machine was available to build
`fracktal.exe`.

Therefore:

- A standalone executable is **not** part of the tested beta package yet.
- On Windows, install Python 3.12, then `pip install pyinstaller` and run
  `pyinstaller packaging\fracktal.spec --noconfirm --clean`; the result is
  `dist\fracktal.exe`. Test `fracktal.exe version`, `fracktal.exe test-connection`
  and `fracktal.exe setup --agent ... --exe-mode` (manual client config:
  command `C:\path\fracktal.exe`, args `["serve-mcp"]`, env `FRACKTAL_DB`).
- Until that is verified on Windows, the supported beta install path is Python
  virtual environment + wheel/source (see `quickstart.md`).

## Reproducibility notes

- Dependencies are pinned only by minimum versions in `requirements.txt`;
  install exactly the versions from the beta test machine if you need
  byte-identical environments (`pip freeze` from the builder).
- Built wheel/sdist hashes are recorded in `dist/release_manifest.json` and
  `dist/SHA256SUMS.txt`.
- Source commit for this beta is recorded in `docs/beta/acceptance_report.md`.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
