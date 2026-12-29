# Phase 15 Acceptance Report — Fracktal 0.1.0-beta.2

**Fracktal — Infinite projects. Finite context. A Larity Labs product.**

Branch: `freebuff/f9c4d2fb99edf1fb7950a9fe` (not merged to `main`).
Date: 2026-12-29. Package version: `0.1.0b2`.
All screenshots below were captured from the running desktop app with local
headless Chromium against a seeded demo database. They are not mockups. The
demo database also used an actual isolated demo project directory
(`/tmp/fracktal_phase15_demo_app`) for agent configuration and a real MCP stdio
handshake (35 tools, 0 errors).

## Highlights

- **Intelligence Command Center**: complete visual redesign and 14 working
  views, all offline and local-first.
- **Memory Atlas**: real stored relationships only, bounded rendering
  (441 nodes, `truncated: true` at 1k/10k/100k), filters, search, inspector.
- **Context Inspector**: budget controls, selection reasons, excluded items,
  duplicate elimination, critical overflow, estimated token count and latency,
  and conventional-vs-fractal comparison. It states clearly that token values
  are estimates, not measured end-to-end agent savings.
- **Fractal Explorer**: real FRK3 archive header, structure counts, templates,
  chunks, archive health and SHA-256-verified record reconstruction.
- **Project Intelligence Briefing**: deterministic, no LLM, 11 evidence-linked
  sections, facts separated from inferred next actions, Markdown export.
- **Session Replay and Memory Time Machine**: reported activity only; checkpoint
  preview, compare, restore and rollback with a database backup first.
- **Agent Command Center and Continuity**: configured vs verified vs active
  status, backup-preserving one-click configuration, and explicit encrypted
  working-set transfer with conflict handling (`skip`/`keep-both`/`fail`).
- **Scale and reliability**: 100k-record search median 61.6 ms / p95 92.2 ms;
  fixed a real health-check bottleneck (about 17 s → 0.51 s at 1,000 records).
- **Tests**: 155 passed, 1 skipped (optional plotly notebook test). 10 new
  Phase 15 regression tests.

## Actual screenshots (all 14 views + mobile)

| View | Screenshot |
| --- | --- |
| Command Center | [dashboard.png](../screenshots/phase15/dashboard.png) |
| Memory Atlas | [atlas.png](../screenshots/phase15/atlas.png) · [viewport](../screenshots/phase15/atlas-viewport.png) |
| Context Inspector | [context.png](../screenshots/phase15/context.png) · [viewport](../screenshots/phase15/context-viewport.png) |
| Fractal Explorer | [fractal.png](../screenshots/phase15/fractal.png) |
| Project Briefing | [briefing.png](../screenshots/phase15/briefing.png) |
| Session Replay | [replay.png](../screenshots/phase15/replay.png) |
| Memory Time Machine | [timeline.png](../screenshots/phase15/timeline.png) |
| Continuity | [continuity.png](../screenshots/phase15/continuity.png) |
| Agent Command Center | [agents.png](../screenshots/phase15/agents.png) |
| Projects | [projects.png](../screenshots/phase15/projects.png) · [detail](../screenshots/phase15/project-detail.png) |
| Memories | [memories.png](../screenshots/phase15/memories.png) |
| Analytics | [analytics.png](../screenshots/phase15/analytics.png) |
| Settings | [settings.png](../screenshots/phase15/settings.png) |
| Mobile (430 px) | [mobile-dashboard.png](../screenshots/phase15/mobile-dashboard.png) |

Capture command and helper: `scripts/capture_phase15_screenshots.py`; seeded
demo: `scripts/seed_phase15_demo.py`. Capture result: 0 console errors and
0 page errors.

## Qualification results

