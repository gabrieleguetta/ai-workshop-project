import re

import pytest

import local_recipes as lr
from food_tools import FoodTools, diet_tags, resolve
from models import Recipe
from tools import MealDataRequest, scale_recipe

HEBREW = re.compile("[א-ת]")

NAMES = {
    "Chicken couscous": "קוסקוס ועוף",
    "Beef stir-fry with noodles": "מוקפץ בקר עם נודלס",
    "Chicken breast pita with tahini": "פיתה עם חזה עוף וטחינה",
    "Chicken breast": "חזה עוף",
    "Turkey meatballs with mashed potatoes": "קציצות הודו עם פירה",
    "Turkey meatballs": "קציצות הודו",
    "Mashed potatoes": "פירה",
    "Tahini": "טחינה",
    "Noodles": "נודלס",
    "Pita": "פיתה",
    "Vegetable soup": "מרק ירקות",
    "Lentil soup": "מרק עדשים",
    "Shakshuka": "שקשוקה",
    "Whole wheat bread": "לחם מלא",
    "Vegetable salad": "סלט ירקות",
}


def test_catalog():
    assert lr.local_names() == NAMES
    assert len({lr.local_recipe(name).id for name in NAMES}) == len(NAMES)
    assert lr.hebrew_instructions("unknown") == []


@pytest.mark.parametrize("english, hebrew", NAMES.items())
def test_bilingual_recipe(english, hebrew):
    recipe = lr.local_recipe(hebrew)
    assert isinstance(recipe, Recipe)
    assert recipe.name == english
    assert recipe == lr.local_recipe(english.upper())
    assert recipe.servings == recipe.timing_servings == 2
    assert 0 < recipe.active_minutes <= recipe.total_minutes
    assert recipe.source.name == "Planner kitchen"
    assert "estimat" in recipe.source.reference.lower()
    translated = lr.hebrew_instructions(recipe.id)
    assert len(recipe.instructions) == len(translated) > 0
    assert all(step.strip() and not HEBREW.search(step) for step in recipe.instructions)
    assert all(HEBREW.search(step) for step in translated)


@pytest.mark.parametrize("name", NAMES)
def test_ingredients_and_local_tables(name):
    recipe = lr.local_recipe(name)
    assert recipe.ingredients_complete and recipe.ingredients
    assert recipe.allergens_complete and recipe.dietary_tags_complete
    tags = set()
    for ingredient in recipe.ingredients:
        food = resolve(ingredient.name)
        assert food and ingredient.ingredient_id
        assert ingredient.quantity == ingredient.grams > 0
        assert ingredient.unit == "g" and not ingredient.estimated_conversion
        assert ingredient.basis in {"raw", "as_supplied"}
        assert ingredient.allergens == food["tags"]
        tags.update(ingredient.allergens)
    assert recipe.dietary_tags == diet_tags(tags)
    request = MealDataRequest(recipe=recipe, servings=2)
    assert FoodTools().get_nutrition(request).status == "ok"
    assert FoodTools().get_prices(request).status == "ok"


@pytest.mark.parametrize(
    "canonical, aliases",
    [
        (
            "Chicken couscous",
            ["Chicken with couscous", "Chicken and couscous", "קוסקוס עם עוף", "עוף עם קוסקוס"],
        ),
        (
            "Beef stir-fry with noodles",
            [
                "Beef stir fry with noodles",
                "Beef noodle stir-fry",
                "מוקפץ בקר ונודלס",
                "מוקפץ עם בקר ונודלס",
            ],
        ),
        (
            "Chicken breast pita with tahini",
            ["Pita with chicken breast and tahini", "פיתה עם חזה עוף עם טחינה"],
        ),
        (
            "Turkey meatballs with mashed potatoes",
            ["Turkey meatballs and mashed potatoes", "קציצות הודו ופירה"],
        ),
        ("Mashed potatoes", ["פירה תפוחי אדמה"]),
        ("Tahini", ["Tahini sauce"]),
        ("Pita", ["Pita bread"]),
        ("Whole wheat bread", ["Wholemeal bread", "Wholegrain bread", "Whole grain bread"]),
    ],
)
def test_exact_aliases(canonical, aliases):
    for alias in aliases:
        assert lr.local_recipe(alias.upper()) == lr.local_recipe(canonical)


@pytest.mark.parametrize(
    "name",
    [
        "פיתה עם בשר כלשהו עם טחינה",
        "Pita with some meat and tahini",
        "פיתה עם בשר וטחינה",
        "פיתה עם חזה עוף",
        "Chicken",
        "Chicken breast with noodles",
        "מרק",
        "Tahini!",
        "טחינה sauce",
        "",
    ],
)
def test_no_substitutions_or_partial_matches(name):
    assert lr.local_recipe(name) is None


def test_missing_table_entry_preserves_known_conflicts(monkeypatch):
    monkeypatch.setattr(lr, "resolve", lambda name: None if name == "Garlic" else resolve(name))
    recipe = lr.local_recipe("Tahini")
    garlic = next(i for i in recipe.ingredients if i.name == "Garlic")
    assert garlic.ingredient_id is None and garlic.basis == "unknown"
    assert "sesame" in {tag for i in recipe.ingredients for tag in i.allergens}
    assert not recipe.allergens_complete
    assert not recipe.dietary_tags_complete and recipe.dietary_tags == []


def test_scaling_and_edits_are_isolated():
    recipe = lr.local_recipe("Chicken breast pita with tahini")
    supplied = {i.name for i in recipe.ingredients if i.basis == "as_supplied"}
    assert supplied == {"Pita Bread", "Tahini"}
    scaled = scale_recipe(recipe, 4)
    assert scaled.timing_servings == 2
    assert [i.grams for i in scaled.ingredients] == [2 * i.grams for i in recipe.ingredients]
    recipe.ingredients[0].grams = 1
    recipe.instructions.clear()
    lr.hebrew_instructions(recipe.id).clear()
    fresh = lr.local_recipe(recipe.name)
    assert fresh.ingredients[0].grams == 300
    assert fresh.instructions and lr.hebrew_instructions(fresh.id)
