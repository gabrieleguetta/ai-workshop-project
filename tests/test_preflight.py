import json
import subprocess

import session_logging
from preflight import check_laptop


def test_static_preflight_never_claims_live_authentication(tmp_path, monkeypatch):
    monkeypatch.setenv("PILOT_LAPTOP_ID", "L02")
    result = check_laptop(log_dir=tmp_path)
    assert result["passed"] and not result["live_verified"]
    assert result["laptop_id"] == "L02"
    assert not any(c["check"] == "live_model" for c in result["checks"])
    records = [
        json.loads(line)
        for line in next(tmp_path.glob("*.jsonl")).read_text(encoding="utf-8").splitlines()
    ]
    assert records[0]["data"]["purpose"] == "preflight"
    assert records[0]["data"]["laptop_id"] == "L02"


def test_wrong_release_fails_preflight(tmp_path):
    result = check_laptop(log_dir=tmp_path, expected_commit="0" * 40)
    assert not result["passed"]
    assert not next(c for c in result["checks"] if c["check"] == "tested_release")["ok"]


def test_release_check_rejects_untracked_runtime_files(tmp_path, monkeypatch):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    git("init", "-q")
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.com",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "--allow-empty",
        "-qm",
        "Initial test commit",
    )
    commit = git("rev-parse", "HEAD")
    monkeypatch.setattr(session_logging, "ROOT", tmp_path)
    (tmp_path / "notes.md").write_text("Untracked study notes", encoding="utf-8")
    assert check_laptop(log_dir=tmp_path, expected_commit=commit)["passed"]
    (tmp_path / "httpx.py").write_text("# Untracked module", encoding="utf-8")
    result = check_laptop(log_dir=tmp_path, expected_commit=commit)
    assert not result["passed"] and result["code"]["untracked_runtime_files"]


def test_unwritable_log_location_is_a_failed_check(tmp_path):
    occupied = tmp_path / "file"
    occupied.write_text("not a directory", encoding="utf-8")
    result = check_laptop(log_dir=occupied)
    assert not result["passed"]
    assert not next(c for c in result["checks"] if c["check"] == "recording")["ok"]
