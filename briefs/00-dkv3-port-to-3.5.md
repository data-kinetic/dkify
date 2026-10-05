# Port the DK v3 fortnight (feature 030) to dkify 3.5: every claim made true on the rebuild

> A `/dk-auto`-ready brief. It is self-contained: every constraint the 3.5 build needs is inlined here.
> It was written by `nk.auto` against dkify `main` at `3eb8210` (3.5.0, Plan Lazarus). Its sources of truth are
> the reviewed `release/3.0` work: dkify #501 (DKOSPLAT-60), #506 (DKOSPLAT-75), branch
> `feat/030-s2-stage-evidence` (DKOSPLAT-77 part B), and the feature 030 spec kit
> (`.dk/specs/030-dkv3-fortnight/` on `feat/030-s1-plane-stage-items`, stages S1–S7).
> Nothing is cherry-picked. `main` has no common ancestor with `release/3.0`, so each behaviour is re-derived
> here against 3.5's own modules, and 3.x-only machinery stays behind.

## What & why

Feature 030 makes five DKOSPLAT claims mechanically true on dkify 3.x:

- Plane tracks stages as work items, and a merge moves an item to Verifying, never to Done.
- Run sync neither loses nor mis-states a run.
- A closed stage carries evidence, and "plan before code" is a real gate for code.
- The attribution rule is enforced.
- Context and memory files say only what is true.

`main` is now the 3.5 rebuild. "Main is the release" (`UPGRADING.md`), so every project that installs dkify
today gets 3.5, and none of the 030 fixes. Philipp decided that the 030 work must also land on 3.5.

3.5 is a different codebase with a different split. It has no headless implement, no sqlite store, no Plane in
core, no run sync in core, no mesh, no numbered doctor codes, and a hard core line budget. Some of the 030
behaviours already hold on 3.5. Some must be re-derived for 3.5's modules. Some belong to a repo other than
dkify core. This brief classifies all of them, with evidence, and stages the in-core work as one draft PR per
Plane item.

## 3.5 architecture facts that shape the port (verified on `3eb8210`)

| Fact | Evidence | Consequence for the port |
|---|---|---|
| Plane is not in core. The Plane plugin is authored in `dkify-marketplace-private`, and that marketplace is empty today. | `_research/native/plugins-harness.md` §6.1 ("Plane is simply **not ported**"; "it lives in `dkify-marketplace-private`, not in dkify"); `gh api repos/data-kinetic/dkify-marketplace-private/git/trees/HEAD?recursive=1` lists only `README.md`, `marketplace.yaml` and two `.gitkeep` files | DKOSPLAT-60's client behaviour ports to the Plane plugin. Core owns only the stage view the plugin reads. |
| Run sync, auth, enrolment and mesh live in `dkify-ops` (C1–C5). That repo does not exist yet. | plan-lazarus §5; `src/dkify/connect.py` `INSTALL` ("dkify-ops is not installed (it is not published yet)"); `gh api repos/data-kinetic/dkify-ops` → "Could not resolve" | DKOSPLAT-75's #483 recurrence key, its recovered pass and its live recording belong to dkify-ops C3. Core owns only the seam, `events.jsonl` and `tasks.jsonl` ("the only seam", plan §3). |
| No sqlite store, no ledger. | plan §8 "Removed from core: store, sqlite, telemetry" | #484's locked-store failure mode does not exist here. Its 3.5 twin does: the seam writer drops a line silently (`emit._append_event`: `except OSError: pass`). |
| No headless implement or recover. The agent works in session: `task begin` → work → `task verify`. `swarm merge` merges lanes serially. | `src/dkify/taskrun.py`, `src/dkify/swarm.py` | #462 (`recover --adopt-file`) has no host. Its 3.5 twin: two swarm lanes that each append a blocker to `memory/blockers.md` conflict, and `merge_lane` aborts the second lane (`swarm.py` `merge_lane`: "Any other conflict → `git merge --abort`"). |
| Doctor has no numeric codes. A finding is `(level, what, fix)`, emitted as `doctor.finding`. | `src/dkify/doctor.py` `run()` | DK065/DK066 (030 FR-009) have no namespace to collide with on 3.5. New checks are named findings that carry a stable `check=` id in their event data (`attribution`, `context_claims`). Numeric codes are not introduced. |
| Core line budget: `CORE_LINES = 11000` ("owner ruling 2026-09-28"), with **10,956 used** on `3eb8210` (44 lines of headroom). | `tests/acceptance/test_budgets.py:14,30-32`; count: `python3 -c "…rglob('*.py')…if l.strip()"` → `10956` | Every in-core stage adds lines, so this is the port's gating constraint. See Blocker B1. No stage may raise the budget on its own authority (plan principle 8: "Budgets are gates"). |
| Hooks go through one entry. A PreToolUse block is exit 2, and the tag-gate already exits 2. Hook p95 must stay under 80 ms. | `src/dkify/hooks.py` `BLOCK = 2`, `tag_gate` returns `BLOCK`; `tests/acceptance/test_tags_jev_check_cli.py::test_tag_gate_hook_uses_the_check_api` asserts `r.returncode == 2`; `tests/acceptance/test_hooks.py::test_plan_gate_p95_latency` | The T029-B001 lesson (an edit-time tag hook must exit 2) **already holds on 3.5**. Any new plan-gate logic must stay inside the 80 ms p95. |
| The capability ledger has two rows `planned` that name this work: `attribution-commit-msg` ("a commit-msg hook for commits the agent makes outside task verify") and `memory-hygiene`. | `capabilities.toml:331-341` | Each stage turns its row green, with the tests that prove it (`tests/test_capabilities.py` checks every listed test exists). |
| `dkify adopt` keeps `.dk/memory/attribution.md` and `.dk/specs/**` from 3.x projects verbatim. | `UPGRADING.md` "adopt keeps"; `src/dkify/adopt.py:187-188` | 3.5 must read the 3.x attribution format and any 3.x `**Closed by**:` evidence lines. See the #61 finding below. |

## Per-item classification (nk.reuse; each claim verified against 3.5 source)

