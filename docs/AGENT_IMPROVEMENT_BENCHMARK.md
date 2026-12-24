# Nutrition planner agent improvement benchmark

## Purpose

This benchmark turns the December pilot's reported agent failures into repeatable, credential-free
regression checks. It covers response-language guidance, repeated discovery questions, corrections,
user priorities, meal repetition, and approximate targets. The tests use the production prompt,
state manager, and constraint checker; they do not call a live model or recipe service.

## Pilot baseline

The pilot report describes the following baseline evidence:

| Failure area | Pilot evidence or identified gap |
| --- | --- |
| Conversation effort | Agent A needed 10 and 18 turns before showing the first meal; Agent B needed 1 and 2. |
| Corrections | Judge and researcher labels agreed in 1 of 3 correction cases. One user repeated a request before it was considered applied. |
| Priorities | Taste was the top priority for both participants; the judge could determine whether it was met in only 1 of 4 sessions. |
| Variety | 24 of 28 proposed meals were replaced with closest database matches, leaving 5 distinct dishes. The pilot did not define an acceptable repetition threshold. |
| Language | One participant used Hebrew. The current agent prompt required English, so bilingual behavior was not specified. |
| Approximate targets | The pilot proposed allowing ±10% for “about” targets; that tolerance was not implemented in the checker. |

The pilot had two participants. These observations are a motivating baseline, not a statistically
reliable performance estimate.

## Regression checks and current result

| Gate | Test | Result after changes | What it proves |
| --- | --- | --- | --- |
| Language and discovery | `test_agent_matches_user_language_and_reuses_already_given_answers` | Pass | The production prompt directs the agent to use Hebrew or English as the user does, reuse supplied answers, and combine discovery questions. |
| Corrections and priorities | `test_agent_keeps_priorities_current_and_reports_correction_results` | Pass | The prompt requires current priorities, mid-session updates, visible correction results, and an explanation when a correction cannot be applied. |
| User-defined variety | `test_agent_collects_user_defined_variety_without_a_fixed_rotation_rule` | Pass | The prompt collects an explicit per-dish occurrence cap without imposing a fixed menu rotation. |
| Priority state | `test_priority_can_change_mid_session_and_is_sent_to_recipe_search` | Pass | A changed priority invalidates the old summary approval, appears in the new summary, and reaches the recipe-search request. |
| Variety enforcement | `test_user_defined_per_dish_occurrence_cap_is_checked` | Pass | The production checker marks a menu over the user's chosen repetition cap. |
| “About” tolerance | `test_approximate_target_uses_explicit_ten_percent_tolerance` | Pass | Values at ±10% pass as a soft preference; values beyond that band fail as a soft preference. |

Run the focused benchmark with:

```powershell
.venv\Scripts\python -m pytest -q tests/test_pilot_improvement_benchmark.py tests/test_state.py tests/test_checks_outputs.py
```

Run the full regression suite with:

```powershell
.venv\Scripts\python -m pytest -q
```

## Interpretation and limits

The deterministic gates show that the application now stores and propagates priorities, checks a
user-selected variety cap, and evaluates approximate targets with the requested tolerance. Prompt
gates show the intended conversational behavior is specified and protected from accidental removal.
They do not establish that a live model will always follow those instructions, that users will need
fewer turns, or that users will judge corrections and priorities as successful. Those outcomes need
consented live sessions with the same tasks and measures as the pilot. No real-user performance
improvement is claimed by this benchmark.
