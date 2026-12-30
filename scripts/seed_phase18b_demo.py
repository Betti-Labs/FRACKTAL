"""Seed a Phase 18B demo database/project for desktop screenshots.

Usage: python scripts/seed_phase18b_demo.py <db_path> <project_dir> <demo_home>
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.seed_phase15_demo import seed as seed_phase15  # noqa: E402


def main() -> int:
    db = Path(sys.argv[1]).expanduser().resolve()
    project_dir = Path(sys.argv[2]).expanduser().resolve()
    demo_home = Path(sys.argv[3]).expanduser().resolve()
    os.environ["FRACKTAL_HOME"] = str(demo_home)
    demo_home.mkdir(parents=True, exist_ok=True)
    project_dir.mkdir(parents=True, exist_ok=True)
    seed_phase15(db)

    from fracktal import aiwg, convergence as cg, integrations, lifecycle_contract as lc
    from fracktal.config import load_config, save_config
    from fracktal.store import FracktalStore

    cfg = load_config()
    cfg.setdefault("projects", {})[str(project_dir)] = "fracktal"
    save_config(cfg)
    store = FracktalStore(db_path=db, enable_embeddings=False)
    pid = "fracktal"

    # AIWG project artifacts and root instructions for the desktop AIWG tab.
    aiwg_dir = project_dir / ".aiwg"
    aiwg_dir.mkdir(exist_ok=True)
    (aiwg_dir / "aiwg.config").write_text("owner=aiwg\nframework=sdlc\n", encoding="utf-8")
    (aiwg_dir / "requirements.md").write_text("# Requirements\nREQ-1 Windows installer passes qualification.\nREQ-2 Cross-agent handoff preserves verified work.\n", encoding="utf-8")
    (project_dir / "AIWG.md").write_text("# AIWG project instructions\nUse SDLC artifacts in .aiwg/.\n", encoding="utf-8")
    (project_dir / "WORKSPACE.md").write_text("# Workspace\nFracktal + AIWG demo workspace.\n", encoding="utf-8")

    cg.set_mission(
        store, pid,
        "Phase 18B: Universal Persistent Intelligence & Development Convergence",
        "private-beta-qualification",
        acceptance_criteria=[
            {"id": "c1", "text": "Universal integration layer discovers and configures supported clients safely", "capability": "universal integration layer"},
            {"id": "c2", "text": "AIWG root instructions and artifacts synchronize incrementally", "capability": "aiwg artifact intelligence"},
            {"id": "c3", "text": "Consolidated lifecycle contract supports handoff and restore", "capability": "lifecycle contract"},
            {"id": "c4", "text": "Windows installer remains qualified", "capability": "windows installer"},
            {"id": "c5", "text": "Physical KAMRUI Linux qualification completed", "capability": "kamrui qualification"},
        ],
        blockers=["Physical KAMRUI/CyberGeek access unavailable"],
        deferred=["Optional predictive background prefetch"],
        acceptance_policy={"target_stage": "private_beta"},
    )
    cg.record_snapshot(
        store, pid,
        files={"fracktal/integrations.py": "i1", "fracktal/aiwg.py": "a1", "fracktal/desktop.py": "d1", "packaging/fracktal.iss": "w1"},
        config={"channel": "beta"}, environment={"os": "windows"}, source_revision="demo-r1",
    )
    cg.register_capability(store, pid, "universal integration layer", "Discovery, preview, safe configuration, diagnostics and removal.")
    cg.register_capability(store, pid, "aiwg artifact intelligence", "Incremental AIWG artifacts plus root AIWG.md and WORKSPACE.md.")
    cg.register_capability(store, pid, "lifecycle contract", "Eight consolidated lifecycle operations over MCP, CLI and Python.")
    cg.register_capability(store, pid, "windows installer", "Previously qualified Windows installer.")
    cg.register_capability(store, pid, "kamrui qualification", "Linux physical qualification.")
    for cap, test, files, criteria in (
        ("universal integration layer", "pytest_phase18b_universal", {"fracktal/integrations.py": "i1"}, ["c1"]),
        ("aiwg artifact intelligence", "test_aiwg_root_instructions", {"fracktal/aiwg.py": "a1"}, ["c2"]),
        ("lifecycle contract", "test_consolidated_lifecycle", {"fracktal/desktop.py": "d1"}, ["c3"]),
        ("windows installer", "test_silent_install", {"packaging/fracktal.iss": "w1"}, ["c4"]),
    ):
        cg.record_verification(
            store, pid, cap, "passed", summary=f"{cap} verified in demo data",
            test_name=test, files=files, config={"channel": "beta"},
            environment={"os": "windows"}, acceptance_criteria=criteria,
            provenance="Phase 18B demo dataset", agent_id="codex" if cap == "windows installer" else "freebuff",
        )
    cg.record_failed_approach(
        store, pid, "Windows installer packaging", "Write guessed configuration for every MCP client",
        observed_failure="Unverified formats could corrupt unrelated user config", viable_if="Client format is verified for the installed version",
        evidence=["security_phase18b.md"],
    )
    cg.record_failed_approach(
        store, pid, "Integration", "Use an in-memory SQLite cache for all FTS rows",
        observed_failure="Memory exceeded 1 GB at 1M records", viable_if="Dataset stays under 50k records",
        evidence=["phase17_results.json"],
    )
    # Repeated audit + repeated plan for the Loop Inspector tab (real stored records, not injection).
    for i in range(2):
        cg.record_verification(
            store, pid, "windows installer", "passed", summary="Silent install verification rerun",
            test_name="test_silent_install", files={"packaging/fracktal.iss": "w1"},
            config={"channel": "beta"}, environment={"os": "windows"}, provenance="Phase 18B demo dataset", agent_id="freebuff",
        )
    for j in range(3):
        store.store_memory(
            f"Rebuild the Windows installer verification pipeline {j}", project_id=pid,
            summary="Rebuild the Windows installer verification pipeline",
            event_type="plan_update", memory_type="plan", session_id=f"demo-s{j % 2}",
            agent_id="codex" if j % 2 else "freebuff",
        )
    cg.detect_loops(store, pid, persist=True)
    lc.create_handoff(
        store, pid, summary="Integration layer and AIWG intelligence are implemented; hardware qualification remains blocked.",
        session_id="demo-session", agent_id="freebuff",
        unfinished_tasks=["Physical KAMRUI Linux qualification"], next_action="Keep optional work deferred and wait for authorized hardware access.",
    )

    # Configure demo project files in the isolated demo home; real user configs are untouched.
    codex = integrations.integrate_client("codex", project_dir=project_dir, project_id=pid, db_path=db, store=store, confirm=True)
    freebuff = integrations.integrate_client("freebuff", project_dir=project_dir, project_id=pid, db_path=db, store=store, confirm=True)
    aw = integrations.integrate_client("aiwg", project_dir=project_dir, project_id=pid, db_path=db, store=store, confirm=True)
    config = load_config()
    config.setdefault("projects", {})[str(project_dir)] = pid
    save_config(config)
    print({"db": str(db), "project_dir": str(project_dir), "codex": codex.get("ok"), "freebuff": freebuff.get("ok"), "aiwg": aw.get("ok")})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
