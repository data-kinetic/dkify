# T007: local proof (2026-10-28)

Head: `1727cbf6` (T001 to T006 landed). Merge base with `origin/main`: `aac4d8c5` (`git merge-base HEAD origin/main`); every
delta below is against it. The full-gate result is the verify of this row (T007), which the lead queues; the `gates run`
below measures this repository's own gate at the new share.

## This repository's gate at the default share

- Request: `uv run --frozen dkify --json gates list` gives the one gate, `pytest`, `"workers": 4` with `"budget": 7`, and the
  text line ends `[extra]  4 of 7 slots`. Before T004 it was `"workers": null` (T001's baseline). The gate declares no
  `workers`, so 4 is the default share: `min(4, ⌈7/2⌉)`.
- Grant: `uv run --frozen dkify gates run`, once, through
  `~/.local/share/dk-chief-of-staff/tools/solo-run "dkify-rs 833-T007-gates-run" 14 -- timeout 7200 uv run --frozen dkify gates run`.
  Run `20261028T014522-c751c0` (`.dk/runs/full-gates.json`: head `1727cbf6`, `verdict: pass`). solo-run started it alone at
  01:45:22, load 4.14, with no other gate or slot held, so the grant equals the request (4 of 7).
- Time: `gates/pytest.log` — `4189 passed, 15 skipped in 216.55s (0:03:36)`; the gate records 216,771 ms and `gates run`
  itself took 216.9 s (`real 216.92`). The post-`gates run` "NOT VERIFIED: HEAD merges origin/main" line is cleared by this
  record.
- Comparison on the same share: T005's verify 231.1 s and T006's verify 237.8 s (queued, busier machine); 216.8 s solo at
  load 4.14.
- **`timeout_s` stays 600; `.dk/config.toml` is unchanged.** Twice the measured time is 433.6 s, which does not exceed 600, so
  the row's condition for raising it is not met. The 600 s limit leaves 166.4 s beyond a run twice as slow as this one, and
  383.2 s (1.8×) beyond the run itself. Raising it by rule would have rounded 433.6 s up to 480 s and cut the room for a
  slower machine by 120 s, for no measurement behind it.

## SC-001: the reproduction

`uv run --frozen python .dk/specs/833-uncapped-gate-share/research/repro_uncapped.py` on this head:

```
configured: e2e workers=2, docs workers=1, budget=4
e2e (no workers) holds 2 of 4 slots
docs (workers = 1) got 1 slot(s) beside it
```

The undeclared gate holds 2 of 4 slots and the declared 1-slot gate starts beside it. On f87126ed the same script printed
`e2e workers=None`, a grant of 4 of 4, and `docs (workers = 1): TimeoutError: no slot in the machine's gate budget (4)
within 2s` (T001's baseline and `research/repro-uncapped.log`).

## Core line budget (FR-008, SC-005)

- `uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_budgets.py` (includes `test_core_line_budget`):
  7 passed, 1.4 s.
- `src/dkify` non-blank Python lines (the test's count, `rglob("*.py")` over non-blank lines): **18,545** on this head, 18,542
  at aac4d8c5. Delta **+3**. Cap 20,000; headroom 1,455.
- Per commit: `aac4d8c5` 18,542, T004 `84b14679` 18,543 (+1), T005 `6cd482be` 18,545 (+2), T006 `1727cbf6` 18,545 (comments
  only, no Python).

## No configuration key, no doctor code, no dependency (FR-008)

- `git log --oneline origin/main..HEAD -- src/dkify/budget.py src/dkify/doctor.py src/dkify/config.py` prints nothing (0
  lines), which stays true after main and #906 are merged in: the feature changes neither the allocator nor the
  `dk.gate-budget.v1` protocol.
- `git diff --stat aac4d8c5..HEAD -- src/dkify` lists exactly two files: `gates.py` (13 insertions, 10 deletions) and
  `share/config.defaults.toml` (2 and 2, comment text). No new dependency (`pyproject.toml` untouched), no new `[gates]` key.

## The gate's other results

The proof's full gate is the verify of this row; `gates run` above passed it on this head (`4189 passed, 15 skipped`, exit 0).

One ground fact is stale, as T006 said it would be: `uv run --frozen dkify --json ground status gate-budget` gives 11 facts
and flags line 13 (the packaged config text's share, cited at `6cd482be`), because T006's verify commit is what changes
`config.defaults.toml`. No gate or test reads it, T007 declares no ground file, so it is re-grounded by the next feature that
touches the area rather than from this row.
