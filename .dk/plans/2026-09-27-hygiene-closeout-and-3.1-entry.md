# Hygiene close-out and 3.1 entry plan

Date: 2026-09-27. Branch: `feat/hygiene-batch` at `04fd75d` (88 commits over `a040bfd`; `origin/main` has not moved). Status: **Phase A done, Phase B local steps done, Phase C blocked on Q3.** Owner answers (2026-09-27): Q1 rc2 · Q2 restore · Q3 see below · Q4 yes · Q5 yes.

Sources reviewed: [notes.md](../../notes.md), [the hygiene batch plan](2026-09-26-hygiene-batch.md), [the acceptance record](2026-09-27-hygiene-verification.md), [the backlog proposal](2026-09-27-backlog-hygiene-proposal.md), [the plugins and app-harness proposal](plugins-and-app-harnesses.md), issue #439, and a fresh local run of doctor, `upgrade --check` and the CI-form suite.

## 1. Verification of notes.md against the original plan

Independent re-run on this checkout (macOS, Python 3.14, `pytest tests/ -q -n auto --dist worksteal -p no:cacheprovider`):

| Claim in notes.md | Re-checked | Result |
|---|---|---|
| 5,982 passed / 59 skipped / 1 permitted DK048 failure at `3bb435d` | suite re-run at `04fd75d` | see §1a |
| `upgrade --check` exits 0, Up to date | run | confirmed; also reports one kept retired-target file (`QWEN.md`) and one edited orphan (`.dk/github-ci.yml`) |
| doctor: no DK054; pre-existing mesh **DK055** remains | run | no DK054. The mesh finding is now **DK040** (`mesh.mode: on-http`, mesh unreachable), not DK055. Wording in notes.md and the acceptance record is stale |
| both version declarations `3.0.0rc1`, tag not chosen | `pyproject.toml`, `__init__.py`, `git ls-remote --tags` | confirmed; `v3.0.0rc1` already exists on origin, so this branch cannot ship under its declared version |
| 20 tasks implemented, six groups gated | status paragraphs in the plan | confirmed by record; 34 step checkboxes remain unticked inside tasks whose status paragraph says implemented (cosmetic drift, as notes.md says) |
| three frozen contracts byte-identical | not re-hashed here | taken from the record |
| owner working-tree deletions untouched | `git status` | confirmed: `LICENSE`, `AGENT_HANDOVER.md`, `index.html`, `.cursor/hooks/state/continual-learning.json` deleted but uncommitted |

### 1a. Suite result

Re-run at `04fd75d` on 2026-09-27: **1 failed, 5,982 passed, 59 skipped, 6 warnings in 182.30s**. The one failure is `tests/test_doctor.py::test_a_venv_behind_the_declared_dependencies_is_reported` (DK048). The six warnings all come from one test that deliberately feeds the pre-2.5.1 dotted spellings (`dk.specify` … `dk.analyze`) to `pipeline/auto.py`; they are the test's subject, not a defect. The recorded counts in notes.md are reproduced exactly. (`.dk/memory/principles.md` §2 still uses the dotted `/dk.distribute` and `/dk.allocate` spellings; fold into B6.)

## 2. Bugs and defects found

Ordered by what blocks the next step.

### B1. DK048 probe treats a crashed interpreter as a healthy venv (product bug, root cause found)

`doctor_checks/runtime.py::declared_dependencies` runs `.dk/.venv/bin/python -c PROBE <dists>` and reads `stdout` only. It never checks `returncode`. When the venv's interpreter cannot start, stdout is empty and the check reports **nothing**, which is the exact failure class DK048 exists to catch (venv present, unusable at import time).

Local reproduction: `venv.EnvBuilder(with_pip=False).create(...)` on macOS with a uv-managed CPython 3.14 copies the launcher (`symlinks=False` default), and the copy dies with `dyld: Library not loaded: @executable_path/../lib/libpython3.14.dylib`. That is why the test fails only on this Mac and passes on Linux CI. The "permitted local failure" has been masking a real gap for the whole batch.

Fix (bug-fix carve-out, no plan-mode needed):
- product: if `returncode != 0` or the probe printed nothing parseable, emit a DK048 (or a sibling code) saying the venv interpreter did not run, with stderr's first line and the same `uv pip install -e ".[dev]"` remedy;
- test: keep the existing case, add a case with a non-executable probe, and build the fixture venv with `symlinks=True` so the case is meaningful on macOS;
- record the lesson: a probe's silence is not a pass.

After this, the "only DK048 may fail" exception in the plan's Global Constraints is retired.

### B2. Committed docs link to untracked evidence

`.dk/plans/2026-09-27-backlog-hygiene-proposal.md` and `2026-09-27-task9-retire-distributor.md` link to `.superpowers/sdd/2026-09-26-hygiene-batch/…` (refresh report, issue snapshot JSON, task reports). That directory ignores itself (`.superpowers/sdd/.gitignore` is `*`). Anyone on a clean clone gets dead links, and the Task 20 issue snapshot that the proposal's exact edits depend on is not in the repo.