| Item | 3.0 source | 3.5 classification | Where it lands on 3.5 |
|---|---|---|---|
| DKOSPLAT-60 `/dk-plane`: a stage is one work item; merged → Verifying, never Done; Done/Cancelled never re-stated; config-driven `link-only` with exit 7 on an unlinked stage; no task items; direct work-item fetch | #501 | **Port with changes. The client half is not applicable to core** (Plane was removed from core). The core half is the stage view the plugin reads. | Core: `stage verify --json` (`dk.stage-status.v2`) plus a consumer-contract fixture (Stage 2 below). Plugin: `dkify-marketplace-private/plugins/plane/` (Blocker B2). |
| DKOSPLAT-75 run sync #483 (X→Y→X snapshot) and #484 (lost entry on a locked store) | #506 | **#483 and the recovered pass: not applicable to core.** They move to dkify-ops C3, which does not exist. **#484's failure class: port with changes.** The seam writer must never drop a line silently. | Core: `emit._append_event`, `runlog.record_attempt` and `swarm.mirror` (Stage 3). dkify-ops: Blocker B3. |
| DKOSPLAT-77 S2: stage closure from recorded evidence | `feat/030-s2-stage-evidence` (fixtures only, T014; implementation not built) | **Port with changes.** 3.5 records `**PR**`/`**Merge sha**` as typed text and never checks them (`stage.cmd_close` `--pr/--merge-sha`). | `stage.py`: `evidence` and `verify` verbs, closure derivation (Stage 1). |
| DKOSPLAT-77 S3: plan gate scoped to code paths | not built on 3.0 | **Port with changes.** On 3.5, a code edit on a non-feature branch is **never gated** (`hooks.plan_gate_reason` returns `None` when `features.active()` is `None`). Feature resolution already refuses to guess (`features.active`: branch, then the recorded active feature, never "latest"), so that half is **already in 3.5**. | `hooks.py` gains the branch-plan rule (Stage 1). |
| DKOSPLAT-77 S7: stage evidence on the wire (dkify half) | not built on 3.0 | **Core half: port** (a generated `dk.stage-status.v2` schema, plus the v1 schema copied verbatim). **Wire half (`dk.run.sync.v3` negotiation): not applicable to core.** It moves to dkify-ops. | `schemas/` (Stage 1); dkify-ops: B3. |
| DKOSPLAT-61 attribution: commit-msg hook, CI check, `banned_phrases()` callers, #438 false positives, read every identity in attribution.md | spec 011 Phase 4; not built on 3.0 | **Port with changes. #438 is not applicable**, because 3.5 has no repo-policy detector (grep `co-author\|commitlint\|husky\|lefthook` over `src/` finds only the template trailer) and attribution is opt-in (`config.defaults.toml`: `attribution = "none"`). **New 3.5 defect found:** `taskrun.parse_attribution` returns `author=None` for the 3.x rule file that `adopt` keeps, and silently takes the first of several `Author:` lines. Verified by running the consumer: `Attribution(author=None, trailer='Buy the ticket. …')` and `Attribution(author='A <a@x.io>')`. | `taskrun.py` (parser, finalizer), `swarm.py` (three commit sites), `hooks.py` (`commit-msg`), new `attribution` command, `check.py` leg, `doctor.py`, `context.py`, CI template (Stage 4). |
| DKOSPLAT-64 context and memory hygiene: #462, #461, #430, T244 | spec 011 Phase 5; not built on 3.0 | **Port with changes.** #462 → swarm memory-merge conflicts. #461 → an agent-written unscoped blocker heading is never renumbered (the allocator exists: `taskrun.add_blocker`). #430 → the AGENTS.md block is **silently overwritten** when hand-edited, and a symlinked context file is **replaced by a regular file** (`Transaction.write` → `os.replace(tmp, path)`). T244 → template rationale. | `swarm.py`, `taskrun.py`, `scaffold.py`/`context.py`, `doctor.py`, `share/templates/attribution.md` (Stage 5). |
| Lesson #492 (fixture runtimes linking `purelib`) | #492 | **Not applicable.** No 3.5 test links `purelib` or writes a `.pth`. `grep -rn "purelib\|get_path\|\.pth" tests src` finds only PYTHONPATH scrubbing. The 3.5 baseline suite is recorded in the audit trail. | — |
| Lesson T029-B001 (the edit-time tag hook must exit 2) | 3.0 T029 | **Already in 3.5**: `hooks.tag_gate` returns `BLOCK` (2), proven by `test_tag_gate_hook_uses_the_check_api`. | — |
| Doctor codes DK065/DK066 | 030 FR-009 | **Not applicable.** 3.5 doctor has no codes. The new findings carry `check="attribution"` and `check="context_claims"`. | Stages 4, 5 |

## Success criteria (measurable)

- SC-1: stages reported `verified` that are not on the default branch with CI `success`: **0**. Checked by `stage verify --strict` on the fixtures (four closure kinds, one of each).
- SC-2: code edits allowed on a non-feature branch with no plan added on that branch: **0** (planted violation). Plan-gate p95: **< 80 ms** over 20 runs.
- SC-3: commits made by dkify (`task verify`, swarm merge, blocker, tick, attempt) that carry a banned trailer: **0** of 5 construction sites. The `dkify attribution check` range over each stage branch has **0** findings.
- SC-4: seam lines lost or torn under the three fault injections: **0**.
- SC-5: swarm lanes aborted only because two lanes appended to the same memory file: **0**.
- SC-6: `dkify doctor` unbacked context claims on a freshly initialised repo: **0**. After the planted hook deletion: **exactly 1**.
- SC-7: core non-blank lines: reported per stage against `CORE_LINES` (B1). Target after all five stages: ≤ the budget the owner rules.

## Common constraints (every stage)

- `[VERLOG]` 3.5 has no CHANGELOG or VERSION bump ("main is the release"). Its ledger is `capabilities.toml`. Every stage adds or flips exactly its own row, with the proving test ids, and appends nothing else.
- `[HOLD MERGE]` Stage 1 (plan-gate default → `branch`) and Stage 4 (a git hook installed by `sync`) change behaviour on every 3.5 machine at the next `install.sh`. Their PR bodies open with a `⛔ HOLD MERGE — needs human sign-off` banner naming the opt-out (`guards.plan_gate = "feature"`; `attribution = "none"`).

