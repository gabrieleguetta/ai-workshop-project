"""Run the same fictional pilot scenarios on the baseline and candidate."""

import json

import pytest
from conftest import decision, evidence, propose, ready, recipe
from test_agent_integration import ScriptedModel, action, contextual_decision
from test_web_app import HEADERS, TextModel, post, running, settled

from agent import Agent
from checks import target_check
from models import RecipeResult, Target
from providers import Response
from scripts.summarize_recording import summarize
from session_logging import SessionLog


@pytest.mark.parametrize("hebrew", [False, True], ids=["english", "hebrew"])
def test_first_draft_in_two_turns_with_only_essential_answers(supplied, hebrew):
    start = (
        "תכנן שתי ארוחות ערב לשני אנשים, בלי אלרגיות, מגבלות או מאכלים שנמנעים מהם."
        if hebrew
        else "Two dinners for two people. No allergies, restrictions or dislikes."
    )
    slots = [
        {
            "id": f"d{day}-dinner",
            "day": f"יום {day}" if hebrew else f"Day {day}",
            "label": "ארוחת ערב" if hebrew else "Dinner",
            "diners": 2,
        }
        for day in (1, 2)
    ]
    model = ScriptedModel(
        [
            action("framework", turn_id=1, quote=start, slots=slots),
            action(
                "requirements",
                turn_id=1,
                quote=start,
                answers={
                    "allergies": [],
                    "dietary": [],
                    "dislikes": [],
                },
            ),
            Response(action="respond", arguments_json="{}", message="What else should I collect?"),
            contextual_decision(),
            action("propose", dishes=[{"slot_id": "d1-dinner", "name": "Soup"}]),
        ]
    )
    agent = Agent(model, supplied)
    summary = agent.reply(start)
    pending = agent.manager.state.pending
    assert pending and pending.kind == "summary", "optional questions delayed summary"
    assert ("סיכום התכנון" if hebrew else "Planning summary") in summary
    assert not agent.manager.state.meals and not supplied.calls
    draft = agent.reply("כן, הסיכום נכון" if hebrew else "Yes, approve the summary")
    state = agent.manager.state
    assert len(state.turns) == 2 and set(state.meals) == {"d1-dinner"}
    assert "Soup" in draft and ("טיוטה" if hebrew else "draft") in draft
    assert state.pending.kind == "menu" and not state.meals["d1-dinner"].approved


def test_first_day_still_requires_allergy_answer(supplied):
    text = "One dinner for two. No dietary restrictions or dislikes."
    agent = Agent(
        ScriptedModel(
            [
                action(
                    "framework",
                    turn_id=1,
                    quote=text,
                    slots=[
                        {"id": "d1-dinner", "day": "Day 1", "label": "Dinner", "diners": 2},
                    ],
                ),
                action(
                    "requirements", turn_id=1, quote=text, answers={"dietary": [], "dislikes": []}
                ),
                Response(action="respond", arguments_json="{}", message="Any allergies?"),
            ]
        ),
        supplied,
    )
    assert agent.reply(text) == "Any allergies?"
    assert not supplied.calls and not agent.manager.state.meals


def test_recipe_selection_respects_variety_across_days(supplied):
    manager = ready(2, ("lunch", "dinner"), supplied)
    manager.state.requirements.repeat_dishes = False
    supplied.search_recipes = lambda query: RecipeResult(
        status="ok", recipes=[recipe("Repeated soup"), recipe(query.dish)]
    )
    propose(manager, {"d1-dinner": "Lentils", "d1-lunch": "Salad"})
    decision(manager)
    manager.apply("mode", {**evidence(manager, "Together"), "mode": "together"})
    propose(manager, {"d2-dinner": "Rice bowl", "d2-lunch": "Bean stew"})
    names = [meal.name for meal in manager.state.meals.values()]
    assert len(set(names)) == 4, f"distinct dishes: {len(set(names))}/4 ({names})"


def test_rejected_ingredient_is_filtered_before_calculation(supplied):
    manager = ready(1, tools=supplied)
    manager.apply(
        "preference",
        {
            **evidence(manager, "No egg in this dinner"),
            "id": "no-egg",
            "kind": "exclude",
            "text": "No egg",
            "terms": ["egg"],
            "scope": {"kind": "meal", "id": "d1-dinner"},
        },
    )
    manager.apply("summary", {})
    decision(manager)
    supplied.search_recipes = lambda query: RecipeResult(
        status="ok",
        recipes=[recipe("Toast", ingredient_id="egg"), recipe("Bean toast", ingredient_id="bean")],
    )
    propose(manager, {"d1-dinner": "Toast"})
    assert manager.state.meals["d1-dinner"].name == "Bean toast"
    assert supplied.calls[0][1].recipe.ingredients[0].name == "bean"


