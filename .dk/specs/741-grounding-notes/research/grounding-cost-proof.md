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

SC-005 needs B below A and below C. B is 6.9 % above C and 69.7 % above A. The `ground.usage` records are in each clone's `.dk/runs/events.jsonl`; no transcript text is in this file.

## What the transcripts show (tool-call names only)

- B ran `dkify --json ground status` and read the note first, as the new `/dk-specify` step says. It did not re-read the source files, and it edited the note.
- C read `src/jobs.py` and `src/scheduler.py` (two reads and one grep) and then wrote its own note.
- Both took 8 API messages in the window. B's extra input is mostly cache reads, which grow with the context of each turn.

So the guidance was followed, and it saved the source reads. In this project the saving was smaller than the cost of the status call, the note and the note edit. With a 60-line project, re-reading the sources is cheap; the notes can only pay back where the area is large. One sample per arm also cannot tell a 7 % difference from noise.

## Spend

Four headless invocations: A specify $0.26, A plan $0.51, C $0.31, B $0.33. About $1.41 in total at the reported `total_cost_usd`, or about 1.8M tokens counting cache reads (68 uncached input, 149,683 cache write, 1,618,155 cache read, 38,739 output). That is more tokens than the 0.2 to 0.45M estimated, because cache reads are counted; the cost was a fraction of that estimate in dollars.

## Not done

No re-run, per the row. A fair test of SC-005 needs a larger area, several samples per arm, and the same brief for both arms of the comparison.
