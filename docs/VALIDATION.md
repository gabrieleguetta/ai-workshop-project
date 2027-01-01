# Executed local validation

## Pilot recording and laptop preparation — December 2, 2026

| Executed check | Result |
| --- | --- |
| `.venv/Scripts/python -m pytest -q` | **198 passed** |
| `.venv/Scripts/python -m ruff check .` | Passed |
| `.venv/Scripts/python -m ruff format --check .` | 35 files already formatted |
| `.venv/Scripts/python -m mypy` | No issues in 13 application source files |
| `node --check web/app.js` | Passed |
| `preflight.py --live --provider codex --model gpt-6.1-sol --laptop-id L01` | Passed: real authenticated model response, live recipe/estimates and flushed/readable recording |
| `scripts/check_live_ui.py --url http://127.0.0.1:8881 --recording` | Passed in **79.42 seconds**: four approved meals, isolated replacement, shopping view, explicit acceptance, JSONL download/audit, export and reset |
| Same recorded HTTP scenario on committed build `2530cd5` | Passed again in **77.33 seconds**; audited 94 JSONL events with explicit acceptance and a complete recording |
| Fresh clone of `2530cd5`, `scripts/setup_planner.ps1`, live preflight with `--expected-commit` | Passed with a new virtual environment: Python 3.9.6, pydantic 2.13.5, httpx 0.28.1, python-dotenv 1.2.1; real local Codex login and food services verified |
| Fresh installation updated to `dc10e11`: exact-commit live preflight and recorded HTTP scenario | Both passed; full four-meal workflow took **79.73 seconds**, including recording, export and reset |
| `demo.py --paced` after the Windows output fix, starting with `PYTHONIOENCODING=cp1255` | Passed: workflow finished at **252.52 seconds**; paced slot ended at **300.12 seconds**; four meals approved and only the requested meal changed |

New tests cover logging order, concurrent durable writes, secret masking, unavailable storage,
invalid JSON event data, actual accepted approval/menu evidence, rejected actions, provider errors,
CLI recording, consent and anonymous codes, duplicate-message protection, reset during a pending
reply, current-session-only log access, four-meal task completion, and recording-summary audits.
Static preflight never claims live authentication; the wrong source commit fails the release check.

A redirected PowerShell demo run exposed a legacy cp1255 console encoding failure when printing
Unicode meal output. The demo entry point now explicitly uses UTF-8 for stdout/stderr, as the
main CLI already did. This failure was a console/output issue, not a successful rehearsal.
The subsequent full paced rehearsal above verifies the fix with the same legacy encoding.

These live checks used development source on the accessible Windows laptop. P00 and preflight
records are validation data under ignored `outputs/`; no participant study has been conducted.
The second physical laptop has not been tested. Both devices still need the agreed reviewed
commit, local authentication, day-of-study preflight and an actual browser walkthrough.

**Chrome computer-use validation is pending.** After the user reinstalled the plugin, its official
diagnostics confirmed that the Chrome extension was enabled and the native host was registered
correctly. The active automation session still referenced the removed old plugin version; loading
the new runtime failed with `Browser use requires a trusted Node REPL browser service`. No Chrome
click, screenshot, keyboard, responsive-layout or download check is claimed by the API results.
A supported kernel refresh then failed to launch the packaged Windows sandbox helper
(`codex-windows-sandbox-setup.exe`, program not found). Restarting the app is the next recovery
step to try; the extension installation no longer appears to be the blocker.

## Local web UI and pilot preparation — November 25, 2026

The current implementation includes the local web UI, participant-session isolation, asynchronous
real-agent requests, explicit approvals, recipe and shopping views, plan export, and fresh reset.
The earlier disconnected-tool notes below describe historical implementations, not this version.

| Executed check | Result |
| --- | --- |
| `.venv/Scripts/python -m pytest -q` | **170 passed**, including 10 real local HTTP tests with test-only model fixtures |
| `.venv/Scripts/python -m ruff check .` | Passed |
| `.venv/Scripts/python -m ruff format --check .` | Passed |
| `.venv/Scripts/python -m mypy` | No issues in 11 application source files |
| `node --check web/app.js` | Passed |
| `.venv/Scripts/python demo.py --paced --output outputs/rehearsals` | Live Sol 6.1 + TheMealDB; final workflow complete at 256.00 s; paced slot 300.00 s; all meals approved; only requested dinner changed |
| `.venv/Scripts/python scripts/check_live_ui.py` | Live local UI API workflow passed in 81.52 s, with both days, isolated edit, export, and reset |
| `.venv/Scripts/python scripts/check_live_ui.py --quick` | Four-interaction manual scenario passed in 52.47 s |

