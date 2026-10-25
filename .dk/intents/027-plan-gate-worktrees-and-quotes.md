---
id: "027"
title: "Plan-gate judges the right directory and leaves quoted filters alone"
kind: "bugfix"
status: "in-progress"
owner: "Nick King"
created: "2026-10-25"
updated: "2026-10-25"
version: "1.0.0"
appetite: "one PR"
issues: [889, 895, 896, 769]
features: []
---

# Intent: plan-gate blocks only real writes, judged where they happen

## Outcome

After this, plan-gate stops blocking two kinds of edit it should allow. The first is a Codex shell call whose
`tool_input` names a `workdir` in another checkout, such as an isolated worktree with its own plan. The second is
a read-only `gh … --jq '<filter>'` whose filter contains `>`. Agents stop rewording commands to get past the gate.
#895, #896 and #769 are closed with evidence that main already fixes them.

## Users and situation

When an agent works in a swarm lane or an isolated worktree, or reads GitHub data through `gh --jq`, it wants
plan-gate to judge only real writes, in the checkout that receives them, so it is not blocked by its own reads.

## Current state (verified)

Checked on main at 6120f1e6, in `src/dkify/hooks.py` and `src/dkify/features.py`:

- **#895 and #896 (swarm lane branches `dkify/wt/<run>-<task>` blocked) are already fixed.** `features.lane_feature`
  came in with 925f2ce2 (#628), first released in v3.7.1. Both reports came from a 3.6.7 build (0ba50547) that
  predates it (`git merge-base --is-ancestor 925f2ce2 0ba50547` is false). `tests/unit/test_lane_plan_gate.py`
  covers it.
- **#769 (a python heredoc that edits spec.md is blocked) does not reproduce.** `hooks.shell_targets` returns `[]`
  for a `python3 - <<'EOF'` body that opens `.dk/specs/001-x/spec.md` and contains `a > b`. That was reported on
  3.8.1; heredoc bodies became data in 3.9.1 (#794).
- **#889 (Codex workdir).** `plan_gate` resolves each edited path against `payload["cwd"]` only. It never reads
  `tool_input.workdir`, the argument Codex's shell and exec tools take: `exec_command.rs` joins it onto the turn cwd.
  Codex's hook contract documents shell `tool_input` as `{"command": …}`, and the hook's `cwd` is the turn cwd. A
  `workdir` is therefore honoured only if Codex passes it through.
- **Quoted filter false positive (local feedback bb6e827a, hit three times on 2026-10-25).**
  - `shell_targets` returns the union of the quote-aware lexer and `_legacy_targets`, which fails closed by design
    (#673) and is spared only text that `shell_code` marks as data.
  - `is_data()` treats a quoted value as data for `gh`/`git` only after the message flags in `_MSG` (`-m`,
    `--body`, …).
  - So `gh issue view 1 --jq '… capture("> (?<q>[^\n]+)") …'` returns the target `[^\n]+`, and plan-gate blocks the
    read.
  - The same rule is in `src/dkify/share/hooks/omp-dkify.ts` (`MSG`, `isData`), held equal by
    `tests/unit/test_codex_guards.py` and `tests/fixtures/omp/shell_targets.test.ts`.

## Workstreams

### W1. Codex `workdir` decides where relative paths land (P1, #889)

- **Problem:** relative paths in a Codex shell call that has a `workdir` are judged in the session's checkout.
- **Do:** when `tool_input` carries a string `workdir` (or `cwd`), relative edited paths resolve against it,
  joined onto the payload `cwd` as Codex does. The owning project is then found from that path.
- **Don't:** change how Claude or OMP payloads resolve, or let a path outside every project be judged.
- **Done when:** a test sends a Codex `Bash` payload whose session cwd is a feature branch without a plan, and
  whose `workdir` is a worktree on a planned feature. The relative write is allowed, where main blocks it. The same
  payload without `workdir` stays blocked.
- **Risk:** low.

### W2. A `gh` jq filter or template is data (P1, feedback bb6e827a)

- **Problem:** a `>` inside `gh --jq '…'` (or `-q`, `--template`) counts as a redirect.
- **Do:** treat the value after `gh`'s `--jq`, `-q` and `--template` as data, like `--body`. Make the change in both
  readers (Python `is_data` and the OMP `isData`) and add each case to the shared table.
- **Don't:** spare text for `git -q` (it takes no value), for `sed`/`awk` scripts (those can write files), or for
  any other command. The legacy floor otherwise stays fail-closed.
- **Done when:** `shell_targets("gh issue view 1 --jq '… capture(\"> (?<q>x)\") …'") == []` in Python and in the OMP
  extension, where main returns a target. `gh api x --jq '.a' > out.json` still returns `out.json`.
- **Risk:** low.

## Behaviour (kind: bugfix)

- **Current:** as above, under Current state.
- **Expected:** as in each workstream's Do.
- **Unchanged:**
  - every row of `tests/fixtures/omp/shell_targets.json` and every `SHELL_CASES` row;
  - the adversarial linear-time cases;
  - lane plan-gate tests;
  - the 80 ms hook budget.

## Constraints

- Python ≥ 3.12, stdlib only. Plan-gate keeps its budget (no new git call on the plan-gate path).
- Python and the OMP extension stay equal (one table). `bun` runs the OMP fixture tests.
- Gates: `uv run pytest -n auto -m "not timing"`, `uv run pytest -m timing`, the `dkify --version` budget,
  `dkify check`, the CI `attribution` job.
- No change to `.dk/config.toml`, `.github/`, existing gates or versions. Commits use the AGENTS.md author and trailer.

## Out of scope

- The legacy reader splitting on `;` inside a quoted `sed` script (it took `push)/` as an in-place file on
  2026-10-25). That is the fail-closed floor's word reader, and a change to it needs the #673 design reviewed.
- Codex not sending `workdir` to hooks: that is upstream. Note it on #889 if a payload shows it missing.

## Known answers

- Do #895 and #896 need code → no; close them as fixed in v3.7.1 (#628).
- Does #769 need code → no; close it as fixed in 3.9.1 (#794), with the reproduction above.

## Verification

- W1 and W2 tests fail on 6120f1e6 and pass on the branch, with both runs recorded.
- Full gates green; the OMP fixture tests pass under bun.
