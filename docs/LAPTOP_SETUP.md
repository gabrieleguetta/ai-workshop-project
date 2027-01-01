# Install and verify each pilot laptop

Use the same fixed, reviewed release commit on every machine. A branch tip or a successful
check on somebody else's laptop does not establish that this device is ready.

## 1. Get the tested source

Clone `https://github.com/gabrieleguetta/ai-workshop-project`, or fetch updates in an existing
checkout. Check out the release tag/full commit supplied with the reviewed PR. Do not reset or
overwrite local work. Confirm `git rev-parse HEAD` matches the agreed commit.

From the project directory on Windows:

```powershell
.\scripts\setup_planner.ps1
```

This creates `.venv`, installs `requirements.txt`, and creates `.env` only if it does not exist.
Python 3.9+ is required. For other systems the equivalent commands are `python3 -m venv .venv`
and `.venv/bin/python -m pip install -r requirements.txt`; use that Python for later commands.

## 2. Configure one provider locally

For Codex, install a compatible CLI, run `codex login`, and verify `codex login status`. Use the
account authorized for the study. Do not copy another person's authentication files.

For OpenRouter, fill `OPENROUTER_API_KEY` and `OPENROUTER_MODEL` in the local `.env`. Choose the
agreed model with structured-response support. The key remains local and must not be committed.
Set `PLANNER_PROVIDER` accordingly. Each laptop needs working network access to the provider
and TheMealDB. The local UI does not make the hosted model work offline.

## 3. Run a real preflight

Set `PILOT_LAPTOP_ID` in the local `.env` to a distinct anonymous code on each physical laptop,
such as L01 and L02. The launch script, CLI and preflight all use that setting by default.

```powershell
.venv\Scripts\python preflight.py --live --provider codex --model gpt-6.1-sol --expected-commit <agreed-full-sha>
```

For OpenRouter, use `--provider openrouter`; `--model` can override its `.env` model. Do not put
keys on the command line. A static run without `--live` explicitly reports that live services
were not verified.

Preflight checks Python and dependencies, the source commit, unchanged tracked files, absence of
untracked runtime files, ingredient tables, a real model response, a live recipe with estimates,
and a flushed, readable JSONL recording. Reports are saved under ignored `outputs/preflight-*.json`. P00 preflight
records are marked as non-participant data. Fix any FAIL before proceeding.

## 4. Check the actual browser workflow

```powershell
.\scripts\start_planner.ps1 -Provider codex -Model gpt-6.1-sol
```

For OpenRouter use `-Provider openrouter` and the agreed model. Open the displayed localhost
URL in Chrome. Run the manual check in MANUAL_SMOKE_TEST.md. For the four-meal check, start a new
session, confirm preferences, approve four meals, change one meal, open the updated shopping list,
and download the JSONL. Reset and confirm the previous conversation disappears and its log remains.
Switch to Plain chat and check that a separate recording starts. Keep validation files out of study results.

Computer-use automation needs the Codex Chrome extension and the Browser connection set up in
the app's Computer use settings. If automation cannot connect, record browser validation as
pending; API checks are separate evidence and do not replace it.

## 5. Record the result and keep the release fixed

Use `docs/pilot_laptops.csv` as a blank template, with each device's actual report file, model,
commit, test date, and browser result. Keep completed copies under `outputs/pilot/`. Do not
mark L02 ready based on tests run on L01. Re-run preflight and the short interaction on the day
of the study. Repeat the five-minute demo on the presentation laptop, including live latency.

No remote laptop has been verified merely because these instructions exist. Each operator must
sign in on that device and run the checks, or provide computer access for the walkthrough.
