"""Reproduce the Hebrew participant edits with the production catalog and no network."""

import json
import re

import pytest
from conftest import decision, evidence, propose, ready

import food_tools
from agent import Agent
from hebrew import lookup
from providers import Response
from rendering import shopping_list
from tools import build_tools
from web_app import planner_view


def planner(days=1):
    agent = Agent(None, build_tools())
    agent.manager = ready(days, ("lunch",), agent.manager.tools)
    agent.manager.add_turn("תכנון ארוחות")
    return agent


def figures(item):
    est = item["model_estimate"] or {}
    values = (
        item["calories"] or est.get("total_kcal"),
        item["cost"] or (est.get("price") or {}).get("amount"),
        item["active_minutes"] or est.get("active_minutes"),
        item["total_minutes"] or est.get("total_minutes"),
    )
    assert all(x is not None and x > 0 for x in values)
    return values


def edit(manager, key, name):
    manager.apply(
        "edit",
        {**evidence(manager, "אני רוצה לשנות ל" + name), "choices": {key: name}, "apply_now": True},
    )


def test_all_six_replacements_and_clarification_in_hebrew(monkeypatch):
    monkeypatch.setattr(
        food_tools, "_get", lambda *args, **kwargs: pytest.fail("unexpected network")
    )
    agent = planner()
    manager = agent.manager
    propose(manager, {"d1-lunch": "שקשוקה"})
    state = manager.state
    for name in [
        "קוסקוס ועוף",
        "מוקפץ בקר עם נודלס",
        "פיתה עם בשר כלשהו עם טחינה",
        "חזה עוף",
        "פיתה עם חזה עוף וטחינה",
        "קציצות הודו עם פירה",
    ]:
        edit(manager, "d1-lunch", name)
        view = planner_view(agent)
        meal = view["meals"][0]
        if "כלשהו" in name:
            assert not meal["recipe"] and not view["shopping"]["complete"]
            assert meal["recipe_options"][0]["name"] == "פיתה עם חזה עוף וטחינה"
            assert state.pending.kind == "recipe_options"
            continue
        assert meal["name"] == name
        assert meal["recipe"]["id"].startswith("local:")
        assert all(re.search("[א-ת]", step) for step in meal["recipe"]["instructions"])
        assert view["shopping"]["complete"] and view["shopping"]["items"]
        assert all(re.search("[א-ת]", item[0]) for item in view["shopping"]["items"])
        figures(meal)
    agent.reply(manager.approval_message())
    assert manager.complete()
    shopping = shopping_list(state)
    assert "תפוחי אדמה" in {i[0] for i in shopping.items}
    assert "טחינה" not in {i[0] for i in shopping.items}


def test_translate_changes_labels_only_and_preserves_approval_and_recipe(monkeypatch):
    agent = planner()
    manager = agent.manager
    manager.add_turn("Show my draft in English")
    propose(manager, {"d1-lunch": "Chicken breast pita with tahini"})
    before = planner_view(agent)
    meal = manager.state.meals["d1-lunch"].model_copy(deep=True)
    monkeypatch.setattr(
        manager.tools, "search_recipes", lambda *_: pytest.fail("unexpected lookup")
    )
    translated = agent.reply("תתרגם לעברית את שמות המאכלים")
    after = planner_view(agent)
    assert "פיתה עם חזה עוף וטחינה" in translated
    assert "מתכונים" in translated and "רשימת קניות" in translated
    assert after["meals"][0]["name"] == "פיתה עם חזה עוף וטחינה"
    assert figures(before["meals"][0]) == figures(after["meals"][0])
    assert before["pending"] == after["pending"] and before["revision"] == after["revision"]
    assert manager.state.meals["d1-lunch"] == meal
    assert "רשימת קניות" in agent.reply("תן לי רשימת קניות")
    agent.reply("Translate to English")
    assert planner_view(agent)["meals"] == before["meals"]


