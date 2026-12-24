"""Audit a JSONL session and summarize measurable events, without printing messages."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from statistics import mean


def summarize(path: Path) -> dict:
    records = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            event = json.loads(line)
        except ValueError:
            raise ValueError(f"Invalid JSON on line {number}.") from None
        if not isinstance(event, dict) or event.get("sequence") != number:
            raise ValueError(f"Missing or out-of-order event on line {number}.")
        records.append(event)
    if not records or records[0].get("event") != "session_started":
        raise ValueError("The recording must begin with session_started.")
    session_id = records[0]["session_id"]
    if any(event.get("session_id") != session_id for event in records):
        raise ValueError("The recording mixes multiple sessions.")
    metadata = records[0]["data"]
    acceptance = next((e for e in records if e["event"] == "task_accepted"), None)
    durations = [
        float(e["data"]["duration_seconds"]) for e in records if e["event"] == "turn_finished"
    ]
    ordered = sorted(durations)
    complete = records[-1]["event"] == "session_ended"
    accepted = acceptance["data"] if acceptance else {}
    current_protocol = metadata.get("acceptance_protocol") == "menu_button"
    manual_outcome = not current_protocol and (
        metadata.get("condition") == "B" or metadata.get("purpose") == "session"
    )
    success = bool(
        complete
        and accepted.get("meal_count") == 4
        and (current_protocol or accepted.get("shopping_list_shown"))
        and accepted.get("within_15_minutes")
    )
    cutoff = acceptance["sequence"] if acceptance else len(records) + 1
    return {
        "session_id": session_id,
        "participant_id": metadata["participant_id"],
        "laptop_id": metadata["laptop_id"],
        "condition": metadata.get("condition"),
        "order": metadata.get("order"),
        "purpose": metadata.get("purpose"),
        "provider": metadata.get("provider"),
        "model": metadata.get("model"),
        "code": metadata.get("code"),
        "recording_complete": complete,
        "event_count": len(records),
        "success_within_15_minutes": None if manual_outcome else success,
        "explicit_acceptance": None if manual_outcome else acceptance is not None,
        "task_duration_seconds_capped": None
        if manual_outcome
        else (min(accepted["duration_seconds"], 900) if acceptance else 900),
        "user_turns_to_accept_or_end": sum(
            e["event"] == "message" and e["data"]["role"] == "user" and e["sequence"] < cutoff
            for e in records
        ),
        "logical_tool_calls": sum(e["event"] == "tool_call" for e in records),
        "model_calls": sum(e["event"] == "model_call" for e in records),
        "accepted_decisions": sum(e["event"] == "approval" for e in records),
        "menu_snapshots": sum(e["event"] == "menu_version" for e in records),
        "turn_processing_seconds_mean": round(mean(durations), 3) if durations else None,
        "turn_processing_seconds_p90": ordered[max(0, math.ceil(len(ordered) * 0.9) - 1)]
        if ordered
        else None,
        "labeling_required": [
            *(["acceptance, shopping-list evidence, and task timing"] if manual_outcome else []),
            "constraint violations",
            "target violations across both systems",
            "correction uptake",
            "priority alignment",
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        result = summarize(args.recording)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Recording audit failed: {error}\n")
    text = json.dumps(result, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text)
    raise SystemExit(0 if result["recording_complete"] else 1)
