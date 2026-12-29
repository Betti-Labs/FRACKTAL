"""Fast tests for Phase 16 qualification tooling (no network, no physical hardware)."""
from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for path in (str(ROOT), str(SCRIPTS)):
    if path not in sys.path:
        sys.path.insert(0, path)

from agent_pack import generate_pack  # noqa: E402
from fracktal import __version__  # noqa: E402
from fracktal.store import FracktalStore  # noqa: E402


def test_phase16_version_and_scripts_are_consistent():
    assert __version__ == "0.1.0b3"
    kamrui = (SCRIPTS / "qualify_kamrui.sh").read_text(encoding="utf-8")
    cyber = (SCRIPTS / "qualify_cybergeek.ps1").read_text(encoding="utf-8")
    assert "0.1.0b3" in kamrui and "0.1.0-beta.3" in cyber.replace("0.1.0-beta.2", "0.1.0-beta.2")
    assert "0.1.0b3" in cyber
    import shutil

    bash = shutil.which("bash")
    if sys.platform == "win32":
        # On Windows, `bash` in PATH can be the WSL stub, not Git Bash.
        git = shutil.which("git")
        if git:
            candidate = Path(git).resolve().parent.parent / "bin" / "bash.exe"
            if candidate.is_file():
                bash = str(candidate)
    if not bash or (sys.platform == "win32" and not bash.lower().endswith("bash.exe")):
        pytest.skip("No usable bash for a shell syntax check on this platform")
    if sys.platform == "win32" and "git" not in bash.lower():
        pytest.skip("Only Git Bash is a valid bash for this check on Windows")
    syntax = subprocess.run([bash, "-n", str(SCRIPTS / "qualify_kamrui.sh")], capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr


def test_qualification_bundle_requires_artifacts_and_handles_missing(tmp_path):
    empty_dist = tmp_path / "dist"
    empty_dist.mkdir()
    strict = subprocess.run(
        [sys.executable, str(SCRIPTS / "build_qualification_bundle.py"),
         "--dist", str(empty_dist), "--output", str(tmp_path / "bundle.zip")],
        capture_output=True, text=True,
    )
    assert strict.returncode == 2
    assert "No release artifacts" in strict.stderr or "dist" in strict.stderr
    relaxed = subprocess.run(
        [sys.executable, str(SCRIPTS / "build_qualification_bundle.py"),
         "--dist", str(empty_dist), "--output", str(tmp_path / "bundle.zip"),
         "--allow-missing-artifacts", "--version", "0.1.0b3"],
        capture_output=True, text=True,
    )
    assert relaxed.returncode == 0, relaxed.stderr
    out = tmp_path / "bundle.zip"
    assert out.is_file()
    with zipfile.ZipFile(out) as zf:
        names = set(zf.namelist())
        readme = zf.read("README_QUALIFY.md").decode("utf-8")
    assert "scripts/qualify_kamrui.sh" in names
    assert "scripts/qualify_cybergeek.ps1" in names
    assert "0.1.0b3" in readme and "physical" in readme.lower()
    manifest = json.loads((tmp_path / "bundle.zip.manifest.json").read_text(encoding="utf-8"))
    assert manifest["physical_results_included"] is False
    assert manifest["display_version"] == "0.1.0-beta.3"


def test_real_agent_eval_reports_blocked_without_agent():
    report_path = ROOT / "docs" / "beta" / "real_agent_eval_phase16.json"
    assert report_path.is_file()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["scenario_count"] == 24
    assert report["held_out_count"] == 11
    assert set(report["conditions"]) == {"no_memory", "baseline_memory", "session_memory", "full_fracktal"}
    assert report["status"] in {"blocked", "completed"}
    if report["status"] == "blocked":
        assert report["measured_results"] is None
        assert "prompt_pack" in report
    help_run = subprocess.run([sys.executable, str(SCRIPTS / "run_real_agent_eval.py"), "--help"],
                              capture_output=True, text=True)
    assert help_run.returncode == 0
    assert "--execute" in help_run.stdout


def test_agent_pack_redacts_secrets_and_writes_files(tmp_path):
    secret_text = (
        "api_key=sk-abcdefghijklmnopqrstuvwxyz123456 "
        "Authorization: Bearer abcdefghijklmnop1234 "
        "ghp_1234567890abcdefghij "
        "-----BEGIN RSA PRIVATE KEY-----\nMIIB\n-----END RSA PRIVATE KEY-----"
    )
    cleaned = generate_pack.redact_secrets(secret_text)
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in cleaned
    assert "abcdefghijklmnop1234" not in cleaned
    assert "ghp_1234567890abcdefghij" not in cleaned
    assert "BEGIN RSA PRIVATE KEY" not in cleaned
    assert "[REDACTED" in cleaned

    store = FracktalStore(db_path=tmp_path / "pack.sqlite", enable_embeddings=False)
    try:
        memory_id = generate_pack.capture_text(
            store, "Use token=supersecretvalue123 and keep it out of memory", project_id="p"
        )
        stored = store.retrieve_memory(memory_id)["content"]
        assert "supersecretvalue123" not in stored
        assert "[REDACTED]" in stored
    finally:
        store.close()

    pack_dir = tmp_path / "pack"
    result = generate_pack.write_agent_pack(
        pack_dir, project_id="p", db_path=str(tmp_path / "pack.sqlite"), agent="freebuff", python="python"
    )
    files = {p.name for p in pack_dir.rglob("*") if p.is_file()}
    assert result
    assert files
    text = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in pack_dir.rglob("*") if p.is_file())
    assert "session_start" in text and "session_end" in text
    assert "REDACTED" in text or "Redact" in text