Fix options: (a) copy the four referenced files into `.dk/plans/evidence/2026-09-26-hygiene-batch/` and repoint the links; (b) inline the essential facts and drop the links. Recommend (a): it is the evidence the proposal's mutations are checked against.

### B3. Release identity is unusable as declared

`3.0.0rc1` is already tagged on origin. `docs/releases-3.0.md` still says no tag or RC exists. The branch cannot be released without choosing `3.0.0rc2` or `3.0.0` and updating three places (`pyproject.toml`, `__init__.py`, the dogfood pin) plus the release doc. See Q1.

### B4. Retired-agent leftovers in the dogfood tree

`QWEN.md` is tracked and edited, so upgrade keeps it as a retired-target file forever. `.cursor/hooks/state/continual-learning.json` is tracked and deleted in the working tree. Both belong to agents this batch retired. The `.dk/github-ci.yml` orphan is a separate profile leftover. None break anything, but they contradict "three supported agents" in dkify's own repo. Fix: decide keep-or-remove per file, commit as a scaffold-only commit (principles §7).

### B5. Open PR #302 targets a retired agent

`fix(auto): interactive next/verify for Cursor sessions` is open, CONFLICTING, and Cursor is no longer a supported target. It should be closed with a one-line reason, or explicitly kept as a 2.x maintenance change. No code change here; an issue-operation decision (Q4).

### B6. Plan checklist drift (cosmetic)

34 unticked illustrative steps in Tasks 7, 8, 10, 11, 13, 14, 16, 17. Reconcile by marking completed steps and labelling superseded examples (`harnesses.py` deletion, old module names), as notes.md §5 already recommends.

### Nonblocking follow-ups carried from the acceptance record (unchanged)

- combined changed-contribution and null-seed delete/off-on/re-init lifecycle test;
- pristine-proof category on command-migration actions;
- final worker/child-loop regression reading the physical index.

Recommend filing these as three GitHub issues (label `hygiene-follow-up`) rather than carrying them in prose. That is an issue mutation and needs Q4.

## 3. Proposed sequence

### Phase A. Clear the bugs on `feat/hygiene-batch` (local, no publication)

1. B1 fix with tests, run `tests/test_doctor.py` and the CI-form suite; expect 0 failures.
2. B2 evidence relocation; B6 checklist reconciliation; refresh the DK055 to DK040 wording in the two records. One docs commit.
3. B4 as a scaffold-only commit after the owner decides on the four files.
4. Update `notes.md` "Remaining gates" §1 to say the DK048 exception is retired.

Exit: CI-form suite fully green locally, `upgrade --check` Up to date, working tree holds only owner-intended changes.

### Phase B. Release finishing (needs Q1, Q2)

1. Version bump in the three places; release notes and upgrade guide per notes.md §5.
2. Push branch, open PR to `main`, let Linux CI (3.11, 3.13, 3.14), Goose pinned render, wheel suite and Trivy run. This is the first remote evidence the batch will have.
3. Merge; tag only when the owner authorises publication (a tag push publishes a prerelease).

### Phase C. Enter 3.1 with the dk pipeline (needs Q3)

