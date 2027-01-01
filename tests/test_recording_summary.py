import json

import pytest

from scripts.summarize_recording import summarize
from session_logging import SessionLog


def test_summary_uses_explicit_acceptance_and_counts_only_observed_events(tmp_path):
    log = SessionLog(tmp_path, "P01", "L01", "test", "test", purpose="validation")
    log.record("message", {"role": "user", "content": "Private text"})
    log.record("tool_call", {"tool": "search_recipes"})
    log.record("turn_finished", {"duration_seconds": 4})
    log.record("turn_finished", {"duration_seconds": 8})
    log.record(
        "task_accepted",
        {
            "meal_count": 4,
            "shopping_list_shown": True,
            "duration_seconds": 30,
            "within_15_minutes": True,
        },
    )
    log.close("task_accepted")
    result = summarize(log.path)
    assert result["success_within_15_minutes"]
    assert result["logical_tool_calls"] == 1
    assert result["turn_processing_seconds_mean"] == 6
    assert result["turn_processing_seconds_p90"] == 8
    assert "Private text" not in json.dumps(result)


def test_unaccepted_or_truncated_recording_is_not_a_success(tmp_path):
    log = SessionLog(tmp_path, "P00", "L01", "test", "test")
    assert log.purpose == "validation"
    assert not summarize(log.path)["recording_complete"]
    log.close()
    result = summarize(log.path)
    assert result["recording_complete"] and not result["success_within_15_minutes"]
    assert result["task_duration_seconds_capped"] == 900


def test_malformed_and_mixed_records_are_rejected(tmp_path):
    log = SessionLog(tmp_path, "P01", "L01", "test", "test", purpose="validation")
    log.close()
    records = [json.loads(line) for line in log.path.read_text(encoding="utf-8").splitlines()]
    records[-1]["session_id"] = "another session"
    log.path.write_text("\n".join(json.dumps(e) for e in records), encoding="utf-8")
    with pytest.raises(ValueError, match="mixes"):
        summarize(log.path)
