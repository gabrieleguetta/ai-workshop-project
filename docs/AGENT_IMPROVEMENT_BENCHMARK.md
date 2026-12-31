# Nutrition Planner pilot improvement benchmark

The December pilot recorded four sessions with two participants. The planner needed 10 and 18
user turns to show a meal, compared with 1 and 2 for plain chat. In the weekly planner session,
recipe substitution left five distinct dishes across 28 slots. The human and model labels agreed
on one of three correction cases. None of the four sessions had recorded whole-menu acceptance.
One participant wrote in Hebrew. These observations motivated the scenarios below.

The live comparison covers four browser sessions and a focused Luna follow-up.
[Live results](LIVE_AGENT_BENCHMARK_RESULTS.md) · [Tester prompt](NUTRITION_PLANNER_TEST_AGENT_PROMPT.md)

## Results

We ran the same nine scenario cases on the latest shared pilot code (`537afa2`), the initial
patch applied on that base (`d067d3e`), and the candidate for this PR. The cases use scripted
structured model actions and controlled recipe results at the application's existing boundaries.
They exercise the real agent, state transitions, recipe selection, checks and local HTTP handlers.

| Scenario | Shared pilot | Initial patch | Candidate |
| --- | --- | --- | --- |
| First draft with complete required answers, English and Hebrew (2 cases) | Summary blocked on optional answers in both | Same block | Summary at turn 1 and a first-day draft at turn 2 in both |
| Missing allergy answer | Asked for allergies before proposing | Pass | Pass |
| Variety across two days with no repeats requested | 1 distinct dish in 4 slots | 1 in 4 | 4 in 4 |
| Scoped exclusion when first recipe includes egg | Selected egg toast | Selected egg toast | Selected bean toast and calculated its data |
| Named dinner correction when search has only a different dish | Changed it to the search match | Same substitution | Preserved the requested dish as provisional, kept lunch, logged the result |
| About 500 kcal | Passed 551 kcal | Failed 551 kcal | Failed 551 kcal, passed 550 kcal, preserved unknown data |
| Current four-meal menu acceptance in Planner and Plain chat (2 cases) | Acceptance endpoint absent in both modes | Endpoint absent | Stale revision rejected, one acceptance logged, session finished in both modes |
| **Passing cases** | **1 / 9** | **2 / 9** | **9 / 9** |

The wider regression suite also checks that a changed priority is saved and sent to recipe
search, that a numeric variety limit is reported, that the ±10% endpoints are inclusive, and
that incompatible budget units and incomplete recipe evidence remain unverified.
The full suite passed **226 tests** at the original benchmark checkpoint. Ruff lint, formatting
for the changed Python files, mypy and JavaScript syntax checks passed at that checkpoint.

## Local follow-on regression checks

After the focused Luna run, we added explicit coverage for the three remaining recipe gaps:

| Failure case | Expected behavior | Automated evidence |
| --- | --- | --- |
| User names a main dish that has no exact catalog recipe on the initial proposal | Keep the requested name provisional and offer only actual catalog alternatives; accept a chosen result only after the user selects it | `test_initial_user_named_dish_offers_catalog_alternatives` |
| A requested side is absent or mismatched | Search the side separately; offer real alternatives and include a chosen side in recipe and shopping data, or leave it empty after rejection | `test_missing_side_offers_real_alternative_and_can_be_left_empty` |
| A retrieved recipe has no complete calorie or price data | Ask the LLM for best-effort totals in kcal and ILS, label them as AI estimates, and keep checks unverified; batch plans so later meals are not skipped | `test_llm_guesses_missing_kcal_and_ils_cost_without_turning_them_into_evidence` and `test_llm_estimates_are_batched_without_skipping_later_meals` |

The latest local suite passed **240 tests**. Ruff, mypy, JavaScript syntax and `git diff
--check` passed. These are stubbed-tool regression tests. The local live run could not start:
the planner reported that Codex is not signed in. No Luna session was recorded for these changes.

## Run the benchmark

Install the project's development dependencies, then run these commands from the repository root.

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q tests/test_pilot_improvement_benchmark.py
python -m pytest -q
```

To reproduce the before results, open a separate checkout of each comparison commit, copy
only the candidate's `tests/test_pilot_improvement_benchmark.py` into that checkout's `tests`
directory, and run the same focused pytest command. Keep the baseline's application code,
test helpers and dependencies in place. Each case shows the failed assertion on the older build.

## What to measure in the next live session

Repeat a two-day lunch-and-dinner task in English and Hebrew with the same model on each build.
Record user turns before the first actual meal, repeated questions, the first response to each
correction, distinct dishes after recipe lookup, and elapsed time to explicit acceptance.
Check the user's top priority against their feedback and review unknown targets separately.
Use the new correction events and acceptance timestamps to cross-check the transcript.

The two-turn result above uses scripted actions. The live reports also measure what the planner did when a user combined approval and a correction in one reply.


## Hebrew workflow follow-on (31 December 2026)

A six-turn live local Planner session covered a five-lunch request in Hebrew, approval, a Tuesday meal replacement, and a combined full-recipe and shopping-list request. The changed meal resolved to a recipe, the rest of the plan remained available, and the final Hebrew response included ingredient quantities, instructions, calories, ILS costs and prep times. The session report records the evidence and limits: [Hebrew workflow live session](live-runs/hebrew-workflow-2026-12-31.md).

The updated local suite passed **304 tests**. The seven Hebrew workflow regressions and a headless browser smoke check passed. Luna could not repeat the live task because its account hit the usage limit, so the result is one live observation; a repeated live-agent result and exhaustive functionality parity remain unmeasured. Numeric values were checked for presence and labeling, not independently validated for accuracy.
