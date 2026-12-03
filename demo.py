"""A real, timed demonstration of the planner; no scripted model responses."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, TypedDict

from dotenv import load_dotenv

from agent import Agent
from providers import PILOT_CODEX_MODEL, select_provider
from tools import build_tools


class DemoStep(TypedDict):
    title: str
    at: int
    text: str


DEMO_STEPS: list[DemoStep] = [
    {
        "title": "Describe the plan",
        "at": 0,
        "text": (
            "Plan Monday and Tuesday, lunch and dinner, for two adults at each meal. "
            "No allergies, dietary restrictions, exclusions, or dislikes. We like Mediterranean "
            "food, Shakshuka, and chicken salad. No cooking-time target and no calorie target. "
            "Budget: at most 100 ILS per day for lunch and dinner together, for both adults "
            "combined, based on consumed ingredients. This daily budget covers exactly the "
            "two planned meals. Repeated dishes are fine; no leftovers or batch cooking. "
            "For both days, please use Shakshuka for lunch and Chicken Quinoa Greek Salad "
            "for dinner. Show Monday first for feedback; after I approve it, show Tuesday "
            "together. First show the requirements summary for my confirmation."
        ),
    },
    {
        "title": "Confirm the requirements",
        "at": 60,
        "text": "Yes, the requirements summary is correct. I approve it. Please propose Monday.",
    },
    {
        "title": "Approve the first day",
        "at": 120,
        "text": "I approve Monday's lunch and dinner.",
    },
    {
        "title": "Choose how to continue",
        "at": 155,
        "text": "Show all the remaining days together. Please propose Tuesday's lunch and dinner.",
    },
    {
        "title": "Finish the initial plan",
        "at": 200,
        "text": "I approve Tuesday's lunch and dinner. Show the final recipes and shopping list.",
    },
    {
        "title": "Make one controlled change",
        "at": 240,
        "text": (
            "Replace only Monday dinner with Dal fry. I explicitly choose Dal fry for that "
            "meal. Keep Monday lunch and all Tuesday meals unchanged."
        ),
    },
]


def rehearse(provider: str, model: Optional[str], paced: bool, directory: Path) -> dict:
    agent = Agent(
        select_provider(provider, model=model, codex_default=PILOT_CODEX_MODEL), build_tools()
    )
    records: list[dict] = []
    started = time.monotonic()
    previous: dict = {}
    print(f"Live rehearsal: {agent.provider.name}", flush=True)
    for number, step in enumerate(DEMO_STEPS, 1):
        if paced:
            while time.monotonic() - started < step["at"]:
                time.sleep(0.25)
        before = time.monotonic()
        print(f"[{before - started:.1f}s] {number}. {step['title']}", flush=True)
        reply = agent.reply(str(step["text"]))
        elapsed = time.monotonic() - started
        records.append(
            {
                "step": number,
                "user": step["text"],
                "assistant": reply,
                "completed_at_seconds": round(elapsed, 2),
                "response_seconds": round(time.monotonic() - before, 2),
                "stage": agent.manager.state.stage,
            }
        )
        print(f"[{elapsed:.1f}s] {reply}\n", flush=True)
        if number == 5:
            previous = {k: m.model_dump() for k, m in agent.manager.state.meals.items()}
    state = agent.manager.state
    changed = [k for k, m in state.meals.items() if previous.get(k) != m.model_dump()]
    valid_change = len(changed) == 1 and "dal" in state.meals[changed[0]].name.casefold()
    workflow_seconds = round(time.monotonic() - started, 2)
    if paced and workflow_seconds < 300:
        print("Use the remaining time to explain recipe sources and data limitations.", flush=True)
        while time.monotonic() - started < 300:
            time.sleep(0.25)
    result = {
        "recorded_at": datetime.now().isoformat(timespec="seconds"),
        "provider": agent.provider.name,
        "paced": paced,
        "workflow_seconds": workflow_seconds,
        "total_seconds": round(time.monotonic() - started, 2),
        "fits_five_minutes": workflow_seconds <= 300,
        "plan_approved": agent.manager.complete(),
        "only_requested_meal_changed": valid_change,
        "steps": records,
    }
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / (datetime.now().strftime("%Y%m%d-%H%M%S") + ".json")
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Rehearsal record: {destination.resolve()}", flush=True)
    print(json.dumps({k: v for k, v in result.items() if k != "steps"}, indent=2), flush=True)
    return result


def main() -> int:
    load_dotenv(Path(__file__).with_name(".env"), override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", default="codex", choices=("codex", "openrouter", "auto"))
    parser.add_argument("--model")
    parser.add_argument("--paced", action="store_true", help="Rehearse the full 300-second slot")
    parser.add_argument("--output", type=Path, default=Path("outputs/rehearsals"))
    args = parser.parse_args()
    result = rehearse(args.provider, args.model, args.paced, args.output)
    return (
        0
        if all(
            result[k] for k in ("fits_five_minutes", "plan_approved", "only_requested_meal_changed")
        )
        else 1
    )


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
