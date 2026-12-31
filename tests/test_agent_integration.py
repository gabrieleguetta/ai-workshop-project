import json

import pytest
from conftest import decision, evidence, propose, ready, recipe

from agent import Agent
from models import RecipeResult
from providers import Response
from rendering import shopping_list
from tools import DisconnectedTools


class ScriptedModel:
    name = "test boundary model"

    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def complete(self, messages):
        self.calls.append(messages)
        response = next(self.responses)
        return response(messages) if callable(response) else response


def action(name, **arguments):
    return Response(message="", action=name, arguments_json=json.dumps(arguments))


def contextual_decision(choice="approve", **extra):
    def respond(messages):
        context = json.loads(messages[-1]["content"].split("\n", 1)[1])
        state = context["state"]
        pending, turn = state["pending"], state["turns"][-1]
        return action(
            "decision",
            turn_id=turn["id"],
            quote=turn["text"],
            target=pending["id"],
            revision=pending["revision"],
            decision=choice,
            **extra,
        )

    return respond


def test_actual_loop_handles_first_day_then_contextual_approval_and_final_outputs(supplied):
    model = ScriptedModel(
        [
            action("propose", dishes=[{"slot_id": "d1-dinner", "name": "Soup"}]),
            contextual_decision(),
        ]
    )
    agent = Agent(model, supplied)
    agent.manager = ready(1, tools=supplied)
    first = agent.reply("Suggest dinner")
    assert "Soup" in first and "draft" in first
    final = agent.reply("Yes, looks good")
    assert agent.manager.complete()
    assert "Shopping list" in final and "carrot: 100 g" in final
    assert "fixture:recipe" in final
    assert [name for name, _ in supplied.calls] == ["recipe", "nutrition", "prices"]


def test_combined_intake_and_approved_draft_use_two_model_calls(supplied):
    start = "Monday dinner for two. No allergies, restrictions or dislikes."
    model = ScriptedModel(
        [
            action(
                "framework",
                turn_id=1,
                quote=start,
                show_summary=True,
                slots=[dict(id="dinner", day="Monday", label="Dinner", diners=2)],
                answers={"allergies": [], "dietary": [], "dislikes": []},
            ),
            contextual_decision(dishes=[{"slot_id": "dinner", "name": "Soup"}]),
        ]
    )
    agent = Agent(model, supplied)
    assert "Planning summary" in agent.reply(start)
    assert not supplied.calls and not agent.manager.state.meals
    assert "Soup" in agent.reply("Yes, show me the plan")
    assert len(model.calls) == 2 and not agent.manager.state.meals["dinner"].approved


def test_combined_intake_and_decision_roll_back_invalid_requests():
    manager = ready(2)
    manager.state.summary_approved = None
    manager.apply("summary", {})
    turn = evidence(manager, "Yes")
    pending = manager.state.pending
    before = manager.state.model_dump()
    with pytest.raises(ValueError):
        manager.apply(
            "decision",
            {
                **turn,
                "target": pending.id,
                "revision": pending.revision,
                "decision": "approve",
                "dishes": [{"slot_id": "d2-dinner", "name": "Soup"}],
            },
        )
    assert manager.state.model_dump() == before
    agent = Agent(ScriptedModel([]), DisconnectedTools())
    turn = evidence(agent.manager, "Dinner for two")
    with pytest.raises(ValueError):
        agent.manager.apply(
            "framework",
            {
                **turn,
                "show_summary": True,
                "answers": {},
                "slots": [dict(id="a", day="Monday", label="Dinner", diners=2)],
            },
        )
    assert not agent.manager.state.slots and not agent.manager.state.pending


