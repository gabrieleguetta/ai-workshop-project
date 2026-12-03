"""Real local HTTP boundaries with model calls replaced only inside tests."""

import threading
import time
from contextlib import contextmanager

import httpx
from conftest import SuppliedTools, decision, evidence, propose, ready

from agent import Agent
from providers import ProviderError, Response
from scripts.summarize_recording import summarize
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


class TextModel:
    name = "test plain chat model"

    def __init__(self):
        self.calls = []

    def complete_text(self, messages):
        self.calls.append(messages)
        return "Plain reply\nIngredients are only text in this mode."


@contextmanager
def running(model=None, factory=None, plain_provider=None):
    model = model or Model()
    factory = factory or (lambda: Agent(model, SuppliedTools()))
    server = PlannerServer(("127.0.0.1", 0), factory, model.name, plain_provider=plain_provider)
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
        assert client.post("/api/message", headers=HEADERS).status_code == 400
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


def start_pilot(server, client, tmp_path, participant="P01", **extra):
    server.log_directory = tmp_path
    server.recording_purpose = "validation"
    client.get("/api/state")
    return client.post(
        "/api/pilot/start",
        headers=HEADERS,
        json={"participant_id": participant, "consent": True, **extra},
    )


def test_pilot_requires_consent_and_anonymous_codes(tmp_path):
    with running() as (server, client, _):
        assert start_pilot(server, client, tmp_path, consent=False).status_code == 400
        assert start_pilot(server, client, tmp_path, participant="Full Name").status_code == 400
        assert not list(tmp_path.iterdir())
        response = start_pilot(server, client, tmp_path)
        assert response.status_code == 200
        assert response.json()["recording"]["participant_id"] == "P01"
        assert not response.json()["plan"]["meals"]


def test_unfinished_pilot_cannot_be_replaced_without_an_explicit_reset(tmp_path):
    with running() as (server, client, _):
        first = start_pilot(server, client, tmp_path).json()["recording"]
        assert start_pilot(server, client, tmp_path, participant="P02").status_code == 409
        assert client.get("/api/state").json()["recording"] == first
        assert len(list(tmp_path.glob("*.jsonl"))) == 1
        client.post("/api/reset", headers=HEADERS, json={}).raise_for_status()
        second = start_pilot(server, client, tmp_path, participant="P02")
        assert second.json()["recording"]["participant_id"] == "P02"


def test_recorded_messages_are_not_duplicated_and_reset_closes_the_log(tmp_path):
    import json

    with running() as (server, client, model):
        start_pilot(server, client, tmp_path)
        post(client, "Hello from P01")
        settled(client)
        post(client, "Hello from P01")
        assert model.calls == 1
        download = client.get("/api/pilot/log")
        records = [json.loads(line) for line in download.text.splitlines()]
        assert (
            len([e for e in records if e["event"] == "message" and e["data"]["role"] == "user"])
            == 1
        )
        with httpx.Client(base_url=str(client.base_url), timeout=3) as other:
            assert other.get("/api/pilot/log").status_code == 404
        reset = client.post("/api/reset", headers=HEADERS, json={}).json()
        assert not reset["recording"]["enabled"] and len(reset["messages"]) == 1
        log = next(tmp_path.glob("*.jsonl"))
        assert (
            json.loads(log.read_text(encoding="utf-8").splitlines()[-1])["data"]["reason"]
            == "reset"
        )


def test_pilot_completion_requires_four_approved_meals_a_current_revision_and_shopping_view(
    tmp_path,
):
    import json

    with running() as (server, client, _):
        start_pilot(server, client, tmp_path)
        finish = {"accept_menu": True, "revision": 0}
        assert client.post("/api/pilot/finish", headers=HEADERS, json=finish).status_code == 409
        session = next(iter(server.sessions.values()))
        manager = ready(2, ("lunch", "dinner"), session.agent.manager.tools)
        manager.recorder = session.agent.recorder
        propose(manager)
        decision(manager)
        manager.apply("mode", {**evidence(manager, "Show together"), "mode": "together"})
        propose(manager)
        decision(manager)
        session.agent.manager = manager
        session.view = planner_view(session.agent)
        finish["revision"] = session.view["revision"]
        assert client.post("/api/pilot/finish", headers=HEADERS, json=finish).status_code == 409
        stale = {"view": "shopping", "revision": finish["revision"] - 1}
        assert client.post("/api/view", headers=HEADERS, json=stale).status_code == 409
        assert not client.get("/api/state").json()["pilot_can_finish"]
        current = {"view": "shopping", "revision": finish["revision"]}
        view = client.post("/api/view", headers=HEADERS, json=current)
        assert view.json()["pilot_can_finish"]
        accepted = client.post("/api/pilot/finish", headers=HEADERS, json=finish)
        assert accepted.status_code == 200 and accepted.json()["pilot_finished"]
        assert accepted.json()["recording"]["ended"]
        assert post(client, "Change another meal", request_id="later").status_code == 409
        assert client.post("/api/pilot/finish", headers=HEADERS, json=finish).status_code == 409
        records = [json.loads(line) for line in client.get("/api/pilot/log").text.splitlines()]
        assert len([r for r in records if r["event"] == "task_accepted"]) == 1
        assert records[-1]["event"] == "session_ended"


