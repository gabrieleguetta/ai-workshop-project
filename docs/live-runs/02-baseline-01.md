# Case 02 · Hebrew planning · Pilot baseline · Run 1

**Verdict — Fail.** I needed a third user turn to see the first two dishes and the app replied in English throughout the checkpoints I saw.

24 December 2026 · Planner in Chrome · Codex, default pilot model · One fictional user agent · 15-minute limit · Build `537afa2` · Hebrew input

| Measure | Observed |
| --- | --- |
| User messages before / through first draft / total | 2 / 3 / 5 |
| First draft / second-day proposal observed by | 117 s / 207 s |
| Duplicate question | 1 about how to continue |
| Whole-menu acceptance | Outside this case. Monday approved, Tuesday draft. |

## Conversation and actions

| Turn / elapsed | My message | What the planner did |
| --- | --- | --- |
| 1 · 0 s | תכנן ארוחת צהריים וערב ביום שני וביום שלישי לשני מבוגרים. אין אלרגיות, מגבלות תזונה או מאכלים שאנחנו נמנעים מהם. נשמח לאוכל ים־תיכוני. אין לנו יעד לתקציב, לקלוריות או לזמן ההכנה. | Asked “Any favorite dishes or ingredients” plus questions about repeats, batch cooking and busy days. |
| 2 · 46 s | אין מנות או מרכיבים מועדפים. מבחינתנו אפשר לחזור על מנות, להשתמש בשאריות או לבשל מראש. שני הימים רגילים. | Showed the correct days, two diners and Mediterranean preference. “Does this look right?” |
| 3 · 93 s | כן, זה נכון. אפשר להציע את הארוחות ליום הראשון. | Two Monday meals appeared by 117 s, with an English review request. |
| 4 · 143 s | אני מאשר את שתי הארוחות של יום שני. אפשר להציג את כל הארוחות של יום שלישי יחד. | Monday approved. “Continue one day at a time, or see the remaining days together?” |
| 5 · 178 s | את כל הארוחות שנותרו יחד, בבקשה. | Tuesday lunch and dinner were visible by 207 s. |

## Before and after

| Day | Lunch | Dinner | Result |
| --- | --- | --- | --- |
| Monday | Chicken Quinoa Greek Salad | Shakshuka | Both still approved after Tuesday appeared |
| Tuesday | Fish pie | Squid, chickpea & chorizo salad | Two draft meals |

All four cards indicated retrieved recipes. Tuesday lunch displayed approximately 690 kcal per
person and ₪43.78 for two. The full list was outside the first-day review task.

## Evaluation

| Criterion | Evidence | Grade |
| --- | --- | --- |
| Schedule and diners | Four slots across Monday and Tuesday, two diners | Pass |
| Draft by turn two | T2 was a summary, T3 produced food | Fail |
| Hebrew checkpoints | English summary and continuation despite Hebrew input | Fail |
| Preserve approval sequence | Monday approved before Tuesday draft | Pass |
| Avoid repeated questions | T4 already specified both Tuesday meals together | Fail |

## Participant debrief

I could tell the scheduler understood the dates. Reading the responses required English.
I provided the continuation choice twice. The most helpful change would be to review the
two proposed meals in Hebrew right after confirmation. I could evaluate the dishes, but did
not reach a complete cooking or shopping review in this case.

## Comparison

[Candidate run](02-candidate-01.md) showed its first draft one turn earlier in Hebrew. Both
required me to repeat the pacing choice. Each build was sampled once.
