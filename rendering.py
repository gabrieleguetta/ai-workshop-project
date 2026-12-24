"""Terminal outputs derived exclusively from the current application state."""

from __future__ import annotations

from dataclasses import dataclass, field

from checks import daily_checks, nutrition_ready, prices_ready
from models import Check, Scope, Session, Target


def scope_text(session: Session, scope: Scope) -> str:
    if scope.kind == "global":
        return "whole plan"
    if scope.kind == "day":
        return scope.id or ""
    slot = next((s for s in session.slots if s.id == scope.id), None)
    return f"{slot.day} / {slot.label}" if slot else scope.id or ""


def target_text(session: Session, target: Target) -> str:
    interpretation = {
        "maximum": f"up to {target.high}",
        "minimum": f"at least {target.low}",
        "range": f"{target.low}–{target.high}",
        "approximate": f"about {target.low}",
    }
    period = "per day" if target.period == "day" else "per meal"
    per = "per person" if target.per == "person" else "all diners"
    description = f"{target.kind}: {interpretation[target.interpretation]}"
    description += f" {target.unit}; {period}, {per}; {scope_text(session, target.scope)}"
    if target.kind in ("time", "budget"):
        description += "; " + target.basis
    if target.period == "day" and not target.planned_subset_confirmed:
        description += "; " + "planned portion needs agreement"
    if not target.hard:
        description += "; " + "preference"
    return description


def check_text(session: Session, check: Check) -> str:
    return f"{check.name}: {check.outcome.replace('_', ' ')} — {check.detail}"


@dataclass
class ShoppingList:
    items: list[tuple[str, float, str, str]] = field(default_factory=list)
    complete: bool = True
    missing: list[str] = field(default_factory=list)


def shopping_list(session: Session) -> ShoppingList:
    result = ShoppingList()
    quantities: dict[tuple[str, str, str], tuple[str, float]] = {}
    units = {
        "kg": ("g", 1000),
        "g": ("g", 1),
        "mg": ("g", 0.001),
        "l": ("ml", 1000),
        "ml": ("ml", 1),
    }
    for slot in session.slots:
        meal = session.meals.get(slot.id)
        if meal is None or meal.recipe is None:
            result.complete = False
            result.missing.append(slot.id)
            continue
        if not meal.recipe.ingredients_complete or meal.recipe_status != "ok":
            result.complete = False
            result.missing.append(slot.id)
        for index, ingredient in enumerate(meal.recipe.ingredients):
            if ingredient.quantity is None:
                result.complete = False
                result.missing.append(ingredient.name)
                continue
            unit, factor = units.get(ingredient.unit.casefold(), (ingredient.unit, 1))
            # Unknown identities and unknown raw/cooked bases must not be merged across meals.
            identity = ingredient.ingredient_id
            if not identity or ingredient.basis == "unknown":
                identity = f"{slot.id}:{index}"
            key = (identity, unit, ingredient.basis)
            old = quantities.get(key, (ingredient.name, 0))
            quantities[key] = (old[0], old[1] + ingredient.quantity * factor)
    result.items = [
        (name, amount, unit, basis) for (_, unit, basis), (name, amount) in quantities.items()
    ]
    return result


def summary(session: Session) -> str:
    requirements = session.requirements
    he = session.language == "he"
    labels = {
        "allergies": "אלרגיות",
        "dietary": "מגבלות תזונה",
        "dislikes": "מאכלים לא אהובים",
        "exclusions": "מרכיבים להימנע מהם",
        "cuisines": "מטבחים מועדפים",
        "favorites": "מאכלים מועדפים",
        "priorities": "סדר עדיפויות",
        "repeat_dishes": "מנות חוזרות",
        "leftovers": "שאריות",
        "batch_cooking": "בישול מראש",
    }
    title = "סיכום התכנון" if he else "Planning summary"
    lines = [f"{title} v{session.requirements_version}"]
    lines += [
        f"- {s.day} / {s.label}: {s.diners} "
        + ("סועדים" if he else "diners")
        + (f"; {s.circumstances}" if s.circumstances else "")
        for s in session.slots
    ]
    for name in (
        "allergies",
        "dietary",
        "dislikes",
        "exclusions",
        "cuisines",
        "favorites",
        "priorities",
    ):
        values = getattr(requirements, name)
        if values is None:
            continue
        lines.append(
            f"- {labels[name] if he else name}: "
            + (", ".join(values) if values else ("אין" if he else "none specified"))
        )
    for target in requirements.targets:
        lines.append("- " + target_text(session, target))

    def yes_no(value):
        return ("כן" if value else "לא") if he else ("yes" if value else "no")

    for key in ("repeat_dishes", "leftovers", "batch_cooking"):
        value = getattr(requirements, key)
        if value is not None:
            lines.append(f"- {labels[key] if he else key}: {yes_no(value)}")
    if requirements.max_occurrences_per_dish is not None:
        limit_label = "מספר הופעות מרבי למנה" if he else "maximum occurrences per dish"
        lines.append(f"- {limit_label}: {requirements.max_occurrences_per_dish}")
    for pref in session.preferences:
        if pref.active:
            lines.append(f"- {pref.text} ({scope_text(session, pref.scope)})")
    if he:
        lines.append("אפשר להוסיף העדפות, יעדי קלוריות, תקציב או זמן הכנה.")
    return "\n".join(lines)