| Area | Status | Evidence |
| --- | --- | --- |
| Physical CyberGeek (Windows) | **BLOCKED — not run** | No SSH keys/config, no host resolution, no remote env in VM. Script `scripts/qualify_cybergeek.ps1`; required results in `physical_qualification.md`. No physical result claimed. |
| Physical KAMRUI (Linux) | **BLOCKED — not run** | Same VM limits. Script `scripts/qualify_kamrui.sh`; required manual reboot step documented. No physical result claimed. |
| Cross-machine continuity | **Simulated two-node local demo passed 9/9 steps** | `scripts/demo_cross_machine.py`; `cross_machine_demo.json`; `cross_machine_demo_artifacts/`. Clearly labelled simulated stores on this VM, not CyberGeek/KAMRUI. Includes duplicate, interrupted, corrupted, wrong-passphrase and conflict tests. |
| Real-agent qualification | **BLOCKED — not run** | No Freebuff CLI, Codex, Claude Code, Cursor, Ollama or model API keys in VM. 24-scenario suite (11 held-out) ready. No measured task success or end-to-end token savings claimed. |
| Daily-driver integration | **Passed** | `scripts/demo_daily_driver.py`; `daily_driver_demo.json`: decisions, verified progress, failures, benchmark/test records and a checkpoint written to a Fracktal store; a separate Python process recovered checkpoint, constraints, failed approaches and open tasks (`recovery_ok: true`). |
| Onboarding notes | **Prepared, not applied** | `onboarding_other_projects.md` for LARI, GreyFrame, SymGo and Fracktal OS. Those projects were not modified or imported. |
| Performance and scalability | **Measured on VM** | `benchmarks/scale_phase15.py`; 1k/10k/100k results in `performance_scalability.md` and `performance_scalability.json`. 2 vCPU / 3.8 GiB VM; synthetic records; no physical machine numbers. |
| Repository migration | **BLOCKED** | 2026-12-29: `laritylabs/FRACKTAL` API 404 (no duplicate); `Betti-Labs/FRACKTAL` 200; no GitHub admin auth. Exact steps in `repository_transfer.md`. URLs unchanged. |
| Demonstration recording | **Not produced** | No screen-recording tool in the VM. Actual screenshots of every major interface are provided instead; this is stated as a limitation, not replaced by a mockup. |
| Security/reliability/usability review | **Automated and test-based** | Existing auth/CSRF/Host/Origin/path/backup/permission tests preserved; new transfer tamper/truncation/wrong-passphrase tests; browser review found and fixed Atlas label collisions, default project, preview-restore latest/own-event, inline fractal verification and honest agent status wording. No external security audit; transfer crypto is stdlib and unaudited. |

## Tests and builds

- Full local suite: `.venv/bin/python -m pytest -q` → **155 passed, 1 skipped**
  (Python 3.12, after the `fracktal/lifecycle.py` optimization).
- Phase 15 tests: `tests/test_phase15_intelligence.py` → 10 passed.
- Desktop assets: `node --check` passed on all JS assets; existing offline-asset
  and auth/CSRF tests pass; captured pages had no external requests and no
  console/page errors.
- Local packages rebuilt with `scripts/build_release.py` after the last code
  and documentation edits; `cd dist && sha256sum -c SHA256SUMS.txt` OK. Artifacts:
  wheel, sdist, docs bundle zip, Linux package tar.gz, `release_manifest.json`,
  `SHA256SUMS.txt`. Wheel contains `fracktal/intelligence.py`,
  `fracktal/transfer.py` and all new desktop assets. Windows standalone exe,
  installer and portable zip are produced by the CI `windows-standalone` job.

## Blockers that remain

1. Physical CyberGeek and KAMRUI qualification (scripts ready; run on the real
   machines and attach the JSON results and manual observations).
2. Real-agent 24-scenario evaluation with actual input/output token telemetry
   (Freebuff first, then Codex, Claude Code, Cursor where authorized).
3. GitHub repository transfer to `laritylabs` (needs admin authorization).
4. Code signing certificate for Windows binaries.
5. Optional: short demonstration recording on a machine with a screen recorder.

`main` is not merged while items 1 and 2 are incomplete.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