The HTTP tests cover independent cookie sessions, reset during a pending reply, duplicate and
parallel requests, stale approval payloads, missing numerical values, provider failure and recovery,
input bounds, project-file isolation, origin restrictions, and export from current state.

Live fictional-demo timing records are under ignored `outputs/`. Participant conversation is not
automatically written to disk. The real two-user pilot has **not** been conducted; the guide and
observation sheet are prepared for it. Prices, nutrition, serving assumptions, missing preparation
times, and partial shopping quantities remain limitations, explicitly shown in the product.

Browser automation was unavailable: browser discovery returned no connected browsers. JavaScript
syntax, served HTML/CSS/JS, and the complete real HTTP workflow were checked; visual layout and
browser-click verification could not be completed automatically.

## Historical implementation validation

Environment: Windows PowerShell, Python 3.9.6, pytest 8.4.2, installed Codex CLI 0.169.0.
Commands below were actually executed from the repository after the implementation and regression
fixes. The repository initially contained no application or test suite.

| Exact command | Actual final result |
| --- | --- |
| `.venv\Scripts\python -m pytest -q` | **126 passed, 0 failed, 0 skipped** |
| `.venv\Scripts\python -m ruff check .` | All checks passed |
| `.venv\Scripts\python -m ruff format --check .` | 17 files already formatted |
| `.venv\Scripts\python -m mypy` | Success, no issues in 8 source files |
| `.venv\Scripts\python main.py --help` | CLI help with provider overrides displayed successfully |
| `.venv\Scripts\python main.py --provider codex` | Expected setup failure: Codex not signed in; supported login instructions, no traceback |
| `git diff --check` | Passed |

The default tests cover session freshness, confirmed/unanswered requirements, scoped preferences
and targets, first-day and continuation rules, real-turn/revision approval checks, refusal/revisit/
explicit-choice/delegation transitions, separate selected snapshots and current drafts, preservation
of unaffected approvals, quantity/recipe/serving invalidation, unavailable/error/partial evidence,
ingredient aggregation, provider selection, JSONL parsing, timeouts, HTTP/subprocess failures,
runtime isolation, secret-safe errors and CLI startup/exit.

No live model completion ran: Codex reports not signed in and no OpenRouter key/model is configured
in this environment. Provider protocol and failure behavior were tested with deterministic boundary
fakes; that does not establish real account connectivity. Run `codex login` outside the planner,
or configure OpenRouter, to use a real conversation. No credentials were requested, copied or saved.

No real recipe/nutrition/price integrations or real end-to-end persona tests ran. Those tools are
intentionally disconnected and remain Gabriele's responsibility, including the vegetarian on a
tight budget, nut-allergy user and high-protein runner. Internal fixtures do not count as those
real scenarios. There are no skipped failing tests or external food calls in the default suite.

## Food tools (Gabriele, Nov 16 2026)

Environment: Windows, Python 3.14.0, pytest 8.4.2, fresh `.venv` from `requirements-dev.txt`.

| Exact command | Actual result |
| --- | --- |
| `.venv\Scripts\python -m pytest -q` | **151 passed** (126 existing + 25 in `tests/test_food_tools.py`) |
| `.venv\Scripts\python -m ruff check .` / `ruff format --check .` | Passed |
| `.venv\Scripts\python -m mypy --python-version 3.10` | No issues in 9 source files (plain `mypy` with the configured 3.9 target fails inside the installed pydantic, which uses 3.10 syntax) |

`tests/test_food_tools.py` replaces TheMealDB with fakes, covering mapping, units, timeout/error,
not-found and partial results. A live check outside pytest called TheMealDB for "Shakshuka"
(vegetarian), "chickpea curry" (nut allergy) and "chicken breast" (no pork). All returned recipes
with complete nutrition and price estimates. Coverage over TheMealDB's 623 non-dessert recipes:
277 have complete nutrition and price estimates. The three persona runs with a live model have
not been done yet (see TESTING.md).