def test_named_correction_preserves_other_meal_and_logs_result(supplied, tmp_path):
    manager = ready(1, ("lunch", "dinner"), supplied)
    propose(manager)
    decision(manager)
    original = manager.state.meals["d1-lunch"].model_copy(deep=True)
    supplied.search_recipes = lambda query: RecipeResult(
        status="ok", recipes=[recipe("Closest soup")]
    )
    log = SessionLog(tmp_path, "P00", "L01", "cli", "fixture")
    manager.recorder = log
    try:
        turn = evidence(manager, "Replace dinner with Salad")
        manager.apply("edit", {**turn, "choices": {"d1-dinner": "Salad"}})
        reply, _ = propose(manager, {"d1-dinner": "Salad"})
        assert manager.state.pending.kind == "recipe_options"
        assert manager.state.meals["d1-dinner"].name == "Salad"
        assert "1. Closest soup" in reply
        selection = evidence(manager, "Choose option 1 for dinner")
        pending = manager.state.pending
        reply, _ = manager.apply(
            "decision",
            {
                **selection,
                "target": pending.id,
                "revision": pending.revision,
                "decision": "choose",
                "option_choices": {"d1-dinner": 1},
            },
        )
    finally:
        log.close()
    assert "Closest soup" in reply
    assert manager.state.meals["d1-dinner"].recipe.name == "Closest soup"
    assert manager.state.meals["d1-lunch"] == original
    events = [json.loads(line) for line in log.path.read_text(encoding="utf-8").splitlines()]
    outcomes = [event["data"] for event in events if event["event"] == "correction_outcome"]
    assert [event["status"] for event in outcomes] == ["options", "draft"]
    assert outcomes[0]["turn_id"] == turn["turn_id"] and outcomes[0]["after"] == "Salad"


def test_about_target_does_not_pass_an_out_of_range_value():
    goal = Target(kind="calories", unit="kcal", interpretation="approximate", low=500)
    assert target_check(goal, 551, True).outcome == "fails"
    assert target_check(goal, 550, True).outcome == "passes"
    assert target_check(goal, None, False).outcome == "cannot_verify"


@pytest.mark.parametrize("mode", ["planner", "plain"])
def test_explicit_acceptance_logs_one_current_menu_and_ends_chat(mode, supplied):
    def factory():
        agent = Agent(ScriptedModel([]), supplied)
        agent.manager = ready(2, ("lunch", "dinner"), supplied)
        propose(agent.manager)
        decision(agent.manager)
        agent.manager.apply("mode", {**evidence(agent.manager, "Together"), "mode": "together"})
        propose(agent.manager)
        decision(agent.manager)
        # The web session starts after this deterministic setup.
        agent.manager.state.turns.clear()
        return agent

    with running(factory=factory if mode == "planner" else None, plain_provider=TextModel()) as (
        server,
        client,
        _,
    ):
        start = (
            client.post("/api/reset", headers=HEADERS, json={"mode": mode})
            .raise_for_status()
            .json()
        )
        assert not start.get("can_accept")
        if mode == "planner":
            session = next(
                s
                for s in server.sessions.values()
                if s.recorder.path.name == start["recording"]["file"]
            )
            session.task_started = session.started
            revision = start["plan"]["revision"]
        else:
            post(client, "Propose four meals for two people.").raise_for_status()
            revision = settled(client)["metrics"]["messages_sent"]
        submit = {"revision": revision, "confirmed_four_meals": True}
        assert (
            client.post("/api/accept", headers=HEADERS, json={**submit, "revision": -1}).status_code
            == 409
        )
        for _ in range(2):
            reply = (
                client.post("/api/accept", headers=HEADERS, json=submit).raise_for_status().json()
            )
            assert reply["accepted"] and reply["recording"]["ended"]
        assert post(client, request_id="message-after-accept").status_code == 409
        log_path = server.log_directory / start["recording"]["file"]
        assert summarize(log_path)["success_within_15_minutes"]
        assert log_path.read_text(encoding="utf-8").count('"event": "task_accepted"') == 1
