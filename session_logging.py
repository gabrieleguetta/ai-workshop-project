"""Opt-in, append-only pilot records. Never used to restore planning state."""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from tools import MealDataRequest, MealTools, RecipeQuery

ROOT = Path(__file__).parent
PARTICIPANT = re.compile(r"P[0-9]{2,4}\Z")
LAPTOP = re.compile(r"L[0-9]{2,4}\Z")
DEFAULT_LAPTOP_ID = "L01"
PILOT_ORDERS = ("A-B", "B-A")
PILOT_MEAL_COUNT = 4
PILOT_TIME_LIMIT_SECONDS = 15 * 60


class RecordingError(RuntimeError):
    """A pilot recording is unavailable or incomplete; do not silently continue."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def code_version() -> dict:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
        )
        dirty = (
            subprocess.run(
                ["git", "diff", "--quiet", "HEAD"],
                cwd=ROOT,
                capture_output=True,
                timeout=3,
                check=False,
            ).returncode
            != 0
        )
        untracked = subprocess.run(
            [
                "git",
                "ls-files",
                "--others",
                "--exclude-standard",
                "-z",
                "--",
                "*.py",
                "*.pyw",
                "*.pyd",
                "*.pth",
                "*.js",
                "*.html",
                "*.css",
                "data/*.csv",
            ],
            cwd=ROOT,
            capture_output=True,
            timeout=3,
            check=True,
        )
        return {
            "commit": result.stdout.strip(),
            "tracked_changes": dirty,
            "untracked_runtime_files": bool(untracked.stdout),
        }
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "tracked_changes": None, "untracked_runtime_files": None}


def known_secrets(provider) -> tuple[str, ...]:
    values = [getattr(provider, "key", "")]
    values += [
        os.environ.get(name, "")
        for name in ("OPENROUTER_API_KEY", "OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN")
    ]
    return tuple(v for v in values if v)


class SessionLog:
    def __init__(
        self,
        directory: Path,
        participant_id: Optional[str],
        laptop_id: str,
        interface: str,
        provider: str,
        model: str = "",
        secrets: tuple[str, ...] = (),
        order: Optional[str] = "A-B",
        purpose: str = "pilot",
        code: Optional[dict] = None,
        *,
        condition: str = "A",
        acceptance_protocol: Optional[str] = None,
    ):
        valid_participant = (
            participant_id is None
            and purpose == "session"
            or (participant_id is not None and PARTICIPANT.fullmatch(participant_id))
        )
        if not valid_participant or not LAPTOP.fullmatch(laptop_id):
            raise ValueError("Use anonymous codes such as P01 and L01.")
        if order not in PILOT_ORDERS and not (purpose == "session" and order is None):
            raise ValueError("Study order must be A-B or B-A.")
        if purpose not in ("pilot", "validation", "preflight", "session"):
            raise ValueError("Unknown recording purpose.")
        if condition not in ("A", "B"):
            raise ValueError("Study condition must be A or B.")
        if participant_id == "P00" and purpose == "pilot":
            purpose = "validation"
        self.session_id = uuid.uuid4().hex
        self.participant_id = participant_id
        self.laptop_id = laptop_id
        self.order = order
        self.purpose = purpose
        self.condition = condition
        self.secrets = secrets
        self.sequence = 0
        self.lock = threading.RLock()
        self.closed = False
        self.failed = False
        self.path = directory / (
            datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
            + f"_{participant_id or 'session'}_{self.session_id[:12]}.jsonl"
        )
        try:
            directory.mkdir(parents=True, exist_ok=True)
            self.file = self.path.open("x", encoding="utf-8", newline="\n")
        except OSError:
            raise RecordingError(
                "Cannot create the session recording. Check the log folder permissions."
            ) from None
        try:
            self.record(
                "session_started",
                {
                    "participant_id": participant_id,
                    "laptop_id": laptop_id,
                    "interface": interface,
                    "condition": self.condition,
                    "order": order,
                    "provider": provider,
                    "model": model,
                    "code": code if code is not None else code_version(),
                    "consent_confirmed": purpose == "pilot",
                    "purpose": purpose,
                    **({"acceptance_protocol": acceptance_protocol} if acceptance_protocol else {}),
                },
            )
        except RecordingError:
            self.file.close()
            raise

    def redact(self, value):
        if isinstance(value, str):
            for secret in sorted(self.secrets, key=len, reverse=True):
                value = value.replace(secret, "[redacted]")
            return re.sub(r"(?i)bearer\s+\S+|\bsk-[a-z0-9_-]+", "[redacted]", value)
        if isinstance(value, dict):
            return {str(k): self.redact(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.redact(v) for v in value]
        return value

    def ensure_open(self) -> None:
        if self.failed:
            raise RecordingError(
                "Session recording failed. Check disk access before starting a new conversation."
            )
        if self.closed:
            raise RecordingError("This recording has ended. Start a new session before continuing.")

    def record(self, event: str, data: dict) -> None:
        self.record_many([(event, data)])

    def record_many(self, events: list[tuple[str, dict]]) -> None:
        with self.lock:
            self.ensure_open()
            try:
                lines = []
                for offset, (event, data) in enumerate(events, 1):
                    lines.append(
                        json.dumps(
                            {
                                "schema_version": 1,
                                "timestamp": utc_now(),
                                "session_id": self.session_id,
                                "sequence": self.sequence + offset,
                                "event": event,
                                "data": self.redact(data),
                            },
                            ensure_ascii=False,
                            allow_nan=False,
                        )
                        + "\n"
                    )
                self.file.write("".join(lines))
                self.file.flush()
                os.fsync(self.file.fileno())
                self.sequence += len(events)
            except (OSError, TypeError, ValueError):
                self.failed = True
                raise RecordingError(
                    "Session recording failed. The recording may be incomplete."
                ) from None

    def close(self, reason: str = "closed") -> None:
        with self.lock:
            if self.closed:
                return
            try:
                self.record("session_ended", {"reason": reason})
            finally:
                self.closed = True
                try:
                    self.file.close()
                except OSError:
                    self.failed = True
                    raise RecordingError(
                        "The recording could not be closed safely. It may be incomplete."
                    ) from None

    def status(self) -> dict:
        return {
            "enabled": True,
            "participant_id": self.participant_id,
            "laptop_id": self.laptop_id,
            "order": self.order,
            "purpose": self.purpose,
            "condition": self.condition,
            "session_id": self.session_id,
            "file": self.path.name,
            "failed": self.failed,
            "ended": self.closed,
        }


class RecordingTools:
    """Record logical MealTools calls, not hidden model reasoning or credentials."""

    def __init__(self, tools: MealTools, recorder: SessionLog):
        self.tools = tools
        self.recorder = recorder

    def call(self, name: str, request):
        call_id = uuid.uuid4().hex
        self.recorder.record(
            "tool_started", {"call_id": call_id, "tool": name, "request": request.model_dump()}
        )
        started = time.monotonic()
        try:
            result = getattr(self.tools, name)(request)
        except Exception as error:
            self.recorder.record(
                "tool_call",
                {
                    "call_id": call_id,
                    "tool": name,
                    "duration_seconds": round(time.monotonic() - started, 4),
                    "status": "error",
                    "error_type": type(error).__name__,
                },
            )
            raise
        self.recorder.record(
            "tool_call",
            {
                "call_id": call_id,
                "tool": name,
                "duration_seconds": round(time.monotonic() - started, 4),
                "status": getattr(result, "status", "invalid_result"),
                "missing": getattr(result, "missing", []),
                "recipe_ids": [r.id for r in getattr(result, "recipes", [])],
            },
        )
        return result

    def search_recipes(self, request: RecipeQuery):
        return self.call("search_recipes", request)

    def get_nutrition(self, request: MealDataRequest):
        return self.call("get_nutrition", request)

    def get_prices(self, request: MealDataRequest):
        return self.call("get_prices", request)
