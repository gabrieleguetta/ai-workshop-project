# Pilot session recordings

Normal sessions do not create a transcript. In the web UI, **Start pilot** creates a fresh
recorded session after the facilitator confirms signed consent and supplies an anonymous
participant code (P01/P02) and task order. The laptop code is supplied at startup. P00 is
reserved for validation. Logs with purpose `validation` or `preflight` are not participant data.

The mode selector determines the condition. Planner is System A. Plain chat is System B and
records messages and reply timing. In B, type acceptance in the chat and end the recording
afterward. The evaluator uses the transcript to determine whether the task succeeded.

Files are created exclusively under `outputs/sessions/` by default, named with a UTC timestamp,
participant code, and random session suffix. Every event is one UTF-8 JSON line with
`schema_version`, `timestamp`, `session_id`, `sequence`, `event`, and `data`. Writes are locked,
flushed, and synced. Files are never used to resume planning state.

| Event | Evidence |
| --- | --- |
| session_started | Anonymous participant/laptop codes, condition, order, purpose, interface, provider/model and source commit/dirty flag |
| task_started | Start of the participant's first message, excluding setup/consent time |
| message | User input or generated full assistant response; role and real turn ID |
| reply_displayed | The brief response displayed by the UI; full responses remain expandable |
| model_call | Duration, success/error and resulting application action; no reasoning trace or model request headers |
| tool_started / tool_call | Logical MealTools request, completion status, missing data, recipe IDs, and duration |
| action_accepted | Validated application action and the resulting revisions |
| approval | Successfully accepted decision, exact user evidence, and target/revision |
| menu_version | Current slots, meal versions, recipe evidence, missing values and approval state |
| view_opened | Which UI view was opened, its menu revision, and whether a shopping list was shown |
| task_accepted | Explicit whole-menu acceptance, four-meal count, shopping-list status, elapsed time and 15-minute flag |
| turn_finished / error / error_displayed | Processing time, failure type, and user-visible error where available |
| session_ended | Completion, reset, replacement, expiry, or shutdown reason |

An approval does not increment a meal's recipe version. Consequently the same menu revision can
have multiple snapshots with different approval status; the event sequence identifies their order.
Rejected actions do not produce accepted approval events. Tool-call counts refer to the three
logical food interfaces, not every HTTP request performed inside recipe search.

Configured keys and common bearer/token strings are masked. Authentication stores, HTTP headers,
API keys and hidden model reasoning are not serialized. Free text may still contain information
the participant volunteers, so recordings must be handled as study data and kept out of Git.

Recording failures are visible and stop further recorded input. Reset starts a fresh unrecorded
session and preserves the old file. An interrupted process may leave an unfinished recording;
the audit script reports that instead of calling it complete. An ended pilot task stays readable
but cannot receive further messages. A new task receives a new session ID and file.

## CLI recording for System A

```powershell
.venv\Scripts\python main.py --provider codex --model gpt-6.1-sol --record --participant P01 --order A-B
```

Enabling CLI recording confirms that consent was already obtained. Set the laptop code in `.env`
and pass the participant's order using `--order A-B` or `--order B-A`. `/finish` explicitly accepts
the whole menu after four meals are approved and the shopping list for the current menu revision
has been displayed. `exit`,
EOF, and Ctrl+C close the recording without claiming task success. Use `--recording-purpose
validation --participant P00` for developer checks.

## Audit and measurable summary

```powershell
.venv\Scripts\python scripts/summarize_recording.py outputs/sessions/<file>.jsonl --output outputs/pilot/<summary>.json
```

The audit verifies JSON, event order, a single session ID, and an end marker. Its summary contains
no message contents. It reports explicit acceptance, success within 15 minutes, capped task
duration, user turns, tool/model calls, accepted decisions, and mean/p90 turn processing times.
P90 uses the nearest-rank definition. Acceptance without four meals and a shown shopping list
is not success. Violation and correction-uptake labels are deliberately left to the study rubric.
For B, the audit leaves acceptance, task success, and capped duration blank for manual scoring.
Use the timestamp of the actual acceptance message in the transcript and verify the shopping list.

For the recorded live developer check, run `scripts/check_live_ui.py --url
http://127.0.0.1:8765 --recording`. This uses P00; do not count it as a participant session.