def test_five_hebrew_lunches_approval_edit_and_combined_list(monkeypatch):
    monkeypatch.setattr(food_tools, "_get", lambda *a, **k: pytest.fail("unexpected network"))
    agent = planner(5)
    manager = agent.manager
    names = ["קוסקוס ועוף", "מוקפץ בקר עם נודלס", "חזה עוף", "מרק עדשים", "קציצות הודו עם פירה"]
    propose(manager, {"d1-lunch": names[0]})
    decision(manager, text="כן, הצג את כל השאר ביחד", mode="together")
    propose(manager, {f"d{i}-lunch": name for i, name in enumerate(names, 1) if i != 1})
    view = planner_view(agent)
    assert len(view["meals"]) == 5
    old = view["meals"][0]
    edit(manager, "d3-lunch", "פיתה עם חזה עוף וטחינה")
    plan = planner_view(agent)
    assert plan["meals"][0] == old
    for meal in plan["meals"]:
        figures(meal)
    assert plan["shopping"]["complete"]
    assert all(v[1] > 0 for v in plan["shopping"]["items"])
    agent.reply(plan["approval_message"])
    assert manager.complete()
    result = agent.reply(
        "אפשר להציג את המתכונים המלאים לכל חמש הארוחות, עם מרכיבים והוראות הכנה, קלוריות ועלות בשקלים? הכן גם רשימת קניות בעברית"
    )
    assert all(m["recipe"]["instructions"][0] in result for m in plan["meals"])
    assert all(m["recipe"]["instructions"][-1] in result for m in plan["meals"])
    assert all(m["name"] in result for m in plan["meals"])
    assert "מטבח המתכנן" in result and "אומדן בינה מלאכותית" not in result
    assert "מתכונים" in agent.reply("הצג לי את המתכונים")
    assert manager.complete()
    assert "רשימת קניות — מלאה" in result
    assert "מידע תזונתי חסר" not in result and "מידע על עלות חסר" not in result
    assert all(re.search("[א-ת]", name) for name, *_ in shopping_list(manager.state).items)


def test_unnamed_hebrew_query_uses_english_search_but_preserves_option_consent(supplied):
    from conftest import recipe

    import hebrew
    from models import RecipeResult

    class Translator:
        def complete(self, messages, *, timeout):
            request = json.loads(messages[-1]["content"])
            return Response(
                message="ok",
                action="translate_food",
                arguments_json=json.dumps(
                    {
                        "translations": {
                            i: "Mushroom pilaf" if text == "פילאף פטריות" else "פילאף עם עשבי תיבול"
                            for i, text in request.items()
                        }
                    }
                ),
            )

    manager = ready(1, tools=supplied)
    manager.language_provider = Translator()
    manager.add_turn("פילאף פטריות")
    seen = []

    def search(query):
        seen.append(query.dish)
        return RecipeResult(status="ok", recipes=[recipe("Herbed pilaf")])

    supplied.search_recipes = search
    propose(manager, {"d1-dinner": "פילאף פטריות"})
    assert seen == ["Mushroom pilaf"]
    assert manager.state.pending.kind == "recipe_options"
    assert manager.state.meals["d1-dinner"].recipe is None
    assert hebrew.label(manager.state, "Herbed pilaf") == "פילאף עם עשבי תיבול"


def test_missing_side_and_bread_are_not_double_counted():
    agent = planner()
    manager = agent.manager
    manager.apply(
        "propose", {"dishes": [{"name": "שקשוקה", "slot_id": "d1-lunch", "sides": ["לחם מלא"]}]}
    )
    meal = planner_view(agent)["meals"][0]
    assert meal["sides"][0]["available"]
    assert "לחם מלא" in str(meal["recipe"]["instructions"])
    assert "קמח מלא" in {i[0] for i in shopping_list(manager.state).items}
    assert lookup("חָזֶה עוֹף") == "Chicken breast"
    assert meal["model_estimate"]["total_minutes"] > 0


def test_hebrew_recipe_and_shopping_request_does_not_rely_on_model_instructions():
    from test_agent_integration import ScriptedModel, action

    agent = planner()
    propose(agent.manager, {"d1-lunch": "שקשוקה"})
    decision(agent.manager)
    before = agent.manager.state.meals["d1-lunch"].model_copy(deep=True)
    agent.provider = ScriptedModel([action("show_plan", view="all")])
    result = agent.reply("איך מכינים את השקשוקה וכמה יעלה לי לקנות את המצרכים?")
    assert "רשימת קניות" in result
    assert "מטבח המתכנן" in result
    assert all(step in result for step in planner_view(agent)["meals"][0]["recipe"]["instructions"])
    assert agent.manager.state.meals["d1-lunch"] == before
    assert agent.manager.complete()


def test_new_hebrew_side_recalculates_totals_and_removal_restores_them():
    agent = planner()
    manager = agent.manager
    propose(manager, {"d1-lunch": "חזה עוף"})
    first = planner_view(agent)
    manager.apply(
        "propose", {"dishes": [{"name": "חזה עוף", "slot_id": "d1-lunch", "sides": ["פירה"]}]}
    )
    second = planner_view(agent)
    assert second["meals"][0]["cost"] > first["meals"][0]["cost"]
    assert figures(second["meals"][0])[0] > figures(first["meals"][0])[0]
    assert "תפוחי אדמה" in {i[0] for i in second["shopping"]["items"]}
    propose(manager, {"d1-lunch": "חזה עוף"})
    third = planner_view(agent)
    assert third["shopping"] == first["shopping"]
    assert figures(third["meals"][0]) == figures(first["meals"][0])
