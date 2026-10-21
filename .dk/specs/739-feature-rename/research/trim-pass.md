# Trim pass: 739-feature-rename (T012)

Measured 2026-10-21 on the head after `origin/main` (v3.10.0) was merged at 33558d36. `task verify` cannot put a count in a commit message, so the per-row counts are recorded here, from each row's before and after (non-blank lines of `*.py` under `src/dkify`).

| Row | What | Lines |
|---|---|---|
| T015 | `rename()` reads the swarm runs through `swarm.manifests` (−7) and `cmd_add` drops an unused import in `tags.py` (−1) | −8 |
| T016 | the backticked `**Feature**:` value (changed in place) and the first-line title (one line) | +1 |
| T019 | a number keeps the slug (2), a taken number is refused naming the next free one (2) | +4 |
| T020 | three behaviour-preserving cuts of the `core-trim` range (`436236b9..b528bb69`) in `report.py`, `cli.py` and `taskrun.py`, with the five cuts of the range together | −21 |
| T017 | `_carry` and the already-moved path (about 9), `taskrun._record` numbering and `report.attempt_lines` skipping a carried line (2) | +11 |
| T018 | the three group patterns (3), `git grep` and grouping (5), the commit and branch commands (1), the result keys (2), the report in `cli.py` (4) minus lines folded away | +14 |
| **This feature** | | **+1** |

Against `main` (15,303 on v3.10.0): `src/dkify` is 15,304. Before the merge it was 15,100 against 15,099, so the sum is the same.

## Looked at and kept

I read every line the feature adds to `features.py`, `cli.py`, `taskrun.py` and `report.py` for duplicated parsing, helpers that existing code already covers and long conditionals.
- `swarm.manifests` and `runlog.latest_by_task` already replace the two hand-written readers the first plan had; nothing is left to fold.
- `_GROUPS` stays three patterns: they differ in shape, and one alternation would hide which group a path is in.
- The taken-number refusal reuses `all_features` and `taken_numbers` as `create()` counts them; sharing a helper with `create()` would cost more lines than it saves (a `def` and a `return`).
- `_carry` reads the recorded active feature itself because `active()` answers with the branch first, which is not the question.
- `report.attempt_lines` skips a carried line with one condition on `renamed_from`; the alternative, a separate filter in `report` and in `usage`, is two places.

Behaviour notes, from the worker that built T017:
- a swarm setup failure (attempt 0) now makes the next attempt 1 instead of 2, because `taskrun._record` numbers from the highest attempt on record, not the count of lines;
- a `merged` line no longer counts as an attempt in that numbering;
- a rename A to B and back to A carries nothing back to A, as the rule says: A still has its own latest attempts.
