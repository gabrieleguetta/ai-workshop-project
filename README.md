# Nutrition Planner: a Human–AI Collaborative Meal-Planning Agent

Final project for **Workshop in Developing Human–AI Collaborative Systems** (BIU 89-6566).
**Team:** Gabriele Guetta, Guy Gedalia.

A local browser and Python terminal planner for the user's requested days, meals and servings.
The planner conversation supports English and Hebrew. Every run starts with fresh preferences, conversation,
approvals and menu. Earlier planning sessions are never restored.

## Local web interface and pilot demo

Run `scripts/start_planner.ps1` from PowerShell, or:

```powershell
.venv\Scripts\python web_app.py --provider codex --model gpt-6.1-sol --open
```

Open **http://127.0.0.1:8765**. The local interface has a real chat, requirement confirmation,
meal approvals, recipe sources, per-person calories, household cost estimates, a consolidated
shopping list, plan download, and a six-step Demo guide with a five-minute timer. It uses the
same Python agent and evidence checks as the terminal version. Buttons send actual user messages;
they do not bypass the approval rules. No extra UI dependencies are required.

The server binds only to this computer. It reuses the configured provider's sign-in; model
inference and recipe searches still require Internet access. Each browser session is isolated
and kept in server memory. **New session** clears that working conversation and plan.
Choose **Plain chat** to start a fresh conversation with the same model and text replies.
Plain chat sends conversation history without planner actions or recipe tools and offers a chat
download. Both web modes automatically save timestamped JSONL messages and timing under ignored
`outputs/sessions/`. Planner adds tool calls, approvals, and menu versions. **Download recording**
saves a copy. Recordings survive mode changes and resets and never restore session state.
Use **Accept menu** to finish the four-meal study task in either web mode.

For a retrieved recipe with missing quantities or timing, Planner can call the model once per
proposal batch. The app uses the existing ingredient tables to calculate rough totals from estimated
grams and displays the result as an **AI estimate**. The original recipe, shopping list, and target
checks keep their source evidence. If estimates remain unavailable, the UI leaves those fields blank.

Use [the two-user pilot guide](docs/PILOT_STUDY.md), the blank
[observation sheet](docs/pilot_observations.csv), and [five-minute demo script](docs/DEMO_SCRIPT.md).
For a shorter pre-presentation check, use the [four-interaction manual script](docs/MANUAL_SMOKE_TEST.md),
rehearsed with the real agent in about 52 seconds.
The pilot results must be filled in by actual participants; software checks are not a user study.
The evaluation deck specifies two days of lunch and dinner, a 15-minute cap per task, and
counterbalanced A/B order. See [session logging](docs/SESSION_LOGGING.md) and
[laptop setup](docs/LAPTOP_SETUP.md) for the recording schema and fixed-version installation.

```powershell
.\scripts\setup_planner.ps1
.venv\Scripts\python preflight.py --live --provider codex --model gpt-6.1-sol --expected-commit <reviewed-sha>
.\scripts\start_planner.ps1 -Provider codex -Model gpt-6.1-sol
```

Set a distinct `PILOT_LAPTOP_ID` in `.env` on each physical laptop. Each needs its own provider
sign-in and passing checks. P00 recordings are validation data. Browser validation and live
preflight are separate checks.

```powershell
.venv\Scripts\python demo.py --paced
```

This runs the prepared interaction with live model and recipe calls, checks final approval and
the isolated replacement, and records actual timing under ignored `outputs/rehearsals/`.

## Install and run

