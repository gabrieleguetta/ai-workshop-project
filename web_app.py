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
from providers import ProviderError, select_provider
from rendering import outputs, scope_text, shopping_list, summary, target_text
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
    def __init__(self, agent: Agent):
        self.agent = agent
        self.lock = threading.RLock()
        self.started = time.monotonic()
        self.touched = self.started
        self.messages = [{"role": "assistant", "text": WELCOME, "brief": WELCOME}]
        self.view = planner_view(agent)
        self.busy = False
        self.closed = False
        self.error: Optional[str] = None
        self.requests: dict[str, str] = {}
        self.durations: list[float] = []

    def snapshot(self) -> dict:
        with self.lock:
            self.touched = time.monotonic()
            return {
                "messages": list(self.messages),
                "plan": self.view,
                "busy": self.busy,
                "error": self.error,
                "metrics": {
                    "elapsed_seconds": round(self.touched - self.started, 1),
                    "messages_sent": len(self.requests),
                    "response_seconds": list(self.durations),
                },
            }

    def finish(self, text: str) -> None:
        started = time.monotonic()
        try:
            reply = self.agent.reply(text)
            error = None
        except ProviderError as failure:
            reply, error = "", str(failure)
        except Exception:
            reply, error = "", "The planner could not finish that message. Please try again."
        with self.lock:
            if self.closed:
                return
            self.view = planner_view(self.agent)
            self.durations.append(round(time.monotonic() - started, 2))
            if reply:
                brief = reply
                if reply.startswith("Planning summary"):
                    brief = (
                        "Here’s what I understood. Review your preferences, then confirm "
                        "them or tell me what to change."
                    )
                elif "Current menu —" in reply:
                    brief = (
                        "Your approved plan is up to date. Open Recipes or Shopping list "
                        "to see the details."
                        if self.view["complete"]
                        else "Your meal proposal is ready. Review the meals and any marked "
                        "data gaps, then tell me what suits you."
                    )
                self.messages.append({"role": "assistant", "text": reply, "brief": brief})
            self.error = error
            self.busy = False


class PlannerServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], factory: Callable[[], Agent], provider: str):
        self.factory = factory
        self.provider = provider
        self.sessions: dict[str, BrowserSession] = {}
        self.sessions_lock = threading.RLock()
        super().__init__(address, PlannerHandler)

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
                del self.sessions[key]
            if sid in self.sessions:
                return sid, self.sessions[sid], False
            if len(self.sessions) >= 30:
                raise ValueError("Too many sessions are open. Restart the local planner.")
            sid = secrets.token_urlsafe(32)
            session = BrowserSession(self.factory())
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
            self.respond({"ok": True, "provider": self.server.provider, "local_only": True})
            return
        if path == "/api/demo":
            self.respond({"steps": DEMO_STEPS, "duration_seconds": 300})
            return
        if path not in ("/api/state", "/api/export"):
            self.respond({"error": "Not found."}, 404)
            return
        try:
            sid, session, fresh = self.current()
        except ValueError as error:
            self.respond({"error": str(error)}, 503)
            return
        if path == "/api/export":
            with session.lock:
                if session.busy:
                    self.respond({"error": "Wait for the current reply before exporting."}, 409)
                    return
                text = (
                    "TABLE — YOUR MEAL PLAN\nAll nutrition and costs are estimates. "
                    "Approval does not verify unavailable data.\n\n"
                    + outputs(session.agent.manager.state)
                )
            self.respond(text, content_type="text/plain; charset=utf-8")
        else:
            self.respond(session.snapshot(), cookie=sid if fresh else "")

    def do_POST(self) -> None:
        if not self.trusted(mutation=True):
            return
        path = urlsplit(self.path).path
        if path not in ("/api/message", "/api/reset"):
            self.respond({"error": "Not found."}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 16000:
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
            with self.server.sessions_lock, session.lock:
                session.closed = True
                self.server.sessions.pop(sid, None)
                sid, session, _ = self.server.session("")
            self.respond(session.snapshot(), cookie=sid)
            return
        text, request_id = payload.get("message"), payload.get("request_id")
        if not isinstance(text, str) or not text.strip() or len(text) > 4000:
            self.respond({"error": "Enter a message of up to 4,000 characters."}, 400)
            return
        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 80:
            self.respond({"error": "Refresh the page before sending this message."}, 400)
            return
        with session.lock:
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
            if expected is not None and expected != session.view["pending"]:
                self.respond(
                    {"error": "The proposal changed. Review the current version first."}, 409
                )
                return
            if len(session.requests) >= 100:
                self.respond(
                    {"error": "This session is full. Export the plan and start a new session."}, 409
                )
                return
            session.requests[request_id] = text.strip()
            session.messages.append({"role": "user", "text": text.strip(), "brief": text.strip()})
            session.busy, session.error = True, None
            threading.Thread(target=session.finish, args=(text.strip(),), daemon=True).start()
            self.respond(session.snapshot(), 202, cookie=sid if fresh else "")


def main() -> int:
    load_dotenv(ROOT / ".env", override=False)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--provider", choices=("codex", "openrouter", "auto"), default="codex")
    parser.add_argument("--model", default="gpt-6.1-sol")
    parser.add_argument("--open", action="store_true", help="Open the local UI in your browser")
    args = parser.parse_args()
    os.environ["CODEX_MODEL"] = args.model
    try:
        provider = select_provider(args.provider)
        server = PlannerServer(
            ("127.0.0.1", args.port), lambda: Agent(provider, build_tools()), provider.name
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
