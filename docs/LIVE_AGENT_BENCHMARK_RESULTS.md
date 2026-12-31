# Nutrition Planner live benchmark · 24 December 2026

**Luna changed dinner in one message, kept lunch and got Tuesday's meals without repeating
the pacing choice.** The first draft included shakshuka. Previously the recipe search paired
that dish with cheese bread. The follow-up still left dinner without a usable soup recipe.

[Read Luna's four-turn report](live-runs/luna-focused-01.md) · [Run the tester prompt](NUTRITION_PLANNER_TEST_AGENT_PROMPT.md) · [Scripted benchmark](AGENT_IMPROVEMENT_BENCHMARK.md)

## What changed in the focused follow-up

| User goal | Before the fix | Patched planner, one Luna session | Remaining gap |
| --- | --- | --- | --- |
| Get a draft with minimal effort | 6 sequential model calls, including one data estimate, in each PR run | 3 calls including one estimate, draft on turn 2 | Tuesday took 19.7 seconds after approval |
| Keep lunch and replace dinner | First request ignored on both builds. PR build required naming soup three times | First request changed dinner. Lunch kept its title and version. | No compatible soup recipe. Five search hits failed the explicit name check. |
| Exclude egg only at dinner | PR build needed a second message to record the restriction | One recorded edit contained soup and an egg exclusion scoped to Monday dinner | No ingredient list to check. The response gave a general warning. |
| Approve Monday and see Tuesday together | Both builds asked again | One Hebrew message approved both meals and displayed both Tuesday drafts | Some descriptions stayed in English |
| Match the requested meal | Brazilian cheese bread displaced shakshuka | Shakshuka came first in the returned list | Bread absent from the ingredients. Tuesday salad added squid and chorizo. |
| Show cost and nutrition | The bread recipe had unmapped tapioca | Two of four final meals had both figures | Green papaya missing from local tables. Soup lacked quantities and ingredients. |

The focused task combines parts of cases 2, 3, 11 and 12. It used four messages in one new
CLI chat after the browser host was unavailable. Luna played the user. The planner used the
same pilot model as the earlier sessions. The operator reviewed session events after the chat.
The CLI did not expose the browser shopping list or recipe controls during this task.

## Evidence before the follow-up

Each row links to one fictional user session in Planner mode in Chrome. All four reached their
assigned endpoints within 15 minutes. Each had at least one failing criterion. Two of twelve
full cases were attempted on each build, with zero passes, two failures, zero blocked, zero
inconclusive and ten unrun per build. The user requested a short follow-up to conserve tokens.

| Task and build | First draft turn / total messages | Planner seconds through first draft | Outcome |
| --- | --- | --- | --- |
| [Hebrew · shared pilot](live-runs/02-baseline-01.md) | 3 / 5 | 46.8 | English checkpoints and repeated pacing |
| [Hebrew · PR #9 before follow-up](live-runs/02-candidate-01.md) | 2 / 4 | 42.9 | Hebrew checkpoints, repeated pacing, mismatched dinner |
| [Dinner · shared pilot](live-runs/03-baseline-01.md) | 3 / 5 | 49.2 | Ignored edit, then substituted Tahini Lentils |
| [Dinner · PR #9 before follow-up](live-runs/03-candidate-01.md) | 2 / 6 | 38.0 | Ignored edit, eventually kept soup provisional |
| [Focused · patched PR #9](live-runs/luna-focused-01.md) | 2 / 4 | 23.0 | Edit and pacing worked on first request, recipe gaps remained |

The first four sessions used the same opening within each pair. The original PR reached a
draft by turn two in 2/2 sessions versus 0/2 on the shared pilot. First corrections worked
in 0/1 per build. Both kept the other meal after recovery. Both repeated pacing in 1/1.
Whole-menu acceptance was outside these assignments.

Planner seconds sum recorded reply durations through the first draft. The participant reports
include time spent reading and inspecting the interface. The combined follow-up used a different
opening and interface. Its timings describe one run. Token counts were unavailable.

## Why the earlier sessions failed

- **Dinner correction.** The planner recorded a rejection of the draft and ended the turn.
  On the retry it saved the exclusion, which triggered a separate review and replacement question.
  A named edit now accepts the slot, dish and exclusions in one validated action.
- **Pacing.** The planner saved approval before saving the requested display mode. The approval
  action can now include that mode. The first day still needs approval before later drafts.
- **Search.** The fallback ranked a title match on bread highly enough to win. A shakshuka
  recipe was already second. Search now uses the main dish before scoring individual words.
- **Latency.** Intake, requirements and summary previously required three calls. Summary
  approval and draft generation required two more. Each pair of user turns can now use one
  call per turn plus an optional estimate. Stored recipe copies and ingredient calculations
  are omitted from subsequent prompts.

## Where the gaps remain

1. Ask for a recipe or offer a named alternative when an explicit meal lacks instructions.
   Keep the user's choice until they decide. Show which exclusion still needs verification.
2. Check sides and unexpected ingredients before presenting a substitute. Verify that the
   shopping list includes the side and retains quantities after a correction.
3. Track missing ingredients separately from missing quantities. Adding green papaya to the
   nutrition and price tables would address the observed lunch gap. Soup needs a recipe first.

The automated suite passed 232 tests. The new regressions cover combined intake and approval,
invalid authorization rollback, scoped edits, bilingual pacing, side-dish substitutions and
dish type. The live follow-up covers one path through those decisions. It leaves browser-only
checks and cases 1 and 4–12 open.

## Follow-on fixes in the current local build

The live run above did not include the latest recipe and estimate changes. Those changes are
implemented and covered by stubbed-tool tests, but have not yet been run with Luna:

- An initially named main dish now enters the same real-catalog alternatives flow as a later
  explicit replacement. It remains provisional until a listed alternative is selected.
- A named side is searched separately. The test selects a real side alternative and confirms it
  enters the consolidated recipe and shopping list; a separate branch rejects alternatives and
  leaves the side empty.
- For retrieved recipes with missing calorie or price data, the LLM fallback now requests an
  all-servings kcal estimate and an ILS ingredient-consumption estimate. Both are labeled as AI
  estimates and remain outside verified target checks. Requests are batched so later meals are not
  skipped after the first eight.

These results show the code paths under controlled fixtures. I tried to start the local planner
for a fresh Luna session, but it exited because its configured Codex provider is not signed in.
No live result was recorded for the latest changes. The available recipe options still come from
the existing recipe catalog; no additional database was connected in this change.
