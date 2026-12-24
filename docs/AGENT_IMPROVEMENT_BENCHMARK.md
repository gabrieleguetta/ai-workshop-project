# Nutrition Planner pilot improvement benchmark

The December pilot recorded four sessions with two participants. The planner needed 10 and 18
user turns to show a meal, compared with 1 and 2 for plain chat. In the weekly planner session,
recipe substitution left five distinct dishes across 28 slots. The human and model labels agreed
on one of three correction cases. None of the four sessions had recorded whole-menu acceptance.
One participant wrote in Hebrew. These observations motivated the scenarios below.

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
The full suite passed **226 tests**. Ruff lint, formatting for the changed Python files,
mypy and JavaScript syntax checks passed. The shared questionnaire analysis script has a
pre-existing formatting difference.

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

The two-turn result is for a complete fictional request and a scripted model. Live model
behavior, participant effort and timing still need fresh sessions. Ingredient coverage and
currency conversion remain limited by the existing data sources.
