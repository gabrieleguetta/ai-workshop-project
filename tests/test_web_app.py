"""Real local HTTP boundaries with model calls replaced only inside tests."""

import json
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from conftest import SuppliedTools, propose, ready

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
    with TemporaryDirectory() as folder:
        server = PlannerServer(
            ("127.0.0.1", 0),
            factory,
            model.name,
            log_directory=Path(folder),
            plain_provider=plain_provider,
        )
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


def test_planner_view_exposes_retrieved_recipe_options():
    from models import MealSide, RecipeOption

    agent = Agent(Model(), SuppliedTools())
    agent.manager = ready(1, tools=agent.manager.tools)
    propose(agent.manager)
    meal = agent.manager.state.meals["d1-dinner"]
    meal.recipe_options = [
        RecipeOption(
            id="fixture:bean-soup",
            name="Bean soup",
            source="fixture",
            ingredients_complete=True,
            allergens_complete=True,
        )
    ]
    meal.sides = [
        MealSide(
            id="side-1",
            name="whole wheat bread",
            recipe_options=[
                RecipeOption(
                    id="fixture:pita",
                    name="Pita Bread",
                    source="fixture",
                    ingredients_complete=True,
                    allergens_complete=True,
                    component_id="side-1",
                )
            ],
        )
    ]
    view = planner_view(agent)
    assert view["meals"][0]["recipe_options"] == [
        {
            "id": "fixture:bean-soup",
            "name": "Bean soup",
            "source": "fixture",
            "ingredients_complete": True,
            "allergens_complete": True,
            "component_id": "main",
        }
    ]
    assert view["meals"][0]["sides"] == [
        {
            "id": "side-1",
            "name": "whole wheat bread",
            "available": False,
            "has_options": True,
            "recipe_options": [
                {
                    "id": "fixture:pita",
                    "name": "Pita Bread",
                    "source": "fixture",
                    "ingredients_complete": True,
                    "allergens_complete": True,
                    "component_id": "side-1",
                }
            ],
        }
    ]


def test_hebrew_meal_button_sends_one_recorded_approval_for_only_the_displayed_slot():
    with running() as (server, client, model):
        client.get("/api/state").raise_for_status()
        session = next(iter(server.sessions.values()))
        agent = session.agent
        agent.manager = ready(1, ("lunch", "dinner"), tools=agent.manager.tools)
        agent.manager.recorder = session.recorder
        agent.manager.add_turn("הצג לי ארוחות")
        propose(agent.manager, {"d1-lunch": "מרק", "d1-dinner": "סלט"})
        session.view = planner_view(agent)
        plan = client.get("/api/state").json()["plan"]
        approval = plan["meals"][0]["approval_message"]
        assert "מרק" in approval and "סלט" not in approval
        post(client, approval, expected_pending=plan["pending"]).raise_for_status()
        state = settled(client)
        assert state["messages"][-2]["text"] == approval
        assert [meal["approved"] for meal in state["plan"]["meals"]] == [True, False]
        assert state["plan"]["pending"]["meals"] == {"d1-dinner": 1}
        assert post(client, approval, "old", expected_pending=plan["pending"]).status_code == 409
        remaining = state["plan"]
        post(client, remaining["approval_message"], "next", expected_pending=remaining["pending"])
        assert settled(client)["plan"]["complete"]
        assert model.calls == 0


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
    with running() as (server, client, _):
        client.get("/api/state").raise_for_status()
        session = next(iter(server.sessions.values()))
        session.agent.manager = ready(1, tools=session.agent.manager.tools)
        propose(session.agent.manager)
        exported = client.get("/api/export")
        assert exported.status_code == 200
        assert "Soup" in exported.text and "Shopping list" in exported.text
        assert "Plan these days" not in exported.text


def test_every_fresh_session_is_recorded_and_reset_preserves_its_log():
    with running() as (server, client, model):
        first = client.get("/api/state").json()["recording"]
        assert (
            first["enabled"] and first["purpose"] == "session" and first["participant_id"] is None
        )
        post(client, "My original conversation").raise_for_status()
        settled(client)
        post(client, "My original conversation").raise_for_status()
        assert model.calls == 1
        path = server.log_directory / first["file"]
        download = client.get("/api/recording").raise_for_status()
        assert download.content == path.read_bytes()
        records = [json.loads(line) for line in download.text.splitlines()]
        assert (
            len([e for e in records if e["event"] == "message" and e["data"]["role"] == "user"])
            == 1
        )
        with httpx.Client(base_url=str(client.base_url), timeout=3) as other:
            assert b"My original conversation" not in other.get("/api/recording").content
        reset = client.post("/api/reset", headers=HEADERS, json={}).raise_for_status().json()
        assert reset["recording"]["file"] != first["file"] and len(reset["messages"]) == 1
        assert (
            json.loads(path.read_text(encoding="utf-8").splitlines()[-1])["data"]["reason"]
            == "reset"
        )