def test_busy_reset_stops_the_recording_without_late_events(tmp_path):
    import json

    gate = threading.Event()
    with running(Model(block=gate)) as (server, client, _):
        start_pilot(server, client, tmp_path)
        post(client, "Old participant")
        client.post("/api/reset", headers=HEADERS, json={})
        gate.set()
        snapshot = settled(client)
        assert not snapshot["recording"]["enabled"]
        records = [
            json.loads(line)
            for line in next(tmp_path.glob("*.jsonl")).read_text(encoding="utf-8").splitlines()
        ]
        assert records[-1]["event"] == "session_ended"
        assert not any(
            e["event"] == "message"
            and e["data"]["role"] == "assistant"
            and e["data"]["turn_id"] > 0
            for e in records
        )


def test_recording_folder_failure_keeps_the_current_session_visible(tmp_path):
    occupied = tmp_path / "file"
    occupied.write_text("not a directory", encoding="utf-8")
    with running() as (server, client, _):
        response = start_pilot(server, client, occupied)
        assert response.status_code == 507
        current = client.get("/api/state").json()
        assert not current["recording"]["enabled"] and len(current["messages"]) == 1


def test_switching_modes_starts_a_new_chat_and_sends_only_plain_history():
    plain = TextModel()
    with running(plain_provider=plain) as (_, client, planner):
        client.get("/api/state").raise_for_status()
        post(client, "A private planner preference").raise_for_status()
        settled(client)
        switched = client.post("/api/reset", headers=HEADERS, json={"mode": "plain"}).json()
        assert (
            switched["mode"] == "plain" and switched["plan"] is None and switched["messages"] == []
        )

        post(client, "Hello from my plain chat").raise_for_status()
        first = settled(client)
        assert first["messages"][-1]["text"] == first["messages"][-1]["brief"]
        post(client, "What did I just say?", request_id="follow-up").raise_for_status()
        settled(client)
        assert plain.calls == [
            [{"role": "user", "content": "Hello from my plain chat"}],
            [
                {"role": "user", "content": "Hello from my plain chat"},
                {"role": "assistant", "content": first["messages"][-1]["text"]},
                {"role": "user", "content": "What did I just say?"},
            ],
        ]
        assert planner.calls == 1
        assert client.get("/api/export").text.startswith("User:\nHello from my plain chat")
        assert (
            client.post("/api/view", headers=HEADERS, json={"view": "shopping"}).status_code == 409
        )
        reset = client.post("/api/reset", headers=HEADERS, json={}).json()
        assert reset["mode"] == "plain" and not reset["messages"]
        back = client.post("/api/reset", headers=HEADERS, json={"mode": "planner"}).json()
        assert back["mode"] == "planner" and len(back["messages"]) == 1


def test_plain_pilot_recording_requires_consent_and_leaves_outcome_for_review(tmp_path):
    with running(plain_provider=TextModel()) as (server, client, _):
        client.post("/api/reset", headers=HEADERS, json={"mode": "plain"}).raise_for_status()
        assert start_pilot(server, client, tmp_path, consent=False).status_code == 400
        start = start_pilot(server, client, tmp_path, participant="P00", order="B-A").json()
        assert start["recording"]["condition"] == "B" and not start["messages"]
        post(client, "Plan four meals for two adults.").raise_for_status()
        settled(client)
        assert (
            client.post("/api/reset", headers=HEADERS, json={"mode": "planner"}).status_code == 409
        )
        assert (
            client.post(
                "/api/pilot/finish", headers=HEADERS, json={"accept_menu": True}
            ).status_code
            == 409
        )
        end = client.post("/api/pilot/end", headers=HEADERS, json={}).json()
        assert end["recording"]["ended"] and end["pilot_finished"]
        assert post(client, "Later message", request_id="later").status_code == 409
        path = tmp_path / start["recording"]["file"]
        data = summarize(path)
        assert data["recording_complete"] and data["condition"] == "B" and data["order"] == "B-A"
        assert data["explicit_acceptance"] is None and data["success_within_15_minutes"] is None
        assert data["user_turns_to_accept_or_end"] == 1 and data["model_calls"] == 1
        assert (
            data["logical_tool_calls"] == data["menu_snapshots"] == data["accepted_decisions"] == 0
        )
        assert client.get("/api/pilot/log").content == path.read_bytes()
