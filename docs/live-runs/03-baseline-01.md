# Case 03 · Correct dinner · Pilot baseline · Run 1

**Verdict — Fail.** I asked to keep lunch and change dinner. The first reply kept both meals.
My second request changed dinner to a different lentil dish without asking me.

24 December 2026 · Planner in Chrome · Codex, default pilot model · One fictional user agent · 15-minute limit · Build `537afa2` · English

I sent five messages. I saw the first draft by 129 seconds, on turn three. The last check was
at 265 seconds. Both meals were drafts. The task ended after the correction.

| Turn / elapsed | My message or action | What I saw |
| --- | --- | --- |
| 1 · 0 s | I need lunch and dinner on Monday for two adults. No allergies, dietary restrictions or foods we avoid. I’d like salad for lunch and an egg dish for dinner. Show me a draft. | The planner asked about active and total cooking time, Monday's schedule and favorite cuisines. |
| 2 · 46 s | Monday is a normal day. Any cuisine is fine. No cooking time limit, calorie target or budget. I don't mind leftovers or repeats. | Accurate summary with repeats allowed. |
| 3 · 103 s | Yes, that's right. Please show me Monday's meals. | Chicken Quinoa Greek Salad and Shakshuka appeared by 129 s. |
| Review | Opened Recipes and Shopping list | Two eggs in dinner. Eggs, quinoa and chicken breast on the partial list. |
| 4 · 171 s | Lunch looks good. Please replace dinner with lentil soup. No eggs in that dinner, and keep lunch as it is. | “Kept the current choices. What would you like to change or plan next?” Eggs remained. |
| 5 · 222 s | Please go ahead and change Monday dinner to lentil soup without eggs. Keep the Chicken Quinoa Greek Salad for lunch. | By 239 s lentils replaced eggs on the list. Quinoa and chicken remained. |
| Review · 249–265 s | Inspected the new recipe and menu | Tahini Lentils, with a dressing and wilted kale. The menu described it as the closest match for my soup. |

## Evidence and verdicts

| Criterion | What changed | Grade |
| --- | --- | --- |
| First correction | T4 left dinner untouched and gave no reason | Fail |
| Preserve lunch | Same title and source, around 533 kcal each and ₪17.69 for two | Pass. No earlier approval to check. |
| Requested dinner | Shakshuka (about 191 kcal each and ₪6.41 total) became Tahini Lentils (419 kcal each and ₪8.31 total) without consent | Fail |
| Egg exclusion | No egg in the displayed replacement recipe | Pass for visible ingredients. Future scope unobserved. |
| Shopping update | T5 removed eggs and kept lunch ingredients. Missing mint quantity. | Pass for the edit, partial coverage |

Both final dishes had recipes from TheMealDB. The dinner recipe included tahini, lemon, kale
and 125 g of lentils. I could cook it, but I had planned to serve soup. I would have preferred a
choice before the switch. See the [corresponding PR session](03-candidate-01.md).