@pytest.mark.parametrize("click", [True, False])
def test_hebrew_meal_change_confirmation_reuses_proposal_without_retyping(supplied, click):
    question = "איזה בשר כדאי בפיתה?"
    model = ScriptedModel(
        [
            action(
                "suggest_edit",
                turn_id=4,
                quote=question,
                suggestion={"slot_id": "d1-dinner", "name": "פיתה עם חזה עוף", "sides": ["טחינה"]},
            )
        ]
    )
    agent = Agent(model, supplied)
    agent.manager = ready(1, tools=supplied)
    propose(agent.manager)
    decision(agent.manager)
    suggestion = agent.reply(question)
    meal = agent.manager.state.meals["d1-dinner"]
    assert meal.name == "Soup" and meal.approved
    assert "פיתה עם חזה עוף" in suggestion and "טחינה" in suggestion
    message = agent.manager.approval_message() if click else "כן"
    agent.reply(message)
    meal = agent.manager.state.meals["d1-dinner"]
    assert meal.name == "פיתה עם חזה עוף" and meal.sides[0].name == "טחינה"
    assert meal.approved and agent.manager.state.pending is None
    assert agent.manager.state.approvals[-1].quote == message
    assert len(model.calls) == 1


def test_typed_refinement_replaces_suggestion_without_approving_old_version(supplied):
    model = ScriptedModel(
        [
            action(
                "suggest_edit",
                turn_id=3,
                quote="Change dinner",
                suggestion={"slot_id": "d1-dinner", "name": "Pita", "sides": ["Tahini"]},
            ),
            action(
                "suggest_edit",
                turn_id=4,
                quote="Yes, but no tahini",
                suggestion={"slot_id": "d1-dinner", "name": "Pita"},
            ),
        ]
    )
    agent = Agent(model, supplied)
    agent.manager = ready(1, tools=supplied)
    propose(agent.manager)
    agent.reply("Change dinner")
    old = agent.manager.state.pending
    agent.reply("Yes, but no tahini")
    assert agent.manager.state.pending.id != old.id
    assert "Tahini" not in agent.manager.approval_message()
    assert agent.manager.state.meals["d1-dinner"].name == "Soup"
    assert not agent.manager.state.meals["d1-dinner"].approved
    agent.reply(agent.manager.approval_message())
    assert agent.manager.complete()
    assert agent.manager.state.pending is None
    assert not agent.manager.state.meals["d1-dinner"].sides


def test_keep_lunch_change_dinner_and_exclude_eggs_in_one_turn(supplied):
    text = "Lunch looks good. Replace dinner with lentil soup. No eggs in dinner."
    agent = Agent(
        ScriptedModel(
            [
                action(
                    "edit",
                    turn_id=3,
                    quote=text,
                    choices={"d1-dinner": "lentil soup"},
                    exclusions={"d1-dinner": ["egg"]},
                    apply_now=True,
                )
            ]
        ),
        supplied,
    )
    agent.manager = ready(1, ("lunch", "dinner"), supplied)
    propose(agent.manager, {"d1-lunch": "Salad", "d1-dinner": "Omelette"})
    lunch = agent.manager.state.meals["d1-lunch"].model_copy(deep=True)
    assert "lentil soup" in agent.reply(text)
    state = agent.manager.state
    assert state.meals["d1-lunch"] == lunch
    assert set(state.pending.meals) == {"d1-lunch", "d1-dinner"}
    assert state.preferences[-1].scope.id == "d1-dinner"
    assert state.preferences[-1].terms == ["egg"]
    assert state.meals["d1-dinner"].recipe.name == "lentil soup"
    assert len(agent.provider.calls) == 1
    decision(agent.manager)
    assert agent.manager.complete()