- `[WHY1]` One PR per Plane item, titled `[DKOSPLAT-n] <conventional subject naming the owning item> (3.5 port)`.
  The body contains: Problem (the 3.5 defect, with file and line); the release/3.0 PR or spec section it ports;
  Evidence (red on `main` → green on the branch, with commands and quoted output); honest unchecked boxes; the
  reviewer (Nick for #60, #64, #75 and #77; Lance for #61). PRs are **draft**. Nobody here marks one ready or merges it.
- `[ATTRB]` Commit author `Dkify by Data Kinetic <dkify@datakinetic.com>`. Every commit message and PR body ends with
  `Buy the ticket. Take the ride.` + blank line + `Co-Authored-By: Dkify <dkify@datakinetic.com>`. No
  `Co-Authored-By: Claude/GPT/Codex/…` line and no "Generated with" line (`AGENTS.md` §Commits; the 3.x
  `.dk/memory/attribution.md`).
- `[NODUP]` Build only on the reuse rows below. The rules have exactly one of each: stage parser (`stage.parse_text`),
  feature resolver (`features.active/resolve`), blocker allocator (`taskrun.add_blocker`'s numbering), attribution
  parser (`taskrun.parse_attribution`), ban list, and message finalizer. Every commit site calls the one finalizer.
- 3.5 conventions (`AGENTS.md`):
  - stdlib only, and no module-level heavy imports (`test_no_module_level_yaml_import`);
  - `emit.event` for every state change;
  - exit codes 0 ok, 1 finding, 2 usage or precondition, 3 nothing to check;
  - every flag has `--help`;
  - new config keys go in `share/config.defaults.toml` with a comment above them;
  - writes are temp-then-`os.replace`;
  - unit tests go in `tests/unit/`, black-box tests in `tests/acceptance/` with `DKIFY_HOME` in a temp dir, and the real `~/.dk` is never touched.
- `[GATENEG]` Every exit gate ships a **planted violation** (a test that breaks the rule and must be rejected). It fails
  on `main` and passes on the branch. It is paired with a positive control that passes on both. The PR quotes both runs.
- `[LOUD]` A missing tool, credential or base ref fails with the cause and the remedy. A gate that passes because it
  saw nothing is a defect (lesson L033).
- Budgets are gates:
  - `CORE_LINES` must not be edited by a stage (Blocker B1);
  - hook p95 stays under 80 ms;
  - `--version` stays under 60 ms;
  - the AGENTS block stays under 8 KiB.
- Frozen contracts are copied verbatim and never edited in place. A new shape gets a new schema file (plan §5; 030 FR-005).
- `[NOLOG]` No token, credential or secret appears in any output, log or fixture.

## Environment matrix (`[ENVSEP]`)

dkify is a local CLI. It has no cluster overlays. Its "environments" are the places the same binary runs:

| Environment | Reached? | Topology there | Correct there? |
|---|---|---|---|
| Developer machine, agent session (Claude Code / Codex / OMP) | yes: hooks call `~/.dk/bin/dkify hook …` | Claude: hooks always run. Codex: hooks run only after a one-time trust. OMP: the rendered `.omp/extensions/dkify.ts` | yes. Codex before trust skips hooks, so CI is the backstop (unchanged). |
| CI (`.github/workflows/dk.yml` from `share/templates/github-ci.yml`, running `dkify check`) | yes: new `attribution` leg | shallow checkout by default | yes, only with `fetch-depth: 0`, or once the base ref is fetched. A missing base exits 2, never 0 (Stage 4). |
| DK-OS runtime image (E2B, `dkos-runtime`; runs the dkify core CLI for every check) | yes, via the core wheel | the v3 runner is not built yet (plan-runtime R1–R5) | yes. Nothing here needs network or credentials. |
| Every project registered on a machine | **yes, instantly**: `install.sh` runs `dkify setup --sync-all`, and hooks read config at runtime | — | Blast radius: the new plan-gate default (Stage 1) applies to every 3.5 project on its next hook call. The opt-out `guards.plan_gate = "feature"` restores today's behaviour and is documented in the PR. |

Asymmetries:

| Thing | Local | CI | Decision |
|---|---|---|---|
| The `commit-msg` git hook | installed by `sync` (when `attribution = "dkify"` and no hook manager) | not present | deliberate. CI runs `dkify attribution check --range`, which covers `--no-verify` and hand-written PR bodies. |
| Base ref for the branch-plan rule | `git merge-base HEAD <default>` | same | with no git and no base, fall back to the feature rule, say so once on stderr, never block every edit (030 FR-030). |

Cross-environment reachability: none. dkify opens no sockets (`tests/acceptance/test_init_sync.py::test_socket_guard_is_armed`).

## Runtime & health contract

N/A: dkify core is a CLI and runs no backend process. Observability goes through the one existing emit path.
Every state change is an `emit.event(...)` that appends to `.dk/runs/events.jsonl`. No new telemetry path,
client or log file is introduced (`[OBSTK]`).

---

## DKOSPLAT-60: the stage view a Plane plugin reads (3.5 port)

**Ports**: dkify #501 (`release/3.0`, head `feat/030-s1-plane-stage-items`). **Reviewer**: Nick.

### What & why
On 3.x, `/dk-plane` read stages from headings and mapped them to cycles. #501 fixes that:

- One stage is one Plane work item, `stage:F/<n>`, parented to the epic.
- Merged or closed means Verifying (or the `dk:verifying` label). Nothing dkify writes can be in the completed group. The done-guard refuses by state group, falling back to name.
- Items already Done or Cancelled are never re-stated.
- `stage_items: create | link-only` comes from the binding config. `push` exits 7 when a stage is unlinked under `link-only`.
- No task-level work items.
- A direct `GET` fetches one work item instead of a list scan.

On 3.5 the Plane client leaves core entirely (plugins-harness §6.1). What core must provide is a
**machine-readable stage view** with each stage's task ids and closure. Without it the plugin has to re-parse
markdown, which was the 3.x failure mode. The client behaviour is recorded here, verbatim, as the plugin's
acceptance list (Blocker B2).

### User stories
- **US-60.1 (P1)**: As the Plane plugin, I can read every stage of a feature, with its task ids and closure, from `dkify --json stage verify`, so I never parse stage-status.md myself.
- **US-60.2 (P1)**: As a plugin author, I have a pinned consumer contract and a fixture, so a core change that drops a field I read fails core's CI, not my plugin at runtime.

### Acceptance scenarios
1. Given a feature with three stages, when `dkify --json stage verify --feature F` runs, then the result carries `stages[]` with `id`, `title`, `state`, `task_ids`, `deferred_task_ids` and `closure` for all three, and validates against `schemas/dk.stage-status.v2.json`.
2. Given the consumer-contract test reads exactly `stages[].{id,title,task_ids,closure}` (the #501 `artifacts.load_stage_view` fields), when core renames or drops one of them, then `tests/unit/test_stage_contract.py` fails. **Planted violation**: the test runs against a stage view with `task_ids` removed and must fail. **Positive control**: real output passes.
3. Given `src/` and `share/`, then zero occurrences of the stage→cycle wording, the cycle default, or a synthetic delivery cycle (030 SC-003). This already holds on 3.5 (`grep -rniE "cycle" src/dkify/share` shows no Plane usage), and a test pins it.

### Plugin acceptance list (not built in this repo; carried verbatim for B2)
The #501 behaviours:

1. One work item per stage, keyed `stage:F/<n>`. Re-running push is a no-op.
2. Merged or closed → Verifying, or the `dk:verifying` label.
3. The done-guard refuses any write in the completed group, by group and falling back to name, with a typed error naming the validator. No HTTP write is issued.
4. Done and Cancelled items are never re-stated.
5. `stage_items: create | link-only`; `link-only` with an unlinked stage makes push exit 7 and list the stage as unmapped.
6. No task items.
7. A direct work-item fetch (`GET …/work-items/<id>/`).
8. `ref` prints `<PROJECT>-<sequence_id>`, and PR titles are `[<ref>] …`.
9. The plugin reads stages **only** through `dkify --json stage verify`. With dkify absent it falls back to headings and reports `closure_source: mark`.

### Reuse map
| Need | Resolution | Existing artifact | Verified contract | Action |
|---|---|---|---|---|
| Stage view with task ids + closure | extend (Stage 1 builds it) | `src/dkify/stage.py` `Stage.as_dict()` | `def as_dict(self) -> dict: {"number","title","glyph","closed",**fields,"deferred"}` | consume Stage 1's `verify` payload; nothing new |
| Consumer fixture | genuine-gap | — | — | `tests/unit/test_stage_contract.py` + `tests/fixtures/stage-status/` (proof: `find tests -name "*stage*"` → only `tests/unit/test_stage.py`, `tests/acceptance/test_tasks_graph_stage.py`) |
| Plugin design record | extend | `_research/native/plugins-harness.md` §6.1 | prose | append "DKOSPLAT-60 acceptance for the plane plugin" (the list above) |

Genuine-gap proof: `grep -rn "stage-status.v\|task_ids" src tests` → 0 hits. New magic values: NONE.

### Exit gate (DKOSPLAT-60, 3.5 core half)
`uv run pytest tests/unit/test_stage_contract.py` green. The planted field drop fails. The capability ledger gains a
`plane-stage-view` row (green, with those tests). The plugin half stays an honest unchecked box: `[ ] plane plugin in dkify-marketplace-private (B2)`.

---

## DKOSPLAT-75: the seam never drops a line (3.5 port)

**Ports**: dkify #506 (`feat/030-s4-run-sync-recovery`). **Reviewer**: Nick.

### What & why
#506 fixes two 3.x run-sync defects:

- **#483**: a feature state that returns X→Y→X is deduplicated by an idempotency key, so DK-OS stays at Y. #506 adds a recurrence count to the key.
- **#484**: a run saved while the sqlite store is locked is lost. #506 adds a recovered pass in `runs sync` and names the remedy on stderr.

On 3.5 both live in dkify-ops C3, which reads `events.jsonl` and `tasks.jsonl`. Core's duty is that the seam is
complete: dkify-ops can only sync what core wrote. Three 3.5 code paths can drop or tear a line with no one told:

1. `emit._append_event` swallows `OSError` silently (`except OSError: pass  # logging must never break the command`). An unwritable `.dk/runs/` loses every event with no trace. This is #484's failure class exactly: a write fails and the entry is gone.
2. `runlog.record_attempt` writes through a buffered text handle. A line longer than the buffer can reach the file in several `write(2)` calls, which parallel swarm workers can interleave.
3. `swarm.mirror` counts `splitlines()` of the lane's jsonl, **including a torn final line with no newline**. When the writer completes that line later, the rest of it is never mirrored.

### User stories
- **US-75.1 (P1)**: As an operator, when dkify cannot append to `.dk/runs/events.jsonl`, I see one warning naming the path and the remedy, and the command still succeeds.
- **US-75.2 (P1)**: As dkify-ops, I receive every attempt line whole, exactly once, even from parallel swarm lanes.

### Acceptance scenarios
1. Given `.dk/runs/events.jsonl` is not writable, when any command emits an event, then stderr carries one `warning: could not append to …/events.jsonl (<errno>): events after this are not recorded; fix the permission`, and the command exits as it would have. **Planted violation**: `chmod 0444 events.jsonl`, run `dkify tasks`, and assert the warning. On `main` stderr is silent.
2. Given `record_attempt` with a 70 KB `gates` payload, then the line reaches `tasks.jsonl` through **one** `os.write` on an `O_APPEND` descriptor. The test patches `os.write` and counts calls. **Planted violation**: on `main` the buffered path makes more than one call.
3. Given a lane's `tasks.jsonl` whose last line has no trailing newline, when `mirror` runs, and then the line is completed and `mirror` runs again, then the lead holds that line exactly once and whole. **Planted violation**: on `main` the completed remainder is never copied.
4. Positive control: every existing mirror and runlog test stays green, and `tests/fixtures/task-attempt.v1.json` is unchanged (`dk.task-attempt.v1` is frozen).

### Reuse map
| Need | Resolution | Existing artifact | Verified contract | Action |
|---|---|---|---|---|
| Event append | extend | `src/dkify/emit.py` `_append_event(record: dict) -> None` | callers: `emit.event`, `hooks.run` (×2) | warn once per process on `OSError`; call sites unchanged |
| Attempt append | extend | `src/dkify/runlog.py` `record_attempt(project, **fields) -> dict` | callers: `taskrun._record`, `swarm` | one `os.write(fd, bytes)` on `os.open(path, O_WRONLY\|O_APPEND\|O_CREAT)` then `os.fsync`; signature unchanged |
| Lane mirror | extend | `src/dkify/swarm.py` `mirror(project, m, tid, wt) -> None` | caller: `remove_worktree` | count only newline-terminated lines; the offset marker format is unchanged |

Genuine-gap proof: none (all extend). New magic values: NONE.

### Exit gate (DKOSPLAT-75, 3.5 core half)
The three planted violations fail on `main` and pass on the branch, and the full suite is green. A `seam-integrity`
ledger row is green. Honest unchecked boxes:

- `[ ] #483 recurrence key and recovered pass in dkify-ops C3 (B3)`
- `[ ] live staging recording (dkify-ops; needs a staging credential a human holds)`

---

## DKOSPLAT-77: a closed stage carries evidence, and code edits need this work's plan (3.5 port)

**Ports**: 030 S2 (branch `feat/030-s2-stage-evidence`: pinned fixtures only, T014), S3 (spec only) and S7's dkify
half (spec only). Contracts: `.dk/specs/030-dkv3-fortnight/contracts/dk.stage-status.v2.md`,
`plan-before-edit-hook.md`. **Reviewer**: Nick.

### What & why
On 3.5, `dkify stage close --pr N --merge-sha S` records whatever it is told. A ✅ carries no proof, and nothing
checks that the SHA is on the default branch or that CI passed. Separately, the plan-gate only guards a **feature
branch**. On any other branch (`fix/foo`, `main`) a code edit needs no plan at all. That is a wider hole than
3.x's D209, where one old plan unlocked every edit.

### User stories
- **US-77.1 (P1)**: As a maintainer, `dkify stage evidence --stage N --pr P` records the closing SHA and its CI run under the stage (`**Closed by**:`). It uses `gh` locally, the Actions environment in CI, or `--sha/--ci-url/--ci-conclusion` marked `source: manual`.
- **US-77.2 (P1)**: As the validator, `dkify stage verify [--strict] [--json]` derives each stage's closure (`verified | claimed | unverifiable | contradicted | open`) and fails strict mode on anything but verified or open.
- **US-77.3 (P1)**: As a maintainer, a code edit on a non-feature branch is blocked unless a plan was added or changed on this branch.
- **US-77.4 (P2)**: As DK-OS and the Plane plugin, I read one pinned shape, `dk.stage-status.v2`, generated from code. It is a strict superset of the frozen `dk.stage-status.v1` copied verbatim from `release/3.0`.

### Acceptance scenarios
1. `stage evidence --stage 1 --pr 12` with `gh` authenticated and PR 12 merged → exactly one line under Stage 1: `**Closed by**: <40-hex> · CI <https url> · <conclusion> · recorded <RFC3339> · source: gh`. Nothing else in the file changes (byte diff). Re-recording the same evidence is a no-op. Different evidence replaces the line and prints the old one on stderr.
2. Inside Actions with `--sha HEAD --ci-conclusion success`: the URL is built from `GITHUB_SERVER_URL/GITHUB_REPOSITORY/actions/runs/GITHUB_RUN_ID`, and the source is `actions`.
3. No `gh` and no manual values: exit 2 naming `gh auth login` or `--sha/--ci-url/--ci-conclusion`. Nothing is written.
4. Closure: ✅ plus a SHA that is an ancestor of the default branch (`origin/HEAD`, else `main`) plus conclusion `success` → `verified`. ✅ with no line → `claimed`. A SHA not in the object store → `unverifiable` (remedy `git fetch`). A SHA not on the default branch, or a conclusion other than success → `contradicted`. No ✅ → `open`, with any evidence still reported.
5. `stage verify --strict` exits 1 naming each claimed, unverifiable or contradicted stage. Without `--strict`, claimed warns and contradicted errors, and the exit is 0 unless something is contradicted.
6. `stage close` keeps its meaning. "Closed" = ✅ (030 FR-024 / Q1-A). When `--pr` is given, `close` records evidence through the same code, and refuses to write ✅ when recording fails unless `--no-evidence` is passed. `/dk-stage close` and the template show the `**Closed by**:` format.
7. Plan gate (`guards.plan_gate`, new default `"branch"`):
   - **planted violation**: branch `fix/foo`, a plan for another feature on `main`, nothing under `.dk/plans/` or `.dk/bugs/*/report.md` changed since `git merge-base HEAD <default>`, edit `src/x.py` → exit 2 "no plan for this branch: add .dk/plans/<date>-<slug>.md (or /dk-plan on a feature)";
   - **positive control**: add `.dk/plans/2026-09-30-foo.md` (untracked counts) → exit 0;
   - a feature branch keeps today's rule;
   - no git → today's behaviour plus one stderr note;
   - `guards.plan_gate = "feature"` → exactly today's behaviour;
   - p95 stays under 80 ms (`test_plan_gate_p95_latency` unchanged and green).
8. `schemas/dk.stage-status.v1.json` is byte-identical to `release/3.0`'s copy. `schemas/dk.stage-status.v2.json` is generated by `dkify.stage.schema(2)`, and a drift test compares it with the committed file. `stage verify --json` output validates against v2. Its v1 projection validates against v1: same fields, `state` from the mark alone, `task_ids` from the task range intersected with tasks.md.

### Reuse map
| Need | Resolution | Existing artifact | Verified contract | Action |
|---|---|---|---|---|
| Stage parser | extend | `src/dkify/stage.py` `parse_text(text, path) -> StageFile`; `FIELD` regex; `FIELD_KEYS` | fields `entry_gate…merge_sha` | add `Closed by` to `FIELD`/`FIELD_KEYS` (one parser) |
| Stage CLI | extend | `stage.register(sub)`; `_context(args)` → `(project, feature_dir, sf, stage, view)` | verbs `status`, `next`, `close` | add `evidence` and `verify`; `close` calls evidence when `--pr` is given |
| Atomic write | reuse-as-is | `stage.write_atomic(path, text)` | tmp + `os.replace` | — |
| Task ids per stage | reuse-as-is | `stage._stage_tasks(stage, view)`; `Stage.contains(task_id)` | — | v1 `task_ids` |
| git calls | reuse-as-is | `paths.git(root, *args, ok=(0,), timeout)` → stdout or None | — | `merge-base --is-ancestor`, `cat-file -e`, `rev-parse` |
| Default branch | extend (move) | `src/dkify/tags.py:175` `default_branch(root) -> str \| None` (`origin/HEAD`, else `main`/`master`/`origin/main`/`origin/master`) | caller: `tags.changed_files` | move to `paths.default_branch`; `tags` imports it (1 call-site); `stage verify` and the plan gate call it. **nk.reuse L005 catch**: the first draft called this a genuine gap after grepping for `origin/HEAD` in the wrong spelling |
| Changed-on-this-branch files | extend | `src/dkify/tags.py:185` `changed_files(root) -> list[str]` (merge-base diff + working tree + cached + untracked) | caller: `tags` CLI `--changed` (`tags.py:351`) | add `pathspecs: tuple[str, ...] = ()` so the hook asks only about `.dk/plans` and `.dk/bugs` (keeps the 80 ms budget); `--changed` unchanged |
| Feature resolution for the gate | reuse-as-is | `features.active(project)` (branch, else recorded; never newest) | — | unchanged |
| Plan gate | extend | `hooks.plan_gate_reason(root, rel) -> str\|None`; mode from `config.get(cfg, "guards.plan_gate", "feature")` | caller: `hooks.plan_gate` | branch rule when `active_feature` is None and mode `branch` |
| Config key | extend | `share/config.defaults.toml` `[guards] plan_gate` | documented by its comment | values `off \| feature \| branch`; default `branch` |
| Schemas | extend | `schemas/` (5 frozen files) | — | copy v1 verbatim; generate v2 |

Genuine-gap proof (systems searched: `src/` incl. `share/`, `tests/`, `schemas/`, `.github/`, `capabilities.toml`): `grep -rn "Closed by\|closure\|stage verify\|stage evidence"` → 0 hits; `ls schemas` → no stage schema. New magic values: NONE (`branch` is a config value in `config.defaults.toml`).

### Exit gate (DKOSPLAT-77, 3.5)
The planted violations (7, and a ✅ without evidence under `--strict`) fail on `main` and pass on the branch. The v1
byte-identity and v2 drift tests are green. Hook p95 is under 80 ms. A `stage-evidence` ledger row is green. The
dkify-ops wire half (`dk.run.sync.v3`) stays `[ ]` (B3).

---

## DKOSPLAT-61: the attribution rule is enforced wherever a commit is made (3.5 port)

**Ports**: 030 S5 (spec 011 Phase 4 T230–T233; not built on 3.0). **Reviewer**: Lance.

### What & why
On 3.5, `task verify` appends the configured trailer, and nothing else enforces the rule:

- no ban list;
- no finalizer: `taskrun.commit_message`, `swarm._message` and `taskrun.save_attempt` each build messages on their own;
- no `commit-msg` hook (`capabilities.toml` `attribution-commit-msg` is `planned`);
- no CI check.

The parser has two defects, proven by running it:

- It reads `author=None` from the 3.x `attribution.md` that `adopt` keeps (`- **Author identity** — \`…\``). As a result, adopted projects commit as the git user.
- It silently takes the first of several `Author:` lines.

### User stories
- **US-61.1 (P1)**: With `attribution = "dkify"`, every commit dkify makes carries the configured author and trailer exactly once, and no banned phrase in its trailer block.
- **US-61.2 (P1)**: An agent's own `git commit` passes a `commit-msg` hook that dkify installed. The hook strips banned trailer lines, adds the trailer once, and warns naming the phrase and the rule file.
- **US-61.3 (P1)**: CI fails a PR whose commits or body carry a banned phrase.
- **US-61.4 (P1)**: The parser reads the 3.x and 3.5 formats alike. A rule file with more than one identity is an error, never a silent first pick.

### Acceptance scenarios
1. Parser. The 3.x file returns `author='Dkify by Data Kinetic <dkify@datakinetic.com>'`, the same trailer, and its `### 3. Banned phrases` list. The 3.5 template returns its author and trailer, with bans = the default list (Claude, GPT, Gemini, Qwen, Codex, Copilot co-author lines; `🤖 Generated with`; `Written by <agent>`). Two `Author` lines → `AttributionError` naming both. **Planted violation**: on `main`, the 3.x file yields `author=None`.
2. Finalizer `taskrun.finalize_message(message, attrib) -> (message, stripped)`. It strips banned lines from the **trailer block only** (git's last paragraph of `Key: value` lines), leaves body prose byte-identical (and warns), keeps exactly one configured trailer (a squash of six trailers → one), and keeps `Run-Id:`. Callers: `taskrun.commit_message`/`verify`, `taskrun.save_attempt`, and `swarm._message` (merge, blocker and tick commits).
3. Hook. `sync` with `attribution = "dkify"` installs `commit-msg` in `git rev-parse --git-path hooks` (correct in linked worktrees): a two-line shim calling `<hook_bin> hook commit-msg "$1"`. It is not installed when `core.hooksPath`, `.husky/` or `lefthook.yml` exists; in that case it prints the one line to add and doctor warns. With dkify absent, the commit proceeds and one stderr line is printed. **Planted violation**: `git commit -m "x\n\nCo-authored-by: Claude <c@a>"` lands clean after the change and dirty on `main`.
4. CI. `dkify attribution check --range origin/main..HEAD [--pr-body-file F]` exits 1 naming the SHA, the line and `.dk/memory/attribution.md`. It exits 2 when the base ref is missing, never 0. A `dkify check` leg `attribution` runs it when `attribution = "dkify"`: on `pull_request` the range is `origin/$GITHUB_BASE_REF..HEAD`; on `push` it is `$before..$after`; an unresolvable range → FAIL. The CI template fetches the base ref. **Planted violation**: a fixture branch with one GPT-4 co-author commit fails the leg.
5. `attribution = "none"` → no hook, no finalizer changes, and the check leg SKIPs.
6. Doctor finding `check="attribution"`: a malformed rule file, several identities, or the hook missing or shadowed by a manager.
7. The context line says the true thing: "task verify, swarm and the commit-msg hook write it" only when the hook is installed.

### Reuse map
| Need | Resolution | Existing artifact | Verified contract | Action |
|---|---|---|---|---|
| Rule parser | extend | `taskrun.parse_attribution(text) -> Attribution(author, trailer)`; `taskrun.attribution(project, cfg)` | callers: `taskrun.verify`, `swarm._attribution` | accept `Author identity`; add `banned: tuple`; raise on several identities |
| Message builders | extend | `taskrun.commit_message(task_id, description, run_id, attrib)`; `swarm._message(subject, run, attrib)`; `taskrun.save_attempt(project, snap, run_id, task_id, files, why)` | call sites: `taskrun.py:733`, `swarm.py:420` (blocker), `swarm.py:617` (merge), `swarm.py:689` (tick), `save_attempt` (attempt ref) | all route through `finalize_message` |
| Context line | extend | `context.agents_block` `attribution_line` | pinned by `tests/acceptance/test_init_sync.py:322` (`"commit-msg" not in block`) | update that assertion deliberately: the line names the hook only when it is installed |
| Hook entry | extend | `hooks.HANDLERS` + `hooks.run(name)` | payload on stdin | `commit-msg` reads the message path from argv |
| Hook shim path | reuse-as-is | `context.hook_bin()` | `"$HOME/.dk/bin/dkify"` or quoted path | the shim calls it |
| CI legs | extend | `check.LEGS`; `_leg(name, status, detail)` | ordered tuple | add `("attribution", leg_attribution)` |
| CLI registration | extend | `cli.COMMAND_MODULES` | `register(sub)` | new `attribution check` in `taskrun` or a small module |
| Doctor | extend | `doctor.run` `check(ok, level, what, fix)` | — | named finding, event data `check="attribution"` |
| CI template | extend | `share/templates/github-ci.yml` | seeded once, then the project's own | `fetch-depth: 0` + env for the range |

Genuine-gap proof: `grep -rn "banned\|finalize\|commit-msg\|hooksPath" src` → only `gitsrc.py:64` (`core.hooksPath=/dev/null`, for plugin clones). The ban list, finalizer and CI leg are new. New magic values: the default ban list lives next to the parser, as the single source.

### Exit gate (DKOSPLAT-61, 3.5)
Planted violations 1, 3 and 4 fail on `main` and pass on the branch. Every commit site calls the finalizer (a test
walks them). `attribution-commit-msg` in `capabilities.toml` → green. Honest box: `[ ] repo governance: squash
message = PR_BODY (GitHub setting, not code)`.

---

## DKOSPLAT-64: context and memory say only what is true (3.5 port)

**Ports**: 030 S6 (#462, #461, #430, 011 T244, context-claims rule; not built on 3.0). **Reviewer**: Nick.

### What & why
3.5 twins of the 3.x defects, each verified in source:

- **#462 → swarm.** Two lanes that each append a `## T0xx-B001` to the same `memory/blockers.md` conflict at merge. `merge_lane` aborts the second lane, and its work waits for a human.
- **#461.** `task verify` commits whatever blocker headings the agent wrote (`## B077 — …`). Only `add_blocker` scopes ids.
- **#430, twice.** Sync rewrites the AGENTS.md block unconditionally, so a hand edit inside it is **lost silently**. A symlinked `AGENTS.md`/`CLAUDE.md` is **replaced by a regular file**, because `Transaction.write` uses `os.replace` on the link path.
- **T244.** The attribution template never says that GitHub's squash merge synthesizes `Co-authored-by:` from the author field.
- **Context claims.** The block claims "hooks block (exit 2) …" for each configured agent, and nothing checks that the hooks are wired.

### Acceptance scenarios
1. Swarm memory merge. The only conflicted paths are `.dk/specs/*/memory/*.md`, and each side only **appended** to the merge base. Result: base + ours' tail + theirs' tail, committed, lane merged. Overlapping edits keep today's abort, and the hunks are reported. **Planted violation**: two lanes each add a blocker; on `main` lane 2 → `conflict`, on the branch → `merged`, with both entries present.
2. Blocker renumbering at `task verify`. A newly added heading that is unscoped (`## B077 — y`) or duplicates an existing id is renumbered to `<task>-B<next>` by the one allocator, and stderr reports it. **Planted violation**: a task adds `## B076 — x` while B076 exists; on `main` it is committed as is.
3. `/dk-implement` body: "report blockers with `dkify task verify` output / `add_blocker`; never allocate ids by hand".
4. Block truth. `.sync.json` records the block hash. An edited block is kept with a warning ("put it in `.dk/overrides/templates/agents-block.md`, or `--force`"); `--force` backs it up first. An unedited block prints no warning. **Planted violation**: edit inside the block and run `sync`; on `main` the edit is gone with no warning.
5. Symlinks. If `AGENTS.md` or `CLAUDE.md` is a symlink, sync never replaces the link and never writes through it. It warns and names the target, and doctor reports it. **Planted violation**: on `main` the link becomes a regular file.
6. The attribution template gains the squash-merge sentence. `parse_attribution(template)` returns the same author and trailer before and after, and a test asserts it (L036: run the consumer).
7. Doctor `check="context_claims"`: every agent the block names has its hook wired (claude: `settings(.local).json` has `hook plan-gate`; codex: `.codex/hooks.json`; omp: `.omp/extensions/dkify.ts`); the attribution line's claim is backed (Stage 4); every active tag is runnable. An unbacked claim is a warn. **Planted violation**: delete the plan-gate entry from `.claude/settings.local.json`; doctor warns; on `main` it is silent.

### Reuse map
| Need | Resolution | Existing artifact | Verified contract | Action |
|---|---|---|---|---|
| Lane merge | extend | `swarm.merge_lane(project, m, tid, branch, tasks_rel, attrib, env)` | returns `(state, sha, paths)` | resolve memory-append conflicts before the abort |
| Blocker allocator | extend | `taskrun.add_blocker(spec_dir, task_id, title, …) -> (id, created)`; `BLOCKER_HEAD` | numbering is inline | extract `next_blocker_id(text, task_id)`; `add_blocker` and renumbering both call it |
| Commit path | extend | `taskrun.verify(project, task_id, feature) -> int` (`spec_changes` land with the code, `taskrun.py:728-731`) | — | renumber before `git add` |
| Block write | extend | `scaffold._sync` → `own.write("AGENTS.md", context.replace_block(...))`; `.sync.json` record | — | record `blocks` hashes; guard |
| Symlink guard | genuine-gap | — | — | proof, systems searched: all of `src/` (`grep -rn "is_symlink\|islink" src` → hits only in `gitsrc.py` (plugin cache), `harness.py:308`, `validate.py:371,576` (harness and plugin paths) and `taskrun.py:108,384` (rollback)); none on the merged-file write path `scaffold._sync` → `Transaction.write` → `os.replace` |
| Doctor | extend | `doctor.run` | — | named finding `context_claims` |
| Template | extend | `share/templates/attribution.md` | parsed by `parse_attribution` | prose only |

New magic values: NONE.

### Exit gate (DKOSPLAT-64, 3.5)
Planted violations 1, 2, 4, 5 and 7 fail on `main` and pass on the branch. The T244 parser-equality test is green.
Ledger rows `memory-merge` and `context-claims` are green. `memory-hygiene` stays `planned`, because the lessons cap is
not DKOSPLAT-64 scope; its notes say so.

---

## Staging (one PR-sized stage per Plane item, in dependency order)

| Stage | Plane | PR title | Depends on | Entry gate | Exit gate |
|---|---|---|---|---|---|
| 1 | DKOSPLAT-77 | `[DKOSPLAT-77] feat(stage): closure from recorded evidence; plan gate for code off feature branches (3.5 port)` | — | baseline suite green on `main` | §DKOSPLAT-77 exit gate |
| 2 | DKOSPLAT-60 | `[DKOSPLAT-60] feat(stage): pinned stage view for the Plane plugin — stage = work item lives in the plugin (3.5 port)` | Stage 1 (v2 view) | Stage 1 branch green | §DKOSPLAT-60 exit gate |
| 3 | DKOSPLAT-75 | `[DKOSPLAT-75] fix(runlog): the run seam never drops or tears a line — #484's failure class (3.5 port)` | — | baseline green | §DKOSPLAT-75 exit gate |
| 4 | DKOSPLAT-61 | `[DKOSPLAT-61] feat(attribution): one finalizer, commit-msg hook, CI check; read 3.x rule files (3.5 port)` | — | baseline green | §DKOSPLAT-61 exit gate |
| 5 | DKOSPLAT-64 | `[DKOSPLAT-64] fix(context): memory merges, scoped blockers, and a context block that never lies (3.5 port)` | Stage 4 (the attribution claim) | Stage 4 branch green | §DKOSPLAT-64 exit gate |

Every stage branches from the spec branch and opens a **draft** PR against `main`. File overlap is limited to
`capabilities.toml` (one row each) and `doctor.py` (Stages 4 and 5), so the stages are otherwise independent.

## Blockers (recorded, not routed around)

- **B1: core line budget.** 10,956 of 11,000 lines are used. The in-core stages add an estimated 400–600 non-blank lines.
  - The budget is an owner ruling. No stage edits `CORE_LINES`.
  - Each PR reports its exact line delta and the budget test result, and carries `[HOLD] needs an owner ruling: raise CORE_LINES to N, or name code to compact`.
  - What unblocks it: Philipp rules on the number, or names what to cut.
- **B2: the Plane plugin.** `dkify-marketplace-private/plugins/plane/` does not exist. Porting #501's client (~6k vendored lines, 39 files, 21 test files per plugins-harness §6.1) into a `dk.plugin.v1` plugin with a `plugin exec` runtime is a separate repo PR. The acceptance list above is its spec. Estimated effort: 2–3 days by one lead with parallel agents.
- **B3: dkify-ops.** The repo does not exist (C1–C5 unbuilt). The #483 recurrence key, the recovered pass, the live staging recording and the `dk.run.sync.v3` negotiation are its C3 acceptance. Blocked on the repo being created. The staging credential is held by a human.

## Preflight (nk.preflight, three passes)

- Pass 1 found three blockers, all fixed:
  - `[NODUP]`/L005: "default branch" was called a genuine gap, but `tags.default_branch` and `tags.changed_files` exist. They are now reuse rows.
  - `[VERLOG]`: no ledger entry per stage. Each stage now owns a `capabilities.toml` row.
  - Platform Steward: two behaviour-changing defaults had no blast-radius banner. `[HOLD MERGE]` is now added for Stages 1 and 4.
  Two nits were also fixed: measurable success criteria were added, and the call sites now have line numbers.
- Pass 2 found one blocker, fixed: the symlink gap proof searched two files. It now covers every `is_symlink` hit in `src/`.
- Pass 3 found no blockers (verdict `ready: true`), with two nits:
  - B1 (budget) is a real stop, and no persona would accept a loosened gate. It stays a blocker for merge, not for drafting.
  - #77 carries S2, S3 and the S7 core half in one PR, because the brief allows one stage per Plane item. The PR body lists the three parts separately.

## Out of scope
- Anything in `release/3.0`. Nothing there changes.
- The Plane validator that sets Done (DKOSPLAT-57).
- GitHub governance: the squash message setting and branch protection.
- A DK-OS consumer for v2 or v3.
- The lessons cap (`memory-hygiene`).
- 030 US-10 (DK_TASK_ID out-of-scope warnings). 3.5 launches no headless task agents, and `task verify` already rejects a done that left declared outputs untouched.

## Assumptions
- A1: Adopted 3.x projects matter on 3.5, so 3.5 reads the 3.x `attribution.md` and `**Closed by**:` formats. `adopt` keeps both files by design.
- A2: The Plane plugin and DK-OS gain more from one stage-status contract across 3.0 and 3.5 than from a 3.5-native shape. So v1 is copied verbatim and v2 follows the 030 contract.
- A3: Making `branch` the plan-gate default is intended, as in 030 (stricter than today). The documented opt-out is `guards.plan_gate = "feature"`.
- A4: The `commit-msg` git hook is installed only under `attribution = "dkify"`. The 3.5 default `none` means dkify adds nothing.

## Verification
For every stage:

1. `uv run pytest` passes on the stage branch.
2. The planted-violation test is run on `main` (red, output quoted) and on the branch (green, output quoted).
3. `dkify doctor --self` shows the stage's ledger row green.
4. The budget test result and line delta are quoted (B1).
5. The installed 3.5 binary (isolated venv, `DKIFY_HOME` in a temp dir) is run against a scratch repo for the black-box scenarios.
