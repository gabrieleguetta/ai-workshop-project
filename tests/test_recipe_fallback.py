import json

from conftest import propose, ready

from checks import nutrition_ready, prices_ready
from food_tools import FoodTools, to_recipe
from models import Meal, RecipeResult, Target
from providers import ProviderError, Response
from recipe_fallback import ESTIMATE_ACTION, MODEL_ESTIMATE_TIMEOUT, estimate_missing_recipe_data
from tools import DisconnectedTools


def retrieved_recipe():
    return to_recipe(
        {
            "idMeal": "52996",
            "strMeal": "French Onion Chicken",
            "strIngredient1": "Chicken Breast",
            "strMeasure1": "400 g",
            "strIngredient2": "Butter",
            "strMeasure2": " ",
            "strIngredient3": "Sugar",
            "strMeasure3": " ",
            "strIngredient4": "Vegetable Oil",
            "strMeasure4": " ",
            "strInstructions": "Use 4 tbsp butter and 2 tsp sugar for four servings, with a drizzle of oil.",
        }
    )


class FrenchOnionTools(FoodTools):
    def search_recipes(self, query):
        return RecipeResult(status="ok", recipes=[retrieved_recipe()])


class Estimator:
    def __init__(self, *, timeout=False):
        self.requests = []
        self.fail = timeout

    def complete(self, messages, *, timeout=None):
        assert timeout == MODEL_ESTIMATE_TIMEOUT
        request = json.loads(messages[-1]["content"])
        self.requests.append(request)
        if self.fail:
            raise ProviderError("Codex timed out.")
        return Response(
            message="Estimated recipe gaps.",
            action=ESTIMATE_ACTION,
            arguments_json=json.dumps(
                {
                    "meals": {
                        slot: {
                            "ingredient_grams": {"0": 999, "1": 28, "2": 4, "3": 12},
                            "active_minutes": 20,
                            "total_minutes": 45,
                            "total_kcal": 820,
                            "price_ils": 26,
                        }
                        for slot in request
                    }
                }
            ),
        )


def test_batch_fallback_calculates_display_estimates_and_preserves_evidence():
    tools, provider = FrenchOnionTools(), Estimator()
    manager = ready(1, ("lunch", "dinner"), tools)
    manager.estimate_provider = provider
    manager.state.requirements.targets = [
        Target(kind="budget", interpretation="maximum", high=50, unit="ILS", basis="consumption")
    ]
    output, _ = propose(manager)
    assert len(provider.requests) == 1 and len(provider.requests[0]) == 2
    assert all(
        row["servings"] == 2 and "0" not in row["missing_ingredients"]
        for row in provider.requests[0].values()
    )
    for meal in manager.state.meals.values():
        assert meal.recipe.ingredients[0].grams == 200
        assert all(ingredient.grams is None for ingredient in meal.recipe.ingredients[1:])
        assert meal.recipe.active_minutes is None and meal.prices.total.amount is None
        estimate = meal.model_estimate
        assert set(estimate.ingredient_grams) == {"1", "2", "3"}
        assert (
            estimate.total_kcal > 0 and estimate.price.amount > 0 and estimate.total_minutes == 45
        )
        assert any(c.name == "budget" and c.outcome == "cannot_verify" for c in meal.checks)
    assert "AI estimate" in output


def test_estimator_timeout_keeps_the_retrieved_meal_and_missing_values():
    manager = ready(1, tools=FrenchOnionTools())
    manager.estimate_provider = Estimator(timeout=True)
    propose(manager)
    meal = next(iter(manager.state.meals.values()))
    assert meal.recipe.id == "themealdb:52996"
    assert meal.model_estimate is None and meal.nutrition.status == "missing_data"


def test_missing_recipe_does_not_trigger_model_recipe_invention():
    provider = Estimator()
    meal = Meal(slot_id="d1-dinner", name="Lemon chicken", recipe_status="not_found")
    estimate_missing_recipe_data(provider, FoodTools(), [meal])
    assert provider.requests == [] and meal.model_estimate is None


