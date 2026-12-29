# Physical hardware qualification — Phase 16 (beta.3)

**Status: BLOCKED from the qualification VM. No physical CyberGeek or KAMRUI
results are claimed.**

## Phase 16 changes

- Scripts now target `0.1.0b3` / `0.1.0-beta.3` / installer `0.1.0.3`.
- `scripts/build_qualification_bundle.py` builds a near-one-click bundle from
  `dist/` (scripts, docs, artifacts, checksums, `README_QUALIFY.md`).
  Build it on a machine that has the release artifacts:
  `python scripts/build_qualification_bundle.py`.
- Results are still produced only on the physical machines. CI runs are not
  physical hardware evidence. Neither `docs/beta/physical_cybergeek_result.json`
  nor `docs/beta/physical_kamrui_result.json` exists until the scripts actually
  run there; do not create them by hand.

---

# Physical hardware qualification — Phase 15

**Status: BLOCKED from the qualification VM. No physical CyberGeek or KAMRUI
results are claimed.**

## What was inspected (2026-12-29, qualification VM)

Actual inspection from this environment:

```text
$ ls ~/.ssh
no ~/.ssh
$ getent hosts cybergeek kamrui
no host resolution for cybergeek/kamrui
$ env | grep -iE 'cybergeek|kamrui|rdp|winrm'
no remote env vars
```

There are no SSH keys or configuration, no host entries for `cybergeek` or
`kamrui`, no remote execution environment variables and no Windows remoting
credentials in this VM. The VM itself is a 2-vCPU / 3.8 GiB Linux container,
not either physical machine. GitHub Actions runs on hosted runners and is
**not** physical hardware evidence.

CI results for the Windows standalone build are kept as CI evidence only. They
do not replace the physical checks below.

## Exact executable qualification scripts

| Machine | Script | Output |
|---------|--------|--------|
| CyberGeek (Windows, Ryzen 7 5700U, 32 GB) | `scripts/qualify_cybergeek.ps1` | `docs/beta/physical_cybergeek_result.json` |
| KAMRUI (independent Linux) | `scripts/qualify_kamrui.sh` | `docs/beta/physical_kamrui_result.json` |

### CyberGeek (Windows)

Run on CyberGeek from the repository root after building the beta.2 installer
or copying `dist/Fracktal-Setup-0.1.0-beta.2.exe` and `dist/SHA256SUMS.txt`:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\qualify_cybergeek.ps1 `
  -InstallerPath .\dist\Fracktal-Setup-0.1.0-beta.2.exe `
  -ChecksumsPath .\dist\SHA256SUMS.txt
```

The script inspects CPU/RAM/OS/disk/network, verifies the installer SHA-256,
installs silently into `%LOCALAPPDATA%\Programs\Fracktal`, checks shortcuts and
uninstaller presence, and runs `fracktal.exe` with a PATH that hides Python.
It tests `setup` with the Freebuff config, MCP `test-connection`, `diagnostics`,
starts the real desktop app on loopback, checks the UI/assets are offline,
measures startup time and API latency, records process RSS/CPU and storage, then
re-runs the installer to verify an upgrade preserves the memory count. Finally
it runs the uninstaller and confirms `fracktal.exe` is removed while the user's
memory database in `%USERPROFILE%\FracktalQualificationProject` is kept.

Manual items after the script:

- Open the Start Menu shortcut and confirm the Command Center page and
  Memory Atlas load visually.
- Confirm Windows SmartScreen behavior (installer is unsigned; document the
  prompt the user sees).
- Confirm one real agent app (for example Freebuff or Claude Code) lists the
  Fracktal MCP tools after restarting the app.

### KAMRUI (Linux)

Run on KAMRUI from the repository root after building the Linux package or
copying `dist/fracktal-0.1.0-beta.2-linux-x86_64.tar.gz` and
`dist/SHA256SUMS.txt`:

```bash
bash scripts/qualify_kamrui.sh
# or: bash scripts/qualify_kamrui.sh --package dist/fracktal-0.1.0-beta.2-linux-x86_64.tar.gz
```

The script inspects hostname, CPU, RAM, disk, kernel and OS, verifies the
package checksum, installs the wheel independently into an isolated venv under
`~/.local/share/fracktal-kamrui-qualification`, runs version/doctor/setup
(Freebuff config)/MCP `test-connection`/diagnostics, starts the desktop app on
loopback, checks offline UI assets and measures startup time, API latency, RSS,
CPU and storage. It queues a background maintenance job, then fully stops and
restarts the desktop to verify memory persists and measures restart startup.
It also prints the recovery command for a real reboot.

Manual item after the script: reboot KAMRUI once (`sudo reboot`), then run:

```bash
~/.local/share/fracktal-kamrui-qualification/venv/bin/python -m fracktal.cli diagnostics \
  --db ~/.local/share/fracktal-kamrui-qualification/kamrui_memory.sqlite
```

and open the desktop URL to confirm memory and jobs recover. The script's
JSON report has `reboot_recovery_note` and does not claim a reboot that did not
happen.

## Required results before beta qualification is complete

- Both JSON result files, with `all_ok: true` and real hardware/OS values.
- Filled manual observation notes (shortcut/GUI click-through, SmartScreen,
  agent app tool list, KAMRUI real reboot).
- No fabricated values. If a check fails, record the failure and fix it before
  merging to `main`.
