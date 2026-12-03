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
from providers import PILOT_CODEX_MODEL, Provider, ProviderError, select_provider
from rendering import outputs, scope_text, shopping_list, summary, target_text
from session_logging import (
    DEFAULT_LAPTOP_ID,
    LAPTOP,
    PARTICIPANT,
    PILOT_MEAL_COUNT,
    PILOT_ORDERS,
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
        meals.append(
            {
                "id": slot.id,
                "day": slot.day,
                "label": slot.label,
                "diners": slot.diners,
                "name": meal.name,
                "description": meal.description,
                "version": meal.version,
                "approved": meal.approved,
                "recipe": recipe.model_dump() if recipe else None,
                "calories": n.kcal if n else None,
                "protein": n.protein_g if n else None,
                "calories_per_person": n.kcal / slot.diners if n and n.kcal is not None else None,
                "cost": p.amount if p else None,
                "currency": p.currency if p else None,
                "price_basis": p.basis if p else None,
                "active_minutes": recipe.active_minutes if recipe and timing else None,
                "total_minutes": recipe.total_minutes if recipe and timing else None,
                "checks": [c.model_dump() for c in meal.checks],
                "missing": meal.nutrition.missing + meal.prices.missing,
            }
        )
    return {
        "stage": s.stage,
        "revision": s.revision,
        "pending": s.pending.model_dump() if s.pending else None,
        "complete": agent.manager.complete(),
        "summary_approved": s.summary_approved == s.requirements_version,
        "summary": summary(s) if s.slots else "",
        "requirements": s.requirements.model_dump(),
        "targets": [target_text(s, t) for t in s.requirements.targets],
        "preferences": [
            {"text": p.text, "scope": scope_text(s, p.scope)} for p in s.preferences if p.active
        ],
        "slots": [slot.model_dump() for slot in s.slots],
        "meals": meals,
        "daily_checks": {
            day: [c.model_dump() for c in checks] for day, checks in daily_checks(s).items()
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
        self.shopping_revision: Optional[int] = None
        self.pilot_finished = False

    def snapshot(self) -> dict:
        with self.lock:
            self.touched = time.monotonic()
            return {
                "mode": self.mode,
                "messages": list(self.messages),
                "plan": self.view,
                "busy": self.busy,
                "error": self.error,
                "recording": self.recorder.status() if self.recorder else {"enabled": False},
                "pilot_finished": self.pilot_finished,
                "shopping_seen": bool(
                    self.view and self.shopping_revision == self.view["revision"]
                ),
                "pilot_can_finish": self.can_finish_pilot(),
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

    def can_finish_pilot(self) -> bool:
        recorder = self.recorder
        return bool(
            recorder
            and not recorder.closed
            and not recorder.failed
            and not self.busy
            and not self.closed
            and self.view
            and self.view["complete"]
            and len(self.view["meals"]) == PILOT_MEAL_COUNT
            and self.shopping_revision == self.view["revision"]
        )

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
                if self.agent and reply.startswith("Planning summary"):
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


class PlannerServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        factory: Callable[[], Agent],
        provider: str,
        log_directory: Path = ROOT / "outputs/sessions",
        laptop_id: str = DEFAULT_LAPTOP_ID,
        recording_purpose: str = "pilot",
        plain_provider: Optional[Provider] = None,
    ):
        self.factory = factory
        self.plain_provider = plain_provider
        self.provider = provider
        self.sessions: dict[str, BrowserSession] = {}
        self.sessions_lock = threading.RLock()
        self.log_directory = log_directory
        self.laptop_id = laptop_id
        self.recording_purpose = recording_purpose
        self.build = code_version()
        super().__init__(address, PlannerHandler)

    def server_close(self) -> None:
        with self.sessions_lock:
            for session in self.sessions.values():
                session.close("server_shutdown")
        super().server_close()

    def new_session(self, mode: str) -> BrowserSession:
        if mode == "plain":
            return BrowserSession(None, self.plain_provider)
        return BrowserSession(self.factory())

    def session(self, cookie: str) -> tuple[str, BrowserSession, bool]:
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
            if sid in self.sessions:
                return sid, self.sessions[sid], False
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
        return self.server.session(self.headers.get("Cookie", ""))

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
                    "recording_supported": True,
                    "code": self.server.build,
                }
            )
            return
        if path == "/api/demo":
            self.respond({"steps": DEMO_STEPS, "duration_seconds": 300})
            return
        if path not in ("/api/state", "/api/export", "/api/pilot/log"):
            self.respond({"error": "Not found."}, 404)
            return
        try:
            sid, session, fresh = self.current()
        except ValueError as error:
            self.respond({"error": str(error)}, 503)
            return
        if path == "/api/pilot/log":
            with session.lock:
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
                if session.busy:
                    self.respond({"error": "Wait for the current reply before exporting."}, 409)
                    return
                if session.agent:
                    label = "SYSTEM A" if session.recorder else "TABLE"
                    text = (
                        f"{label} — YOUR MEAL PLAN\nAll nutrition and costs are estimates. "
                        "Approval does not verify unavailable data.\n\n"
                        + outputs(session.agent.manager.state)
                    )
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
        except RecordingError as error:
            self.respond({"error": str(error)}, 507)

    def handle_post(self) -> None:
        if not self.trusted(mutation=True):
            return
        path = urlsplit(self.path).path
        if path not in (
            "/api/message",
            "/api/reset",
            "/api/pilot/start",
            "/api/pilot/finish",
            "/api/pilot/end",
            "/api/view",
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
                if session.closed or (
                    mode != session.mode and session.recorder and not session.recorder.closed
                ):
                    self.respond(
                        {"error": "End the current recording before switching modes."}, 409
                    )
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
                    session.error = "The previous recording may be incomplete. Check disk access before another pilot task."
            self.respond(session.snapshot(), cookie=sid)
            return
        if path == "/api/pilot/start":
            participant = payload.get("participant_id", "")
            order = payload.get("order", PILOT_ORDERS[0])
            if (
                payload.get("consent") is not True
                or not isinstance(participant, str)
                or not PARTICIPANT.fullmatch(participant)
                or order not in PILOT_ORDERS
            ):
                self.respond(
                    {"error": "Use an anonymous code such as P01 and confirm signed consent."}, 400
                )
                return
            with self.server.sessions_lock, session.lock:
                if session.closed or (session.recorder and not session.recorder.closed):
                    self.respond(
                        {
                            "error": "Finish the current pilot task or use New session to end it first."
                        },
                        409,
                    )
                    return
                if session.busy:
                    self.respond(
                        {"error": "Wait for the current reply before starting a pilot task."}, 409
                    )
                    return
                replacement = self.server.new_session(session.mode)
                recorder = SessionLog(
                    self.server.log_directory,
                    participant,
                    self.server.laptop_id,
                    "web",
                    self.server.provider,
                    getattr(replacement.provider, "model", ""),
                    known_secrets(replacement.provider),
                    order,
                    self.server.recording_purpose,
                    code=self.server.build,
                    condition="A" if replacement.agent else "B",
                )
                if replacement.agent:
                    try:
                        recorder.record(
                            "message", {"role": "assistant", "turn_id": 0, "content": WELCOME}
                        )
                    except RecordingError:
                        recorder.close("start_failed")
                        raise
                replacement.start_recording(recorder)
                session.close("replaced_by_pilot")
                self.server.sessions.pop(sid, None)
                sid = secrets.token_urlsafe(32)
                session = self.server.sessions[sid] = replacement
            self.respond(session.snapshot(), cookie=sid)
            return
        if path == "/api/view":
            view = payload.get("view")
            if view not in ("menu", "recipes", "shopping"):
                self.respond({"error": "Unknown plan view."}, 400)
                return
            with session.lock:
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
        if path == "/api/pilot/end":
            with session.lock:
                ending_log = session.recorder
                if (
                    session.agent
                    or not ending_log
                    or ending_log.closed
                    or ending_log.failed
                    or session.busy
                ):
                    self.respond(
                        {"error": "End an active plain-chat recording after its reply."}, 409
                    )
                    return
                ending_log.close("baseline_ended")
                session.pilot_finished = True
            self.respond(session.snapshot())
            return
        if path == "/api/pilot/finish":
            with session.lock:
                finishing_log = session.recorder
                agent, plan = session.agent, session.view
                if (
                    not agent
                    or not plan
                    or not finishing_log
                    or session.busy
                    or session.pilot_finished
                ):
                    self.respond(
                        {"error": "Finish an active recorded task after the current reply."}, 409
                    )
                    return
                if (
                    payload.get("accept_menu") is not True
                    or payload.get("revision") != plan["revision"]
                    or not session.can_finish_pilot()
                ):
                    self.respond(
                        {
                            "error": "Approve all four meals and open the shopping list before accepting the whole menu."
                        },
                        409,
                    )
                    return
                acceptance_text = "I accept the whole menu and finish this task."
                message = "Task finished. Your recording is saved. Start a new session for the next participant."
                turn = agent.manager.add_turn(acceptance_text)
                elapsed = time.monotonic() - (session.task_started or session.started)
                finishing_log.record_many(
                    [
                        (
                            "message",
                            {"role": "user", "turn_id": turn.id, "content": acceptance_text},
                        ),
                        (
                            "task_accepted",
                            {
                                "turn_id": turn.id,
                                "revision": plan["revision"],
                                "meal_count": PILOT_MEAL_COUNT,
                                "shopping_list_shown": True,
                                "shopping_complete": plan["shopping"]["complete"],
                                "duration_seconds": round(elapsed, 4),
                                "within_15_minutes": elapsed <= PILOT_TIME_LIMIT_SECONDS,
                            },
                        ),
                        ("message", {"role": "assistant", "turn_id": turn.id, "content": message}),
                    ]
                )
                finishing_log.close("task_accepted")
                session.pilot_finished = True
                session.messages.append(
                    {"role": "user", "text": acceptance_text, "brief": acceptance_text}
                )
                session.messages.append({"role": "assistant", "text": message, "brief": message})
            self.respond(session.snapshot())
            return
        text, request_id = payload.get("message"), payload.get("request_id")
        if not isinstance(text, str) or not text.strip() or len(text) > 4000:
            self.respond({"error": "Enter a message of up to 4,000 characters."}, 400)
            return
        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 80:
            self.respond({"error": "Refresh the page before sending this message."}, 400)
            return
        with session.lock:
            if (
                session.closed
                or session.pilot_finished
                or (session.recorder and session.recorder.failed)
            ):
                self.respond(
                    {
                        "error": "This pilot task has ended or recording failed. Start a new session."
                    },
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
    parser.add_argument("--recording-purpose", choices=("pilot", "validation"), default="pilot")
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
            lambda: Agent(provider, build_tools()),
            provider.name,
            args.log_dir,
            args.laptop_id,
            args.recording_purpose,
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
