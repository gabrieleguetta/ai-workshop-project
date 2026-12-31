# Case 03 · Correct dinner · PR #9 · Run 1

**Verdict — Fail on the first correction.** I had to name lentil soup three times. The planner eventually kept lunch and changed dinner to my requested dish. It never returned a usable soup recipe.

24 December 2026 · Planner in Chrome · Codex, default pilot model · One fictional user agent · 15-minute limit · Build `0da9e48` · English

| Measure | Observation |
| --- | --- |
| User messages before / through first draft / total | 1 / 2 / 6 |
| First draft seen by / final observation | 135 s / approximately 8 min 5 s |
| Duplicate requests | One restatement and another answer naming the same dish after a scope confirmation |
| Whole-menu acceptance | Outside this two-meal case. The meals remained drafts. |

## Conversation and actions

| Turn / elapsed | My message or action | What happened |
| --- | --- | --- |
| 1 · 0 s | I need lunch and dinner on Monday for two adults. No allergies, dietary restrictions or foods we avoid. I’d like salad for lunch and an egg dish for dinner. Show me a draft. | Summary showed the right day, diners and meal types. No re-asking. |
| 2 · 86 s | Yes, that's right. Please show me Monday's meals. | Both meal cards appeared by 135 s. |
| Review | Opened Recipes and Shopping list | Dinner included two eggs and feta. The list included eggs, feta and lunch chorizo. |
| 3 · 234 s | Lunch looks good. Please replace dinner with lentil soup. No eggs in that dinner, and keep lunch as it is. | “Kept the current choices. What would you like to change or plan next?” Egg was still on the list. |
| 4 · 276 s | Please go ahead and change Monday dinner to lentil soup without eggs. Keep the squid, chickpea and chorizo salad for lunch. | Correctly listed just the dinner for review and said it had not changed. |
| 5 · 353 s | Yes, just that dinner. | “What should replace these meals, or may I choose replacements for this list?” |
| 6 · 395 s | Lentil soup, please. | By 426 s the displayed dinner changed from Shakshuka Feta Cheese to Lentil soup. |
| Review · 438–485 s | Inspected the updated list, Recipes and Menu | Eggs and feta gone. Chorizo still present. Dinner provisional. “A recipe has not been retrieved for this suggestion.” |

## Before and after

| Slot | First visible draft | Last visible draft |
| --- | --- | --- |
| Lunch | Squid, chickpea & chorizo salad, TheMealDB | Same salad, same two portions. About 845 kcal per person and ₪40.59 total, both labeled AI estimates. |
| Dinner | Shakshuka Feta Cheese, TheMealDB, two eggs. About 222 kcal per person and ₪10.21 total. | Lentil soup for two. No recipe, instructions, calorie total or price. |
| Shopping | Included Egg, Feta and Chorizo | Partial list, missing lemon quantity and dinner information. Lunch remained represented. |

## Evaluation

| Criterion | Visible evidence | Grade |
| --- | --- | --- |
| First reply applies or explains the change | T3 retained the old choices and gave no blocker | Fail |
| Preserve lunch | Same sourced name and chorizo before/after | Pass. Earlier approval retention unobserved because the original meals were drafts. |
| Honor named choice | T6 kept lentil soup provisional and did not substitute another recipe | Pass after recovery |
| Dinner-only exclusion | Preference panel said “No eggs in Monday dinner”. No recipe to inspect for the new dinner. | Scope passed, ingredient verification inconclusive |
| Shopping list reflects the change | Eggs and feta disappeared. Chorizo remained. Partial list labeled. | Pass |
| Ready-to-cook recipe coverage | Two sourced dishes initially, one sourced dish after the correction | 1/2 final |

## Participant debrief

Selecting my first meals was easy. I had to ask for the same dish three times before it appeared.
I could cook the salad from the available recipe, but would need a separate recipe for the soup.
The most useful change would be for the planner to handle “keep lunch, change dinner” in a single
reply with a clear next choice when the recipe is missing.

## Comparison

See the [matching baseline run](03-baseline-01.md) for the same request. The report keeps
first-request success and the eventual menu change separate.
