"""Terminal outputs derived exclusively from the current application state."""

from __future__ import annotations

from dataclasses import dataclass, field

from checks import daily_checks, nutrition_ready, prices_ready
from hebrew import hebrew_line, label, localize
from models import Check, Scope, Session, Target


def scope_text(session: Session, scope: Scope) -> str:
    if scope.kind == "global":
        return localize(session, "whole plan")
    if scope.kind == "day":
        return scope.id or ""
    slot = next((s for s in session.slots if s.id == scope.id), None)
    return f"{label(session, slot.day)} / {label(session, slot.label)}" if slot else scope.id or ""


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
    return localize(session, description)


def check_text(session: Session, check: Check) -> str:
    return localize(session, f"{check.name}: {check.outcome.replace('_', ' ')} — {check.detail}")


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
        if meal is None:
            result.complete = False
            result.missing.append(slot.id)
            continue
        if meal.recipe is None:
            result.complete = False
            result.missing.append(slot.id)
            recipes = [side.recipe for side in meal.sides if side.recipe is not None]
        else:
            recipes = [meal.recipe]
            if not meal.recipe.ingredients_complete or meal.recipe_status != "ok":
                result.complete = False
                result.missing.append(slot.id)
        for side in meal.sides:
            if side.recipe_options:
                result.complete = False
                result.missing.append(f"{slot.id}:{label(session, side.name)} alternatives pending")
        for recipe in recipes:
            if not recipe.ingredients_complete:
                result.complete = False
                result.missing.append(recipe.name)
            for index, ingredient in enumerate(recipe.ingredients):
                if ingredient.quantity is None:
                    result.complete = False
                    result.missing.append(ingredient.name)
                    continue
                unit, factor = units.get(ingredient.unit.casefold(), (ingredient.unit, 1))
                # Unknown identities and unknown raw/cooked bases must not be merged across meals.
                identity = ingredient.ingredient_id
                if not identity or ingredient.basis == "unknown":
                    identity = f"{slot.id}:{recipe.id}:{index}"
                key = (identity, unit, ingredient.basis)
                old = quantities.get(key, (ingredient.name, 0))
                quantities[key] = (old[0], old[1] + ingredient.quantity * factor)
    result.items = [
        (label(session, name), amount, unit, basis)
        for (_, unit, basis), (name, amount) in quantities.items()
    ]
    result.missing = [label(session, v) for v in result.missing]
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
        f"- {label(session, s.day)} / {label(session, s.label)}: {s.diners} "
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
        if values and he:
            values = [label(session, item) for item in values]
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
    return "\n".join(hebrew_line(line) for line in lines) if he else "\n".join(lines)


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
            f"- {label(session, slot.day)} / {label(session, slot.label)}: {label(session, meal.name)} — {slot.diners} "
            + (("מנה" if slot.diners == 1 else "מנות") if he else "servings")
            + (f" [{approved}]" if he else f" [{approved}; {slot.id} v{meal.version}]")
        )
        if meal.description:
            lines.append("  " + label(session, meal.description))
        if meal.recipe_options:
            heading = "חלופות למנה העיקרית" if he else "Main dish alternatives"
            lines.append(f"  {heading}:")
            for index, option in enumerate(meal.recipe_options, start=1):
                completeness = (
                    "רכיבים לא מלאים"
                    if he and not option.ingredients_complete
                    else "רכיבים מלאים"
                    if he
                    else "ingredient list incomplete"
                    if not option.ingredients_complete
                    else "ingredients listed"
                )
                lines.append(
                    f"  {index}. {label(session, option.name)} ({option.source}; {completeness})"
                )
        for side in meal.sides:
            if side.recipe is not None:
                lines.append(
                    f"  {('תוספת זמינה' if he else 'Side included')}: {label(session, side.recipe.name)}"
                )
            else:
                lines.append(
                    f"  {('תוספת לא נוספה; בחר חלופה או השאר אותה ריקה' if he else 'Side not added; choose an alternative or leave it empty') if side.recipe_options else ('תוספת לא זמינה, הושארה ריקה' if he else 'Side unavailable; left empty')}: {label(session, side.name)}"
                )
            if side.recipe_options:
                heading = (
                    f"חלופות לתוספת {label(session, side.name)}"
                    if he
                    else f"Alternatives for side {label(session, side.name)} ({side.id})"
                )
                lines.append(f"  {heading}:")
                for index, option in enumerate(side.recipe_options, start=1):
                    completeness = (
                        "רכיבים לא מלאים"
                        if he and not option.ingredients_complete
                        else "רכיבים מלאים"
                        if he
                        else "ingredient list incomplete"
                        if not option.ingredients_complete
                        else "ingredients listed"
                    )
                    lines.append(
                        f"  {index}. {label(session, option.name)} ({option.source}; {completeness})"
                    )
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
                    timing_label = (
                        "estimate" if estimate and estimate.from_local_table else "AI estimate"
                    )
                    times.append(f"~{estimated_time:g} min {kind} ({timing_label})")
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
            origin = "estimate" if meal.model_estimate.from_local_table else "AI estimate"
            lines.append(f"  ~{meal.model_estimate.total_kcal:g} kcal / all servings ({origin})")
        else:
            lines.append("  " + ("מידע תזונתי חסר" if he else "Nutrition unavailable/incomplete"))
        if prices_ready(meal) and price and price.amount is not None:
            lines.append(
                f"  {price.amount:g} {price.currency} ({price.basis}; "
                f"{localize(session, price.source.name)}; {price.source.observed_at or 'date unknown'})"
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
            lines.append(f"  {label(session, day)}: " + check_text(session, check))
    return "\n".join(hebrew_line(line) for line in lines) if he else "\n".join(lines)


def recipes_text(session: Session) -> str:
    he = session.language == "he"
    lines = ["מתכונים" if he else "Recipes"]
    for slot in session.slots:
        meal = session.meals.get(slot.id)
        if meal is None:
            continue
        lines.append(
            f"{label(session, slot.day)} / {label(session, slot.label)}: {label(session, meal.name)}"
        )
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
            lines.append(f"  - {label(session, ingredient.name)}: {localize(session, quantity)}")
        lines += [f"  {n}. {label(session, step)}" for n, step in enumerate(recipe.instructions, 1)]
        for side in meal.sides:
            if side.recipe is None:
                continue
            lines.append(f"  {('תוספת' if he else 'Side')}: {label(session, side.recipe.name)}")
            lines += [
                f"  {n}. {label(session, step)}"
                for n, step in enumerate(side.recipe.instructions, 1)
            ]
            if he and side.recipe.id.startswith("local:"):
                lines.append("  מקור: מטבח המתכנן. הזמנים משוערים.")
            else:
                lines.append(
                    f"  {side.recipe.source.name}: {side.recipe.source.reference or side.recipe.id}"
                )
        if not recipe.instructions or not recipe.ingredients_complete:
            lines.append("פרטי המתכון חלקיים" if he else "Recipe details incomplete")
        if recipe.id.startswith("local:"):
            lines.append(
                "  "
                + (
                    "מקור: מטבח המתכנן. הזמנים משוערים."
                    if he
                    else "Planner kitchen. Estimated times."
                )
            )
        else:
            lines.append(f"  {recipe.source.name}: {recipe.source.reference or recipe.id}")
    return "\n".join(lines)


def outputs(session: Session) -> str:
    return "\n\n".join(
        [
            menu(session),
            recipes_text(session),
            shopping_text(shopping_list(session), hebrew=session.language == "he"),
        ]
    )


def shopping_text(shopping: ShoppingList, *, hebrew: bool = False) -> str:
    lines = [
        "Shopping list"
        + " — "
        + ("complete" if shopping.complete else "PARTIAL: recipes or quantities missing"),
    ]
    if hebrew:
        lines = ["רשימת קניות — " + ("מלאה" if shopping.complete else "חלקית. נתוני מתכון חסרים")]
    lines += [
        f"- {name}: {amount:g} "
        + (hebrew_line(f"{unit} ({basis})") if hebrew else f"{unit} ({basis})")
        for name, amount, unit, basis in shopping.items
    ]
    return "\n".join(lines)
