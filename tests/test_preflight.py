import json

from preflight import check_laptop


def test_static_preflight_never_claims_live_authentication(tmp_path):
    result = check_laptop(log_dir=tmp_path)
    assert result["passed"] and not result["live_verified"]
    assert not any(c["check"] == "live_model" for c in result["checks"])
    records = [
        json.loads(line)
        for line in next(tmp_path.glob("*.jsonl")).read_text(encoding="utf-8").splitlines()
    ]
    assert records[0]["data"]["purpose"] == "preflight"


def test_wrong_release_fails_preflight(tmp_path):
    result = check_laptop(log_dir=tmp_path, expected_commit="0" * 40)
    assert not result["passed"]
    assert not next(c for c in result["checks"] if c["check"] == "tested_release")["ok"]


def test_unwritable_log_location_is_a_failed_check(tmp_path):
    occupied = tmp_path / "file"
    occupied.write_text("not a directory", encoding="utf-8")
    result = check_laptop(log_dir=occupied)
    assert not result["passed"]
    assert not next(c for c in result["checks"] if c["check"] == "recording")["ok"]