def test_recipe_and_shopping_views_are_recorded_for_current_menu_only():
    with running() as (server, client, _):
        client.get("/api/state").raise_for_status()
        session = next(iter(server.sessions.values()))
        session.agent.manager = ready(1, tools=session.agent.manager.tools)
        propose(session.agent.manager)
        session.view = planner_view(session.agent)
        revision = session.view["revision"]
        stale = {"view": "shopping", "revision": revision - 1}
        assert client.post("/api/view", headers=HEADERS, json=stale).status_code == 409
        client.post(
            "/api/view", headers=HEADERS, json={"view": "shopping", "revision": revision}
        ).raise_for_status()
        rows = [json.loads(line) for line in client.get("/api/recording").text.splitlines()]
        assert [e["data"]["revision"] for e in rows if e["event"] == "view_opened"] == [revision]


def test_busy_reset_stops_the_recording_without_late_events():
    gate = threading.Event()
    with running(Model(block=gate)) as (server, client, _):
        old = client.get("/api/state").json()["recording"]["file"]
        post(client, "Previous conversation").raise_for_status()
        client.post("/api/reset", headers=HEADERS, json={}).raise_for_status()
        gate.set()
        assert settled(client)["recording"]["file"] != old
        rows = [
            json.loads(line)
            for line in (server.log_directory / old).read_text(encoding="utf-8").splitlines()
        ]
        assert rows[-1]["event"] == "session_ended"
        assert not any(
            e["event"] == "message"
            and e["data"]["role"] == "assistant"
            and e["data"]["turn_id"] > 0
            for e in rows
        )


def test_unwritable_recording_folder_prevents_new_session_without_losing_current_one(tmp_path):
    occupied = tmp_path / "file"
    occupied.write_text("not a directory", encoding="utf-8")
    with running() as (server, client, _):
        current = client.get("/api/state").json()["recording"]
        server.log_directory = occupied
        assert client.post("/api/reset", headers=HEADERS, json={}).status_code == 507
        assert client.get("/api/state").json()["recording"] == current
        with httpx.Client(base_url=str(client.base_url), timeout=3) as other:
            assert other.get("/api/state").status_code == 507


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


def test_plain_chat_records_text_and_timing_automatically_without_claiming_task_success():
    with running(plain_provider=TextModel()) as (server, client, _):
        start = (
            client.post("/api/reset", headers=HEADERS, json={"mode": "plain"})
            .raise_for_status()
            .json()
        )
        assert start["recording"]["condition"] == "B" and not start["messages"]
        post(client, "Plan four meals for two adults.").raise_for_status()
        settled(client)
        path = server.log_directory / start["recording"]["file"]
        assert client.get("/api/recording").content == path.read_bytes()
        client.post("/api/reset", headers=HEADERS, json={"mode": "planner"}).raise_for_status()
        data = summarize(path)
        assert data["recording_complete"] and data["condition"] == "B" and data["order"] is None
        assert data["explicit_acceptance"] is False and data["success_within_15_minutes"] is False
        assert data["user_turns_to_accept_or_end"] == 1 and data["model_calls"] == 1
        assert (
            data["logical_tool_calls"] == data["menu_snapshots"] == data["accepted_decisions"] == 0
        )


def test_stale_browser_tab_cannot_send_plain_text_into_a_new_planner_session():
    with running(plain_provider=TextModel()) as (server, client, planner):
        plain = (
            client.post("/api/reset", headers=HEADERS, json={"mode": "plain"})
            .raise_for_status()
            .json()
        )
        stale = {"X-Planner-Session": plain["recording"]["session_id"]}
        planner_session = (
            client.post("/api/reset", headers=HEADERS, json={"mode": "planner"})
            .raise_for_status()
            .json()
        )
        payload = {"message": "Plain chat private text", "request_id": "stale-tab"}
        response = client.post("/api/message", headers={**HEADERS, **stale}, json=payload)
        assert response.status_code == 409 and planner.calls == 0
        assert client.get("/api/recording", headers=stale).status_code == 409

        client.cookies.clear()
        count = len(list(server.log_directory.glob("*.jsonl")))
        response = client.post("/api/message", headers={**HEADERS, **stale}, json=payload)
        assert response.status_code == 409 and planner.calls == 0
        assert len(list(server.log_directory.glob("*.jsonl"))) == count
        assert planner_session["mode"] == "planner"