def test_missing_named_recipe_offers_five_safe_choices_and_waits_for_selection(supplied):
    supplied.status = "not_found"
    manager = ready(1, ("lunch", "dinner"), supplied)
    propose(manager, {"d1-lunch": "Salad", "d1-dinner": "Omelette"})
    decision(manager)
    supplied.search_recipes = lambda query: RecipeResult(
        status="ok",
        recipes=[
            recipe("Egg Drop Soup", ingredient_id="egg"),
            recipe("Lentil Tomato Soup", ingredient_id="tomato"),
            recipe("Chickpea Stew", ingredient_id="chickpea"),
            recipe("Carrot Soup", ingredient_id="carrot"),
            recipe("Bean Stew", ingredient_id="bean"),
            recipe("Vegetable Soup", ingredient_id="cabbage"),
            recipe("Tomato Soup", ingredient_id="tomato"),
            recipe("Lentil Tomato Soup", ingredient_id="tomato"),
        ],
    )
    choose_second = contextual_decision("choose", option_choices={"d1-dinner": 2})
    model = ScriptedModel(
        [
            action(
                "edit",
                turn_id=4,
                quote="Replace dinner with lentil soup, no eggs.",
                choices={"d1-dinner": "lentil soup"},
                exclusions={"d1-dinner": ["egg"]},
                apply_now=True,
            ),
            choose_second,
        ]
    )
    agent = Agent(model, supplied)
    agent.manager = manager

    proposal = agent.reply("Replace dinner with lentil soup, no eggs.")
    state = manager.state
    assert "couldn't find a matching recipe" in proposal
    assert "1. Lentil Tomato Soup" in proposal
    assert "5. Vegetable Soup" in proposal
    assert "Egg Drop Soup" not in proposal
    assert state.pending.kind == "recipe_options"
    assert state.meals["d1-dinner"].name == "lentil soup"
    assert state.meals["d1-dinner"].recipe is None
    assert not state.meals["d1-dinner"].approved
    assert state.meals["d1-lunch"].approved

    selected = agent.reply("I'll take option 2.")
    assert "Chickpea Stew" in selected
    assert state.meals["d1-dinner"].name == "Chickpea Stew"
    assert state.meals["d1-dinner"].recipe.ingredients_complete
    assert state.pending.kind == "menu"


def test_initial_user_named_dish_offers_catalog_alternatives(supplied):
    supplied.search_recipes = lambda query: RecipeResult(
        status="ok",
        recipes=[recipe("Lentil Tomato Soup", ingredient_id="tomato")],
    )
    manager = ready(1, tools=supplied)
    proposal, _ = manager.apply(
        "propose",
        {"dishes": [{"slot_id": "d1-dinner", "name": "lentil soup", "user_named": True}]},
    )
    meal = manager.state.meals["d1-dinner"]
    assert "couldn't find a matching recipe" in proposal
    assert meal.name == "lentil soup" and meal.recipe is None
    assert [option.name for option in meal.recipe_options] == ["Lentil Tomato Soup"]
    assert manager.state.pending.kind == "recipe_options"

    selected, _ = decision(
        manager, "choose", text="Use option 1, Lentil Tomato Soup", option_choices={"d1-dinner": 1}
    )
    assert "Lentil Tomato Soup" in selected
    assert manager.state.meals["d1-dinner"].recipe.name == "Lentil Tomato Soup"


