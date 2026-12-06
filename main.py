"""Nutrition Planner CLI entry point."""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Callable, Optional

from dotenv import load_dotenv

from agent import Agent
from providers import ProviderError, select_provider
from rendering import shopping_list, shopping_text
from session_logging import (
    DEFAULT_LAPTOP_ID,
    PILOT_MEAL_COUNT,
    PILOT_ORDERS,
    PILOT_TIME_LIMIT_SECONDS,
    RecordingError,
    SessionLog,
    known_secrets,
)
from tools import build_tools


def main(
    argv: Optional[list[str]] = None,
    input_fn: Callable = input,
    output_fn: Callable = print,
    provider_factory: Callable = select_provider,
) -> int:
    load_dotenv(Path(__file__).with_name(".env"), override=False)
    parser = argparse.ArgumentParser(description="Collaborative Nutrition Planner")
    parser.add_argument("--provider", choices=("auto", "openrouter", "codex"), default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument(
        "--record", action="store_true", help="Use the legacy study recording format after consent"
    )
    parser.add_argument("--participant", default="")
    parser.add_argument("--laptop-id", default=os.environ.get("PILOT_LAPTOP_ID", DEFAULT_LAPTOP_ID))
    parser.add_argument("--order", choices=PILOT_ORDERS, default=PILOT_ORDERS[0])
    parser.add_argument(
        "--log-dir",
        type=Path,
        default=Path(
            os.environ.get("PLANNER_LOG_DIR", str(Path(__file__).parent / "outputs/sessions"))
        ),
    )
    parser.add_argument("--recording-purpose", choices=("pilot", "validation"), default="pilot")
    args = parser.parse_args(argv)
    selected_provider = args.provider or os.environ.get("PLANNER_PROVIDER", "auto")
    try:
        provider = (
            provider_factory(selected_provider, model=args.model)
            if args.model
            else provider_factory(selected_provider)
        )
        agent = Agent(provider, build_tools(), estimate_recipe_gaps=True)
        recorder = SessionLog(
            args.log_dir,
            args.participant if args.record else None,
            args.laptop_id,
            "cli",
            provider.name,
            getattr(provider, "model", ""),
            known_secrets(provider),
            order=args.order if args.record else None,
            purpose=args.recording_purpose if args.record else "session",
        )
        agent.start_recording(recorder)
    except (RecordingError, ValueError) as error:
        output_fn(f"Setup: {error}")
        return 2
    except (ProviderError, OSError) as error:
        output_fn(f"Setup: {error}")
        return 2
    output_fn(f"Nutrition Planner — {provider.name}")
    output_fn("Fresh session. Messages are saved to a local recording. Type exit to leave.")
    output_fn("What days and meals would you like to plan, and for how many diners?")
    if args.record:
        output_fn(
            f"Pilot recording enabled for {args.participant} on {args.laptop_id}, order {args.order}. "
            "Consent must already be obtained."
        )
        output_fn(
            "After all four meals are approved and the shopping list is shown, /finish accepts the whole menu and ends the task."
        )
    started = time.monotonic()
    try:
        recorder.record(
            "message",
            {
                "role": "assistant",
                "turn_id": 0,
                "content": "What days and meals would you like to plan, and for how many diners?",
            },
        )
        result = conversation(agent, input_fn, output_fn, started)
    except RecordingError as error:
        output_fn(str(error))
        result = 2
    try:
        agent.close_recording("cli_closed")
    except RecordingError as error:
        output_fn(str(error))
        result = 2
    return result


def conversation(agent: Agent, input_fn: Callable, output_fn: Callable, started: float) -> int:
    first_message: Optional[float] = None
    shopping_revision: Optional[int] = None
    while True:
        try:
            text = input_fn("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            output_fn("Goodbye")
            return 0
        if text.casefold() in ("exit", "quit"):
            output_fn("Goodbye")
            return 0
        if not text:
            continue
        if first_message is None:
            first_message = time.monotonic()
            if agent.recorder:
                agent.recorder.record("task_started", {})
        if text == "/finish" and agent.recorder and agent.recorder.purpose != "session":
            if (
                not agent.manager.complete()
                or len(agent.manager.state.meals) != PILOT_MEAL_COUNT
                or shopping_revision != agent.manager.state.revision
            ):
                message = "Approve all four meals and display the shopping list before finishing."
                turn = agent.manager.add_turn(text)
                agent.recorder.record_many(
                    [
                        ("message", {"role": "user", "turn_id": turn.id, "content": text}),
                        ("message", {"role": "assistant", "turn_id": turn.id, "content": message}),
                        ("control_rejected", {"command": "/finish", "reason": "task_not_complete"}),
                    ]
                )
                output_fn(message)
                continue
            turn = agent.manager.add_turn(text)
            elapsed = time.monotonic() - (first_message if first_message is not None else started)
            message = "Task finished. Your recording is saved."
            agent.recorder.record_many(
                [
                    ("message", {"role": "user", "turn_id": turn.id, "content": text}),
                    (
                        "task_accepted",
                        {
                            "turn_id": turn.id,
                            "revision": agent.manager.state.revision,
                            "meal_count": PILOT_MEAL_COUNT,
                            "shopping_list_shown": True,
                            "duration_seconds": round(elapsed, 4),
                            "within_15_minutes": elapsed <= PILOT_TIME_LIMIT_SECONDS,
                        },
                    ),
                    ("message", {"role": "assistant", "turn_id": turn.id, "content": message}),
                ]
            )
            agent.close_recording("task_accepted")
            output_fn(message)
            return 0
        try:
            reply = agent.reply(text)
            output_fn(reply)
            state = agent.manager.state
            if agent.recorder and agent.manager.complete() and shopping_revision != state.revision:
                shopping = shopping_list(state)
                section = shopping_text(shopping)
                # The meal approval normally includes this exact rendered section.
                if not reply.endswith("\n\n" + section):
                    if agent.recorder.purpose == "session":
                        continue
                    output_fn(section)
                    agent.recorder.record(
                        "message",
                        {"role": "assistant", "turn_id": state.turns[-1].id, "content": section},
                    )
                shopping_revision = state.revision
                agent.recorder.record(
                    "view_opened",
                    {
                        "view": "shopping",
                        "shopping_list_shown": True,
                        "shopping_complete": shopping.complete,
                        "revision": shopping_revision,
                    },
                )
        except ProviderError as error:
            output_fn(str(error))
            if agent.recorder:
                agent.recorder.record("error_displayed", {"content": str(error)})
        except KeyboardInterrupt:
            output_fn("Goodbye")
            return 0


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
