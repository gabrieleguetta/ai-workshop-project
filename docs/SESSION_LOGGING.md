# Session recordings

Both web modes and the terminal planner start a new recording automatically. Use **Download
recording** in the web UI for the current JSONL file. Planner logs condition A. Plain chat logs
condition B with messages and timing only. Each recording includes a session ID and laptop code.
If running an evaluation, keep the participant code, order, and recording filename in the
facilitator's observation sheet.

Files are created exclusively under `outputs/sessions/` by default, named with a UTC timestamp,
session label, and random session suffix. Every event is one UTF-8 JSON line with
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
| task_accepted | Explicit whole-menu acceptance from the CLI or earlier pilot recordings |
| turn_finished / error / error_displayed | Processing time, failure type, and user-visible error where available |
| session_ended | Completion, reset, replacement, expiry, or shutdown reason |

An approval does not increment a meal's recipe version. Consequently the same menu revision can
have multiple snapshots with different approval status; the event sequence identifies their order.
Rejected actions do not produce accepted approval events. Tool-call counts refer to the three
logical food interfaces, not every HTTP request performed inside recipe search.

Configured keys and common bearer/token strings are masked. Authentication stores, HTTP headers,
API keys and hidden model reasoning are not serialized. Free text may still contain information
the participant volunteers, so recordings must be handled as study data and kept out of Git.

Recording failures are visible and stop further input. Reset or a mode change closes the old file
and opens a new one. An interrupted process can leave a file without an end marker. The audit
reports whether the marker was written.

## Legacy CLI study recordings

```powershell
.venv\Scripts\python main.py --provider codex --model gpt-6.1-sol --record --participant P01 --order A-B
```

The legacy `--record` option adds study metadata after consent. Set the laptop code in `.env`
and pass the participant's order using `--order A-B` or `--order B-A`. In this mode, `/finish`
explicitly accepts the whole menu after four meals are approved and the shopping list for the
current menu revision has been displayed. Use `--recording-purpose validation --participant P00`
for developer checks. In all terminal sessions, `exit`, EOF, and Ctrl+C close the recording.

## Audit and measurable summary

```powershell
.venv\Scripts\python scripts/summarize_recording.py outputs/sessions/<file>.jsonl --output outputs/pilot/<summary>.json
```

The audit verifies JSON, event order, a single session ID, and an end marker. Its summary contains
no message contents. It reports explicit acceptance, success within 15 minutes, capped task
duration, user turns, tool/model calls, accepted decisions, and mean/p90 turn processing times.
P90 uses the nearest-rank definition. Acceptance without four meals and a shown shopping list
is not success. Violation and correction-uptake labels are deliberately left to the study rubric.
For automatic recordings, the audit leaves acceptance, success, and capped duration blank for manual scoring.
Use the timestamp of the actual acceptance message in the transcript and verify the shopping list.

For the live developer check, run `scripts/check_live_ui.py --url http://127.0.0.1:8765` against
a server configured to write its recordings to a validation folder.
