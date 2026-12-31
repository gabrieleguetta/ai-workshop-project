"""Loopback-only web interface for the real planner. Sessions live in memory."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import threading
import time
import webbrowser
from dataclasses import asdict
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlsplit

from dotenv import load_dotenv

from agent import Agent
from checks import daily_checks, nutrition_ready, prices_ready
from demo import DEMO_STEPS
from hebrew import label, localize
from providers import PILOT_CODEX_MODEL, Provider, ProviderError, select_provider
from rendering import outputs, scope_text, shopping_list, summary, target_text
from session_logging import (
    DEFAULT_LAPTOP_ID,
    LAPTOP,
    PILOT_MEAL_COUNT,
    PILOT_TIME_LIMIT_SECONDS,
    RecordingError,
    SessionLog,
    code_version,
    known_secrets,
    utc_now,
)
from tools import build_tools

ROOT = Path(__file__).parent
STATIC = ROOT / "web"
WELCOME = "What days and meals would you like to plan, and for how many diners?"


def planner_view(agent: Agent) -> dict:
    """Expose evidenced values, with unavailable totals represented by null."""
    s = agent.manager.state
    meals = []
    for slot in s.slots:
        meal = s.meals.get(slot.id)
        if meal is None:
            continue
        n = meal.nutrition.total if nutrition_ready(meal) else None
        p = meal.prices.total if prices_ready(meal) else None
        recipe = meal.recipe
        timing = recipe is not None and recipe.timing_servings == slot.diners
        displayed_recipe = recipe.model_dump() if recipe else None
        if displayed_recipe and recipe:
            displayed_recipe["name"] = label(s, recipe.name)
            if s.language == "he":
                displayed_recipe["source"]["name"] = localize(s, recipe.source.name)
                if recipe.id.startswith("local:"):
                    displayed_recipe["source"]["reference"] = None
            for item in displayed_recipe["ingredients"]:
                item["name"] = label(s, item["name"])
            steps = [label(s, step) for step in recipe.instructions]
            for side in meal.sides:
                if side.recipe:
                    steps.extend(
                        f"{label(s, side.recipe.name)} — {label(s, step)}"
                        for step in side.recipe.instructions
                    )
            displayed_recipe["instructions"] = steps
        meals.append(
            {
                "id": slot.id,
                "day": label(s, slot.day),
                "label": label(s, slot.label),
                "diners": slot.diners,
                "name": label(s, meal.name),
                "description": label(s, meal.description),
                "recipe_options": [
                    {**option.model_dump(), "name": label(s, option.name)}
                    for option in meal.recipe_options
                ],
                "sides": [
                    {
                        "id": side.id,
                        "name": label(s, side.name),
                        "available": side.recipe is not None,
                        "has_options": bool(side.recipe_options),
                        "recipe_options": [
                            {**option.model_dump(), "name": label(s, option.name)}
                            for option in side.recipe_options
                        ],
                    }
                    for side in meal.sides
                ],
                "version": meal.version,
                "approved": meal.approved,
                "approval_message": agent.manager.approval_message(slot.id),
                "recipe": displayed_recipe,
                "calories": n.kcal if n else None,
                "protein": n.protein_g if n else None,
                "calories_per_person": n.kcal / slot.diners if n and n.kcal is not None else None,
                "cost": p.amount if p else None,
                "currency": p.currency if p else None,
                "price_basis": p.basis if p else None,
                "active_minutes": recipe.active_minutes if recipe and timing else None,
                "total_minutes": recipe.total_minutes if recipe and timing else None,
                "checks": [
                    {**c.model_dump(), "detail": localize(s, c.detail)} for c in meal.checks
                ],
                "missing": [
                    localize(s, gap) for gap in meal.nutrition.missing + meal.prices.missing
                ],
                "model_estimate": meal.model_estimate.model_dump() if meal.model_estimate else None,
            }
        )
    return {
        "language": s.language,
        "stage": s.stage,
        "revision": s.revision,
        "pending": s.pending.model_dump() if s.pending else None,
        "approval_message": agent.manager.approval_message(),
        "suggested_change": agent.manager.suggestion_text()
        if s.pending and s.pending.suggestion
        else None,
        "complete": agent.manager.complete(),
        "summary_approved": s.summary_approved == s.requirements_version,
        "summary": summary(s) if s.slots else "",
        "requirements": s.requirements.model_dump(),
        "targets": [target_text(s, t) for t in s.requirements.targets],
        "preferences": [
            {"text": p.text, "scope": scope_text(s, p.scope)} for p in s.preferences if p.active
        ],
        "slots": [
            {**slot.model_dump(), "day": label(s, slot.day), "label": label(s, slot.label)}
            for slot in s.slots
        ],
        "meals": meals,
        "daily_checks": {
            label(s, day): [{**c.model_dump(), "detail": localize(s, c.detail)} for c in checks]
            for day, checks in daily_checks(s).items()
        },
        "shopping": asdict(shopping_list(s)),
        "changes": list(s.changes),
        "approval_count": len(s.approvals),
    }


class BrowserSession:
    def __init__(self, agent: Optional[Agent], plain_provider: Optional[Provider] = None):
        provider = agent.provider if agent else plain_provider
        if provider is None:
            raise ValueError("Plain chat is unavailable on this server.")
        self.agent = agent
        self.provider = provider
        self.mode = "planner" if agent else "plain"
        self.recorder: Optional[SessionLog] = None
        self.lock = threading.RLock()
        self.started = time.monotonic()
        self.touched = self.started
        self.messages = [{"role": "assistant", "text": WELCOME, "brief": WELCOME}] if agent else []
        self.view = planner_view(agent) if agent else None
        self.busy = False
        self.closed = False
        self.error: Optional[str] = None
        self.requests: dict[str, str] = {}
        self.durations: list[float] = []
        self.task_started: Optional[float] = None
        self.accepted = False
        self.shopping_revision: Optional[int] = None

    def can_accept(self) -> bool:
        if self.busy or self.closed or self.accepted or self.task_started is None:
            return False
        if self.recorder and (self.recorder.failed or self.recorder.closed):
            return False
        return (
            self.view is None and bool(self.messages) and self.messages[-1]["role"] == "assistant"
        ) or (
            self.view is not None
            and self.view["complete"]
            and self.view["stage"] == "complete"
            and len(self.view["meals"]) == PILOT_MEAL_COUNT
        )

    def snapshot(self) -> dict:
        with self.lock:
            self.touched = time.monotonic()
            return {
                "mode": self.mode,
                "messages": list(self.messages),
                "plan": self.view,
                "busy": self.busy,
                "accepted": self.accepted,
                "can_accept": self.can_accept(),
                "error": self.error,
                "recording": self.recorder.status() if self.recorder else {"enabled": False},
                "metrics": {
                    "elapsed_seconds": round(self.touched - self.started, 1),
                    "messages_sent": sum(m["role"] == "user" for m in self.messages),
                    "response_seconds": list(self.durations),
                },
            }

    def start_recording(self, recorder: SessionLog) -> None:
        if self.agent:
            self.agent.start_recording(recorder)
        self.recorder = recorder

    def finish(self, text: str) -> None:
        started = time.monotonic()
        try:
            if self.agent:
                reply = self.agent.reply(text)
            else:
                history = [{"role": m["role"], "content": m["text"]} for m in self.messages]
                reply = self.provider.complete_text(history)
            error = None
        except ProviderError as failure:
            reply, error = "", str(failure)
        except RecordingError as failure:
            reply, error = "", str(failure)
        except Exception:
            reply, error = "", "The request could not be completed. Please try again."
        with self.lock:
            if self.closed:
                return
            duration = time.monotonic() - started
            previous_changes = len(self.view["changes"]) if self.view else 0
            if self.agent:
                self.view = planner_view(self.agent)
            elif self.recorder:
                try:
                    turn = {
                        "turn_id": len(self.requests),
                        "duration_seconds": round(duration, 4),
                        "status": "error" if error else "ok",
                    }
                    events = [("model_call", turn)]
                    if reply:
                        events.append(
                            (
                                "message",
                                {"role": "assistant", "turn_id": turn["turn_id"], "content": reply},
                            )
                        )
                    self.recorder.record_many([*events, ("turn_finished", turn)])
                except RecordingError as failure:
                    reply, error = "", str(failure)
            self.durations.append(round(duration, 2))
            if reply:
                brief = reply
                if self.view and self.view["language"] == "he" and reply.startswith("סיכום התכנון"):
                    brief = "זה סיכום הבקשה שלך. אפשר לאשר או לכתוב מה לשנות."
                elif (
                    self.view
                    and "מתכונים\n" in reply
                    and "רשימת קניות —" in reply
                    and "התפריט הנוכחי —" in reply
                ):
                    brief = ("התפריט אושר. " if self.view["complete"] else "") + (
                        "המתכונים ורשימת הקניות מופיעים למטה ובכרטיסיות המתאימות. "
                        "אפשר לפתוח את התשובה המלאה לצפייה בכל הפרטים."
                    )
                elif self.view and "התפריט הנוכחי —" in reply and "חלופות" not in reply:
                    brief = (
                        "התפריט אושר. המתכונים ורשימת הקניות זמינים בתפריט."
                        if self.view["complete"]
                        else "הצעת הארוחות מוכנה. אפשר לאשר או לכתוב מה לשנות."
                    )
                    if len(self.view["changes"]) > previous_changes:
                        brief += "\n" + "\n".join(self.view["changes"][previous_changes:])
                elif self.agent and reply.startswith("Planning summary"):
                    brief = (
                        "Here’s what I understood. Review your preferences, then confirm "
                        "them or tell me what to change."
                    )
                elif self.view and "Current menu —" in reply:
                    brief = (
                        "Your approved plan is up to date. Open Recipes or Shopping list "
                        "to see the details."
                        if self.view["complete"]
                        else "Your meal proposal is ready. Review the meals and any marked "
                        "data gaps, then tell me what suits you."
                    )
                    if previous_changes and len(self.view["changes"]) > previous_changes:
                        brief += "\n" + "\n".join(self.view["changes"][previous_changes:])
                if self.agent and self.recorder:
                    try:
                        self.recorder.record(
                            "reply_displayed",
                            {
                                "turn_id": self.agent.manager.state.turns[-1].id,
                                "content": brief,
                                "full_response_available": reply != brief,
                            },
                        )
                    except RecordingError as failure:
                        error = str(failure)
                self.messages.append({"role": "assistant", "text": reply, "brief": brief})
            self.error = error
            if error and self.recorder and not self.recorder.failed:
                try:
                    self.recorder.record("error_displayed", {"content": error})
                except RecordingError as failure:
                    self.error = str(failure)
            self.busy = False

    def close(self, reason: str) -> Optional[str]:
        with self.lock:
            self.closed = True
            try:
                if self.recorder:
                    self.recorder.close(reason)
            except RecordingError as error:
                return str(error)
        return None


class SessionChangedError(Exception):
    """The browser's session ended or was replaced since it loaded the page."""


class PlannerServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        factory: Callable[[], Agent],
        provider: str,
        log_directory: Path = ROOT / "outputs/sessions",
        laptop_id: str = DEFAULT_LAPTOP_ID,
        plain_provider: Optional[Provider] = None,
    ):
        self.factory = factory
        self.plain_provider = plain_provider
        self.provider = provider
        self.sessions: dict[str, BrowserSession] = {}
        self.sessions_lock = threading.RLock()
        self.log_directory = log_directory
        self.laptop_id = laptop_id
        self.build = code_version()
        super().__init__(address, PlannerHandler)

    def server_close(self) -> None:
        with self.sessions_lock:
            for session in self.sessions.values():
                session.close("server_shutdown")
        super().server_close()

    def new_session(self, mode: str) -> BrowserSession:
        session = (
            BrowserSession(None, self.plain_provider)
            if mode == "plain"
            else BrowserSession(self.factory())
        )
        recorder = SessionLog(
            self.log_directory,
            None,
            self.laptop_id,
            "web",
            session.provider.name,
            getattr(session.provider, "model", ""),
            known_secrets(session.provider),
            order=None,
            purpose="session",
            code=self.build,
            condition="A" if session.agent else "B",
            acceptance_protocol="menu_button",
        )
        if session.agent:
            try:
                recorder.record("message", {"role": "assistant", "turn_id": 0, "content": WELCOME})
            except RecordingError:
                recorder.close("start_failed")
                raise
        session.start_recording(recorder)
        return session

    def session(
        self, cookie: str, expected_id: Optional[str] = None
    ) -> tuple[str, BrowserSession, bool]:
        jar = SimpleCookie()
        try:
            jar.load(cookie)
            sid = jar["planner_session"].value if "planner_session" in jar else ""
        except Exception:
            sid = ""
        with self.sessions_lock:
            expired = [
                key
                for key, value in self.sessions.items()
                if time.monotonic() - value.touched > 6 * 3600 and not value.busy
            ]
            for key in expired:
                self.sessions[key].close("expired")
                del self.sessions[key]
            current = self.sessions.get(sid)
            if current:
                if expected_id is not None and (
                    current.recorder is None or current.recorder.session_id != expected_id
                ):
                    raise SessionChangedError()
                return sid, current, False
            if expected_id is not None:
                raise SessionChangedError()
            if len(self.sessions) >= 30:
                raise ValueError("Too many sessions are open. Restart the local planner.")
            sid = secrets.token_urlsafe(32)
            session = self.new_session("planner")
            self.sessions[sid] = session
            return sid, session, True


