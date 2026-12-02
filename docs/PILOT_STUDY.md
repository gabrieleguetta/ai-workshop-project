# Two-user pilot: facilitator guide

This is a usability pilot of the real nutrition planner, not a nutritional or medical evaluation.
Recruit two adults who have not implemented the system. Use fictional meal preferences; no real
medical details, names, email addresses, or account credentials are needed. Use P01 and P02 on the
observation sheet. The pilot has not been conducted just because the software passes its tests.

## Before each participant

1. Run `scripts/start_planner.ps1` and check that the model is available.
2. Select **New session**. Confirm that the conversation, meals, and requirements are empty.
3. Explain that messages are sent to the configured model provider and recipe searches go to
   TheMealDB. Session content stays in the local process until reset or shutdown. No transcript
   is automatically written to disk. Downloads are optional and contain the current session.
4. Obtain verbal agreement to participate and to take anonymous observation notes. Participation
   is voluntary; they may stop at any time. Do not record audio or video without separate consent.
5. Ask the participant to think aloud. Read the task, then avoid coaching unless they get stuck.

Allow about 12–15 minutes for the task and 3–5 minutes for discussion. The two participants should
work independently. Use separate sessions sequentially on the same laptop; do not share a plan.

## Participant tasks

**P01: a small plan with a correction**

Plan lunch and dinner for two adults on one day. Use fictional preferences: Mediterranean food,
no allergies or dietary restrictions, no calorie target, a household budget of 100 ILS for those
two meals, and no time target. Review the requirement summary, make an initial plan, then replace
one dinner while preserving lunch. Find the final recipes and shopping list.

**P02: restrictions and uncertainty**

Plan two dinners for two adults. Use fictional vegetarian preferences (eggs and dairy allowed),
no allergies, no calorie target, a budget of 60 ILS per dinner for both diners, and a preferred
30-minute active preparation limit. Approve the first day, choose how to continue, and review the
rest. Identify which requirements are verified and which cannot be verified. Ask for a change if
an unsuitable recipe is proposed, then find the final ingredients and shopping list.

Do not count acceptance of an unverified time limit as proof that the limit is satisfied. Current
recipe data has no reliable cooking times. Costs and nutrition are estimates, and recipe servings
are assumed to be four before scaling. Missing values must remain clearly unavailable.

## What to observe

- Can the participant supply preferences and understand what the agent still needs?
- Is the summary accurate, and is approval explicit?
- Do they distinguish the requested dish from a substituted retrieved recipe?
- Can they distinguish **approved by you** from **data verified**?
- Does the requested edit leave unrelated meals and approvals unchanged?
- Can they find recipe sources, per-person versus household amounts, and the shopping list?
- Record elapsed time, facilitator interventions, errors, and recovery attempts.
- A successful task ends with the intended meals approved and the shopping list found; record
  data completeness separately, including remaining warnings and known conflicts.

## After each participant

Ask for 1–7 ratings of ease, sense of control, and confidence that they understand the limitations.
These are informal pilot questions, not a validated questionnaire. Ask: What was confusing?
What did you expect to happen? Did the agent ever change something without your permission?
What would you improve first? Record one short anonymous observation or quote, with permission.

Use `docs/pilot_observations.csv` for notes. Leave results blank until actual participants complete
the study. Do not claim statistical conclusions from two participants. Summarize recurring issues
and prioritize fixes for the next iteration. Reset the session before the next participant.

## Readiness and stop conditions

Before the pilot, run the test suite and a live demo rehearsal. Stop and fix any loss of an
unaffected approval, hidden known restriction conflict, fabricated numbers, inability to reset,
or leakage of one participant's session into another. If the provider or recipe service is down,
explain the outage and reschedule rather than presenting simulated outputs as live results.
