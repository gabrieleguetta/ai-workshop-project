"""Exercise the real UI API with Sol 6.1; no fake responses or recorded state."""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import httpx

HEADERS = {"X-Planner-Request": "1"}
QUICK_STEPS = [
    {
        "title": "Describe one day",
        "text": (
            "Plan Monday lunch and dinner for two adults. No allergies, dietary restrictions, "
            "exclusions, or dislikes. We like Mediterranean food, Shakshuka, and chicken salad. "
            "No calorie or cooking-time target. Budget: at most 100 ILS for both planned meals "
            "together and both adults combined, based on consumed ingredients. Repeats are fine; "
            "no leftovers or batch cooking. Use Shakshuka for lunch and Chicken Quinoa Greek "
            "Salad for dinner. First show the requirements summary for my confirmation."
        ),
    },
    {
        "title": "Confirm preferences",
        "text": "Yes, I confirm the requirements summary. Please propose both meals.",
    },
    {
        "title": "Approve the plan",
        "text": "I approve the lunch and dinner. Show the final recipes and shopping list.",
    },
    {
        "title": "Change dinner only",
        "text": "Replace only Monday dinner with Dal fry. I explicitly choose Dal fry. Keep Monday lunch unchanged.",
    },
]


def run(base_url: str, quick: bool = False, recording: bool = False) -> dict:
    started = time.monotonic()
    timings = []
    with httpx.Client(base_url=base_url, timeout=10) as client:
        assert client.get("/").status_code == 200
        assert client.get("/app.js").status_code == 200
        health = client.get("/api/health").json()
        steps = QUICK_STEPS if quick else client.get("/api/demo").json()["steps"]
        state = client.get("/api/state").json()
        if recording:
            started_pilot = client.post(
                "/api/pilot/start",
                headers=HEADERS,
                json={"participant_id": "P00", "consent": True, "order": "A-B"},
            )
            started_pilot.raise_for_status()
            state = started_pilot.json()
            assert state["recording"]["enabled"]
        assert not state["plan"]["meals"] and len(state["messages"]) == 1
        before_edit = {}
        for index, step in enumerate(steps):
            text = step["text"]
            if index == 1:
                text = "Yes, the requirements summary is correct. I approve it."
            elif index == 2 or (not quick and index == 4):
                text = "I approve this meal proposal. I understand that marked missing data remains unverified."
            elif not quick and index == 3:
                text = "Show all the remaining days together. Please propose them now."
            payload = {"message": text, "request_id": f"live-ui-check-{index}"}
            if state["plan"]["pending"]:
                payload["expected_pending"] = state["plan"]["pending"]
            response = client.post("/api/message", json=payload, headers=HEADERS)
            response.raise_for_status()
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                state = client.get("/api/state").json()
                if not state["busy"]:
                    break
                time.sleep(0.5)
            assert not state["busy"] and state["error"] is None, state["error"]
            timings.append(
                {
                    "step": step["title"],
                    "at_seconds": round(time.monotonic() - started, 2),
                    "stage": state["plan"]["stage"],
                }
            )
            print(json.dumps(timings[-1]), flush=True)
            if index == (2 if quick else 4):
                assert state["plan"]["complete"] and len(state["plan"]["meals"]) == (
                    2 if quick else 4
                )
                before_edit = {m["id"]: m for m in state["plan"]["meals"]}
        assert state["plan"]["complete"] and all(m["approved"] for m in state["plan"]["meals"])
        changed = [m for m in state["plan"]["meals"] if m != before_edit.get(m["id"])]
        assert len(changed) == 1 and "dal" in changed[0]["name"].casefold()
        assert all(
            m["recipe"] and m["recipe"]["source"]["reference"] for m in state["plan"]["meals"]
        )
        assert all(
            m["active_minutes"] is None and m["total_minutes"] is None
            for m in state["plan"]["meals"]
        )
        exported = client.get("/api/export")
        assert exported.status_code == 200 and "Shopping list" in exported.text
        recording_file = None
        if recording:
            client.post("/api/view", headers=HEADERS, json={"view": "shopping"}).raise_for_status()
            if not quick:
                finished = client.post(
                    "/api/pilot/finish",
                    headers=HEADERS,
                    json={"accept_menu": True, "revision": state["plan"]["revision"]},
                )
                finished.raise_for_status()
                assert finished.json()["pilot_finished"]
            download = client.get("/api/pilot/log")
            download.raise_for_status()
            records = [json.loads(line) for line in download.text.splitlines()]
            assert [e["sequence"] for e in records] == list(range(1, len(records) + 1))
            assert all(e["timestamp"].endswith("Z") for e in records)
            assert any(e["event"] == "approval" for e in records)
            assert any(e["event"] == "menu_version" for e in records)
            assert any(e["event"] == "tool_call" for e in records)
            assert any(e["event"] == "turn_finished" for e in records)
            assert len([e for e in records if e["event"] == "task_accepted"]) == (0 if quick else 1)
            recording_file = state["recording"]["file"]
        reset = client.post("/api/reset", headers=HEADERS, json={}).json()
        assert not reset["plan"]["meals"] and len(reset["messages"]) == 1
    result = {
        "recorded_at": datetime.now().isoformat(timespec="seconds"),
        "provider": health["provider"],
        "scenario": "four-message manual check" if quick else "six-message demo",
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "passed": True,
        "recording_validated": recording,
        "recording_file": recording_file,
        "checks": [
            "requirement confirmation",
            "all planned meals approved",
            "one isolated edit",
            "retrieved sources",
            "missing time visible",
            "plan export",
            "fresh participant reset",
        ],
        "steps": timings,
    }
    result["fits_target"] = result["elapsed_seconds"] <= (120 if quick else 300)
    output = Path("outputs/manual-smoke-check.json" if quick else "outputs/live-ui-check.json")
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8877")
    parser.add_argument("--quick", action="store_true", help="Run the four-message manual scenario")
    parser.add_argument(
        "--recording", action="store_true", help="Validate an opt-in P00 recording too"
    )
    args = parser.parse_args()
    result = run(args.url, args.quick, args.recording)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["fits_target"] else 1)