def test_missing_side_offers_real_alternative_and_can_be_left_empty(supplied):
    def recipes(query):
        if query.dish == "Shakshuka":
            return RecipeResult(status="ok", recipes=[recipe("Shakshuka", ingredient_id="tomato")])
        if query.dish in ("whole wheat bread", "Pita Bread"):
            return RecipeResult(status="ok", recipes=[recipe("Pita Bread", ingredient_id="flour")])
        return RecipeResult(status="not_found")

    supplied.search_recipes = recipes
    manager = ready(1, tools=supplied)
    proposal, _ = manager.apply(
        "propose",
        {
            "dishes": [
                {
                    "slot_id": "d1-dinner",
                    "name": "Shakshuka",
                    "user_named": True,
                    "sides": ["whole wheat bread"],
                }
            ]
        },
    )
    meal = manager.state.meals["d1-dinner"]
    assert "Alternatives for side whole wheat bread" in proposal
    assert meal.name == "Shakshuka" and meal.recipe.name == "Shakshuka"
    assert meal.sides[0].recipe is None
    assert [option.name for option in meal.sides[0].recipe_options] == ["Pita Bread"]

    selected, _ = decision(
        manager,
        "choose",
        text="Use Pita Bread as the side",
        option_choices={"d1-dinner::side-1": 1},
    )
    meal = manager.state.meals["d1-dinner"]
    assert "Pita Bread" in selected
    assert meal.sides[0].recipe.name == "Pita Bread"
    assert [ingredient.name for ingredient in meal.recipe.ingredients] == ["tomato", "flour"]
    assert {item[0] for item in shopping_list(manager.state).items} == {"tomato", "flour"}

    empty_manager = ready(1, tools=supplied)
    empty_manager.apply(
        "propose",
        {
            "dishes": [
                {
                    "slot_id": "d1-dinner",
                    "name": "Shakshuka",
                    "user_named": True,
                    "sides": ["whole wheat bread"],
                }
            ]
        },
    )
    rejected, _ = decision(
        empty_manager, "reject", text="No bread alternative; leave the side empty"
    )
    assert "left empty" in rejected
    assert empty_manager.state.meals["d1-dinner"].recipe.name == "Shakshuka"
    assert empty_manager.state.meals["d1-dinner"].sides[0].recipe is None
    assert not empty_manager.state.meals["d1-dinner"].sides[0].recipe_options
    assert {item[0] for item in shopping_list(empty_manager.state).items} == {"tomato"}


def test_rejecting_recipe_alternatives_keeps_requested_dish(supplied):
    supplied.status = "not_found"
    manager = ready(1, ("dinner",), supplied)
    manager.apply("propose", {"dishes": [{"slot_id": "d1-dinner", "name": "Soup"}]})
    manager.apply(
        "decision",
        {
            **evidence(manager, "I want lentil soup instead"),
            "target": manager.state.pending.id,
            "revision": manager.state.pending.revision,
            "decision": "reject",
        },
    )
    supplied.search_recipes = lambda query: RecipeResult(
        status="ok", recipes=[recipe("Lentil Tomato Soup", ingredient_id="tomato")]
    )
    manager.apply(
        "edit",
        {
            **evidence(manager, "Replace dinner with lentil soup"),
            "choices": {"d1-dinner": "lentil soup"},
            "apply_now": True,
        },
    )
    assert manager.state.pending.kind == "recipe_options"
    result, _ = manager.apply(
        "decision",
        {
            **evidence(manager, "None of those. Keep my requested soup."),
            "target": manager.state.pending.id,
            "revision": manager.state.pending.revision,
            "decision": "reject",
        },
    )
    assert "No alternative was selected" in result
    assert manager.state.meals["d1-dinner"].name == "lentil soup"
    assert not manager.state.meals["d1-dinner"].recipe_options
    assert manager.state.pending.kind == "menu"


