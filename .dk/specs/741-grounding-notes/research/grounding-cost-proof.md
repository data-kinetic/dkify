# SC-005: the grounding cost of a second planning run (T014)

**Result: not met in this sample.** Arm B, which cited the notes, cost more than the control and more than arm A. Recorded as it came out; not re-run (T014's rule).

Run 2026-10-20 with Claude Code 2.1.304, `claude-sonnet-5-5` for every arm, `claude -p --output-format json`, in scratch clones of one small dkify project (a two-file job scheduler, about 60 lines, with its test). Skills were rendered from this branch (`dkify sync`). Philipp approved the spend on 2026-10-20.

## The runs

| Arm | What ran | Session |
|---|---|---|
| A | brief 1 (a retry limit for failed deliveries), no notes: `/dk-specify`, then `/dk-plan` with `--resume` in the same session; `.dk/ground/` committed afterwards | `158d3c07-363b-4afb-bfac-b73f744bbeca` |
| C | brief 2 (pause and resume a job), no notes, `/dk-specify` only: the control | `411785a2-b888-4309-8f62-0e3e32217f02` |
| B | brief 2 with A's committed `.dk/ground/scheduler.md` (8 facts, all fresh) and a "Current state" line citing it by area, `/dk-specify` only | `5cbda645-0943-40f5-849d-a56c802d9918` |

Both briefs are about the same area (scheduled job delivery). A wrote one note of 8 facts, each sourced to `src/jobs.py` or `src/scheduler.py`.

## The measurement (`scripts/ground_cost.py`, first prompt to first write of `spec.md`)

| Arm | Feature | API messages | Input (prompt + cache read + cache write) | of which uncached | Output |
|---|---|---|---|---|---|
| A | 001-scheduler-delivery-retry | 5 | 221,469 | 10 | 5,845 |
| C | 001-pause-scheduled-jobs | 8 | 358,344 | 16 | 9,115 |
| B | 002-pause-resume-jobs | 8 | 375,776 | 16 | 9,064 |

SC-005 needs B below A and below C. B is 4.9 % above C and 69.7 % above A. The `ground.usage` records are in each clone's `.dk/runs/events.jsonl`; no transcript text is in this file.

## What the transcripts show (tool-call names only)

- B ran `dkify --json ground status` and read the note first, as the new `/dk-specify` step says. It did not re-read the source files, and it edited the note.
- C read `src/jobs.py` and `src/scheduler.py` (two reads and one grep) and then wrote its own note.
- Both took 8 API messages in the window. B's extra input is mostly cache reads, which grow with the context of each turn.

So the guidance was followed, and it saved the source reads. In this project the saving was smaller than the cost of the status call, the note and the note edit. With a 60-line project, re-reading the sources is cheap; the notes can only pay back where the area is large. One sample per arm also cannot tell a 5 % difference from noise.

## Spend

Four headless invocations: A specify $0.26, A plan $0.51, C $0.31, B $0.33. About $1.41 in total at the reported `total_cost_usd`, or about 1.8M tokens counting cache reads (68 uncached input, 149,683 cache write, 1,618,155 cache read, 38,739 output). The 0.2 to 0.45M estimate did not count cache reads.

## Not done

No re-run, per the row. A fair test of SC-005 needs a larger area, several samples per arm, and the same brief for both arms of the comparison.

## T014b: larger comparison

Recorded in tasks.md as T015: dkify ids are `T` plus digits, so `T014b` is a skipped row there, and T015 carries no `[needs:T014]` because T014 stays held and red, which would keep this row from ever beginning. Philipp approved about $10-25 on 2026-10-20; the runs cost $4.54.

**Result: met on the medians, not in every pair, and not separable from noise at this sample size.** B's median is below both C's and A's; B was below C and A in two of three pairs, and the middle pair went the other way by a wide margin.

### Setup

- Project: a scratch local clone of dkify's own source at `origin/main` 436236b9 (v3.9.1 plus #801), a fresh clone per run, nothing pushed. Skills and hooks rendered from this branch (`dkify sync` with this checkout's dkify), the same install for every arm.
- Area: the gates and `dkify task verify` path: `src/dkify/gates.py` (717 lines), `taskrun.py` (1,152), `tasks.py` (248), `tasks_cli.py` (261): 2,378 lines in four files, in a repository of about 22,800 lines of source.
- Briefs, in this folder: `t014b-brief1.txt` (a per-gate `retries` setting, arm A) and `t014b-brief2.txt` (`dkify task verify --skip-gate`, arms B and C); `t014b-promptA.txt` and `t014b-promptC.txt` are the exact prompts. Arm B's prompt is brief 2's prompt plus a "Current state (verified)" paragraph naming `.dk/ground/<note>` (the note A wrote) and saying to cite it.
- Arms: A x3 ran `/dk-specify` brief 1 then `/dk-plan` resumed in the same session; its `.dk/ground/` note was kept. C x3 ran `/dk-specify` brief 2 with no notes. B x3 ran `/dk-specify` brief 2 in a fresh clone carrying the note of the A run with the same number, committed.
- Headless: Claude Code 2.1.304, `claude-sonnet-5-5` for all, `claude -p --output-format json --model sonnet --permission-mode acceptEdits --max-budget-usd 4`, one invocation at a time, in the order C1 B1 A2 C2 B2 A3 C3 B3 (A1 first), so drift in the model or the machine hits the arms alike.
- Measured with `scripts/ground_cost.py` from each clone, from the first prompt to the first write of `spec.md`. The three A notes were 13, 12 and 11 lines.

