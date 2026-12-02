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
from session_logging import RecordingError, SessionLog, known_secrets
from tools import build_tools


def main(
    argv: Optional[list[str]] = None,
    input_fn: Callable = input,
    output_fn: Callable = print,
    provider_factory: Callable = select_provider,
) -> int:
    parser = argparse.ArgumentParser(description="Collaborative Nutrition Planner")
    parser.add_argument("--provider", choices=("auto", "openrouter", "codex"), default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument(
        "--record", action="store_true", help="Record this pilot task after obtaining consent"
    )
    parser.add_argument("--participant", default="")
    parser.add_argument("--laptop-id", default="L01")
    parser.add_argument("--log-dir", type=Path, default=Path("outputs/sessions"))
    parser.add_argument("--recording-purpose", choices=("pilot", "validation"), default="pilot")
    args = parser.parse_args(argv)
    load_dotenv(Path(__file__).with_name(".env"), override=False)
    selected_provider = args.provider or os.environ.get("PLANNER_PROVIDER", "auto")
    if args.model:
        openrouter = selected_provider == "openrouter" or (
            selected_provider == "auto" and bool(os.environ.get("OPENROUTER_API_KEY"))
        )
        os.environ["OPENROUTER_MODEL" if openrouter else "CODEX_MODEL"] = args.model
    try:
        provider = provider_factory(selected_provider)
        agent = Agent(provider, build_tools())
        if args.record:
            recorder = SessionLog(
                args.log_dir,
                args.participant,
                args.laptop_id,
                "cli",
                provider.name,
                getattr(provider, "model", ""),
                known_secrets(provider),
                purpose=args.recording_purpose,
            )
            agent.start_recording(recorder)
    except (RecordingError, ValueError) as error:
        output_fn(f"Setup: {error}")
        return 2
    except (ProviderError, OSError) as error:
        output_fn(f"Setup: {error}")
        return 2
    output_fn(f"Nutrition Planner — {provider.name}")
    output_fn("Fresh session. Type exit to leave.")
    output_fn("What days and meals would you like to plan, and for how many diners?")
    if agent.recorder:
        output_fn(
            f"Pilot recording enabled for {args.participant}. Consent must already be obtained."
        )
        output_fn(
            "After all four meals are approved and the shopping list is shown, /finish accepts the whole menu and ends the task."
        )
    started = time.monotonic()
    try:
        if agent.recorder:
            agent.recorder.record(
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
    shopping_shown = False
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
        if text == "/finish" and agent.recorder:
            if (
                not agent.manager.complete()
                or len(agent.manager.state.meals) != 4
                or not shopping_shown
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
                            "meal_count": 4,
                            "shopping_list_shown": True,
                            "duration_seconds": round(elapsed, 4),
                            "within_15_minutes": elapsed <= 900,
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
            if "Shopping list" in reply:
                shopping_shown = True
                if agent.recorder:
                    agent.recorder.record(
                        "view_opened",
                        {
                            "view": "shopping",
                            "shopping_list_shown": True,
                            "revision": agent.manager.state.revision,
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
