"""Real local HTTP boundaries with model calls replaced only inside tests."""

import threading
import time
from contextlib import contextmanager

import httpx
from conftest import SuppliedTools, propose, ready

from agent import Agent
from providers import ProviderError, Response
from web_app import PlannerServer, planner_view

HEADERS = {"X-Planner-Request": "1"}


class Model:
    name = "test model"

    def __init__(self, block=None, fail=False):
        self.calls = 0
        self.block = block
        self.fail = fail

    def complete(self, messages):
        self.calls += 1
        if self.block:
            self.block.wait(3)
        if self.fail:
            self.fail = False
            raise ProviderError("Model connection failed. Please try again.")
        return Response(message="Which days would you like?", action="respond", arguments_json="{}")


@contextmanager
def running(model=None, factory=None):
    model = model or Model()
    factory = factory or (lambda: Agent(model, SuppliedTools()))
    server = PlannerServer(("127.0.0.1", 0), factory, model.name)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    with httpx.Client(base_url=f"http://127.0.0.1:{server.server_port}", timeout=4) as client:
        try:
            yield server, client, model
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)


def post(client, text="Plan a meal", request_id="message-1", **extra):
    return client.post(
        "/api/message", headers=HEADERS, json={"message": text, "request_id": request_id, **extra}
    )


def settled(client):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        snapshot = client.get("/api/state").json()
        if not snapshot["busy"]:
            return snapshot
        time.sleep(0.01)
    raise AssertionError("The test reply did not finish")


def test_page_and_assets_serve_without_exposing_project_files():
    with running() as (_, client, _):
        response = client.get("/")
        assert response.status_code == 200 and "Let’s make a plan" in response.text
        assert "script-src 'self'" in response.headers["Content-Security-Policy"]
        for path in ("/app.css", "/app.js", "/api/health", "/api/demo"):
            assert client.get(path).status_code == 200
        for path in ("/.env", "/providers.py", "/.git/config"):
            assert client.get(path).status_code == 404


def test_browser_sessions_are_isolated_and_reset_replaces_the_session():
    with running() as (_, client, _):
        client.get("/api/state")
        original_cookie = client.cookies.get("planner_session")
        post(client, "Private fictional preferences for P01")
        first = settled(client)
        assert len(first["messages"]) == 3
        with httpx.Client(base_url=str(client.base_url), timeout=3) as second:
            other = second.get("/api/state").json()
            assert len(other["messages"]) == 1 and not other["plan"]["slots"]
        reset = client.post("/api/reset", headers=HEADERS, json={})
        assert len(reset.json()["messages"]) == 1
        assert client.cookies.get("planner_session") != original_cookie
        assert "P01" not in reset.text


def test_messages_are_idempotent_and_parallel_mutations_are_rejected():
    gate = threading.Event()
    with running(Model(block=gate)) as (_, client, model):
        client.get("/api/state")
        response = post(client)
        assert response.status_code == 202 and response.json()["busy"]
        assert post(client).status_code == 200
        assert post(client, "Different message", request_id="message-2").status_code == 409
        gate.set()
        snapshot = settled(client)
        assert model.calls == 1 and snapshot["metrics"]["messages_sent"] == 1
        assert len(snapshot["messages"]) == 3


def test_reset_discards_late_results_from_the_previous_participant():
    gate = threading.Event()
    with running(Model(block=gate)) as (server, client, _):
        client.get("/api/state")
        post(client, "Old participant")
        old = next(iter(server.sessions.values()))
        client.post("/api/reset", headers=HEADERS, json={})
        gate.set()
        assert old.closed
        snapshot = settled(client)
        assert len(snapshot["messages"]) == 1 and "Old participant" not in str(snapshot)


def test_cross_origin_missing_header_and_rebound_hosts_are_rejected():
    with running() as (_, client, _):
        assert client.get("/api/state", headers={"Host": "example.com"}).status_code == 403
        assert (
            client.get("/api/state", headers={"Origin": "https://example.com"}).status_code == 403
        )
        assert client.post("/api/reset", json={}).status_code == 403
        assert (
            client.post(
                "/api/reset", json={}, headers={**HEADERS, "Origin": "https://example.com"}
            ).status_code
            == 403
        )
        cookie = client.get("/api/state").headers["set-cookie"]
        assert "HttpOnly" in cookie and "SameSite=Strict" in cookie


def test_missing_values_stay_null_and_are_separate_from_user_approval():
    agent = Agent(Model(), SuppliedTools())
    agent.manager = ready(1, tools=agent.manager.tools)
    propose(agent.manager)
    meal = agent.manager.state.meals["d1-dinner"]
    meal.nutrition.total.kcal = None
    meal.prices.total.amount = None
    meal.recipe.active_minutes = None
    meal.recipe.total_minutes = None
    meal.approved_version = meal.version
    view = planner_view(agent)
    assert view["complete"] and view["meals"][0]["approved"]
    for key in ("calories", "calories_per_person", "cost", "active_minutes", "total_minutes"):
        assert view["meals"][0][key] is None


def test_stale_approval_payload_cannot_apply_to_a_new_pending_decision():
    with running() as (_, client, model):
        client.get("/api/state")
        response = post(client, "I approve", expected_pending={"id": "old-summary", "revision": 1})
        assert response.status_code == 409 and model.calls == 0


def test_provider_failure_is_visible_and_a_followup_can_recover():
    with running(Model(fail=True)) as (_, client, model):
        client.get("/api/state")
        post(client)
        snapshot = settled(client)
        assert "connection failed" in snapshot["error"]
        post(client, "Try again", request_id="message-2")
        snapshot = settled(client)
        assert snapshot["error"] is None and model.calls == 2


def test_invalid_or_oversized_messages_are_rejected():
    with running() as (_, client, model):
        for text in ("", " " * 3, "a" * 4001, 123):
            assert post(client, text).status_code == 400
        response = client.post("/api/message", headers=HEADERS, content="a" * 16001)
        assert response.status_code == 413 and model.calls == 0


def test_export_comes_from_current_state_and_omits_the_conversation():
    def factory():
        agent = Agent(Model(), SuppliedTools())
        agent.manager = ready(1, tools=agent.manager.tools)
        propose(agent.manager)
        return agent

    with running(factory=factory) as (_, client, _):
        client.get("/api/state")
        exported = client.get("/api/export")
        assert exported.status_code == 200
        assert "Soup" in exported.text and "Shopping list" in exported.text
        assert "Plan these days" not in exported.text