class PlannerHandler(BaseHTTPRequestHandler):
    server: PlannerServer

    def log_message(self, format: str, *args) -> None:
        # Avoid automatically logging participant messages or identifiers.
        return

    def trusted(self, mutation: bool = False) -> bool:
        allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        if self.headers.get("Host") not in allowed:
            self.respond({"error": "This planner is available only on this computer."}, 403)
            return False
        origin = self.headers.get("Origin")
        if origin and origin not in {"http://" + host for host in allowed}:
            self.respond({"error": "Cross-origin requests are not allowed."}, 403)
            return False
        if mutation and self.headers.get("X-Planner-Request") != "1":
            self.respond({"error": "Open the planner page before sending messages."}, 403)
            return False
        return True

    def respond(self, value, code: int = 200, cookie: str = "", content_type: str = "") -> None:
        if content_type:
            data = value if isinstance(value, bytes) else value.encode("utf-8")
        else:
            data = json.dumps(value, ensure_ascii=False).encode("utf-8")
            content_type = "application/json; charset=utf-8"
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; "
            "style-src 'self'; img-src 'self' data:; connect-src 'self'; "
            "base-uri 'none'; object-src 'none'; frame-ancestors 'none'",
        )
        if cookie:
            self.send_header(
                "Set-Cookie", f"planner_session={cookie}; HttpOnly; SameSite=Strict; Path=/"
            )
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def current(self) -> tuple[str, BrowserSession, bool]:
        return self.server.session(
            self.headers.get("Cookie", ""), self.headers.get("X-Planner-Session")
        )

    def session_changed(self) -> None:
        self.respond({"error": "This session has changed. Refresh the page to continue."}, 409)

    def do_GET(self) -> None:
        if not self.trusted():
            return
        path = urlsplit(self.path).path
        assets = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/app.css": ("app.css", "text/css; charset=utf-8"),
            "/app.js": ("app.js", "text/javascript; charset=utf-8"),
        }
        if path in assets:
            filename, content_type = assets[path]
            self.respond((STATIC / filename).read_bytes(), content_type=content_type)
            return
        if path == "/api/health":
            self.respond(
                {
                    "ok": True,
                    "provider": self.server.provider,
                    "local_only": True,
                    "recording_automatic": True,
                    "code": self.server.build,
                }
            )
            return
        if path == "/api/demo":
            self.respond({"steps": DEMO_STEPS, "duration_seconds": 300})
            return
        if path not in ("/api/state", "/api/export", "/api/recording"):
            self.respond({"error": "Not found."}, 404)
            return
        try:
            sid, session, fresh = self.current()
        except SessionChangedError:
            self.session_changed()
            return
        except ValueError as error:
            self.respond({"error": str(error)}, 503)
            return
        except RecordingError as error:
            self.respond({"error": str(error)}, 507)
            return
        if path == "/api/recording":
            with session.lock:
                if session.closed:
                    self.session_changed()
                    return
                recorder = session.recorder
                if not recorder:
                    self.respond({"error": "This session is not being recorded."}, 404)
                    return
                if session.busy:
                    self.respond(
                        {"error": "Wait for the current reply before downloading the recording."},
                        409,
                    )
                    return
                with recorder.lock:
                    self.respond(
                        recorder.path.read_bytes(),
                        content_type="application/x-ndjson; charset=utf-8",
                    )
            return
        if path == "/api/export":
            with session.lock:
                if session.closed:
                    self.session_changed()
                    return
                if session.busy:
                    self.respond({"error": "Wait for the current reply before exporting."}, 409)
                    return
                if session.agent:
                    text = (
                        "תכנון הארוחות שלך\nהערכים התזונתיים והעלויות משוערים. נתונים חסרים טרם אומתו.\n\n"
                        if session.agent.manager.state.language == "he"
                        else "TABLE — YOUR MEAL PLAN\nAll nutrition and costs are estimates. "
                        "Approval does not verify unavailable data.\n\n"
                    ) + outputs(session.agent.manager.state)
                else:
                    text = "\n\n".join(
                        f"{m['role'].capitalize()}:\n{m['text']}" for m in session.messages
                    )
            self.respond(text, content_type="text/plain; charset=utf-8")
        else:
            self.respond(session.snapshot(), cookie=sid if fresh else "")

    def do_POST(self) -> None:
        try:
            self.handle_post()
        except SessionChangedError:
            self.session_changed()
        except RecordingError as error:
            self.respond({"error": str(error)}, 507)

    def handle_post(self) -> None:
        if not self.trusted(mutation=True):
            return
        path = urlsplit(self.path).path
        if path not in (
            "/api/message",
            "/api/reset",
            "/api/view",
            "/api/accept",
        ):
            self.respond({"error": "Not found."}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                self.respond({"error": "Send a JSON request body."}, 400)
                return
            if length > 16000:
                self.respond({"error": "Please send a shorter message."}, 413)
                return
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError()
            sid, session, fresh = self.current()
        except (ValueError, UnicodeDecodeError):
            self.respond({"error": "The request could not be read. Refresh and try again."}, 400)
            return
        if path == "/api/reset":
            mode = payload.get("mode", session.mode)
            if mode not in ("planner", "plain"):
                self.respond({"error": "Choose Planner or Plain chat."}, 400)
                return
            with self.server.sessions_lock, session.lock:
                if session.closed:
                    self.respond({"error": "This session has ended. Refresh to continue."}, 409)
                    return
                try:
                    replacement = self.server.new_session(mode)
                except ValueError as error:
                    self.respond({"error": str(error)}, 409)
                    return
                recording_error = session.close("reset")
                self.server.sessions.pop(sid, None)
                sid = secrets.token_urlsafe(32)
                session = self.server.sessions[sid] = replacement
                if recording_error:
                    session.error = "The previous recording may be incomplete. Check disk access."
            self.respond(session.snapshot(), cookie=sid)
            return
        if path == "/api/accept":
            with session.lock:
                if session.closed:
                    self.session_changed()
                    return
                revision = session.view["revision"] if session.view else len(session.requests)
                if session.accepted and payload.get("revision") == revision:
                    self.respond(session.snapshot(), cookie=sid if fresh else "")
                    return
                if not session.can_accept() or payload.get("revision") != revision:
                    self.respond(
                        {"error": "Review the current four-meal menu before accepting."}, 409
                    )
                    return
                if session.view is None and payload.get("confirmed_four_meals") is not True:
                    self.respond({"error": "Confirm the plain chat menu contains four meals."}, 400)
                    return
                assert session.task_started is not None
                elapsed = time.monotonic() - session.task_started
                if session.recorder:
                    session.recorder.record(
                        "task_accepted",
                        {
                            "revision": revision,
                            "meal_count": PILOT_MEAL_COUNT,
                            "meal_count_source": "planner" if session.view else "participant",
                            "shopping_list_shown": bool(
                                session.view and session.shopping_revision == revision
                            ),
                            "duration_seconds": round(elapsed, 4),
                            "within_15_minutes": elapsed <= PILOT_TIME_LIMIT_SECONDS,
                        },
                    )
                    session.recorder.close("task_accepted")
                session.accepted = True
            self.respond(session.snapshot(), cookie=sid if fresh else "")
            return
        if path == "/api/view":
            view = payload.get("view")
            if view not in ("menu", "recipes", "shopping"):
                self.respond({"error": "Unknown plan view."}, 400)
                return
            with session.lock:
                if session.closed:
                    self.session_changed()
                    return
                plan = session.view
                if plan is None:
                    self.respond({"error": "Plan views are available in Planner mode."}, 409)
                    return
                revision = plan["revision"]
                if payload.get("revision", revision) != revision:
                    self.respond({"error": "The plan changed. Open the current view again."}, 409)
                    return
                shown = view == "shopping" and bool(plan["meals"])
                if shown:
                    session.shopping_revision = revision
                if session.recorder and not session.recorder.closed:
                    session.recorder.record(
                        "view_opened",
                        {
                            "view": view,
                            "revision": revision,
                            "shopping_list_shown": shown,
                            "shopping_complete": plan["shopping"]["complete"],
                        },
                    )
            self.respond(session.snapshot(), cookie=sid if fresh else "")
            return
        text, request_id = payload.get("message"), payload.get("request_id")
        if not isinstance(text, str) or not text.strip() or len(text) > 4000:
            self.respond({"error": "Enter a message of up to 4,000 characters."}, 400)
            return
        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 80:
            self.respond({"error": "Refresh the page before sending this message."}, 400)
            return
        with session.lock:
            if session.closed or session.accepted or (session.recorder and session.recorder.failed):
                self.respond(
                    {"error": "This session has ended or recording failed. Start a new session."},
                    409,
                )
                return
            if request_id in session.requests:
                if session.requests[request_id] != text.strip():
                    self.respond({"error": "This message identifier was already used."}, 409)
                    return
                self.respond(session.snapshot(), cookie=sid if fresh else "")
                return
            if session.busy:
                self.respond(
                    {"error": "Wait for the current reply before sending another message."}, 409
                )
                return
            expected = payload.get("expected_pending")
            if expected is not None and (not session.view or expected != session.view["pending"]):
                self.respond(
                    {"error": "The proposal changed. Review the current version first."}, 409
                )
                return
            if len(session.requests) >= 100:
                self.respond(
                    {"error": "This session is full. Export the plan and start a new session."}, 409
                )
                return
            if session.task_started is None:
                if session.recorder:
                    session.recorder.record("task_started", {"first_message_at": utc_now()})
                session.task_started = time.monotonic()
            if session.recorder and not session.agent:
                session.recorder.record(
                    "message",
                    {"role": "user", "turn_id": len(session.requests) + 1, "content": text.strip()},
                )
            session.requests[request_id] = text.strip()
            session.messages.append({"role": "user", "text": text.strip(), "brief": text.strip()})
            session.busy, session.error = True, None
            threading.Thread(target=session.finish, args=(text.strip(),), daemon=True).start()
            self.respond(session.snapshot(), 202, cookie=sid if fresh else "")


def main() -> int:
    load_dotenv(ROOT / ".env", override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--provider", choices=("codex", "openrouter", "auto"), default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--laptop-id", default=os.environ.get("PILOT_LAPTOP_ID", DEFAULT_LAPTOP_ID))
    parser.add_argument(
        "--log-dir",
        type=Path,
        default=Path(os.environ.get("PLANNER_LOG_DIR", str(ROOT / "outputs/sessions"))),
    )
    parser.add_argument("--open", action="store_true", help="Open the local UI in your browser")
    args = parser.parse_args()
    if not LAPTOP.fullmatch(args.laptop_id):
        parser.error("Use an anonymous laptop code such as L01.")
    selected_provider = args.provider or os.environ.get("PLANNER_PROVIDER", "auto")
    try:
        provider = select_provider(
            selected_provider, model=args.model, codex_default=PILOT_CODEX_MODEL
        )
        server = PlannerServer(
            ("127.0.0.1", args.port),
            lambda: Agent(provider, build_tools(), estimate_recipe_gaps=True),
            provider.name,
            args.log_dir,
            args.laptop_id,
            plain_provider=provider,
        )
    except (ProviderError, OSError) as error:
        print(f"Setup: {error}")
        return 2
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"Table meal planner: {url}\n{provider.name}\nPress Ctrl+C to stop.", flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
