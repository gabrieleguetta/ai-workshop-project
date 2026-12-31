# Hebrew workflow | live session report

**Verdict: Partial pass.** A Hebrew user completed a five-lunch plan, approved it with short replies, changed one meal, and received Hebrew recipe and shopping details. The revised meal was accepted without retyping the entire plan. This was one live session on the local candidate build, not a repeated Luna run.

| Detail | Observation |
| --- | --- |
| Date and interface | 31 December 2026, local Planner web app |
| Provider | Codex, gpt-6.1-sol |
| Language | Hebrew |
| Task | Five lunches, one diner; repeat meals allowed; user supplied a dish for each day |
| User turns | 6, including the initial plan, approvals, one change, and final request for recipes and shopping list |
| Final state | The requested Tuesday chicken breast in pita with tahini was selected and approved. Other meals remained in the plan. |

## Session observations

1. The participant entered a five-day request in Hebrew. The planner returned a Hebrew summary and asked for confirmation.
2. A short Hebrew yes advanced to the first day's proposal. Approving that day showed the remaining meals together, as requested.
3. The participant replaced Tuesday's chicken breast with a specific pita meal. The app retained the rest of the plan and showed a selectable matching option.
4. The participant approved the replacement in Hebrew.
5. The participant requested all full recipes and a shopping list in Hebrew. The final reply contained recipe sections, ingredient quantities, preparation instructions, and a consolidated shopping list. Numeric calorie and ILS cost estimates appeared for the meals. The log confirms the data was returned; numeric accuracy was not independently verified.

## Evaluation

| Criterion | Grade | Evidence |
| --- | --- | --- |
| Hebrew input and response | Pass | Summary, corrections, approval and final recipe/list response were in Hebrew. |
| Confirmation without retyping | Pass | Short yes replies advanced the plan and approved the selected replacement. |
| Hebrew meal lookup | Pass | The replacement resolved to a recipe instead of leaving a Hebrew title without recipe data. |
| Nutrition, cost and prep metadata retained | Pass for presence | The plan and final response included numeric calories, ILS cost and preparation-time estimates. Accuracy and market-price freshness were not established. |
| Recipe display | Pass | Full ingredients and instructions appeared in the final response. |
| Shopping list | Pass | A consolidated list with quantities appeared in Hebrew. |
| Full parity across all functionality | Not established | This single run did not exercise every dietary, allergy, unavailable-side, or shopping-edit branch. |
| Luna re-run | Blocked | Luna hit the account usage limit before a second live-agent report was returned. This does not invalidate the recorded live session; it means the repeat run remains unmeasured. |

## Automated evidence

The local regression suite completed with **304 passed**. It includes seven Hebrew workflow tests covering all six recorded replacements and ambiguity clarification, translation without losing approval or recipe identity, five Hebrew meals and shopping output, side handling, and recipe/list retrieval. A headless browser smoke check also passed for RTL layout, approval controls, displayed numeric values, recipe instructions, and the shopping view. These checks use controlled local fixtures; they do not establish nutrition accuracy or exhaustive live-model behavior.

## Remaining check

Repeat this exact task with Luna when the account quota permits, then exercise an unavailable side and an allergy-scoped recipe in Hebrew. Compare the visible recipe and shopping quantities and inspect whether estimates remain clearly labeled.