### Per run (window: first prompt to first `spec.md` write)

Input is prompt + cache read + cache write. Cost is the whole invocation's reported `total_cost_usd` (A's `/dk-plan` step excluded; it is listed below).

| Arm | Run | Feature | API messages | Input | Cache read | Cache write | Output (incl. thinking) | Cost |
|---|---|---|---|---|---|---|---|---|
| A | 1 | 760-gate-retries | 9 | 481,568 | 427,708 | 53,842 | 13,377 | $0.45 |
| A | 2 | 760-gate-retries | 6 | 330,093 | 275,579 | 54,502 | 7,220 | $0.36 |
| A | 3 | 760-gate-retries | 9 | 498,268 | 445,020 | 53,230 | 8,695 | $0.39 |
| C | 1 | 760-skip-gate-flag | 10 | 509,261 | 462,630 | 46,611 | 6,060 | $0.41 |
| C | 2 | 760-skip-gate | 7 | 354,123 | 303,219 | 50,890 | 7,923 | $0.45 |
| C | 3 | 760-skip-gate-flag | 6 | 284,164 | 239,597 | 44,555 | 6,869 | $0.31 |
| B | 1 | 760-skip-gate | 6 | 271,397 | 237,053 | 34,332 | 4,696 | $0.24 |
| B | 2 | 760-skip-gate | 10 | 553,867 | 501,237 | 52,610 | 9,965 | $0.42 |
| B | 3 | 760-skip-gate-flag | 6 | 270,682 | 236,488 | 34,182 | 4,266 | $0.23 |

Uncached prompt tokens were 12 to 20 in every run.

### Medians and comparison

| Arm | Median input | Range | Median cost |
|---|---|---|---|
| A | 481,568 | 330,093 to 498,268 | $0.39 |
| C | 354,123 | 284,164 to 509,261 | $0.41 |
| B | 271,397 | 270,682 to 553,867 | $0.24 |

- B against C, medians: -23.4 %. B against A, medians: -43.6 %.
- B below C in each pair? Pair 1 yes (-46.7 %), pair 2 **no** (+56.4 %), pair 3 yes (-4.7 %): 2 of 3.
- B below its own A in each pair? Pair 1 yes (-43.6 %), pair 2 **no** (+67.8 %), pair 3 yes (-45.8 %): 2 of 3. A is a different brief, so B against A is a weaker comparison than B against C.
- The ranges overlap: B's and C's both span roughly 270,000 to 550,000. B2 is the run that spoiled it, at 10 messages.

### What the transcripts show (tool-call names and counts only)

Before the first `spec.md` write, B1 and B3 made 4 file reads each (2 and 4 of them source files) and one or two `dkify ground status` calls; C runs made 5, 18 and 10 reads and A runs 8, 10 and 12. B2 made 16 reads (12 of them source files), about as many as C2's 18, so the note saved it little. Where B followed the note, it was cheaper by roughly the cost of the source reads it skipped, as the guidance intends; B2 is the case where the agent read the note and the sources anyway. A's `/dk-plan` step (resumed) wrote no `plan.md` in any of the three runs (A1's reply named an open clarification); the notes came from the specify step. I can't tell from counts alone why B2 re-read; no transcript text is kept here.

### SC-005 verdict

SC-005 asks for B below A and below C. **It is met on the medians (-23.4 % against C, -43.6 % against A) but it did not hold in every pair (2 of 3), and with three samples per arm and overlapping ranges it is not shown beyond noise.** On a 2,378-line area the saving is visible where the agent trusted the note (B1 and B3 spent 47 % and 5 % less than their controls); T014's small project showed no saving. A fair statement for the PR: the guidance helps on a real area, the effect is not yet reliable.

### Spend

Twelve headless invocations in all, nine specify runs and three resumed `/dk-plan` steps, no re-runs: $4.54 at the reported `total_cost_usd` (A $2.48 with its plan steps, C $1.17, B $0.89). In tokens: 188 uncached input, 499,322 cache write, 4,804,059 cache read, 87,482 output: 586,992 without cache reads, 5,391,051 with them.
