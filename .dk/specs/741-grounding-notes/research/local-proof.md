# Local proof: 741-grounding-notes (T013)

Run 2026-10-20 on the head after `origin/main` (v3.9.1 and after) was merged at 6b6ebedb.

## Full gate

`PYTEST_XDIST_AUTO_NUM_WORKERS=2 uv run --frozen dkify gates run`, once, on the clean committed head:

```
  gate pytest       pass         263.6s
full-gates record for 6b6ebedbac44: pass
gates: pass
exit 0
```

The gate passed in 263.6 s, and the full-gates record covers the merge, so `dkify tasks` no longer says NOT VERIFIED (#708).

## Core budget

- `src/dkify` is 15,093 non-blank Python lines against `CORE_LINES = 15100`; `test_core_line_budget` passes.
- T001 measured 15,075 before any change. The 18 lines in between came from `origin/main` (3.9.1), not from this branch: `git diff origin/main --stat -- src/dkify` lists only `share/` files (command bodies, one template, the Codex rules), and no `.py` file. This feature adds 0 core lines.

## Body sizes (limit 9,216 bytes)

| Body | Bytes |
|---|---|
| `dk-specify.md` | 3,416 |
| `dk-plan.md` | 4,248 |
| `dk-auto.md` | 4,756 |

## Quickstart sections 1 to 4, in a scratch repository

```
init exit 0
$ dk ground status
no .dk/ground/: nothing to check
exit 3
$ dk ground status (after the note)
dkify ground status: 1 fact(s) in 1 area(s), 0 stale, 0 unverifiable
exit 0
$ dk ground status (after the change)
STALE        scheduler.md:3  jobs.update merges the delivery settings  (src/jobs.py @ 0f58df2)
dkify ground status: 1 fact(s) in 1 area(s), 1 stale, 0 unverifiable
exit 1
--- section 2
unchanged on the branch: cite 09d7109fdaffce91381d3a7e8a7f3487372345b9
Squash commit -- not updating HEAD
$ dk ground status (after squash)
dkify ground status: 1 fact(s) in 1 area(s), 0 stale, 0 unverifiable
exit 0
--- section 3
sync exit 0
.claude/skills/dk-plan/SKILL.md:19:   Read the grounding notes first: `dkify --json ground status`, then `.dk/ground/<area>.md` for the area
.claude/skills/dk-specify/SKILL.md:20:4. **Ground it.** Run `dkify --json ground status`; exit 3 means there are no notes yet, and this area
47:6. **Commit the plan.** When the phases are done, commit the feature's planning docs and decisions on their own: `git add .dk/specs/<feature>/ .dk/memory/decisions.md && git commit -m "docs(<feature>): spec, plan and tasks"`. When the run wrote grounding no
# <area>

<!--
A grounding note: what is true of this area of the system today, with the files each fact came from.
Save as .dk/ground/<area>.md and commit it. `dkify ground status [<area>]` checks every fact against the repository.

A fact is a bullet that ends in a bracketed source. Every other line is prose.
  - <fact> [src: <path>, <dir>/ @ <sha>]     the system's own files, repository-relativ--- section 4
{"ts": "2026-10-20T13:45:27+0200", "event": "ground.usage", "schema": "dk.ground-usage.v1", "revision": 1, "feature": "001-demo", "agent_session_id": "11111111-2222-4333-8444-555555555555", "window": {"started_at": "2026-10-20T09:00:00+00:00", "ended_at": "2026-10-20T09:00:30+00:00"}, "messages": 4,
{"ts": "2026-10-20T13:45:27+0200", "event": "ground.usage", "schema": "dk.ground-usage.v1", "revision": 1, "feature": "001-demo", "agent_session_id": "11111111-2222-4333-8444-555555555555", "window": {"started_at": "2026-10-20T09:00:00+00:00", "ended_at": "2026-10-20T09:00:30+00:00"}, "messages": 4,
```

Section 1: exit 3 with no notes, then 0 with one fresh fact, then 1 with the fact stale after the change. Section 2: the fact cites the merge-base, and after a squash merge it is still fresh. Section 3: `dkify sync` renders the bodies with the status call and the commit step naming `.dk/memory/decisions.md` and `.dk/ground/`. Section 4: `scripts/ground_cost.py` on the `ground-usage` fixture gives 187 prompt, 73 completion, 4,370 cache read and 300 cache write over 4 messages, equal to `expected.json`.

## Not run

T014, the three live planning runs of SC-005, is separate.