def test_llm_guesses_missing_kcal_and_ils_cost_without_turning_them_into_evidence():
    provider = Estimator()
    meal = Meal(
        slot_id="d1-dinner",
        name="French Onion Chicken",
        recipe=retrieved_recipe(),
        recipe_status="ok",
    )
    estimate_missing_recipe_data(provider, DisconnectedTools(), [meal])

    request = provider.requests[0]["d1-dinner"]
    assert request["missing_kcal"] and request["missing_price"]
    assert meal.model_estimate.total_kcal == 820
    assert meal.model_estimate.price.amount == 26
    assert meal.model_estimate.price.currency == "ILS"
    assert meal.model_estimate.price.estimated
    assert meal.nutrition.status == "not_connected"
    assert meal.prices.status == "not_connected"
    assert not nutrition_ready(meal) and not prices_ready(meal)


def test_llm_estimates_are_batched_without_skipping_later_meals():
    provider = Estimator()
    meals = [
        Meal(
            slot_id=f"meal-{index}",
            name="French Onion Chicken",
            recipe=retrieved_recipe(),
            recipe_status="ok",
        )
        for index in range(9)
    ]
    estimate_missing_recipe_data(provider, DisconnectedTools(), meals)

    assert [len(request) for request in provider.requests] == [8, 1]
    assert all(meal.model_estimate.total_kcal == 820 for meal in meals)
    assert all(meal.model_estimate.price.amount == 26 for meal in meals)


def test_estimates_only_missing_times_and_keeps_valid_meals_in_partial_response():
    class PartialEstimator(Estimator):
        def complete(self, messages, *, timeout=None):
            response = super().complete(messages, timeout=timeout)
            payload = json.loads(response.arguments_json)
            if "d1-dinner" in payload["meals"]:
                payload["meals"]["d1-dinner"]["total_minutes"] = "unknown"
            response.arguments_json = json.dumps(payload)
            return response

    tools, provider = FrenchOnionTools(), PartialEstimator()
    lunch = Meal(slot_id="d1-lunch", name="Chicken", recipe=retrieved_recipe())
    lunch.recipe.timing_servings = lunch.recipe.servings
    lunch.recipe.total_minutes = 30
    dinner = Meal(slot_id="d1-dinner", name="Chicken", recipe=retrieved_recipe())
    estimate_missing_recipe_data(provider, tools, [lunch, dinner])

    request = provider.requests[0]["d1-lunch"]
    assert request["known_times"] == {"total_minutes": 30}
    assert request["missing_times"] == ["active_minutes"]
    assert lunch.model_estimate.active_minutes == 20
    assert lunch.model_estimate.total_minutes is None and lunch.recipe.total_minutes == 30
    assert dinner.model_estimate is None

    lunch.recipe.total_minutes = 10
    estimate_missing_recipe_data(provider, tools, [lunch])
    assert lunch.model_estimate.active_minutes is None
    assert lunch.model_estimate.total_kcal > 0


def test_retry_only_missing_calories_price_and_time_without_overwriting_valid_fields():
    class MissingFields(Estimator):
        def complete(self, messages, *, timeout=None):
            reply = super().complete(messages, timeout=timeout)
            if len(self.requests) == 1:
                data = json.loads(reply.arguments_json)
                for meal in data["meals"].values():
                    del meal["price_ils"], meal["total_minutes"]
                    meal["total_kcal"] = 501
                reply.arguments_json = json.dumps(data)
            return reply

    provider = MissingFields()
    meal = Meal(slot_id="d1-lunch", name="Lunch", recipe=retrieved_recipe(), recipe_status="ok")
    estimate_missing_recipe_data(provider, DisconnectedTools(), [meal])
    assert len(provider.requests) == 2
    retry = provider.requests[-1]["d1-lunch"]
    assert not retry["missing_kcal"] and retry["missing_price"]
    assert retry["missing_times"] == ["total_minutes"]
    assert meal.model_estimate.total_minutes == 45 and meal.model_estimate.total_kcal == 501
    assert meal.model_estimate.price.amount == 26
