# Third-Party Dependency License Review

Fracktal's own license is MIT (see `LICENSE`) and is unchanged. This review
covers runtime and build dependencies used for the beta. It is a practical
review, not legal advice; verify license texts yourself before commercial
distribution.

Checked from installed package metadata on 2026-12-28 (`pip` metadata
`License` / `License-Expression` / classifiers).

## Direct runtime dependencies (`requirements.txt`)

| Package | Version seen | License | Notes |
| --- | --- | --- | --- |
| `mcp` | 2.4.1 | MIT | MCP Python SDK; core runtime dependency |
| `numpy` | 2.5.5 | BSD-3-Clause (plus 0BSD/MIT/Zlib/CC0 components) | Legacy modules; not required by new product code |
| `pandas` | 3.1.2 | BSD-3-Clause | Legacy modules; not required by new product code |
| `rank-bm25` | 0.2.2 | Apache-2.0 | Legacy code; keep license notice |
| `zstandard` (optional, recommended) | 0.26.0 | BSD-3-Clause | Install separately; not in `requirements.txt` |
| `brotli` (optional, recommended) | 1.2.1 | MIT | Install separately; not in `requirements.txt` |

## Transitive runtime dependencies (from `mcp`)

| Package | License | Package | License |
| --- | --- | --- | --- |
| `pydantic`, `pydantic-core` | MIT | `pydantic` deps: `annotated-types`, `typing-extensions` | MIT / PSF-2.0 |
| `anyio` | MIT | `httpx2`, `httpcore2` | BSD-3-Clause |
| `h11` | MIT | `idna` | BSD-3-Clause |
| `starlette`, `sse-starlette`, `uvicorn` | BSD-3-Clause | `certifi` | MPL-2.0 |
| `jsonschema`, `referencing`, `rpds-py` | MIT | `attrs` | MIT |
| `rich`, `markdown-it-py`, `mdurl` | MIT | `Pygments` | BSD-2-Clause |
| `python-multipart` | Apache-2.0 | `opentelemetry-api` | Apache-2.0 |
| `PyJWT` | MIT | `cryptography` | Apache-2.0 OR BSD-3-Clause |
| `cffi` | MIT-0 | `pycparser` | BSD-3-Clause |
| `typing-inspection` | MIT | `truststore` | MIT |
| `tzdata` | Apache-2.0 | `sse-starlette` deps | see package metadata |

Transitive list reflects the packages present in the build environment; your
platform may resolve a slightly different set. Run
`pip licenses`/`pip show <name>` after installation for the exact set.

## Development and build tools (not shipped in runtime)

| Tool | License | Notes |
| --- | --- | --- |
| `pytest` | MIT | Tests |
| `build`, `setuptools`, `wheel` | MIT | Build backend |
| `pyinstaller` (optional) | GPL-2.0-or-later with bootloader exception | Build tool only. The exception allows distributing built executables under any license. Not a runtime dependency. |
| `playwright` (used once for screenshots) | Apache-2.0 | Not a project dependency, not shipped |

## Distribution considerations

- **MIT / BSD / Apache-2.0**: permissive. Keep copyright and license notices in
  the distribution; include a third-party notices file if you redistribute a
  bundled installer.
- **Apache-2.0** (`rank-bm25`, `python-multipart`, `opentelemetry-api`,
  `tzdata`): include the license text and preserve NOTICE/attribution where
  present.
- **MPL-2.0** (`certifi`): weak file-level copyleft. Distributing it unmodified
  with its license notice is fine; changes to its files must be shared under
  MPL-2.0.
- **PSF-2.0 / MIT-0 / BSD-2-Clause**: permissive; include license text.
- **No GPL/LGPL/AGPL code is linked into Fracktal at runtime.** PyInstaller is
  a build-time tool with an explicit exception for built executables.
- AIWG is an optional external tool and is not bundled. Its license is its own;
  Fracktal does not depend on it.
- No payment, subscription, license-enforcement or account SDKs are included.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
