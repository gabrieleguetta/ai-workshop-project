"""Transactional state transitions and user-turn-bound approval/delegation rules."""

from __future__ import annotations

from collections import Counter
from typing import Literal, Optional

from pydantic import Field

from checks import applies, check_meal, daily_checks, dish_key, recheck, repetition_limit
from hebrew import HE, label, lookup, prepare_display, prepare_search
from models import (
    Approval,
    Meal,
    MealSide,
    MealSuggestion,
    Model,
    ModelEstimate,
    NutritionResult,
    Pending,
    Preference,
    PriceResult,
    RecipeOption,
    RecipeResult,
    Replacement,
    Requirements,
    Scope,
    Session,
    Slot,
    Turn,
)
from providers import Provider
from recipe_fallback import estimate_missing_recipe_data
from rendering import menu, outputs, recipes_text, shopping_list, shopping_text, summary
from session_logging import RecordingError, SessionLog
from tools import MealDataRequest, MealTools, RecipeQuery, scale_recipe


class TransitionError(ValueError):
    """An action is not authorized or its target is no longer current."""


class Evidence(Model):
    turn_id: int
    quote: str = Field(min_length=1)


class FrameworkAction(Evidence):
    slots: list[Slot] = Field(min_length=1)
    answers: Optional[Requirements] = None
    show_summary: bool = False


class RequirementsAction(Evidence):
    # Patch keys are validated against Requirements before any state mutation.
    answers: Requirements


class PreferenceAction(Evidence):
    id: str
    kind: Literal["like", "dislike", "exclude", "dietary", "allergy", "other"]
    text: str
    terms: list[str] = Field(default_factory=list)
    scope: Optional[Scope] = None
    active: bool = True


class ModeAction(Evidence):
    mode: Literal["day_by_day", "together"]


class Dish(Model):
    slot_id: str
    name: str = Field(min_length=1)
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    recipe_id: Optional[str] = None
    sides: list[str] = Field(default_factory=list)
    user_named: bool = False


class ShowPlanAction(Model):
    view: Literal["menu", "recipes", "shopping", "all"]
    language: Optional[Literal["he", "en"]] = None


class ProposalAction(Model):
    dishes: list[Dish] = Field(min_length=1)


class DecisionAction(Evidence):
    target: str
    revision: int
    meal_id: Optional[str] = None
    decision: Literal["approve", "reject", "revisit", "delegate", "choose"]
    choices: dict[str, str] = Field(default_factory=dict)
    option_choices: dict[str, int] = Field(default_factory=dict)
    mode: Optional[Literal["day_by_day", "together"]] = None
    dishes: Optional[list[Dish]] = Field(default=None, min_length=1)


class EditAction(Evidence):
    choices: dict[str, str]
    exclusions: dict[str, list[str]] = Field(default_factory=dict)
    apply_now: bool = False


class SuggestEditAction(Evidence):
    suggestion: MealSuggestion


ACTION_MODELS: dict[str, type[Model]] = {
    "framework": FrameworkAction,
    "requirements": RequirementsAction,
    "preference": PreferenceAction,
    "decision": DecisionAction,
    "mode": ModeAction,
    "propose": ProposalAction,
    "edit": EditAction,
    "suggest_edit": SuggestEditAction,
    "show_plan": ShowPlanAction,
}