The proposal is approved (issue #439 says all seven §7 decisions were approved on 2026-09-25), but it was code-checked against `4252405`, which predates the whole hygiene batch. Before `/dk-specify`, a v4 re-check is needed because these assumptions moved:

| Proposal assumption | State on `feat/hygiene-batch` |
|---|---|
| seven agent targets; gemini and qwen get TOML frontmatter | only claude, codex, goose exist in `src/dkify/agents/` |
| rename `harnesses.py` to `agent_clis.py` | amendment 7 explicitly retained `harnesses.py`; proposal already says not needed for 3.1 |
| packs ship inside the wheel; `available_packs()` | still true, plus `retired_vendored.json` and the sibling-layout deprecation now exist |
| manifest `owner` and `source_sha256` fields | both exist in `scaffold/manifest.py`; `source_sha256` is read but never written (as the proposal says) |
| `reconcile_dropped` handles removal | exists (6 references) |
| `normalize_command` admits only `dk-*` | exists (8 references) |
| command bodies resolve from the wheel then `.dk/overrides/commands/` | new since the proposal: `command_bodies.py`. The app-harness renderer must plug into this resolver, not the old `.dk/commands/*.md` path |
| spec 013 amendment A003 | `013/amendments.md` still says "proposed"; 013 has 0/64 tasks done |

Recommended route: `/dk-specify` a feature `015-app-harness` from issue #439's acceptance list, `/dk-clarify` against the eight rows above, then `/dk-plan`, `/dk-tasks`, `/dk-graph`, `/dk-analyze`. Or `/dk-auto` with the brief if the owner wants zero interaction. Either way it runs on a fresh branch off `main` after Phase B merges, not on the hygiene branch.

## 4. Questions for the owner

Q1. **Release version.** `3.0.0rc2` (another pilot, prerelease job only) or `3.0.0` (needs the shared certification gate, AT01–AT15, and a current Carbon manifest)? Recommendation: `rc2`; the hygiene batch changes what upgrade deletes on live rc1 consumers and deserves one pilot cycle.

Q2. **Owner deletions.** `LICENSE`, `AGENT_HANDOVER.md`, `index.html` and the Cursor state file are deleted but uncommitted. Commit them on this branch, on a separate branch, or restore? `LICENSE` matters: it is in the sdist build-input list, so deleting it changes the package.

Q3. **3.1 entry.** Run the dk pipeline interactively (`/dk-specify` then `/dk-clarify` with your answers) or autonomously (`/dk-auto`)? And is `harness/<name>/` the final on-disk location, given dkify itself now reserves `.dk/overrides/`?

Q4. **Issue operations.** Authorise, or not: apply the three backlog edits (#245, #246, #443); close PR #302; file three follow-up issues. None have been performed.

Q5. **Evidence layout.** Accept B2 option (a), copying the referenced `.superpowers` evidence under `.dk/plans/evidence/`? The superpowers tooling is no longer used here, so this is the last dependency on it.

## 5. Options and impact summary

| Choice | Option | Impact |
|---|---|---|
| DK048 | fix product + test now | removes the standing test exception; small change in `doctor_checks/runtime.py`; one lesson entry |
| DK048 | keep the exception | the doctor silently passes broken venvs on macOS uv installs; the exception stays in every future CI note |
| Release | `rc2` first | one more consumer upgrade cycle; lowest risk to DK-OS-v3 and dk-alchemy |
| Release | straight to `3.0.0` | needs Carbon certification and live acceptance not established anywhere locally |
| 3.1 entry | pipeline on a fresh branch after merge | clean base, proposal re-checked against real code |
| 3.1 entry | start on the hygiene branch | mixes release finishing with new feature work; blocks the release PR |
| Evidence | copy into `.dk/plans/evidence/` | four small files; links work on a clean clone |
| Evidence | leave as is | the backlog proposal's exact edits cannot be verified by anyone else |

## 6. Execution log (2026-09-27)

| Item | Outcome |
|---|---|
| Q2 restore | `LICENSE`, `AGENT_HANDOVER.md`, `index.html`, `.cursor/hooks/state/continual-learning.json` restored with `git checkout` |
| B1 | product fix in `doctor_checks/runtime.py` (exit code and stderr read; "interpreter does not run" finding with rebuild remedy); original test uses `symlinks=True`; two new tests; lesson recorded |
| B2 | six files copied to `.dk/plans/evidence/2026-09-26-hygiene-batch/`; links in the backlog proposal and Task 9 record repointed; secret scan clean |
| B3 | version `3.0.0rc2` in three places; pin moved by `dkify upgrade`; `upgrade --check` Up to date; tag-vs-version step added to `release.yml` |
| B4 | owner chose restore for the Cursor state file; `QWEN.md` and `.dk/github-ci.yml` orphan left as they were, still to decide |
| B5 | PR #302 closed with reason |
| B6 | 34 boxes ticked under a reconciliation note; two *Superseded example* labels; `principles.md` dotted spellings fixed; DK055 wording corrected to DK040 |
| Follow-ups | #467, #468, #469 filed with label `hygiene-follow-up` |
| Backlog edits | #245 title+body, #246 title, #443 body applied; live `updatedAt` matched the snapshot for all three first; bodies read back byte-identical |
| Release docs | rc2 section in `docs/releases-3.0.md`; "From 3.0.0rc1 to 3.0.0rc2" in the upgrade guide |
| Not done | push, PR to main, tag (publishing), Linux CI evidence |

### Q3 as answered, and what it changes

> **Resolved 2026-09-27:** reading 1 was wrong. Plane is a **plugin**. The split is recorded in [2026-09-27-plugin-harness-split.md](2026-09-27-plugin-harness-split.md), spec 013 A003 and decision D027. The analysis below is kept for the record.

The owner's answer: *"no, these are native dkify harnesses; `harness/<name>/` is for the harnesses we build, e.g. plane. This also allows future harnesses to leverage dkify without being in the dkify repo."*

Read literally, this differs from the v3 proposal in two ways that a spec has to resolve before `/dk-specify` runs:

1. **Plane is a harness, not a plugin.** The proposal (§2, §4, §5 phase 3.3) makes Plane the first *plugin* and reserves *harness* for app tooling. The answer puts Plane, and anything Data Kinetic builds to sit beside an app, under `harness/<name>/`. If that is intended, the plugin/harness split collapses to one concept (a harness that may wrap an external system), and issues #439 and #443 plus spec 013 amendment A003 need one more edit each.
2. **The dkify repo ships no harnesses.** "Native dkify harnesses" then means the core `dk-*` command set only; everything else lives in the repo it serves, or in a marketplace repo, and refers back to dkify by `requires.dkify`. That is consistent with the proposal's §3 and §4b and needs no change.

Recommendation: confirm reading 1 in one line before specifying. If confirmed, the 3.1 spec is "repo-local and marketplace harnesses, `harness/<name>/`, `dk.app-harness.v1`", with Plane's move (3.3) becoming a harness extraction rather than a plugin one; the word *plugin* is dropped from the spec kit, or kept only for third-party agent-native bundles. If not confirmed, the v3 proposal stands and only the eight assumption rows in §3 Phase C need the re-check.