Python 3.9+ (also compatible with the originally proposed Python 3.12 environment):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python main.py
```

On macOS/Linux use `source .venv/bin/activate` and `cp .env.example .env`.
Real `.env` files are ignored. Never commit credentials or Codex authentication caches.
Type naturally, for example “Plan Monday lunch and dinner for two; dinner must be quick”.
The terminal planner also saves a recording automatically in `outputs/sessions/`.
Type `exit`, or send EOF, to leave.

## Choose a model provider

Set `PLANNER_PROVIDER=auto|openrouter|codex`, or override with
`python main.py --provider codex`. The provider and authentication mode appear at startup.

- **auto:** select OpenRouter if `OPENROUTER_API_KEY` is nonempty; otherwise try local Codex.
- **openrouter:** set `OPENROUTER_API_KEY` and `OPENROUTER_MODEL` in `.env` or the environment.
  Choose an available model supporting JSON Schema structured outputs; no model is hardcoded.
- **codex:** install the official Codex CLI, run `codex login` outside the planner, and confirm
  with `codex login status`. ChatGPT sign-in uses the account's applicable limits. API-key sign-in
  uses usage-based billing and is identified separately. The CLI reuses credentials; this
  application never reads or copies tokens. Optional `CODEX_MODEL` overrides model selection.

`PLANNER_TIMEOUT` defaults to 120 seconds. Provider failures report authentication, usage/credit
limits, connection or malformed-response problems without silently switching providers.
Missing setup exits with a short instruction, never canned meal-planning responses.

The Codex adapter targets CLI 0.169.0 or a compatible version supporting the inspected flags.
Each completion uses a fresh temporary directory, stdin, JSONL and an output schema, read-only
sandbox, `--ephemeral` and `--ignore-user-config`. Shell tools, hooks, apps, plugins, web search,
memories and delegation are disabled. Runtime instructions replace coding instructions. No
repository files, implementation prompt, saved thread IDs or earlier planning transcripts are
passed to it. Older CLIs lacking the isolation flags need an upgrade. Managed CLI policy still
applies; conflicts are reported as provider failures. Non-default authentication-store settings
may need supported managed CLI configuration because user configuration is ignored; never copy
authentication files into this project.

References: [Codex non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode),
[Codex authentication](https://learn.chatgpt.com/docs/auth),
[Codex configuration](https://learn.chatgpt.com/docs/config-file/config-basic),
[OpenRouter structured outputs](https://openrouter.ai/docs/guides/features/structured-outputs).

## Collaboration and evidence

The agent collects the schedule, diners, and explicit allergy, dietary and dislike answers
before showing a summary for confirmation. Users can add cuisines, priorities, nutrition targets,
budget, cooking time and variety preferences at summary review or while refining the plan.
Multiple days begin with one
complete requested day. After feedback and approval, the user chooses day-by-day planning or
reviewing the remaining days together. A single meal needs no continuation question.

Python owns stable meal IDs, scoped preferences, draft versions, actual user-turn evidence,
pending decisions and approvals. Contextual replies such as “yes” work for an unambiguous pending
decision; stale revisions and invented approval flags cannot change state. General preference
changes offer review of earlier meals without rewriting them. Agreeing to revisit leads to
a list and a separate replacement-choice/delegation decision. Delegation covers only that list
under those preferences. Unaffected approvals remain valid. Corrections are possible throughout.

User-approved and technically verified are separate. Checks over structured evidence produce
passes/fails/cannot verify; missing data is never zero. Daily targets need an agreed planned
portion. Household budgets are not silently divided by diners or meals. Local targets override
corresponding global targets. Approximate goals use a soft ±10% band when compatible data are
available. The planner also uses any repetition limit the user sets when choosing among
available recipe matches. Preparation times only verify their evidenced serving quantity. Generic recipes
cannot establish package allergy safety or absence of cross-contamination. This is general
meal planning, not medical coaching.

## Food tools and data

`tools.build_tools()` registers `FoodTools` from `food_tools.py`. Python calls it during drafting:
it searches a recipe, scales it to the slot's diners, then estimates nutrition and cost. The LLM
never calls these tools or supplies their numbers.

| Tool | Source | Returns |
| --- | --- | --- |
| `search_recipes` | [TheMealDB](https://www.themealdb.com/api.php) (free, no key, 10 s timeout) | Up to 5 recipes with ingredients, parsed quantities, instructions and a source link |
| `get_nutrition` | `data/nutrition.csv` (~145 ingredients, per 100 g raw, USDA-based) | kcal and protein per ingredient and in total |
| `get_prices` | `data/prices.csv` (same ingredients, ₪/kg) | Consumption cost per ingredient and in total |

How the data is mapped:

- **Search:** first by exact dish name. Otherwise each meaningful word is searched and results
  are ranked by whole-word overlap (a word in the recipe name counts most, in its ingredients
  less, cooking words like "grilled" least). A recipe needs at least one real match, so
  "Grilled chicken" never returns "Grilled eggplant". Last resort: the dish as a main
  ingredient. Candidates that clash with known allergies, exclusions, dislikes or dietary needs
  are ranked last.
- **Ingredient names** match by name, alias and plural ("Red Onions" → Onion, "Plain Flour" →
  Flour). Descriptor words are dropped only as a fallback. There is no fuzzy guessing, so
  "Chicken Stock" never becomes chicken.
- **Measures** such as "1 1/2 cups", "2-3 tbsp", "800g", "2 cloves" and "juice of 1" are parsed into
  quantity and unit. The original measure is kept, and the conversion to grams is flagged as an
  estimate. Counted items ("2 onions") use a per-item weight from the table.
- **Allergens and diet tags** (vegetarian, vegan, pescatarian, dairy-free, gluten-free, nut-free) come
  from table tags. If any ingredient is unknown, they are marked incomplete, so checks report
  *cannot verify* instead of a false pass.
- **Missing data stays missing.** An unknown ingredient or quantity makes the meal's total `null`
  with status `missing_data`, never a partial sum presented as complete.

Known limits:

- **Servings are assumed.** TheMealDB gives no servings, so every recipe is treated as 4 servings
  before scaling.
- **Rough gram conversions.** One cup is taken as 240 g for every food.
- **No source cooking times.** TheMealDB has none, so time targets show *cannot verify*. The web UI
  can display a separately labeled AI time estimate.
- **Prices are estimates,** not live supermarket quotes. They are always shown as estimates.
- **Partial coverage.** About 58% (359 of 623) of TheMealDB's non-dessert recipes get complete nutrition.
  The rest show *unavailable* until missing ingredients are added to the CSVs. To add one, put a
  row (with aliases) in `nutrition.csv` and a matching row in `prices.csv`.

See [Gabriele's handoff](docs/GABRIELE_HANDOFF.md) for the contract and
[TESTING.md](TESTING.md) for the end-to-end personas and bug log.

## Development and tests

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
python -m mypy
```