class StateManager:
    def __init__(self, tools: MealTools, *, estimate_provider: Optional[Provider] = None):
        self.state = Session()
        self.tools = tools
        self.estimate_provider = estimate_provider
        self.language_provider: Optional[Provider] = None
        self.recorder: Optional[SessionLog] = None

    def add_turn(self, text: str) -> Turn:
        turn = Turn(id=len(self.state.turns) + 1, text=text)
        self.state.turns.append(turn)
        if any("\u05d0" <= char <= "\u05ea" for char in text):
            self.state.language = "he"
        elif any(char.isalpha() for char in text) and not (
            self.state.language == "he"
            and text.strip().casefold() in {"ok", "yes", "no", "ok.", "yes."}
        ):
            self.state.language = "en"
        return turn

    def say(self, english: str, hebrew: str) -> str:
        return hebrew if self.state.language == "he" else english

    def evidence(self, action: Evidence) -> None:
        if not self.state.turns or action.turn_id != self.state.turns[-1].id:
            raise TransitionError("Use the actual current user turn")
        if action.quote not in self.state.turns[-1].text or not action.quote.strip():
            raise TransitionError("Evidence must quote the actual user message")

    def validate_scope(self, scope: Scope) -> None:
        valid = [s.day if scope.kind == "day" else s.id for s in self.state.slots]
        if scope.kind != "global" and scope.id not in valid:
            raise TransitionError("Unknown preference/target scope")

    def apply(self, name: str, arguments: dict) -> tuple[str, bool]:
        """Return (user-visible result, must return control to user). Roll back on rejection."""
        if self.recorder:
            self.recorder.ensure_open()
        before = self.state.model_copy(deep=True)
        try:
            if name == "summary":
                if arguments:
                    raise TransitionError("Summary takes no arguments")
                result = self.confirm_summary()
            elif name in ACTION_MODELS:
                action = ACTION_MODELS[name].model_validate(arguments)
                if isinstance(action, Evidence):
                    self.evidence(action)
                result = getattr(self, "on_" + name)(action)
            else:
                raise TransitionError("Unknown action")
            if name != "show_plan":
                recheck(self.state)
                self.update_stage()
            if self.recorder:
                s = self.state
                events = [
                    (
                        "action_accepted",
                        {
                            "action": name,
                            "arguments": arguments,
                            "turn_id": s.turns[-1].id,
                            "revision": s.revision,
                            "requirements_revision": s.requirements_version,
                        },
                    )
                ]
                for approval in s.approvals[len(before.approvals) :]:
                    events.append(
                        (
                            "approval",
                            {
                                **approval.model_dump(),
                                "kind": before.pending.kind
                                if before.pending and approval.target == before.pending.id
                                else "replacement",
                            },
                        )
                    )
                if before.meals != s.meals or before.slots != s.slots:
                    events.append(
                        (
                            "menu_version",
                            {
                                "revision": s.revision,
                                "requirements_revision": s.requirements_version,
                                "slots": [slot.model_dump() for slot in s.slots],
                                "meals": {
                                    key: {**meal.model_dump(), "approved": meal.approved}
                                    for key, meal in s.meals.items()
                                },
                            },
                        )
                    )
                if before.turns and before.meals:
                    if name in ("requirements", "preference", "framework"):
                        changed_fields = [
                            key
                            for key in type(s.requirements).model_fields
                            if getattr(before.requirements, key) != getattr(s.requirements, key)
                        ]
                        if before.preferences != s.preferences:
                            changed_fields.append("preferences")
                        if before.slots != s.slots:
                            changed_fields.append("slots")
                        events.append(
                            (
                                "correction_outcome",
                                {
                                    "turn_id": s.turns[-1].id,
                                    "action": name,
                                    "status": "recorded" if changed_fields else "not_applied",
                                    "changed_fields": changed_fields,
                                    "revision": s.revision,
                                },
                            )
                        )
                    elif (
                        (name == "propose" and before.replacement)
                        or (name == "edit" and before.meals != s.meals)
                        or (
                            name == "decision"
                            and before.pending
                            and before.pending.kind in ("recipe_options", "meal_change")
                            and before.meals != s.meals
                        )
                    ):
                        for key in before.meals:
                            old, new = before.meals[key], s.meals[key]
                            if old.version == new.version:
                                continue
                            conflicts = [
                                c.name for c in new.checks if c.hard and c.outcome == "fails"
                            ]
                            events.append(
                                (
                                    "correction_outcome",
                                    {
                                        "turn_id": before.replacement.turn_id
                                        if name == "propose" and before.replacement
                                        else s.turns[-1].id,
                                        "action": "replace_meal",
                                        "status": (
                                            "conflict"
                                            if conflicts
                                            else "not_applied"
                                            if dish_key(old.name) == dish_key(new.name)
                                            else "options"
                                            if new.recipe_options
                                            else "approved"
                                            if new.approved
                                            else "draft"
                                        ),
                                        "slot_id": key,
                                        "before": old.name,
                                        "after": new.name,
                                        "conflicts": conflicts,
                                        "revision": s.revision,
                                    },
                                )
                            )
                self.recorder.record_many(events)
            return result
        except (ValueError, TypeError, KeyError, AttributeError):
            self.state = before
            raise

    def pending(
        self,
        kind: Literal["summary", "menu", "revisit", "replacement", "recipe_options", "meal_change"],
        meals: Optional[dict[str, int]] = None,
    ) -> Pending:
        s = self.state
        p = Pending(
            id=f"{kind}-{s.revision}-{s.requirements_version}-{len(s.approvals)}",
            kind=kind,
            revision=s.requirements_version if kind == "summary" else s.revision,
            created_turn=s.turns[-1].id,
            meals=meals or {},
        )
        s.pending = p
        return p

    def changed_requirements(self, affected: list[str]) -> tuple[str, bool]:
        s = self.state
        s.requirements_version += 1
        s.summary_approved = None
        s.replacement = None
        s.pending = None
        if affected:
            self.pending("revisit", {key: s.meals[key].version for key in affected})
            return (
                self.affected_text(affected)
                + "\n"
                + self.say(
                    "Should we revisit these earlier meals too? They have not been changed.",
                    "לעדכן גם את הארוחות הקודמות האלה? הן עדיין כפי שנבחרו.",
                ),
                True,
            )
        return "Requirements updated", False

    def on_framework(self, action: FrameworkAction) -> tuple[str, bool]:
        s = self.state
        if s.slots and (action.answers is not None or action.show_summary):
            raise TransitionError("Use separate actions when revising an existing framework")
        if s.slots == action.slots:
            return "Framework unchanged", False
        ids = [slot.id for slot in action.slots]
        if len(ids) != len(set(ids)):
            raise TransitionError("Meal IDs must be unique")
        old = {slot.id: slot for slot in s.slots}
        s.slots = action.slots
        s.revision += 1
        for key in list(s.meals):
            if key not in ids:
                del s.meals[key]
                s.selected_meals.pop(key, None)
        for slot in s.slots:
            if slot.id in old and slot.id in s.meals and slot != old[slot.id]:
                meal = s.meals[slot.id]
                meal.version += 1
                meal.approved_version = None
                if meal.recipe:
                    meal.recipe = scale_recipe(meal.source_recipe or meal.recipe, slot.diners)
                self.derived(meal, slot)
        # Explicit removal of a slot also removes its local targets/preferences.
        days = {slot.day for slot in s.slots}

        def retained(scope: Scope) -> bool:
            return scope.kind == "global" or scope.id in (days if scope.kind == "day" else ids)

        s.requirements.targets = [t for t in s.requirements.targets if retained(t.scope)]
        s.preferences = [p for p in s.preferences if retained(p.scope)]
        s.changes.append(f"Framework corrected by user turn {action.turn_id}")
        result = self.changed_requirements([])
        if action.answers is not None:
            result = self.on_requirements(
                RequirementsAction(
                    turn_id=action.turn_id, quote=action.quote, answers=action.answers
                )
            )
        return self.confirm_summary() if action.show_summary else result

    def on_requirements(self, action: RequirementsAction) -> tuple[str, bool]:
        s = self.state
        original = s.requirements.model_dump()
        patch = action.answers.model_dump(exclude_unset=True)
        updated = Requirements.model_validate({**original, **patch})
        for target in updated.targets:
            self.validate_scope(target.scope)
        if updated == s.requirements:
            return "Requirements unchanged", False
        changed = {key for key in patch if original[key] != updated.model_dump()[key]}
        changed_targets = [t for t in s.requirements.targets if t not in updated.targets]
        changed_targets += [t for t in updated.targets if t not in s.requirements.targets]
        s.requirements = updated
        for key in changed:
            s.requirement_turns[key] = action.turn_id
        substantive = {key for key in changed if not key.endswith("_answered") and key != "targets"}
        affected = [
            key
            for key in s.meals
            if substantive or any(applies(t.scope, self.slot(key)) for t in changed_targets)
        ]
        return self.changed_requirements(affected)

    def on_preference(self, action: PreferenceAction) -> tuple[str, bool]:
        s = self.state
        if action.scope is None:
            return self.say(
                "Does that apply generally, or just to this day/meal?",
                "זה חל על כל התפריט או רק על היום או הארוחה הזאת?",
            ), True
        self.validate_scope(action.scope)
        previous = next((p for p in s.preferences if p.id == action.id), None)
        if previous and all(
            getattr(previous, key) == getattr(action, key)
            for key in ("kind", "text", "terms", "scope", "active")
        ):
            return "Preference unchanged", False
        old_scope = previous.scope if previous else None
        s.preferences = [p for p in s.preferences if p.id != action.id]
        s.preferences.append(Preference(**action.model_dump()))
        affected = [
            key
            for key in s.meals
            if applies(action.scope, self.slot(key))
            or (old_scope is not None and applies(old_scope, self.slot(key)))
        ]
        return self.changed_requirements(affected)

    def confirm_summary(self) -> tuple[str, bool]:
        s = self.state
        if s.pending and s.pending.kind in ("revisit", "replacement"):
            raise TransitionError("Resolve the earlier-meal decision first")
        missing = s.requirements.missing()
        if not s.slots or missing:
            raise TransitionError(
                "Collect the framework and missing answers first: " + ", ".join(missing)
            )
        if s.summary_approved == s.requirements_version:
            return "The current summary is already approved", False
        self.pending("summary")
        return summary(s) + "\n" + self.say(
            "Is this correct, or would you like to add or change anything?",
            "האם זה נכון, או שתרצה להוסיף או לשנות משהו?",
        ), True

    def affected_text(self, keys) -> str:
        s = self.state
        return "\n".join(
            f"- {label(s, self.slot(key).day)} / {label(s, self.slot(key).label)}: {label(s, s.meals[key].name)}"
            for key in keys
        )

    def on_show_plan(self, action: ShowPlanAction) -> tuple[str, bool]:
        s = self.state
        if not s.meals:
            raise TransitionError("Prepare a meal before displaying its details")
        if action.language:
            s.language = action.language
        prepare_display(s, self.language_provider)
        if action.view == "shopping":
            return shopping_text(shopping_list(s), hebrew=s.language == "he"), True
        if action.view == "recipes":
            return recipes_text(s), True
        if action.view == "menu":
            return menu(s), True
        return outputs(s), True

    def on_suggest_edit(self, action: SuggestEditAction) -> tuple[str, bool]:
        s = self.state
        dish = action.suggestion
        key = dish.slot_id
        if key not in s.meals or not dish.name.strip() or any(not v.strip() for v in dish.sides):
            raise TransitionError("Identify one existing meal and its proposed dish")
        previous = s.pending
        review = previous.previous_review if previous else None
        if previous and previous.kind == "revisit":
            review = "revisit"
        elif previous and previous.kind == "replacement":
            review = "replacement"
        if review and previous and set(previous.meals) != {key}:
            raise TransitionError("Confirm the scope of earlier meals before proposing a change")
        if s.replacement or (
            not review
            and (
                s.summary_approved != s.requirements_version
                or (previous and previous.kind not in ("menu", "meal_change"))
            )
        ):
            raise TransitionError("Resolve the outstanding decision first")
        pending = self.pending("meal_change", {key: s.meals[key].version})
        pending.previous_review = review
        pending.id += f"-{action.turn_id}"
        pending.suggestion = dish
        return self.suggestion_text() + "\n" + self.say(
            "Approve this meal or tell me what to change.",
            "אפשר לאשר את הארוחה או לכתוב מה לשנות.",
        ), True

    def suggestion_text(self) -> str:
        pending = self.state.pending
        if not pending or not pending.suggestion:
            raise TransitionError("No meal change is awaiting approval")
        dish = pending.suggestion
        slot = self.slot(dish.slot_id)
        parts = [dish.name, *dish.sides]
        return f"{label(self.state, slot.day)} / {label(self.state, slot.label)} — " + " + ".join(
            label(self.state, p) for p in parts
        )

    def approval_message(self, meal_id: Optional[str] = None) -> Optional[str]:
        s = self.state
        pending = s.pending
        if not pending or pending.kind not in ("meal_change", "menu"):
            return None
        if meal_id is not None and (pending.kind != "menu" or meal_id not in pending.meals):
            return None
        if pending.kind == "meal_change":
            return (
                self.say("I approve this change. ", "אני מאשר את השינוי. ") + self.suggestion_text()
            )
        keys = [meal_id] if meal_id is not None else list(pending.meals)
        if not keys or any(
            c.hard and c.outcome == "fails" for key in keys for c in s.meals[key].checks
        ):
            return None
        names = [
            f"{label(s, self.slot(key).day)} / {label(s, self.slot(key).label)} — {label(s, s.meals[key].name)}"
            for key in keys
        ]
        return self.say("I approve ", "אני מאשר את ") + ", ".join(names)

    def on_decision(self, action: DecisionAction) -> tuple[str, bool]:
        s = self.state
        pending = s.pending
        if (
            pending is None
            or action.target != pending.id
            or action.revision != pending.revision
            or action.turn_id <= pending.created_turn
        ):
            raise TransitionError(
                "No matching current decision was shown before this user response"
            )
        if any(
            key not in s.meals or s.meals[key].version != version
            for key, version in pending.meals.items()
        ):
            raise TransitionError("Proposal changed; show the current version before asking again")
        allowed = {
            "summary": {"approve", "reject"},
            "menu": {"approve", "reject"},
            "meal_change": {"approve", "reject"},
            "revisit": {"revisit", "reject"},
            "replacement": {"delegate", "choose", "reject"},
            "recipe_options": {"choose", "reject"},
        }
        if action.decision not in allowed[pending.kind]:
            raise TransitionError(
                "Revisiting a meal is separate from delegating replacement selection"
            )
        approved_keys = pending.meals
        if action.meal_id is not None:
            if (
                pending.kind != "menu"
                or action.decision != "approve"
                or action.meal_id not in pending.meals
                or action.mode is not None
            ):
                raise TransitionError("Approve only a meal in the current proposal")
            approved_keys = {action.meal_id: pending.meals[action.meal_id]}
        if action.mode is not None:
            if pending.kind != "menu" or action.decision != "approve":
                raise TransitionError("Only a menu approval may include a continuation mode")
            self.on_mode(ModeAction(turn_id=action.turn_id, quote=action.quote, mode=action.mode))
        if action.dishes is not None and (
            pending.kind != "summary" or action.decision != "approve"
        ):
            raise TransitionError("Only a summary approval may include the first draft")
        if action.option_choices and (
            pending.kind != "recipe_options" or action.decision != "choose"
        ):
            raise TransitionError("Recipe option numbers only apply to a recipe choice")
        s.approvals.append(
            Approval(
                target=pending.id,
                revision=pending.revision,
                turn_id=action.turn_id,
                quote=action.quote,
                decision=action.decision,
                meals=approved_keys,
            )
        )
        s.pending = None
        if pending.kind == "meal_change":
            if action.decision == "reject":
                if pending.previous_review:
                    self.pending(pending.previous_review, pending.meals)
                    return self.affected_text(pending.meals) + "\n" + self.say(
                        "What would you change?", "מה תרצה לשנות?"
                    ), True
                drafts = {k: m.version for k, m in s.meals.items() if not m.approved}
                if drafts:
                    self.pending("menu", drafts)
                return self.say("What would you change?", "מה תרצה לשנות?"), True
            dish = pending.suggestion
            if not dish or set(pending.meals) != {dish.slot_id} or action.choices:
                raise TransitionError("Approve only the displayed change")
            s.replacement = Replacement(
                meals=pending.meals,
                requirements_version=s.requirements_version,
                turn_id=action.turn_id,
                choices={dish.slot_id: dish.name},
            )
            return self.on_propose(
                ProposalAction(dishes=[Dish(**dish.model_dump(), user_named=True)]),
                confirmed_change=True,
            )
        if pending.kind == "recipe_options":
            if action.decision == "reject":
                for key in pending.meals:
                    s.meals[key].recipe_options = []
                    for side in s.meals[key].sides:
                        side.recipe_options = []
                review = {key: meal.version for key, meal in s.meals.items() if not meal.approved}
                self.pending("menu", review)
                return (
                    self.say(
                        "I kept your requested dishes provisional and left unavailable sides empty. No alternative was selected.",
                        "השארתי את המנות שביקשת כהצעות ראשוניות, ואת התוספות שלא נמצאו השארתי ריקות. לא נבחרה חלופה.",
                    )
                    + "\n"
                    + menu(s),
                    True,
                )
            if not action.option_choices or action.choices:
                raise TransitionError("Choose at least one listed recipe")
            available: dict[str, tuple[str, str, list[RecipeOption]]] = {}
            for key in pending.meals:
                meal = s.meals[key]
                if meal.recipe_options:
                    available[key] = (key, "main", meal.recipe_options)
                for side in meal.sides:
                    if side.recipe_options:
                        available[f"{key}::{side.id}"] = (key, side.id, side.recipe_options)
            if not set(action.option_choices) <= set(available):
                raise TransitionError("Choose only a listed recipe component")
            selected: list[Dish] = []
            choices: dict[str, str] = {}
            chosen_by_meal: dict[str, dict[str, RecipeOption]] = {}
            for key, number in action.option_choices.items():
                meal_key, component_id, options = available[key]
                if number < 1 or number > len(options):
                    raise TransitionError("That recipe option is no longer available")
                chosen_by_meal.setdefault(meal_key, {})[component_id] = options[number - 1]
            for meal_key, chosen in chosen_by_meal.items():
                old = s.meals[meal_key]
                main_option = chosen.get("main")
                name = main_option.name if main_option else old.name
                recipe_id = (
                    main_option.id
                    if main_option
                    else (old.source_recipe.id if old.source_recipe else None)
                )
                sides = [side.name for side in old.sides]
                for component_id, option in chosen.items():
                    if component_id == "main":
                        continue
                    side_index = next(
                        (i for i, side in enumerate(old.sides) if side.id == component_id), None
                    )
                    if side_index is None:
                        raise TransitionError("That side option is no longer available")
                    sides[side_index] = option.name
                selected.append(
                    Dish(
                        slot_id=meal_key,
                        name=name,
                        description=old.description,
                        tags=old.tags,
                        recipe_id=recipe_id,
                        sides=sides,
                        user_named=True,
                    )
                )
                choices[meal_key] = name
            s.replacement = Replacement(
                meals={key: pending.meals[key] for key in choices},
                requirements_version=s.requirements_version,
                turn_id=action.turn_id,
                choices=choices,
            )
            result, stop = self.on_propose(ProposalAction(dishes=selected))
            remaining = {
                key: s.meals[key].version
                for key in pending.meals
                if s.meals[key].recipe_options
                or any(side.recipe_options for side in s.meals[key].sides)
            }
            if remaining:
                self.pending("recipe_options", remaining)
                return result + "\n" + self.recipe_option_prompt(remaining) + "\n" + menu(s), True
            return result, stop
        if action.decision == "reject":
            s.replacement = None
            message = self.say(
                "Kept the current choices. What would you like to change or plan next?",
                "הבחירות נשארו כפי שהן. מה תרצה לשנות או לתכנן עכשיו?",
            )
            if pending.kind in ("revisit", "replacement"):
                message += "\n" + (outputs(s) if self.complete() else menu(s))
            return message, True
        if pending.kind == "summary":
            s.summary_approved = s.requirements_version
            if action.dishes is not None:
                return self.on_propose(ProposalAction(dishes=action.dishes))
            return "Summary approved", False
        if pending.kind == "menu":
            for key in approved_keys:
                s.meals[key].approved_version = s.meals[key].version
                s.selected_meals[key] = s.meals[key].model_copy(deep=True)
            remaining = {k: v for k, v in pending.meals.items() if k not in approved_keys}
            if remaining:
                self.pending("menu", remaining)
                return self.say(
                    "Meal approved. Review the remaining meals.",
                    "הארוחה אושרה. אפשר להמשיך לבדיקת שאר הארוחות.",
                ) + "\n" + menu(s), True
            return self.after_menu_approval()
        if pending.kind == "revisit":
            self.pending("replacement", pending.meals)
            return (
                self.affected_text(pending.meals)
                + "\n"
                + self.say(
                    "What should replace these meals, or may I choose replacements for this list?",
                    "מה להציע במקום הארוחות האלה, או שאוכל לבחור עבורך?",
                ),
                True,
            )
        if action.decision == "choose":
            if set(action.choices) != set(pending.meals):
                raise TransitionError("Specify replacements for exactly the listed meals")
            if any(
                name.casefold() not in action.quote.casefold() for name in action.choices.values()
            ):
                raise TransitionError(
                    "Replacement choices must come from the user's actual response"
                )
        s.replacement = Replacement(
            meals=pending.meals,
            requirements_version=s.requirements_version,
            turn_id=action.turn_id,
            choices=action.choices,
            delegated=action.decision == "delegate",
        )
        return "Replacement selection authorized for listed meals only", False

    def after_menu_approval(self) -> tuple[str, bool]:
        s = self.state
        s.calibrated = True
        if self.complete():
            return outputs(s), True
        if s.mode is None and len(self.days()) > 1:
            return self.say(
                "Continue one day at a time, or see the remaining days together?",
                "להמשיך יום אחר יום, או להציג את כל הימים הנותרים יחד?",
            ), True
        return "Menu selection approved; technical checks remain separate", False

    def on_edit(self, action: EditAction) -> tuple[str, bool]:
        if not action.exclusions.keys() <= action.choices.keys():
            raise TransitionError("Exclusions must apply to a named replacement")
        if not action.choices or any(key not in self.state.meals for key in action.choices):
            raise TransitionError("An edit must identify existing meals")
        if any(
            not name.strip() or name.casefold() not in action.quote.casefold()
            for name in action.choices.values()
        ):
            raise TransitionError(
                "Use suggest_edit to show the full proposed dish for confirmation when the "
                "current quote lacks its full name. Never ask the user to type it again."
            )
        summary_was_current = self.state.summary_approved == self.state.requirements_version
        for key, terms in action.exclusions.items():
            if not terms or any(not term.strip() for term in terms):
                raise TransitionError("Specify the excluded ingredients")
            self.on_preference(
                PreferenceAction(
                    id=f"edit-{action.turn_id}-{key}",
                    kind="exclude",
                    terms=terms,
                    text=action.quote,
                    scope=Scope(kind="meal", id=key),
                    turn_id=action.turn_id,
                    quote=action.quote,
                )
            )
        # The explicit edit authorizes this slot's exclusion for the same replacement.
        # An unrelated outstanding summary still requires its own approval.
        if action.exclusions and summary_was_current:
            self.state.summary_approved = self.state.requirements_version
        self.state.replacement = Replacement(
            meals={key: self.state.meals[key].version for key in action.choices},
            requirements_version=self.state.requirements_version,
            turn_id=action.turn_id,
            choices=action.choices,
        )
        self.state.pending = None
        if action.apply_now or action.exclusions:
            return self.on_propose(
                ProposalAction(dishes=[Dish(slot_id=k, name=v) for k, v in action.choices.items()])
            )
        return "Explicit user replacements recorded", False

    def on_mode(self, action: ModeAction) -> tuple[str, bool]:
        if len(self.days()) <= 1:
            raise TransitionError("One day/meal does not need a continuation mode")
        self.state.mode = action.mode
        return "Continuation mode updated", False

    def slot(self, key: str) -> Slot:
        for slot in self.state.slots:
            if slot.id == key:
                return slot
        raise TransitionError("Unknown meal ID")

    def days(self) -> list[str]:
        return list(dict.fromkeys(s.day for s in self.state.slots))

    def complete(self) -> bool:
        return bool(self.state.slots) and all(
            slot.id in self.state.meals and self.state.meals[slot.id].approved
            for slot in self.state.slots
        )

    def proposal_scope(self) -> set[str]:
        s = self.state
        if not s.calibrated:
            return {slot.id for slot in s.slots if slot.day == self.days()[0]}
        if len(self.days()) > 1 and s.mode is None:
            raise TransitionError("Ask for the continuation mode")
        remaining = [
            slot for slot in s.slots if slot.id not in s.meals or not s.meals[slot.id].approved
        ]
        if s.mode == "together":
            return {slot.id for slot in remaining}
        return (
            {slot.id for slot in remaining if slot.day == remaining[0].day} if remaining else set()
        )

    def derived(self, meal: Meal, slot: Slot) -> None:
        # Clear stale values before every calculation, including failed tool calls.
        meal.nutrition = NutritionResult(status="missing_data")
        meal.prices = PriceResult(status="missing_data")
        if not meal.recipe:
            meal.nutrition = NutritionResult(
                status=meal.recipe_status
                if meal.recipe_status in ("not_connected", "error")
                else "missing_data"
            )
            meal.prices = PriceResult(status=meal.nutrition.status)
            return
        request = MealDataRequest(recipe=meal.recipe.model_copy(deep=True), servings=slot.diners)
        for name, attr, model in (
            ("get_nutrition", "nutrition", NutritionResult),
            ("get_prices", "prices", PriceResult),
        ):
            try:
                raw = getattr(self.tools, name)(request.model_copy(deep=True))
                value = model.model_validate(raw)
            except RecordingError:
                raise
            except Exception:
                value = model(status="error")
            setattr(meal, attr, value)

    def develop(self, dish: Dish, other_names: Counter, *, exact_choice: bool = False) -> Meal:
        s = self.state
        slot = self.slot(dish.slot_id)
        old = s.meals.get(slot.id)
        meal = Meal(
            slot_id=slot.id,
            name=dish.name,
            description=dish.description,
            tags=dish.tags,
            sides=[MealSide(id=f"side-{i}", name=name) for i, name in enumerate(dish.sides, 1)],
            version=old.version + 1 if old else 1,
        )
        catalog_name = lookup(dish.name, s)
        user_named = exact_choice or dish.user_named or bool(HE.search(dish.name))
        if HE.search(catalog_name):
            meal.recipe_status = "not_found"
            meal.description = self.say(
                "Please clarify the dish or its main ingredients.",
                "לא הצלחתי לזהות את המנה. אפשר לפרט מהם המרכיבים העיקריים?",
            )
            self.derived(meal, slot)
            return meal
        query = RecipeQuery(
            dish=catalog_name,
            slot=slot,
            requirements=s.requirements,
            scoped_preferences=[
                p.text for p in s.preferences if p.active and applies(p.scope, slot)
            ],
        )
        try:
            result = RecipeResult.model_validate(
                self.tools.search_recipes(query.model_copy(deep=True))
            )
        except RecordingError:
            raise
        except Exception:
            result = RecipeResult(status="error")
        meal.recipe_status = result.status
        if result.status in ("ok", "missing_data") and result.recipes:
            candidates = [
                r for r in result.recipes if dish.recipe_id is None or r.id == dish.recipe_id
            ]
            if not candidates:
                raise TransitionError("Selected recipe ID was not returned by the recipe tool")
            limit = repetition_limit(s)

            def repeats(recipe):
                return limit is not None and other_names[dish_key(recipe.name)] >= limit

            if not user_named:
                candidates.sort(key=repeats)
            options: list[RecipeOption] = []
            for recipe in candidates:
                exact_match = dish_key(recipe.name) == dish_key(catalog_name)
                if user_named and not exact_match:
                    if repeats(recipe):
                        continue
                    candidate = meal.model_copy(
                        update={
                            "name": recipe.name,
                            "recipe": scale_recipe(recipe, slot.diners),
                            "tags": [],
                        }
                    )
                    if any(
                        c.outcome == "fails" and (c.hard or c.name == "dislikes")
                        for c in check_meal(s, candidate, slot)
                    ):
                        continue
                    if all(dish_key(option.name) != dish_key(recipe.name) for option in options):
                        options.append(
                            RecipeOption(
                                id=recipe.id,
                                name=recipe.name,
                                source=recipe.source.name,
                                ingredients_complete=recipe.ingredients_complete,
                                allergens_complete=recipe.allergens_complete,
                                component_id="main",
                            )
                        )
                    continue
                if repeats(recipe) and not exact_match:
                    continue
                tags = dish.tags if exact_match else []
                candidate = meal.model_copy(
                    update={"name": recipe.name, "recipe": recipe, "tags": tags}
                )
                if (not user_named or recipe.id.startswith("local:")) and any(
                    c.outcome == "fails" and (c.hard or c.name == "dislikes")
                    for c in check_meal(s, candidate, slot)
                ):
                    continue
                meal.source_recipe = recipe.model_copy(deep=True)
                meal.recipe = scale_recipe(meal.source_recipe, slot.diners)
                meal.tags = tags
                if not exact_match:
                    meal.description = self.say(
                        f"Closest suitable recipe found for “{dish.name}”.",
                        f"המתכון המתאים הקרוב ביותר ל־{dish.name}.",
                    )
                meal.name = recipe.name
                break
            if meal.recipe is None:
                meal.recipe_status = "not_found"
                meal.recipe_options = options[:5]
                meal.description = self.say(
                    "No compatible recipe was found for this dish.",
                    "לא נמצא מתכון מתאים למנה הזאת.",
                )

        for side in meal.sides:
            side_query = RecipeQuery(
                dish=lookup(side.name, s),
                slot=slot,
                requirements=s.requirements,
                scoped_preferences=[
                    p.text for p in s.preferences if p.active and applies(p.scope, slot)
                ],
            )
            if HE.search(side_query.dish):
                continue
            try:
                side_result = RecipeResult.model_validate(
                    self.tools.search_recipes(side_query.model_copy(deep=True))
                )
            except RecordingError:
                raise
            except Exception:
                side_result = RecipeResult(status="error")
            side.recipe_status = side_result.status
            if side_result.status not in ("ok", "missing_data") or not side_result.recipes:
                continue
            exact_side = next(
                (r for r in side_result.recipes if dish_key(r.name) == dish_key(side_query.dish)),
                None,
            )
            if exact_side is not None:
                side.recipe = scale_recipe(exact_side, slot.diners)
                side.recipe_status = side_result.status
                continue
            side_options: list[RecipeOption] = []
            for recipe in side_result.recipes:
                candidate_recipe = scale_recipe(recipe, slot.diners)
                candidate_base = (
                    meal.recipe.model_copy(deep=True) if meal.recipe else candidate_recipe
                )
                if meal.recipe:
                    candidate_base.ingredients.extend(candidate_recipe.ingredients)
                candidate = meal.model_copy(update={"recipe": candidate_base})
                if any(
                    c.outcome == "fails" and (c.hard or c.name == "dislikes")
                    for c in check_meal(s, candidate, slot)
                ):
                    continue
                if all(dish_key(option.name) != dish_key(recipe.name) for option in side_options):
                    side_options.append(
                        RecipeOption(
                            id=recipe.id,
                            name=recipe.name,
                            source=recipe.source.name,
                            ingredients_complete=recipe.ingredients_complete,
                            allergens_complete=recipe.allergens_complete,
                            component_id=side.id,
                        )
                    )
                if len(side_options) == 5:
                    break
            side.recipe_options = side_options

        if meal.recipe is not None:
            meal.recipe = meal.recipe.model_copy(deep=True)
            side_recipes = [side.recipe for side in meal.sides if side.recipe is not None]
            if side_recipes:
                meal.recipe.dietary_tags_complete = meal.recipe.dietary_tags_complete and all(
                    side_recipe.dietary_tags_complete for side_recipe in side_recipes
                )
                supported_tags = {tag.casefold() for tag in meal.recipe.dietary_tags}
                for side_recipe in side_recipes:
                    supported_tags &= {tag.casefold() for tag in side_recipe.dietary_tags}
                meal.recipe.dietary_tags = sorted(supported_tags)
                # Never present a main-only duration as covering the selected sides.
                components = [meal.recipe, *side_recipes]
                totals = [r.total_minutes for r in components]
                active = [r.active_minutes for r in components]
                meal.recipe.total_minutes = (
                    sum(t or 0 for t in totals) if None not in totals else None
                )
                meal.recipe.active_minutes = (
                    sum(t or 0 for t in active) if None not in active else None
                )
                meal.recipe.timing_servings = None
            for side in meal.sides:
                if side.recipe is not None:
                    meal.recipe.ingredients_complete = (
                        meal.recipe.ingredients_complete and side.recipe.ingredients_complete
                    )
                    meal.recipe.allergens_complete = (
                        meal.recipe.allergens_complete and side.recipe.allergens_complete
                    )
                    meal.recipe.ingredients.extend(
                        ingredient.model_copy(deep=True) for ingredient in side.recipe.ingredients
                    )
        if (
            meal.recipe
            and meal.recipe.id.startswith("local:")
            and all(
                side.recipe is None or side.recipe.id.startswith("local:") for side in meal.sides
            )
        ):
            # Timings are kitchen estimates. Keep them out of verified time checks.
            meal.model_estimate = ModelEstimate(
                from_local_table=True,
                active_minutes=meal.recipe.active_minutes,
                total_minutes=meal.recipe.total_minutes,
            )
            meal.recipe.timing_servings = None
        self.derived(meal, slot)
        if meal.model_estimate and meal.nutrition.total and meal.nutrition.total.complete:
            if not meal.nutrition.total.basis_verified:
                meal.model_estimate.total_kcal = meal.nutrition.total.kcal
        return meal

    def on_propose(
        self, action: ProposalAction, *, confirmed_change: bool = False
    ) -> tuple[str, bool]:
        s = self.state
        keys = {dish.slot_id for dish in action.dishes}
        if len(keys) != len(action.dishes):
            raise TransitionError("Duplicate proposal slots")
        grant = s.replacement
        if grant:
            if (
                grant.requirements_version != s.requirements_version
                or keys != set(grant.meals)
                or any(s.meals[k].version != version for k, version in grant.meals.items())
            ):
                raise TransitionError(
                    "Replacement authorization is stale or outside the listed scope"
                )
            if not grant.delegated and any(
                grant.choices.get(d.slot_id) != d.name for d in action.dishes
            ):
                raise TransitionError("Use the user's explicit replacement choices")
        else:
            if s.summary_approved != s.requirements_version:
                raise TransitionError(
                    "The current requirements summary needs actual user confirmation"
                )
            if s.pending and s.pending.kind != "menu":
                raise TransitionError("Resolve the pending decision first")
            if keys != self.proposal_scope():
                raise TransitionError(
                    "Propose exactly the requested first/next day or agreed remaining group"
                )
            if any(key in s.meals and s.meals[key].approved for key in keys):
                raise TransitionError(
                    "Earlier approved meals require explicit replacement authorization"
                )
        prepare_search(
            s, [name for d in action.dishes for name in [d.name, *d.sides]], self.language_provider
        )
        previous = {key: s.meals[key].name for key in keys if key in s.meals}
        was_approved = {key: s.meals[key].approved for key in keys if key in s.meals}
        other_names = Counter(dish_key(m.name) for key, m in s.meals.items() if key not in keys)
        for dish in action.dishes:
            meal = self.develop(dish, other_names, exact_choice=bool(grant and not grant.delegated))
            s.meals[dish.slot_id] = meal
            other_names[dish_key(meal.name)] += 1
        if self.estimate_provider is not None:
            estimate_missing_recipe_data(
                self.estimate_provider,
                self.tools,
                [s.meals[dish.slot_id] for dish in action.dishes],
                self.recorder,
                s.turns[-1].id if s.turns else None,
            )
        prepare_display(s, self.language_provider)
        s.revision += 1
        recheck(s)
        s.replacement = None
        changes = [
            f"{label(s, self.slot(key).day)} / {label(s, self.slot(key).label)}: "
            f"{label(s, previous.get(key, '—'))} → {label(s, s.meals[key].name)}"
            for key in sorted(keys)
        ]
        s.changes += changes
        if grant:
            known_conflict = any(
                c.hard and c.outcome == "fails" for key in keys for c in s.meals[key].checks
            )
            known_conflict = known_conflict or any(
                c.hard and c.outcome == "fails"
                for day, day_checks in daily_checks(s).items()
                if day in {self.slot(k).day for k in keys}
                for c in day_checks
            )
            for key in keys:
                unresolved_options = bool(s.meals[key].recipe_options) or any(
                    side.recipe_options for side in s.meals[key].sides
                )
                if (
                    (was_approved.get(key) or confirmed_change)
                    and not known_conflict
                    and not unresolved_options
                ):
                    s.meals[key].approved_version = s.meals[key].version
                    s.selected_meals[key] = s.meals[key].model_copy(deep=True)
            s.approvals.append(
                Approval(
                    target="replacement",
                    revision=s.revision,
                    turn_id=grant.turn_id,
                    quote=s.turns[grant.turn_id - 1].text,
                    decision="delegate" if grant.delegated else "choose",
                    meals={key: s.meals[key].version for key in keys},
                )
            )
            if all(s.meals[key].approved for key in keys):
                if confirmed_change and not all(was_approved.values()):
                    remaining = {k: m.version for k, m in s.meals.items() if not m.approved}
                    if remaining:
                        self.pending("menu", remaining)
                    else:
                        result, stop = self.after_menu_approval()
                        return "\n".join(changes) + "\n" + result, stop
                return "\n".join(changes) + "\n" + (
                    outputs(s) if self.complete() else menu(s)
                ), True
        # Keep untouched drafts available for review alongside the edited dinner.
        review = {key: meal.version for key, meal in s.meals.items() if not meal.approved}
        alternatives = {
            key: s.meals[key].version
            for key in keys
            if s.meals[key].recipe_options
            or any(side.recipe_options for side in s.meals[key].sides)
        }
        if alternatives:
            self.pending("recipe_options", alternatives)
            return self.recipe_option_prompt(alternatives) + "\n" + menu(s), True
        self.pending("menu", review)
        return "\n".join(changes) + "\n" + menu(s) + "\n" + self.say(
            "What suits you, and what would you change? You can approve this proposal.",
            "מה מתאים לך ומה תרצה לשנות? אפשר גם לאשר את ההצעה.",
        ), True

    def recipe_option_prompt(self, meals: dict[str, int]) -> str:
        s = self.state
        requests = ", ".join(
            label(s, component)
            for key in meals
            for component in [
                *([s.meals[key].name] if s.meals[key].recipe_options else []),
                *[side.name for side in s.meals[key].sides if side.recipe_options],
            ]
        )
        if s.language == "he":
            if "בשר" in requests and "טחינה" in requests and "פיתה" in requests:
                return (
                    "איזה בשר להוסיף לפיתה עם הטחינה? אפשר לבחור בהצעה שלמטה או לכתוב סוג בשר אחר."
                )
            return (
                f"לא מצאתי מתכון תואם ל־{requests}. אפשרויות המתכון שמצאתי מופיעות למטה. "
                "אלה מנות או תוספות אחרות. בחר אפשרות רק אם היא מתאימה לך; אפשר להשאיר "
                "תוספת ריקה."
            )
        return (
            f"I couldn't find a matching recipe for {requests}. The recipe options I found are "
            "listed below. They are different dishes or sides. Choose one only if it suits you; "
            "you can leave an unavailable side empty."
        )

    def update_stage(self) -> None:
        s = self.state
        if s.pending:
            s.stage = s.pending.kind
        elif s.requirements.missing() or not s.slots:
            s.stage = "collect"
        elif s.summary_approved != s.requirements_version:
            s.stage = "confirm_summary"
        elif self.complete():
            s.stage = "complete"
        elif s.calibrated and len(self.days()) > 1 and s.mode is None:
            s.stage = "continuation"
        else:
            s.stage = "planning"


def action_contracts() -> dict:
    return {key: model.model_json_schema() for key, model in ACTION_MODELS.items()}