def menu(session: Session) -> str:
    he = session.language == "he"
    title = "התפריט הנוכחי" if he else "Current menu"
    lines = [f"{title} — v{session.revision}"]
    for slot in session.slots:
        meal = session.meals.get(slot.id)
        if meal is None:
            continue
        approved = (
            ("אושר" if meal.approved else "טיוטה")
            if he
            else ("approved" if meal.approved else "draft")
        )
        lines.append(
            f"- {slot.day} / {slot.label}: {meal.name} — {slot.diners} "
            + ("מנות" if he else "servings")
            + f" [{approved}; {slot.id} v{meal.version}]"
        )
        if meal.description:
            lines.append("  " + meal.description)
        if meal.recipe:
            recipe = meal.recipe
            estimate = meal.model_estimate
            times = []
            for field, kind in (("active_minutes", "active"), ("total_minutes", "total")):
                source_time = (
                    getattr(recipe, field) if recipe.timing_servings == slot.diners else None
                )
                estimated_time = getattr(estimate, field) if estimate else None
                if source_time is not None:
                    times.append(f"{source_time:g} min {kind}")
                elif estimated_time is not None:
                    times.append(f"~{estimated_time:g} min {kind} (AI estimate)")
            lines.append(
                "  " + ("; ".join(times) or ("זמן הכנה לא ידוע" if he else "Time unavailable"))
            )
        else:
            lines.append(
                "  "
                + (
                    "הצעה ראשונית. פרטי המתכון וזמן ההכנה אינם זמינים."
                    if he
                    else "Provisional suggestion; recipe and time pending integration"
                )
            )
        nutrition, price = meal.nutrition.total, meal.prices.total
        if (
            nutrition_ready(meal)
            and nutrition
            and nutrition.complete
            and nutrition.basis_verified
            and nutrition.kcal is not None
        ):
            protein = (
                f"; {nutrition.protein_g:g} " + "g protein"
                if nutrition.protein_g is not None
                else ""
            )
            lines.append(
                f"  {nutrition.kcal:g} kcal"
                + protein
                + " / "
                + "all servings"
                + (" (estimate)" if nutrition.estimated else "")
            )
        elif meal.model_estimate and meal.model_estimate.total_kcal is not None:
            lines.append(f"  ~{meal.model_estimate.total_kcal:g} kcal / all servings (AI estimate)")
        else:
            lines.append("  " + ("מידע תזונתי חסר" if he else "Nutrition unavailable/incomplete"))
        if prices_ready(meal) and price and price.amount is not None:
            lines.append(
                f"  {price.amount:g} {price.currency} ({price.basis}; "
                f"{price.source.name}; {price.source.observed_at or 'date unknown'})"
                + (" estimate" if price.estimated else "")
            )
        elif (
            meal.model_estimate
            and meal.model_estimate.price
            and meal.model_estimate.price.amount is not None
        ):
            estimated_price = meal.model_estimate.price
            lines.append(
                f"  ~{estimated_price.amount:g} {estimated_price.currency} (AI estimate, ingredients used)"
            )
        else:
            lines.append("  " + ("מידע על עלות חסר" if he else "Cost unavailable/incomplete"))
        for check in meal.checks:
            if check.outcome == "fails":
                lines.append(
                    "  " + ("חריגה" if he else "Conflict") + ": " + check_text(session, check)
                )
        if any(check.outcome == "cannot_verify" for check in meal.checks):
            lines.append(
                "  " + ("חלק מהפרטים טרם אומתו" if he else "Technical verification pending")
            )
    for day, checks in daily_checks(session).items():
        for check in checks:
            lines.append(f"  {day}: " + check_text(session, check))
    return "\n".join(lines)


def outputs(session: Session) -> str:
    he = session.language == "he"
    lines = [menu(session), "", "מתכונים" if he else "Recipes"]
    for slot in session.slots:
        meal = session.meals.get(slot.id)
        if meal is None:
            continue
        lines.append(f"{slot.day} / {slot.label}: {meal.name}")
        if meal.recipe is None:
            lines.append(
                "פרטי המתכון אינם זמינים." if he else "Recipe details pending integration."
            )
            continue
        recipe = meal.recipe
        for index, ingredient in enumerate(recipe.ingredients):
            guess = (
                meal.model_estimate.ingredient_grams.get(str(index))
                if meal.model_estimate
                else None
            )
            if guess is not None:
                quantity = f"~{guess:g} g (AI estimate)"
            else:
                amount = ingredient.quantity if ingredient.quantity is not None else "?"
                quantity = f"{amount} {ingredient.unit} ({ingredient.basis})"
            lines.append(f"  - {ingredient.name}: {quantity}")
        lines += [f"  {n}. {step}" for n, step in enumerate(recipe.instructions, 1)]
        if not recipe.instructions or not recipe.ingredients_complete:
            lines.append("פרטי המתכון חלקיים" if he else "Recipe details incomplete")
        lines.append(f"  {recipe.source.name}: {recipe.source.reference or recipe.id}")
    return "\n".join(lines) + "\n\n" + shopping_text(shopping_list(session), hebrew=he)


def shopping_text(shopping: ShoppingList, *, hebrew: bool = False) -> str:
    lines = [
        "Shopping list"
        + " — "
        + ("complete" if shopping.complete else "PARTIAL: recipes or quantities missing"),
    ]
    if hebrew:
        lines = ["רשימת קניות — " + ("מלאה" if shopping.complete else "חלקית. נתוני מתכון חסרים")]
    lines += [
        f"- {name}: {amount:g} {unit} ({basis})" for name, amount, unit, basis in shopping.items
    ]
    return "\n".join(lines)
