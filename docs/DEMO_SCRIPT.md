# Five-minute live demonstration

Use the live planner with GPT-6.1-Sol and TheMealDB. This is a deliberately compressed interaction,
not a claim that a normal participant finishes a complete planning session in five minutes.
The exact copy-and-paste messages are in `demo.py` and in the UI's **Demo guide**.

## Preparation

- Run `scripts/start_planner.ps1` on the presentation laptop. Keep it awake and online.
- Use a fresh session and open the Demo guide. Do not use a participant's session for the demo.
- Verify Sol 6.1 access and recipe retrieval with `python demo.py` before class.
- Rehearse the full slot with `python demo.py --paced`. It makes real model and recipe calls,
  records actual response times, checks final approvals and the isolated edit, and paces the
  presentation to 300 seconds. Exit code 1 means timing or workflow needs attention.
- Keep the same model, network, and scenario for class. Live latency varies; repeat if necessary.

## Run of show

| Time | Interaction | What to explain while it runs |
| --- | --- | --- |
| 0:00–1:00 | Paste **Describe the plan**. Review the requirement summary. | The task is collaborative meal planning. The user supplies the days, diners, preferences and scope of the budget. |
| 1:00–2:00 | Paste **Confirm the requirements**. Inspect Monday's proposed meals. | Summary approval precedes planning. Recipes come from a real source; nutrition and prices are local estimates. |
| 2:00–2:35 | Paste **Approve the first day**. | Planning starts with one coherent day. The planner asks how to continue. |
| 2:35–3:20 | Paste **Choose how to continue**. Inspect Tuesday. | The user chooses to see the remaining day together. |
| 3:20–4:00 | Paste **Finish the initial plan**. Open recipes and shopping. | Approval and technical verification are separate. Unknown time is not a zero-minute recipe. |
| 4:00–5:00 | Paste **Make one controlled change**. Inspect Monday dinner and the shopping list. | Only the requested dinner changes; the other meals keep their approval. Show the updated recipe source and explain remaining uncertainties. |

Use the waiting time to explain the product. Keep each explanation to one or two sentences.
The last 15–20 seconds should state the pilot question: can two new users finish the task, retain
control during revisions, and correctly understand missing data?

## Recovery

If a summary needs clarification, answer truthfully rather than approving incorrect information.
If a request fails, use the visible error and retry the message; never claim the operation worked.
If live latency exceeds the slot, finish with what actually completed and disclose the limit.
Do not pre-approve future proposals, invent cooking times, or present cached screenshots as a
live interaction. Rehearsal measurements belong in the validation record, not in invented study results.

## Observed rehearsal

On December 2, 2026, the full paced rehearsal passed again after fixing Windows Unicode console
output. The final change completed at **252.52 seconds** (4:13), and the paced slot ended at
**300.12 seconds** (5:00). All four meals were approved and exactly the requested meal changed.
A freshly cloned/installed copy also passed the recorded HTTP scenario in **79.73 seconds**,
including final whole-menu acceptance, JSONL audit/download, plan export and reset. These are
live model/API checks; Chrome computer-use validation remains pending as described in VALIDATION.md.

The corrected six-message script was rehearsed live on November 25, 2026 with GPT-6.1-Sol and
TheMealDB. With presentation pacing enabled, the last change completed at **256.00 seconds**
(4:16); the full presentation slot ended at **300.00 seconds** (5:00). All four meals were
approved, and exactly the requested dinner changed. A separate unpaced run through the UI's
real HTTP interface passed in **81.52 seconds**, including export and reset. Live latency can
vary, so repeat on the presentation laptop before class.