Default tests require no keys, live model calls or unfinished integrations. Small fixtures live
only in `tests/`: tool results, model responses, HTTP transport and subprocess/auth status. They
exercise business rules, actual agent/state/tool/output collaboration, provider selection,
Codex parsing/isolation, failure handling and CLI startup/exit. These are internal tests, not
real end-to-end persona evaluation. Exact executed commands and counts are recorded in
[validation results](docs/VALIDATION.md).
See the [pilot improvement benchmark](docs/AGENT_IMPROVEMENT_BENCHMARK.md) for the
before-and-after scenario results.

## Code map and ownership

| File | Responsibility |
| --- | --- |
| `main.py` | CLI, configuration, fresh run, clean exit |
| `web_app.py`, `web/` | Local HTTP UI, isolated sessions, pilot consent and task completion |
| `session_logging.py` | Timestamped JSONL recordings, secret masking, durable writes |
| `preflight.py` | Source, dependencies, recording and real provider/food checks per laptop |
| `agent.py` | Runtime instructions and bounded single-agent loop |
| `providers.py` | OpenRouter and isolated Codex structured-response adapters |
| `models.py` | Validated in-memory state and evidence contracts |
| `state.py` | Transactional actions, approvals and replacement authorization |
| `tools.py` | Three interfaces, disconnected defaults, scaling and registration |
| `food_tools.py` | TheMealDB search, measure parsing, nutrition and price estimates |
| `data/` | `nutrition.csv` and `prices.csv` ingredient tables |
| `checks.py` | Deterministic constraints, scope overrides and completeness |
| `rendering.py` | Menu, recipes and consolidated shopping list from state |
| `tests/` | Credential-free unit and internal integration tests |

Guy implements the CLI, model access, collaboration, state, rules, outputs and internal tests.
Gabriele implements **and connects** real recipe/nutrition/price tools and owns real end-to-end
tests, including the vegetarian on a tight budget, nut-allergy user and high-protein runner.
No database, saved preference profile, or multi-agent system is used. The optional local web UI
shares the same in-memory planning engine as the terminal interface.

## Course evaluation plan

Compare the agent with a plain chat baseline in user sessions, measuring plan satisfaction,
sense of control, time to a finished plan and adherence to the collaboration workflow.
End-to-end persona runs with the connected tools are tracked in [TESTING.md](TESTING.md);
the user study remains future work.