def test_recipe_options_can_be_chosen_one_meal_at_a_time(supplied):
    supplied.status = "not_found"
    manager = ready(1, ("lunch", "dinner"), supplied)
    propose(manager, {"d1-lunch": "Salad", "d1-dinner": "Omelette"})
    decision(manager)
    supplied.search_recipes = lambda query: RecipeResult(
        status="ok",
        recipes=[
            recipe("Lentil Tomato Soup", ingredient_id="tomato"),
            recipe("Chickpea Stew", ingredient_id="chickpea"),
        ],
    )
    update = evidence(
        manager,
        "Replace lunch with lentil soup and dinner with tomato soup.",
    )
    manager.apply(
        "edit",
        {
            **update,
            "choices": {"d1-lunch": "lentil soup", "d1-dinner": "tomato soup"},
            "apply_now": True,
        },
    )
    first_options = manager.state.pending
    assert first_options.kind == "recipe_options"
    assert set(first_options.meals) == {"d1-lunch", "d1-dinner"}

    first_choice = evidence(manager, "Choose option 2 for lunch")
    result, _ = manager.apply(
        "decision",
        {
            **first_choice,
            "target": first_options.id,
            "revision": first_options.revision,
            "decision": "choose",
            "option_choices": {"d1-lunch": 2},
        },
    )
    second_options = manager.state.pending
    assert "Chickpea Stew" in result
    assert second_options.kind == "recipe_options"
    assert set(second_options.meals) == {"d1-dinner"}

    second_choice = evidence(manager, "Choose option 1 for dinner")
    result, _ = manager.apply(
        "decision",
        {
            **second_choice,
            "target": second_options.id,
            "revision": second_options.revision,
            "decision": "choose",
            "option_choices": {"d1-dinner": 1},
        },
    )
    assert "Lentil Tomato Soup" in result
    assert manager.state.meals["d1-lunch"].name == "Chickpea Stew"
    assert manager.state.meals["d1-dinner"].name == "Lentil Tomato Soup"
    assert manager.state.pending.kind == "menu"


def test_menu_approval_includes_pacing_in_hebrew():
    agent = Agent(
        ScriptedModel(
            [
                contextual_decision(mode="together"),
                action(
                    "propose", dishes=[{"slot_id": f"d{i}-dinner", "name": "Soup"} for i in (2, 3)]
                ),
            ]
        ),
        DisconnectedTools(),
    )
    agent.manager = ready(3)
    propose(agent.manager)
    agent.reply("אני מאשר את יום שני. תציג את שאר הימים יחד")
    assert agent.manager.state.mode == "together"
    assert set(agent.manager.state.pending.meals) == {"d2-dinner", "d3-dinner"}
    assert agent.manager.state.meals["d1-dinner"].approved


def test_multi_day_first_proposal_cannot_expand_to_whole_week():
    manager = ready(3, ("lunch", "dinner"))
    before = manager.state.model_dump()
    with pytest.raises(ValueError):
        manager.apply(
            "propose", {"dishes": [{"slot_id": s.id, "name": "Soup"} for s in manager.state.slots]}
        )
    assert manager.state.model_dump() == before
    propose(manager)
    assert set(manager.state.meals) == {"d1-lunch", "d1-dinner"}


@pytest.mark.parametrize("labels", [("dinner",), ("breakfast", "lunch", "dinner")])
def test_single_meal_and_single_day_do_not_ask_continuation(labels):
    manager = ready(1, labels)
    propose(manager)
    final, stop = decision(manager)
    assert stop and manager.complete()
    assert manager.state.mode is None and "remaining days" not in final


@pytest.mark.parametrize(
    "mode,expected", [("day_by_day", {"d2-dinner"}), ("together", {"d2-dinner", "d3-dinner"})]
)
def test_continuation_mode_controls_scope_and_can_change(mode, expected):
    manager = ready(3)
    propose(manager)
    result, stop = decision(manager)
    assert stop and "one day at a time" in result
    manager.apply("mode", {**evidence(manager, mode), "mode": mode})
    assert manager.proposal_scope() == expected
    manager.apply("mode", {**evidence(manager, "Show the rest together"), "mode": "together"})
    propose(manager)
    assert not manager.state.meals["d2-dinner"].approved
    assert not manager.state.meals["d3-dinner"].approved
    assert manager.state.meals["d1-dinner"].approved


def test_preselected_mode_does_not_ask_again():
    manager = ready(2)
    manager.apply(
        "mode",
        {**evidence(manager, "After the first day show the rest together"), "mode": "together"},
    )
    propose(manager)
    result, stop = decision(manager)
    assert not stop and "one day at a time" not in result


