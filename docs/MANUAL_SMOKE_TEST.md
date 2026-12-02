# A short manual check of the real agent

Open http://127.0.0.1:8765 after running `scripts/start_planner.ps1`. Start a **New session**.
Use this four-interaction check before a presentation. Its target is under two minutes of model
and recipe time; reading and typing add your own time. It is separate from the paced five-minute
class demonstration. Do not approve a summary that differs from what you requested.

## 1. Paste this opening message

```text
Plan Monday lunch and dinner for two adults. No allergies, dietary restrictions, exclusions, or dislikes. We like Mediterranean food, Shakshuka, and chicken salad. No calorie or cooking-time target. Budget: at most 100 ILS for both planned meals together and both adults combined, based on consumed ingredients. Repeats are fine; no leftovers or batch cooking. Use Shakshuka for lunch and Chicken Quinoa Greek Salad for dinner. First show the requirements summary for my confirmation.
```

**Check:** the summary has exactly one day, lunch and dinner, two diners, the correct shared
100 ILS budget, and no invented calorie or cooking-time target. No menu should be approved yet.

## 2. Confirm the summary

Click **Confirm preferences**, or type:

```text
Yes, the requirements summary is correct. I approve it.
```

**Check:** two draft meals appear, with real recipe sources. Calories are labeled per person;
costs are labeled for all servings. Preparation time is **Unavailable**, not zero. If a recipe
differs from the requested dish, that difference must be visible. Do not approve an unwanted swap.

## 3. Approve the menu and inspect the output

Click **Approve with noted data gaps**, or type:

```text
I approve this meal proposal. I understand that marked missing data remains unverified.
```

**Check:** both meals say **Approved by you**. Open **Recipes**, then **Shopping list**. Recipe
instructions and sources are present. The shopping list can be partial when a quantity is unknown;
the partial label must be visible. Download plan should produce a readable text file.

## 4. Change only dinner

```text
Replace only Monday dinner with Dal fry. I explicitly choose Dal fry. Keep Monday lunch unchanged.
```

**Check:** dinner changes to Dal fry. Lunch remains Shakshuka with the same approval and serving
count. The recipe and shopping list update. Missing preparation time remains clearly marked.

## Pass / fail

Pass only if all four interactions complete, the intended meals are approved, the isolated edit
preserves lunch, sources are real, unavailable data stays unavailable, and export works. If the
agent asks a genuine clarification, answer it and record the additional time. If it changes the
wrong meal, invents a number, or fails to recover from an error, stop and record the issue.

Select **New session** afterward; check that the previous conversation and plan disappear.

For an automated repetition of these same UI interactions against the live server:

```powershell
.venv\Scripts\python scripts/check_live_ui.py --url http://127.0.0.1:8765 --quick
```

This uses the real model and recipe service, checks the results, and writes an ignored timing
record to `outputs/manual-smoke-check.json`. It does not stand in for a real participant study.

## Observed rehearsal

On November 25, 2026, this four-interaction sequence passed against the real local UI API using
GPT-6.1-Sol and live TheMealDB searches in **52.47 seconds**. Summary appeared at 22.39 seconds,
the proposal at 35.34, approval at 41.06, and the isolated dinner edit at 52.45. Export and fresh
session reset also passed. This is one observed run, not a latency guarantee; allow up to two
minutes plus your own inspection time. Browser click/layout verification was unavailable in the
automation environment; the HTTP workflow and application rules were exercised directly.
