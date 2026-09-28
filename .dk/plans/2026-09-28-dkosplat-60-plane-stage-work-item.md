# DKOSPLAT-60 — `/dk-plane`: stage = one work item; merged → Verifying, never Done

Stage 1 of `.dk/specs/030-dkv3-fortnight` (T001–T013, FR-011–FR-020, US-1–US-4). PR title
`[DKOSPLAT-60] feat(plane): …`. Every Plane-client change is in the vendored client under
`templates/scaffold-orchestrate/`; nothing new lands in dkify core (#441).

## The model

- A feature is an epic. Each stage in `stage-status.md` is one work item under it
  (`stage:F/<n>`, named `F · Stage <n> — <title>`), and each task is parented to its
  stage's item. The stage view comes from `dkify feature verify F --json`, falling back to
  the stage-status headings.
- A merged stage, a closed stage and a ticked task go to **Verifying** (the state, or the
  `dk:verifying` label when the project has no such state). Done is written by the
  validator only: every write goes through `_guarded_write`, which refuses a
  completed-group state with `DoneStateRefused` before any HTTP call. Completed states are
  found by group, falling back to the name.
- No synthetic cycle. Cycles are emitted only when `plane.cycles` declares them.
  `stage_maps_to: cycle` is migrated to `work_item` when it is the unedited default, and
  `plane-cli doctor` reports it as unsupported.
- `plane-cli link` adopts a hand-seeded item by `<PROJECT>-<seq>`. `ref` prints that
  reference, and PRs are titled `[<ref>] …`. `reconcile --merged` moves an item to
  Verifying and drops `dk:in-flight`.

## Steps

| Task | What | Commit |
|---|---|---|
| T001 | orchestrate suite runs in CI (shard 1) | `e6fea3a` |
| T002 | Done-guard planted violation, red first | `c580d01` |
| T003 | `completed_ids` by group, `DoneStateRefused`, guard in `_guarded_write` | `8a0474d` |
| T004 | dry-run plan validated against the Done guard | `97a0b84` |
| T005 | Verifying state and the `dk:verifying` fallback | `c1c0865` |
| T006 | `load_stage_view()` with the headings fallback | `2fcb09c` |
| T007 | planner: one work item per stage, tasks parented, `stage_items` | `b47a4c8` |
| T008 | `link`, `ref`, `reconcile --merged` | `f75396f` |
| T009 | synthetic cycle removed; declared cycles only | `71b3364` |
| T010 | config defaults, `cycle` migration, doctor finding | `682eee9` |
| T011 | prose: `dk-plane.md`, `scaffold/plane.md` (SC-003 grep: 0) | `c5f9bc1` |
| T012 | release-ledger entry, no version bump | `8e636ab` |
| T013 | exit gate (below) | this commit |

## Exit gate (DKOSPLAT-60)

Verified 2026-09-28 against `45806d1` + T013, orchestrate suite in a CI-equivalent uv venv
(`uv pip install -e "templates/scaffold-orchestrate[dev]"`, Python 3.11).

- [x] `tests/test_done_guard.py` is red on `origin/main` (`2262d29`): **46 failed, 15
      passed**. Every verb client (move, handover, lifecycle, populate, push) fails
      `DID NOT RAISE ConfigError` for a completed-group payload, and handover, populate and
      push write the Done state, in both the groups-present and groups-absent variants.
- [x] `tests/test_done_guard.py` is green after: **61 passed**. The refusal names the
      validator, and the fake client records zero writes and zero non-state reads in both
      variants.
- [x] The `stage_maps_to: cycle` doctor fixture passes:
      `tests/test_cli.py::test_doctor_reports_stage_maps_to_cycle_as_unsupported`.
- [x] SC-004 passes: `tests/test_stage_items.py::test_exit_gate_sc004_three_stage_dry_run`.
      On a 3-stage feature, `push --dry-run --json` plans 3 stage items, each parented to
      the epic, with every task under its stage. It plans 0 cycles and 0 Done-group states,
      although the project has a completed state, and the verified stage lands in Verifying.
- [x] The full orchestrate suite is green: 237 passed, 3 skipped (the live tests, which
      need `DKPLANE_LIVE=1`).
- [x] `dkify upgrade --check` reports "Up to date" against HEAD's manifest. A fresh
      worktree does report `+ .env.example`, but that file is gitignored and absent from
      every checkout (T010-B002), so it is not drift in the tree.
- [ ] `[DKOSPLAT-60]` PR merged, and DKOSPLAT-60 moved to Verifying. Not a runtime check;
      it is open until the merge.

### Review fixes (PR #501)

- **Done items stay Done.** The guard only refused writes *to* Done; push and
  `reconcile --merged` would move an item already in Done back to Verifying. Both now go
  through `diff.status_patch`, one helper (NODUP), which leaves a completed-group item's
  state and labels alone. The completed set is the guard's live read plus the cache's
  `completed_ids`. The item is reported as "already Done (validator-owned); state left
  alone" (`report.done_left_alone`, or `skipped` on the `--merged` entry).
  - Red first: the three new `tests/test_done_guard.py` cases (push of a ticked task,
    push of a closed stage, `reconcile --merged`, in both group variants) gave **6
    failed, 61 passed**. Push wrote `('PATCH', '…/work-items/w1/', {'state':
    'st-ver'})` (`w2` for the stage) onto the Done item, and reconcile applied `{'state':
    'st-ver', 'labels': []}`.
  - Green after: `tests/test_done_guard.py` **67 passed**.
- **`link` protects hand-seeded items.** It also adopts the feature's epic
  (`specs/F/`). Several stages may share one item: it is planned once, never renamed,
  and Verifying only when every stage on it is. Other sharing exits 7.
  `plane.task_items: create | none` is new, with a default of `create`. This repo sets
  `stage_items: link-only` and `task_items: none`. Under `link-only`, an unlinked epic
  is not created either, and each unmapped ref names its `plane-cli link` command. A
  fixture mirroring the seeded DKOSPLAT project (epic item, -60/-61/-64/-75/-77, with
  S2, S3 and S7 on -77) plans zero creates, and with one stage unlinked it plans zero
  creates and names that stage.
- `find_work_item_by_ref` makes one direct fetch (`GET workspaces/<slug>/work-items/
  <PROJECT>-<seq>/`) instead of paging through every item.
- Full orchestrate suite: 260 passed, 3 skipped.

#### Round 2

- **(f) Cancelled items stay cancelled.** `diff.status_patch` also leaves an item in a
  cancelled-group state (by group, else the name "Cancelled") alone. It is reported as
  "already Cancelled; state left alone" (`report.cancelled_left_alone`, or `skipped`).
  Writing TO a cancelled state stays unguarded: dkify's mapping never resolves to one,
  and a manifest may cancel on purpose.
  - Red first, against this head (code stashed, new tests kept): **6 failed, 67
    passed**. Push wrote `('PATCH', '…/work-items/w1/', {'state': 'st-ver'})` onto the
    Cancelled task item (`w2` for the stage), and `reconcile --merged` applied
    `{'state': 'st-ver', 'labels': []}`, in both group variants.
  - Green after: `tests/test_done_guard.py` **73 passed**.
- **(d) The client reads the config.** `stage_items` and `task_items` resolve as: the
  flag, else `plane.*` in `.dk/config.yaml` (`--config`), else `create`. This holds for
  push, pull and reconcile. With this repo's block as the config, a bare `push --dry-run`
  against the seeded fake project plans 0 creates. `--stage-items create` overrides it.
- **(e) link-only refuses.** An unlinked stage or epic makes `push` exit **7**
  (conflict-needs-human, kind `unmapped`), dry run included. It writes nothing, prints
  the `plane-cli link` hint on stderr, and puts it in `partial.report.unmapped_remedy`.
- Full orchestrate suite: 272 passed, 3 skipped.