@pytest.mark.parametrize("failure", [False, True])
def test_disconnected_or_failed_tools_preserve_choices_and_return_control(supplied, failure):
    supplied.failure = failure
    tools = supplied if failure else DisconnectedTools()
    model = ScriptedModel(
        [
            action("propose", dishes=[{"slot_id": "d1-dinner", "name": "Soup"}]),
            contextual_decision(),
        ]
    )
    agent = Agent(model, tools)
    agent.manager = ready(1, tools=tools)
    proposal = agent.reply("What about soup?")
    assert "pending integration" in proposal
    final = agent.reply("Yes, choose that")
    assert agent.manager.state.meals["d1-dinner"].approved
    assert "PARTIAL" in final and "Technical verification pending" in final
    assert len(model.calls) == 2
    assert len(supplied.calls) == (1 if failure else 0)


@pytest.mark.parametrize(
    "response",
    [
        action("unknown"),
        Response(message="", action="framework", arguments_json="not-json"),
        action("framework", slots="invalid"),
        action("respond", approved=True),
    ],
)
def test_unknown_and_malformed_actions_leave_state_intact_and_loop_is_bounded(response):
    model = ScriptedModel([response] * 3)
    agent = Agent(model, DisconnectedTools(), max_actions=3)
    result = agent.reply("Plan a meal")
    assert "clarify" in result
    assert len(model.calls) == 3 and not agent.manager.state.meals
    assert not agent.manager.state.slots and not agent.manager.state.approvals


def test_freeform_prose_never_changes_authoritative_state():
    model = ScriptedModel(
        [Response(message="You approved an entire week", action="respond", arguments_json="{}")]
    )
    agent = Agent(model, DisconnectedTools())
    agent.reply("Hello")
    assert not agent.manager.state.meals and not agent.manager.state.approvals


def test_loop_supports_complete_scoped_earlier_meal_delegation():
    model = ScriptedModel(
        [
            action(
                "preference",
                turn_id=4,
                quote="No soup at dinner",
                id="soup",
                kind="dislike",
                text="No soup at dinner",
                terms=["soup"],
                scope={"kind": "meal", "id": "d1-dinner"},
            ),
            contextual_decision("revisit"),
            contextual_decision("delegate"),
            action("propose", dishes=[{"slot_id": "d1-dinner", "name": "Salad"}]),
        ]
    )
    agent = Agent(model, DisconnectedTools())
    agent.manager = ready(1, ("lunch", "dinner"))
    propose(agent.manager)
    decision(agent.manager)
    # ready: initial request + summary approval; menu approval is user turn 3.
    original_version = agent.manager.state.meals["d1-lunch"].version
    revisit = agent.reply("No soup at dinner")
    assert "Should we revisit" in revisit
    selection = agent.reply("Yes, revisit dinner")
    assert "may I choose" in selection
    result = agent.reply("Choose the replacement for dinner")
    assert "Soup → Salad" in result
    assert agent.manager.state.meals["d1-dinner"].approved
    assert agent.manager.state.meals["d1-lunch"].version == original_version


def test_summary_is_shown_by_code_when_model_only_claims_it():
    model = ScriptedModel(
        [
            Response(
                message="Please approve the summary on screen.",
                action="respond",
                arguments_json="{}",
            )
        ]
    )
    agent = Agent(model, DisconnectedTools())
    agent.manager = ready(1)
    agent.manager.state.summary_approved = None  # answers complete, summary not yet shown
    agent.manager.update_stage()
    text = agent.reply("Done, those are all my answers")
    assert "Planning summary" in text and agent.manager.state.pending.kind == "summary"


def test_stated_budget_ambiguity_can_be_clarified_before_summary():
    agent = Agent(
        ScriptedModel(
            [Response(action="clarify", arguments_json="{}", message="Is that in shekels?")]
        ),
        DisconnectedTools(),
    )
    agent.manager = ready(1)
    agent.manager.state.summary_approved = None
    agent.manager.update_stage()
    assert agent.reply("Our budget is 50") == "Is that in shekels?"
    assert agent.manager.state.pending is None
