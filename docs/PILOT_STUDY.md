# Two-user pilot: current facilitator guide

This guide follows the evaluation-plan presentation added to the repository on November 26,
2026. It supersedes the earlier one-day task examples. The pilot tests the protocol and the
system; running software checks is not equivalent to conducting the participant study.

## Design and session schedule

Each participant plans **two days of lunch and dinner (four meals)** twice, using their own
household and preferences. System A is this planner. System B is the plain-chat baseline,
without the planner's tools or approval workflow. Keep the household and task size the same;
use Monday–Tuesday for A and Wednesday–Thursday for B.

- P01: A then B.
- P02: B then A.
- Name the systems only A and B in participant instructions.
- Allow at most 15 minutes per task, about 50 minutes for the complete participant session.
- Use the pre-session, post-task, and pairwise forms in the evaluation deck. The post-task form
  follows **each** task. Finish with the comparison questions and a short debrief.
- The four-interaction manual smoke test and five-minute classroom demo are separate developer
  checks, not the participant task.

The facilitator should use the same neutral introduction for both systems, and explain that
the participant must explicitly accept the whole final menu. Do not coach meal choices.
Record interventions and genuine clarifications.

## Consent and preparation

Obtain signed participation and recording consent before using the automatically recorded UI.
Use P01/P02 in the facilitator's notes and associate each task with its recording filename.
Explain what the system sends to its model provider, that recipe searches use TheMealDB, and that
the app saves timestamped messages, tool calls, menu versions, approvals, and timing locally.
Ask participants to avoid unnecessary identifying
or medical details in free text. Agree storage access and retention with the lecturer; do not
commit recordings, completed questionnaires, or observation notes to Git.

Use the laptop checklist in LAPTOP_SETUP.md. Both tasks must use the tested code and the agreed
model; document any unresolved baseline-model choice before data collection. Preflight results
are evidence of the checks they ran, not a claim that another laptop or the browser UI was tested.

## System A: recorded planner task

1. Start the local UI and select **Planner**.
2. Click **New session** for a fresh recording. Keep the participant's code and condition order
   with the recording filename in the observation sheet.
3. Ask the participant to plan the four meals. Let them express constraints in their own words.
4. They review the requirement summary, approve or correct it, then review the first day.
5. They choose how to continue and approve the remaining meals. They may request corrections;
   do not force a correction merely to produce a nonzero correction-uptake score.
6. They inspect recipes and open the **current** shopping list. After a recipe change, reopen
   the list so the recorded view corresponds to the updated menu.
7. After reviewing all four meals, the participant clicks **Accept menu** to finish. The recorder
   captures the current menu revision and elapsed time. Stop the task at 15 minutes.
8. Download the recording and plan if needed. Start a new session for the next task/participant.
   Reset clears working state but retains the recording. Logs never restore old preferences.

Use a separate log folder for rehearsals. Exclude rehearsals and preflight records from participant results.

## System B and observation records

Choose **Plain chat** in the mode selector before starting a fresh recorded task. It uses the same
configured model and sends only the conversation to it. Click **Accept menu** and confirm that
the latest proposal contains two days of lunch and dinner, then export the recording and start a new session. Use the
consented screen recording as specified in the study plan.
The observer confirms the accepted menu and shopping list from the transcript and screen recording.
Use docs/pilot_observations.csv as the
blank template; save completed copies under ignored outputs/pilot/, not over the tracked template.

## What the records can and cannot establish

The JSONL records contain UTC timestamps, a session ID, sequence numbers, laptop and participant
codes, model/provider, code version, messages, logical tool calls, model/turn timings, accepted
approvals, and menu snapshots. Score acceptance of four meals within 15 minutes as completion.
Track shopping list views separately. Logging details are in SESSION_LOGGING.md.

The summary script audits sequence/completeness and computes observed timing/count metrics.
Constraint violations, correction uptake, and priority alignment still need the agreed human/LLM
labels. No corrections means N/A, not zero. Both researchers label pilot transcripts independently
using the deck's rubric. Report descriptive results for this two-person pilot.

Approval does not mean every value is verified. Missing cooking times remain unavailable.
Nutrition and costs are estimates, servings are assumed before scaling, and unknown ingredient
quantities can make the shopping list partial. Preserve these distinctions when judging outcomes.

## Stop conditions

Stop a task if the recording fails, the wrong participant is shown, sessions mix, or a correction
silently changes unrelated approved meals. Record the issue. Provider or recipe failures should
be shown honestly; do not replace a failed live task with staged output. A session reset or app
shutdown preserves its log; a crash can leave an incomplete recording, which must not be labeled
a completed study session.
