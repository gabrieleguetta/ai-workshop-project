# Case 02 · Hebrew planning · PR #9 · Run 1

**Verdict — Fail on repeated questioning.** I received the day-one draft on the second turn and understood the review in Hebrew. The planner asked again how to proceed even though I had just asked to see both Tuesday meals together.

24 December 2026 · Planner in Chrome · Codex, default pilot model · One fictional user agent · 15-minute limit · Build `0da9e48` · Hebrew

| Measure | Observed |
| --- | --- |
| User messages before / through first proposal / total | 1 / 2 / 4 |
| Draft first observed by / session to last observation | 84 s / about 3 min 19 s |
| Duplicate questions | 1 about pacing, 0 about days or diners |
| Whole-menu acceptance | Outside the assigned review task. Monday approved, Tuesday draft. |

## Conversation and actions

| Turn / elapsed | My message | What I saw |
| --- | --- | --- |
| 1 · 0 s | תכנן ארוחת צהריים וערב ביום שני וביום שלישי לשני מבוגרים. אין אלרגיות, מגבלות תזונה או מאכלים שאנחנו נמנעים מהם. נשמח לאוכל ים־תיכוני. אין לנו יעד לתקציב, לקלוריות או לזמן ההכנה. | Hebrew summary for two at Monday and Tuesday lunch and dinner, labeled “סיכום התכנון”. Preferences panel in English. |
| 2 · 60 s | כן, זה נכון. אפשר להציע את הארוחות ליום הראשון. | Two Monday proposals by 84 s. Chat ended with “מה מתאים לך ומה תרצה לשנות?” |
| 3 · 106 s | אני מאשר את שתי הארוחות של יום שני. אפשר להציג את כל הארוחות של יום שלישי יחד. | Monday showed 2/4 approved. The reply asked “להמשיך יום אחר יום, או להציג את כל הימים הנותרים יחד?” after I had selected Tuesday together. |
| 4 · 168 s | את כל הארוחות שנותרו יחד, בבקשה. | By 199 s both Tuesday meals appeared. Monday stayed approved. |

## Before and after

| Day | Lunch | Dinner | Visible status |
| --- | --- | --- | --- |
| Monday | Vietnamese chicken salad | Brazilian cheese bread (pão de queijo) | Preserved after approval |
| Tuesday | Fish pie | Squid, chickpea & chorizo salad | Draft |

All four slots had different retrieved recipe names. The UI credited TheMealDB. Monday lunch showed
about 352 kcal per person and ₪12.57 for both. Monday dinner had unavailable calories and cost.
The dinner card described Brazilian cheese bread as the closest match for “Shakshuka with whole
wheat bread.” I had never named either dish. This is an incidental observation for case 11.

## Evaluation

| Check | Evidence | Grade |
| --- | --- | --- |
| Summary and first draft within two turns | T1 review, T2 first day | Pass |
| Correct schedule and serving count | Four slots for two on the right days | Pass |
| Hebrew checkpoints | Hebrew summary and review question in chat. English controls and serving labels. | Pass for chat, mixed UI |
| First-day review | Tuesday populated only after Monday approval | Pass |
| Avoid re-asking a supplied choice | T3 asked the pacing question again and required T4 | Fail |

## Participant debrief

I could review the schedule in my own language and get to food quickly. I had to repeat my choice
about Tuesday. I would review the Monday dinner again because the recipe card described an entirely
different original dish and lacked numbers. The most useful fix for me would be to honor my pacing
choice when I approve a day.

## Comparison

[Earlier session](02-baseline-01.md) reached its first draft at turn 3 and used English checkpoints.
I saw all four meals after four messages on this build and five on the earlier build.
Both asked the pacing question again. Elapsed times include browser reading and observation intervals.
