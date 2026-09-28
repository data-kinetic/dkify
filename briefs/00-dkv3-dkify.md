# DK v3 fortnight: dkify claims made true

> `dk.auto`-ready brief — **ONE feature, seven PR-sized stages, five Plane items**
> (DKOSPLAT-60, -77, -75, -61, -64). One `/dk-auto` run on this file produces one feature; `/dk-stage`
> then cuts one stage per Plane item (DKOSPLAT-77 is three stages, below) so Plane still moves item by item.
> Consolidates and supersedes the six nk.auto briefs now in `briefs/_superseded/`
> (01 attribution, 02 run-sync, 03 plan gate, 04 stage evidence, 05 context/memory, 06 Plane).
> Base: drafted against `8060639`; re-checked against `origin/main` `5a9c3ec` on 2026-09-28 (#485/#489 touched
> `execution/server.py`, `execution/cli.py`, `tests/test_arc_limits.py`, `.dk/bugs`, `.dk/memory/lessons.md` —
> no file in any reuse map below). Audit trail: `briefs/nk-auto-decisions.json` (`consolidation`).
>
> **Feature id**: `030-dkv3-fortnight` (dkify's reserved range for DK v3 work is 030–035; this brief uses 030
> and releases 031–035). The feature directory `.dk/specs/030-dkv3-fortnight/` is the **delivery vehicle**
> (spec/plan/tasks/stage-status that `/dk-stage` and `/dk-implement` need). It is **not** a new home for
> requirements that existing specs already own — see "Requirement homes" below.

## What & why
The DK v3 kickoff (2026-09-28) set one rule for "done": **SHA on main + validator probe passes + a planted
violation fails; merged → Verifying; only the validator moves an item to Done.** Five dkify items on the
DKOSPLAT board are claims dkify makes today that are not yet mechanically true:
- `/dk-plane` says stages map to Cycles and marks merged work Done — the opposite of the v3 tracking model,
  and the mapping is present-but-inert (DKOSPLAT-60);
- a stage is "closed" because someone typed ✅, and "plan before code" is advisory for code paths (DKOSPLAT-77);
- run sync can leave DK-OS stale (#483) or silently lose a run (#484), with no live evidence (DKOSPLAT-75);
- the attribution rule is parsed and then ignored — no commit layer enforces it (DKOSPLAT-61);
- the context/memory files agents read first lose data (#462, #461), warn falsely (#430), and make
  enforcement claims nothing checks (DKOSPLAT-64).
Each section below makes one claim true, writes its own exit gate + planted violation into the repo so the
validator has something concrete to prove, and ships as its own `[DKOSPLAT-n]` PR.

## Requirement homes — extend, never respin
The feature's `spec.md` MUST reference these homes rather than restate them. Each task in
`030-dkv3-fortnight/tasks.md` names the owning id it executes (e.g. `T012 [extends 011:T230]`); the stage's PR
ticks BOTH the umbrella task and the owning line, and writes the exit-gate line into the owning file.

| Plane | Owning spec / plan (extended) | Exit-gate line written into | Owning ids ticked |
|---|---|---|---|
| DKOSPLAT-60 | ad-hoc plan `.dk/plans/2026-09-28-dkosplat-60-plane-stage-work-item.md` (no spec covers the Plane client) | that plan, `## Exit gate (DKOSPLAT-60)` | — |
| DKOSPLAT-77 part B | existing stage machinery (`pipeline/stage.py`, `/dk-stage close`, run-sync `feature` section #400); addendum plan `.dk/plans/2026-09-28-dkosplat-77b-stage-evidence.md` | that plan, `## Exit gate (DKOSPLAT-77b)` | — |
| DKOSPLAT-77 part A | spec 010 (`.dk/specs/010-runtime-split`) T130–T132 → new T133–T136 block under the same "plan gate" heading | `010/tasks.md` T136 | 010 T133–T136 |
| DKOSPLAT-75 | plan `.dk/plans/2026-09-28-480-dkos-run-sync.md` (#480; #481 merged `a035f2d`, in v3.0.0rc3) → new "Follow-ups (DKOSPLAT-75)" section | that plan, `## Exit gate (DKOSPLAT-75)` | the plan's follow-ups; `Closes #483`, `Closes #484` |
| DKOSPLAT-61 | spec 011 (`.dk/specs/011-identity-and-attribution`) Phase 4 T230–T233 (Phases 1–3 merged: #220, #221, #436) + #438 | `011/tasks.md` under Phase 4 | 011 T230–T233 |
| DKOSPLAT-64 | #427 recover/`record_blockers` work (#462, #461); #426/#299 pointer work (#430); spec 011 Phase 5 **T244** (as rewritten by 011 plan V3); a new doctor rule | `011/tasks.md` after T244 | 011 T244; `Closes #462`, `#461`, `#430` |

The ad-hoc/addendum plan files carry only the exit gate and a pointer to the umbrella phase — the executable
tasks live once, in `030-dkv3-fortnight/tasks.md` (`[NODUP]`).

## Item index (dependency order = stage order)
| Stage | Plane | PR title prefix | What | Due | Depends on (in-repo) | Wave | Cross-repo / external |
|---|---|---|---|---|---|---|---|
| S1 | DKOSPLAT-60 | `[DKOSPLAT-60]` | `/dk-plane`: stage = one work item; merged → Verifying, never Done | **2026-10-01** | — (reads S2's JSON when present; heading fallback) | 1 | dk-os half (bind `.dk/plane-bindings.yaml` → `dkc`/DKOSPLAT) out of scope; #441 plugin move; DKOSPLAT-57 validator owns Done |
| S2 | DKOSPLAT-77 (B, phase 1) | `[DKOSPLAT-77]` | stage closure derived from recorded evidence; `dk.stage-status.v2`; `feature evidence` / `feature verify` | backlog block B10 — start now | — | 1 | alchemy brief 04 is held until dkify #77 lands |
| S3 | DKOSPLAT-77 (A) | `[DKOSPLAT-77]` | plan gate judges code edits by this work's plan | B10 — start now | S2 (`feature_cli.py`) | 2 | — |
| S4 | DKOSPLAT-75 | `[DKOSPLAT-75]` | run sync: #483, #484, live staging recording | backlog block B9 — start now | — | 1 | human-held staging enrollment (`dkos:runs:write`); DK-OS #36/#37 gate prod evidence (DKOSPLAT-76) |
| S5 | DKOSPLAT-61 | `[DKOSPLAT-61]` | attribution enforced at construction, `commit-msg` hook, CI | **2026-10-09** | S1 (`ci.yml`, `upgrade_steps.py`) | 2 | DKOSPLAT-50 (Nick, due 2026-10-03) for the scaffold CI backstop; squash-merge setting is Nick's governance; dk-os #62 / alchemy #63 (alchemy brief 01 held until this merges) |
| S6 | DKOSPLAT-64 | `[DKOSPLAT-64]` | context/memory say only what is true | backlog block B5 — start now | S3 (`context.py`, `implement.py`), S5 (doctor attribution check, `doctor_checks/agents.py`, `upgrade_steps.py`) | 3 | open PR #488 (015 S2) — rebase if it merges first |
| S7 | DKOSPLAT-77 (B, phase 2) | `[DKOSPLAT-77]` | `dk.run.sync.v3` wire + capability negotiation (dkify side) | B10 | S2, S4 (`run_sync.py`, `operational_sync.py`) | 2 | DK-OS consumer change in `data-kinetic/dk-os` (verified at `a7e2304`); pinning + DK-OS gate after DK-OS ships |

"Due" is a deadline, not a start date (Philipp's rule): every wave-1 stage starts now. Stage numbers S1–S7 are
this feature's own and are **not** the Plane labels "dkify S6–S12" nor spec 016's fix-order S-numbers (L034):
refer to work by `DKOSPLAT-n` + stage title, never by a bare `S\d+`.

## Common constraints (apply to every section — not repeated below)
- **PR titles** start with `[DKOSPLAT-n]` and carry a conventional subject naming the owning id, e.g.
  `[DKOSPLAT-61] feat(011): strip banned trailers at construction — T230/T231`,
  `[DKOSPLAT-77] feat(010): plan gate judges code edits by the active feature's plan — T133`,
  `[DKOSPLAT-75] fix(sync): a recurring feature snapshot gets its own key — #483`. The Plane labels
  "dkify S6", "S7–S8", "S9", "S10", "S12" are not dkify's own S-numbering; say `DKOSPLAT-n` everywhere in the repo.
- **Extend, never respin**: no new spec directory other than this feature's; every stage writes its exit gate
  into the owning file named in "Requirement homes".
- `[NODUP]` build only via each section's verified Reuse map; creating a parallel artifact for any row is a
  defect; every "new" maps to a genuine-gap row with its 0-hit grep proof; no new magic values outside the
  existing config homes named in the rows. Across sections: ONE stage parser (`pipeline/stage.py`, consumed by
  S1 via `dkify feature verify --json`), ONE declared-output parser (`graph/build.py` `declared_paths`), ONE
  feature-resolution rule set (`mcp/tools.py` `feature_context`), ONE blocker allocator (`record_blockers`),
  ONE attribution finalizer (`attribution.finalize_message`) and ONE ban list (`banned_phrases`).
- `[GATENEG]` every exit gate ships a planted violation (and, where stated, a positive control) as tests in a
  path a `pull_request` workflow runs (`tests/` via `ci.yml`; `templates/scaffold-orchestrate/tests` only
  after S1 adds its `ci.yml` step — L038). Never only post-merge (L014).
- `[LOUD]` no silent skip, no guessed value: a missing tool/credential/base ref fails with the cause and the
  remedy named; a gate that passes because it saw nothing is a defect (L014, L033).
- `[FROZN]` never edit a pinned schema (`dk.run.sync.v2.json`, `dk.run.v2.json`, …); a new shape is a new
  schema-version file; `.dk/scripts/check-frozen-schemas.py` passes in every stage.
- Tag vocabulary: `[FROZN]` and `[NOLOG]` are defined in this repo's `.dk/tags.yaml` (`[FROZN]` per D030);
  `[ATTRB]` is added to `.dk/tags.yaml` by S5 itself; `[NODUP]`, `[GATENEG]`, `[LOUD]`, `[ENVSEP]`, `[WHOLE]`,
  `[PROOF]`, `[VERLOG]`, `[NOSECRET]` are the nk kit's (`~/.dk/nk/memory/tags.md`). No other tag is used.
- `[NOLOG]` (this repo's active tag): no secrets, tokens or credentials in logs; annotate new files and tests
  with the tags that govern them.
- `[ATTRB]` commits and PRs follow `.dk/memory/attribution.md`: author `Dkify by Data Kinetic
  <dkify@datakinetic.com>`, the three-line trailer block, none of the banned phrases.
- **Release ledger** (`[VERLOG]`, this repo's form — it has no CHANGELOG): each stage appends one entry to
  `docs/releases-3.0.md` if merged before the 3.0.0 tag (DKOSPLAT-39, due 2026-10-07), otherwise to the next
  release's notes (`docs/releases-3.1.md`, created by 015 T027). No version bump in any PR; releases bump
  `pyproject.toml`. The ledger is append-only and appended at rebase time — it does not make stages conflict.
- **Doctor codes**: S5 and S6 each add a finding code; allocate the next free code at implementation time in
  merge order (DK057 is next free on `5a9c3ec`; open PR #488 may claim codes first).
- **Open PR #488 (015 Stage 2)** touches init/upgrade rendering: whichever stage touches those paths after it
  merges rebases onto it; never fork its code paths. Spec 015 Stage 6 (T023 `## App commands` in
  `render_generated_block`, the 015 context/doc tasks) stays with 015.
- **Proof in every PR** (`[PROOF]`): red-before-green on `origin/main` quoted; the new gate run against the
  stage's own branch (L025); unverified items left as honest unchecked boxes.

## Common environment & runtime notes
- No section touches Kubernetes overlays or a `base/`; the "environments" are the dkify repo (dogfood), its CI,
  scaffolded projects reached via `dkify init`/`dkify upgrade`, remote runners, and DK-OS staging/prod where a
  section says so. Each section's matrix names what it reaches.
- No section adds a backend process or telemetry (`[OPSRD]`/`[OBSTK]` not engaged); each section states its
  own N/A reason.
- Cluster reality: the kit access ladder failed on 2026-09-28 (`kq.sh`/`tunnel.sh` aborted sourcing the kit
  `.env`, L035 — since fixed); DK-OS staging rows come from direct HTTPS probes and are **unverified** beyond
  the status codes quoted in §DKOSPLAT-75.

## Staging — instructions to `/dk-plan`, `/dk-tasks` and `/dk-stage`
1. **`/dk-tasks`**: emit exactly **seven phases, one per stage S1–S7**, headed
   `## Phase N — [DKOSPLAT-n] <stage title>` in the order of the Item index. **No generic "Setup" or
   "Foundational" phase**: each stage's scaffolding lives inside its own phase (the stages share no foundation).
   Every task carries its owning id (`[extends 011:T230]`, `[extends 010:T133]`, `[extends plan-480]`,
   `[closes #483]`) and the stage's exit-gate tasks (write the gate line into the owning file; the planted
   violation test; the positive control) are the last tasks of their phase. Tasks that write
   `docs/releases-3.0.md` are marked append-only.
2. **"Dependencies & Execution Order"** in `tasks.md` reproduces the Item index: S2 → S3; S1 → S5;
   S3 + S5 → S6; S2 + S4 → S7. **Parallel-safe**: wave 1 = {S1, S2, S4}; wave 2 = {S3, S5, S7}; wave 3 = {S6}.
   The parallel-safety claim rests on this file map (verified against the reuse maps; `docs/releases-3.0.md` excluded as append-only):

   | Stage | Files it changes (beyond its tests/fixtures) |
   |---|---|
   | S1 | `templates/scaffold-orchestrate/**`, `src/dkify/scaffold/init.py`, `src/dkify/scaffold/upgrade_steps.py` (plane backfill), `templates/commands/dk-plane.md`, `templates/scaffold/plane.md`, `.dk/config.yaml`, `.github/workflows/ci.yml` |
   | S2 | `src/dkify/pipeline/stage.py`, `src/dkify/feature_sync.py`, `src/dkify/feature_cli.py`, `schemas/dk.stage-status.v2.json`, `scripts/generate_v2_contracts.py`, `templates/commands/dk-stage.md`, `templates/scaffold/stage-status-template.md`, `templates/scaffold/example-stage-status.md` |
   | S3 | `src/dkify/agents/claude.py`, `.claude/hooks/plan-before-edit.sh`, `src/dkify/feature_cli.py`, `src/dkify/pipeline/implement.py`, `src/dkify/scaffold/context.py`, `.dk/scripts/bash/common.sh` (parity only), `.dk/specs/010-runtime-split/tasks.md` |
   | S4 | `src/dkify/run_sync.py`, `src/dkify/operational_sync.py`, `src/dkify/ledger/store.py`, `tests/dkos_run_sync_stub.py`, `fixtures/contracts/dkos-run-sync/*`, `scripts/record-dkos-run-sync-live.py`, plan 480 |
   | S5 | `src/dkify/attribution.py`, `src/dkify/attribution_cli.py` (new), `src/dkify/cli.py`, `src/dkify/attribution_policy.py`, `src/dkify/pipeline/gitops.py`, `src/dkify/execution/worker.py`, `src/dkify/project_cli.py`, `src/dkify/mesh/backends/git.py`, `src/dkify/scaffold/upgrade_steps.py`, `src/dkify/doctor_checks/{__init__,agents}.py`, `.dk/tags.yaml`, `templates/scaffold/tags.yaml`, `.github/workflows/ci.yml`, `templates/scaffold/github-ci.yml`, `.dk/hooks/commit-msg` (rendered), `.dk/specs/011-identity-and-attribution/tasks.md` |
   | S6 | `src/dkify/implement_cli.py`, `src/dkify/pipeline/implement.py`, `templates/commands/dk-implement.md`, `src/dkify/scaffold/upgrade_steps.py`, `src/dkify/scaffold/context.py`, `src/dkify/doctor_checks/agents.py`, `templates/scaffold/attribution.md`, `.dk/memory/attribution.md`, `.dk/specs/011-identity-and-attribution/tasks.md` |
   | S7 | `src/dkify/run_sync.py`, `src/dkify/enrollment.py`, `src/dkify/operational_sync.py`, `src/dkify/feature_sync.py` (v3 `feature` section), `schemas/dk.run.sync.v3.json`, `scripts/generate_v2_contracts.py`, `.dk/scripts/check-frozen-schemas.py` (after DK-OS pins) |

   **Generated files are regenerated, never hand-merged.** S1, S2, S3, S5 and S6 change sources that
   `dkify upgrade` renders into this repo — `.dk/manifest.json` (per-file sha256), `.claude/hooks/*`,
   `.claude/skills/*`, `.codex/skills/*`, `.goose/recipes/*`, `.dk/commands/*`, `.dk/hooks/*`, the context
   files' `dk:generated` block and `.dk/config.yaml`. These are shared by every such stage, so they are NOT a
   parallel-safety conflict and NOT resolved by hand: after each rebase the stage re-runs `dkify upgrade` from
   its own tree and commits the result, and `dkify upgrade --check` reporting no drift is part of every
   stage's exit gate. A hand-edited hash in `.dk/manifest.json` is a defect.

3. **`/dk-stage init`**: map **phase N → stage N, one to one**. This mapping overrides the default
   "Phase 1 + Phase 2 become Stage 1" and "bundle shared foundational code" heuristics — if they are applied,
   run `/dk-stage replan`. For each stage write: title `[DKOSPLAT-n] <title>`; entry gate = its in-repo
   dependencies merged (S1, S2, S4: "feature branch created and tasks.md generated"); exit gate = the section's
   exit gate (probe + planted violation) + PR merged + owning file updated; exit-gate type `runtime-green`
   except where a section states a human-held or cross-repo half (S4 live recording, S7 DK-OS half), which is
   recorded as an explicit unchecked box, not as a pass; delegated via `/dk-implement <range>` (`/dk-swarm`
   only for a stage with ≥ 5 `[P]` tasks — N7).
4. **One stage = one PR = one Plane item move.** Each stage's PR is titled `[DKOSPLAT-n] …`; its merge moves
   that item to **Verifying** (never Done). DKOSPLAT-77 has three stages (S2, S3, S7): their PR bodies say
   "part k of 3 — DKOSPLAT-77 stays In Progress" until the last of them merges; only that merge moves it to
   Verifying. This repo has `plane.enabled: false`, so the move is by PR title + the owner, not by
   `/dk-plane reconcile`.
5. **Plan-gate dogfood (after S3 merges)**: this repo's branches are `feat/NNN-…`, so S3's hook resolves no
   feature from the branch and requires a plan changed on the branch. Every stage still open when S3 merges therefore runs under
   `dkify implement` (which exports `DK_FEATURE`/`DK_TASK_ID` after S3) or with
   `DK_FEATURE=030-dkv3-fortnight` exported in the session. S3's PR quotes this working (L025).
6. **Stage-evidence dogfood (after S2 merges)**: `/dk-stage close` for S2 onwards records `**Closed by**:`
   via `dkify feature evidence`; this feature's own `stage-status.md` is the first real input to
   `dkify feature verify --strict`. A stage closed before S2 is on `main` (S1, and any wave-1 stage) gets its
   `**Closed by**:` line recorded with `dkify feature evidence` once S2 merges — its SHA and CI run exist, so
   this is proof, not a backfilled guess; until then `verify` reports it as `claimed`, which is honest.

---

## DKOSPLAT-60 — `/dk-plane`: a stage is one Plane work item, cycles stay weekly time boxes, merged means Verifying — never Done
**Stage S1 · due 2026-10-01 · wave 1 · extends**: ad-hoc plan `.dk/plans/2026-09-28-dkosplat-60-plane-stage-work-item.md`
(the dkify half of DKOSPLAT-60; binding dk-os's `.dk/plane-bindings.yaml` to `dkc`/DKOSPLAT is the dk-os half
and out of scope). **Coordination:** issue #441 (dkify 3.3, "Plane → plugin") will move
`templates/scaffold-orchestrate/`, `templates/commands/dk-plane.md` and the `plane:` config block wholesale
into a plugin. This change lands in their current home and moves with them; it must not add new Plane surface
to dkify core. **Consumes** S2's `dkify feature verify F --json` (`dk.stage-status.v2`) when dkify is on PATH;
the contract test that proves this client parses S2's real output (§77b/SC-4) ships with whichever of S1/S2
merges second.

### What & why
The DK v3 kickoff settled how delivery is tracked in Plane (DKOSPLAT): **cycles are weekly time
boxes; each stage is one Plane work item; PR titles carry `[DKOSPLAT-n]`; a merged PR moves the
item to Verifying, and only the validator moves it to Done.** dkify's `/dk-plane` encodes the
opposite in three places:
1. Config and prose map stages to Cycles: `src/dkify/scaffold/init.py:140`
   `"stage_maps_to": "cycle"` (also this repo's `.dk/config.yaml:51`),
   `templates/commands/dk-plane.md:18` ("stage→Cycle") and `:76` ("+ Cycles for stages"),
   `templates/scaffold-orchestrate/plane/local/artifacts.py:8` (`stage:<feature>/<stage-id> -> cycle | milestone`).
2. **Present but inert**: nothing implements any stage mapping. `plane/sync/plan.py`
   `build_plan(feature, remote_index, maptable)` emits only `create_epic` / `create_work_item` /
   `patch_work_item` for the feature and its tasks; `Feature.stage_ref()` has 0 callers;
   `stage_maps_to` is read by 0 lines of code. The agent is left to "map stages to cycles" from prose.
3. Completion writes Done: `plane/sync/generate.py:30` maps `done|complete|tasks-complete → "Done"`;
   `plane/sync/diff.py:54` maps a ticked task to the `done` state; `plane/schema.py` `require_writable`
   *requires* a done state. Every synthesized work item is also forced into a fake `"delivery"`
   cycle (`generate.py:28` `DEFAULT_CYCLE`).
### User stories
- **US-1 (P1)**: As a delivery lead, each dkify stage in `stage-status.md` appears as exactly one
  Plane work item under its feature's epic, with that stage's tasks as its children.
- **US-2 (P1)**: As the validator owner, nothing dkify writes ever sets a work item to a Done-group
  state; merged / closed / ticked maps to **Verifying**.
- **US-3 (P1)**: As a reviewer, a PR opened by `/dk-plane run` is titled `[<PROJECT>-<seq>] …`
  (e.g. `[DKOSPLAT-61] …`), from the work item's real identifier and sequence id.
- **US-4 (P2)**: As a planner, cycles are only the weekly time boxes someone declared; dkify never
  derives a cycle from a stage or invents a `delivery` cycle.
### Acceptance scenarios
1. Given feature F with `stage-status.md` stages 1–3 and a bound project, when
   `plane-cli push --dry-run` (or `/dk-plane populate`) runs, then the plan contains one
   `create_work_item` per stage with `local_ref = stage:F/<n>`, parent = F's epic, name
   `F · Stage <n> — <title>`, and each task work item's parent is its stage's work item (task→stage
   from the stage's task range); zero `create_cycle` actions.
2. Re-running is a no-op (link table keyed by `stage:F/<n>`, never by title).
3. Given a stage marked closed (§DKOSPLAT-77 part B (S2)'s `closure == verified` when available, else ✅) or a task
   ticked, then the desired state is the project's **Verifying** state (`STATE_CANDIDATES` gains
   `"verifying": ["verifying", "in verification", "validating"]`); if the project has none, the
   `dk:verifying` label is applied instead (mirrors the existing `review_label_fallback`).
4. **Guard:** any action whose payload would set a state in Plane's `completed` group (resolved from
   `list_states()` group, not by name) is refused by the client with a typed error and a message
   naming the validator as the only writer of Done — including `move`, `handover`, `lifecycle` and
   `populate` paths. A manifest that asks for `state: Done` fails `--dry-run` loudly.
5. `plane-cli ref <work-item-id>` prints `<PROJECT_IDENTIFIER>-<sequence_id>` (e.g. `DKOSPLAT-61`)
   from the API (`identifier` from the project, `sequence_id` from the work item); `/dk-plane run`
   titles the PR `[<ref>] <conventional subject>` and `reconcile` moves a merged item to Verifying
   and drops `dk:in-flight` — never Done.
6. `generate.py` (`plane-cli scaffold`) emits no `cycles` unless the source repo declares them, and
   no item carries `cycle: delivery`; per-stage items appear when `stage-status.md` exists.
7. Config: new projects get `stage_maps_to: work_item`; `dkify upgrade` rewrites an existing
   `stage_maps_to: cycle` (the unedited dkify default — no code ever consumed it) to `work_item`
   and reports it; any other value is left alone with a warning.
8. Given a project whose stage items were seeded by hand (DKOSPLAT: e.g. DKOSPLAT-61 "dkify S6 …"),
   when `plane-cli link stage:F/<n> DKOSPLAT-61` runs, then the link table maps that stage to the
   existing work item (resolved by identifier + sequence id) and `push` patches it instead of
   creating a duplicate; with `plane.stage_items: link-only` in the binding, `push` never creates
   stage items and lists unlinked stages as `unmapped` in its report (default `create`).
9. `/dk-plane` prose (`templates/commands/dk-plane.md`), `templates/scaffold/plane.md` and the
   `artifacts.py` docstring state the new model; `dkify upgrade` re-renders the command.
### Success criteria
- SC-1: `pytest templates/scaffold-orchestrate/tests -q` green **and run by `ci.yml` on
  `pull_request`** (today no workflow runs them — see gap proof).
- SC-2: `grep -rn "stage→Cycle\|Cycles for stages\|\"stage_maps_to\": \"cycle\"\|DEFAULT_CYCLE" templates src` → 0.
- SC-3: dry-run of `push` against a fixture feature quoted in the PR (the stage items, their
  parents, zero cycles, zero Done).
### Exit gate — DKOSPLAT-60 (written into the repo)
In the ad-hoc plan, `## Exit gate (DKOSPLAT-60)`:
- **Probe:** `pytest templates/scaffold-orchestrate/tests/test_sync.py templates/scaffold-orchestrate/tests/test_generate.py templates/scaffold-orchestrate/tests/test_schema.py -q` green on main (run by a new `ci.yml` step), and `plane-cli push --dry-run --json` on the fixture shows one work item per stage.
- **Planted violation (must be rejected):** a fixture manifest / sync plan that sets a stage work
  item to the `completed`-group state → the client raises the Done-guard error (test asserts the
  refusal and that no HTTP PATCH was issued against the fake client); a second fixture asking for a
  stage→cycle mapping (`stage_maps_to: cycle`) → `plane-cli doctor` reports it as unsupported.
### Reuse map (verified; `[NODUP]`)
| Need | Resolution | Existing artifact (path) | Verified contract | Action |
|---|---|---|---|---|
| Sync planner | extend | `templates/scaffold-orchestrate/plane/sync/plan.py` | `build_plan(feature, remote_index, maptable) -> (actions, conflicts, report)`; `Action(op, local_ref, plane_type, payload={}, plane_id=None, reason="")` (`plane/sync/actions.py`) | add stage work-item actions + task parenting; no new op beyond `create_work_item`/`patch_work_item` |
| Stage parsing | extend | `plane/local/artifacts.py` `Feature.stages: List[Stage(sid, title)]`, `Feature.stage_ref(sid)`, `_parse_stages(path)`, `STAGE_RE` | parses headings only; no task ranges | read each stage's `task_ids` and `closure` from `dkify feature verify F --json` (added by §DKOSPLAT-77 part B (S2); its output is `dk.stage-status.v2` built by `pipeline/stage.py`) when dkify is on PATH — one parser; fall back to `STAGE_RE` headings when it is not, and then map no task parents (stated in output) |
| Executor | reuse-as-is | `plane/sync/reconcile.py:76` `_execute(client, maptable, action, result)` | handles `create_epic`/`create_work_item`/`patch_work_item` | unchanged; guard sits in the client write path |
| State map | extend | `plane/schema.py` `STATE_CANDIDATES`, `fetch_schema(client)`, `require_writable(schema_cache)`, `_map_states(states)` | name-based candidates for todo/doing/done; requires done | add `verifying`; resolve Plane state **group** (`completed`) for the guard; stop requiring `done` |
| Task/feature → state | extend | `plane/sync/diff.py:52` `_state_id_for(task, schema_cache)` (`"done" if task.done else "todo"`); `plane/sync/generate.py:29` `_STATE` | map to Done | map to `verifying` |
| Write guard | extend | `plane/client.py:78` `_guarded_write(self, fn)` (the existing `--confirm-writes` gate) used by `create_work_item(body)` :87, `patch_work_item(work_item_id, body)` :91, `create_epic` :95, `patch_epic` :99 | every Plane write goes through the client (the prose's "client owns ALL Plane REST I/O"); handover/lifecycle/populate/move all call these | add the Done-guard next to the write gate: refuse a `state` whose id is in the completed group unless an explicit `allow_done=True` the CLI never sets (reserved for the validator) |
| Synthetic cycle | remove | `plane/sync/generate.py:28` `DEFAULT_CYCLE`, `cycle: "delivery"` on every item | — | delete; cycles only from explicit manifest input (`populate` still supports declared cycles — `client.create_cycle(body)`, `endpoints.CYCLES`) |
| Adopt seeded items | extend | `plane/local/maptable.py` (the only local writer — `artifacts.py` docstring) `maptable.upsert(local_ref, plane_type=…, plane_id=…, etag=…)` (as called in `reconcile._execute`) | link table keyed by `local_ref` | new verb `link` writes `stage:F/<n>` → resolved work-item id; `stage_items: create\|link-only` read from the binding |
| PR ref | extend | `plane/client.py` `list_work_items(fields=…)` (line 40), `list_projects` (fields include `identifier`, line 28) | `sequence_id` not requested today | request `sequence_id`; new verb `ref` in `plane/cli.py` `_build_parser` choices |
| Config default + migration | extend | `src/dkify/scaffold/init.py:140`; the plane-key backfill in `dkify upgrade` (covered by `tests/test_plane.py::test_upgrade_backfills_expanded_plane_keys`) | dict of plane defaults; upgrade backfills missing keys | default `work_item`; migrate the old default value; this repo's `.dk/config.yaml:51` updated by running `dkify upgrade` |
| Command prose | extend | `templates/commands/dk-plane.md` (lines 18, 76, `run`, `reconcile`), `templates/scaffold/plane.md` | agent instructions | state the model, the `[<ref>]` title rule, merged → Verifying |
| CI | extend | `.github/workflows/ci.yml` (installs `-e ".[dev]" -e "templates/scaffold-distributor[dev]"`) | no step runs `templates/scaffold-orchestrate/tests` | add `pip install -e templates/scaffold-orchestrate[dev]` + `pytest templates/scaffold-orchestrate/tests -q` on shard 1 |

Genuine-gap proof (searched `src/`, `templates/`, `tests/`, `.github/workflows/` content, `Makefile`, `pyproject.toml`):
- `grep -rn "stage_ref" templates/scaffold-orchestrate/plane` → definition only (0 callers).
- `grep -rn "stage_maps_to" src templates tests .dk/config.yaml` → `init.py:140` + `.dk/config.yaml:51`; 0 readers.
- `grep -rn "orchestrate" .github/workflows/ci.yml` → only an exclusion in a path-leak grep (line 589): the client's 18 test files are run by no workflow.
- `grep -rn "sequence_id" templates/scaffold-orchestrate/plane` → 0.
New magic values: `"verifying"` candidates and the `dk:verifying` label go into `STATE_CANDIDATES` and the `plane.labels` block beside `review` — the existing config homes.
### Environment matrix (`[ENVSEP]`)
| Environment | Reached? | Difference | Correct? |
|---|---|---|---|
| Projects with `plane.enabled: true` (vendored client under `.dk/plane/`) | yes — via `dkify upgrade --plane=on` re-vendoring | Plane Cloud vs self-hosted Community v1.3.1 (paths differ, see `endpoints.py:48`) | yes — state groups exist in both; test with a fake client for each |
| Projects with Plane off (default) | config default only | client not vendored | yes — inert |
| DKOSPLAT workspace (`dkc`) | only when dk-os binds it (dk-os half) | seeded by Nick's seed plan | yes — this section never writes Done, which is the seed's rule |
**Asymmetries**: a project whose Plane has no "Verifying" state uses the `dk:verifying` label — stated, tested. **Cross-env**: the client's multi-entity guard (never cross-write entities) unchanged.
### Runtime & health contract
N/A — a vendored CLI client invoked by an agent; no service, no telemetry.
### Item-specific constraints
- `[NODUP]` one stage parser (S2's, via `dkify feature verify --json`) where dkify is available; no third emoji parser.
- `[LOUD]` the Done-guard is a typed refusal, never a silent skip.
- `[GATENEG]` planted violation runs in PR CI (new `ci.yml` step), not only in the vendored copy.
- `[WHOLE]` every "stage→Cycle" statement removed (SC-2 grep = 0).
- Writes stay gated behind `bind --confirm-writes`; `--dry-run` mutates nothing.
- No new Plane surface in dkify core (#441).
### Out of scope
- dk-os `.dk/plane-bindings.yaml` → `dkc`/DKOSPLAT (dk-os half of DKOSPLAT-60).
- The validator that sets Done (dk-proof, DKOSPLAT-57).
- Moving Plane to a plugin (#441).
- Creating the weekly cycles themselves (a planner declares them).
### Assumptions
- A1: Plane exposes a state `group` (`backlog|unstarted|started|completed|cancelled`) on `list_states()` in both Cloud and Community v1.3.1; if Community lacks it, the guard falls back to the `done` name candidates — tested both ways.
- A2: stage work-item names use `F · Stage <n> — <title>`; DKOSPLAT's hand-seeded names (e.g. "dkify S6 …") are not rewritten — existing links are matched by `external_id`, not title.
- A3: §DKOSPLAT-77 part B (S2) may land later; until then closure = ✅ (stated in the push report as `closure_source: mark`).
### Verification
- `pytest templates/scaffold-orchestrate/tests -q` and `pytest tests/test_plane.py -q`, quoted.
- Red-before-green: the Done-guard test on `origin/main` (no guard → PATCH issued) quoted.
- `plane-cli push --dry-run --json` on a fixture repo with a 3-stage feature; quote the actions.
- `dkify upgrade --check` on a Plane-on fixture shows the config migration line.

---

## DKOSPLAT-77 — stage closure from evidence (part B) and a real plan gate for code (part A)
One Plane item, two disjoint parts, three stages: **S2** (part B phase 1), **S3** (part A), **S7** (part B
phase 2). Parts A and B share no files except `src/dkify/feature_cli.py`, which is why S3 follows S2.
DKOSPLAT-77 moves to Verifying when the last of S2/S3/S7 merges. Plane's item text asks for "an additive
CI/evidence field in run-sync **or** stage-status; stage closure from evidence not the ✅ emoji; version in
envelope vs User-Agent" (S2, S7) and "gate code-path edits on the active feature's plan, render into
scaffold" (S3).

### Part B — Stage closure is derived from recorded evidence (closing SHA + CI run), and DK-OS can receive it
**Stages S2 (phase 1, wave 1) and S7 (phase 2, wave 2, after S2 + S4) · backlog block B10 · extends**: the existing
stage machinery — `src/dkify/pipeline/stage.py` (`dk.stage-status.v1`), the `/dk-stage close` command body,
and the run-sync `feature` section (#400) — and adds **new schema versions beside the frozen ones**. No new
spec directory: record the exit gate in the addendum plan `.dk/plans/2026-09-28-dkosplat-77b-stage-evidence.md`
(the repo's convention for work that spans an existing contract). **Cross-repo dependency**: DK-OS
(`data-kinetic/dk-os`) ships the consumer half; dkify never *sends* anything new until DK-OS advertises it.

**Phase split (consolidation decision C5).** S2 = acceptance 1–6, SC-3, SC-4, the `dk.stage-status.v2`
half of SC-2, and every reuse row except the two marked S7. S7 = acceptance 7, the `dk.run.sync.v3` half of
SC-2, the rows "Envelope + negotiation" and "Frozen-schema guard", and the DK-OS section. S7 can merge before
DK-OS ships: it is capability-gated, so until a binding records `run_sync: dk.run.sync.v3`, dkify sends v2
byte-identically (acceptance 7) — and DK-OS step 1 needs a dkify commit that already ships the v3 schema, so
dkify's half must merge first. Only S7's `PINNED` addition and the DK-OS exit gate wait on DK-OS.

#### What & why
A stage is "closed" today because someone typed ✅ in `stage-status.md`:
`STAGE_STATES = {"✅": "closed", …}` and `Stage.closed` is `self.mark == "✅"`
(`src/dkify/pipeline/stage.py:24,61`). That emoji flows to DK-OS inside run sync
(`feature.stage_status`, `dk.stage-status.v1`) and becomes the org's view of progress. The v3
rule is "Done = SHA on main + validator probe passes + a planted violation fails"; an emoji is
none of those. The evidence already exists in prose (`**PR**:` and `**Evidence**:` lines — see
`.dk/specs/015-app-harness/stage-status.md`), but nothing parses or checks it. This section makes
closure a function of recorded, checkable evidence — the closing commit SHA on the default
branch and the CI run (URL + conclusion) for it — and gives DK-OS an additive, negotiated way to
receive it.

**Decision on version transport (asked in the item):** the dkify version stays in
`User-Agent: dkify/<version>` only. DK-OS already reads it there (`run-sync.service.ts:89`,
`dkifyVersion(userAgent)`, 400 if absent) and stores it as the workspace's `dk_version`; a second
copy in the envelope would be two sources for one fact (`[NODUP]`), and `dk.run.sync.v2` is frozen.
#### User stories
- **US-1 (P1)**: As a maintainer, `/dk-stage close` records the closing SHA and the CI run for it
  in `stage-status.md`, from `gh` (or from GitHub Actions env when run in CI), never from my typing.
- **US-2 (P1)**: As the validator, a stage marked ✅ whose evidence is missing, whose SHA is not
  on the default branch, or whose CI conclusion is not `success` is reported — and fails
  `dkify feature verify --strict`.
- **US-3 (P2)**: As DK-OS, I receive per-stage evidence and a verified/claimed distinction, only
  after I advertise that I understand it.
#### Acceptance scenarios (1–6 → S2; 7 → S7)
1. Given stage 1 of feature F with PR #N merged, when `dkify feature evidence F --stage 1 --pr N`
   runs with `gh` authenticated, then `stage-status.md` gains under Stage 1 one line
   `**Closed by**: <40-hex sha> · CI <run url> · <conclusion> · recorded <RFC3339>` and nothing else changes.
2. Given the same inside GitHub Actions (`GITHUB_RUN_ID` set) with `--sha HEAD`, then the CI URL is
   `$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID` and the conclusion is taken
   from `--ci-conclusion` (the caller's job status) — no `gh` needed.
3. Given `gh` unavailable and no `--ci-url/--ci-conclusion`, then the command exits 2 with the
   remedy, and writes nothing (offline is normal; guessing evidence is not).
4. `read_stage_status` parses `**Closed by**:` into `Stage.evidence` and derives
   `Stage.closure ∈ {verified, claimed, unverifiable, contradicted, open}`:
   verified = ✅ + evidence + SHA is an ancestor of the default branch + conclusion `success`;
   claimed = ✅ without evidence; unverifiable = evidence present but the SHA is not in the local
   object store (shallow or stale clone — never guessed either way; `verify` names `git fetch` as
   the remedy); contradicted = SHA present locally but not an ancestor of the default branch, or
   conclusion ≠ `success`; open = no ✅. `verify --strict` fails on claimed, unverifiable and contradicted.
5. `Stage.closed` keeps returning `verified or claimed` (compat for `implement --stage`, swarm,
   MCP `dk_stage_status`); a new `Stage.verified` is `closure == "verified"`. `to_dict` for
   `dk.stage-status.v1` is byte-for-byte unchanged for every existing fixture.
6. `dkify feature verify [F] [--strict] [--json]` prints each stage's closure; `claimed` warns,
   `contradicted` errors; `--strict` exits 1 on either (this is the CI/validator entry). `--json`
   emits `to_dict_v2` (`dk.stage-status.v2`: every v1 field incl. `task_ids`, plus `closure` and
   `evidence`) — the one machine-readable stage view other tools (§DKOSPLAT-60 (S1)'s Plane client) consume.
7. (Phase 2, after DK-OS) Given the binding recorded `run_sync: dk.run.sync.v3` at `mesh enroll`
   (because `dk.capabilities.v1` listed it), when a run is enqueued, then the envelope is
   `dk.run.sync.v3` whose `feature.stage_status` is `dk.stage-status.v2` (v1 + per-stage `closure`
   and optional `evidence {sha, ci_url, ci_conclusion, recorded_at}`); otherwise the envelope is
   byte-identical v2 exactly as today.
#### Success criteria
- SC-1: `.dk/scripts/check-frozen-schemas.py` passes — `dk.run.sync.v2.json` untouched.
- SC-2: new `schemas/dk.stage-status.v2.json` and `schemas/dk.run.sync.v3.json` are generated from
  code (the #400 precedent: `feature_sync.py` builds the stage-status schema) and validated by
  `tests/test_schemas.py` against real `to_dict()` output.
- SC-3: running `dkify feature verify --strict` on this repo's own `.dk/specs/*` is quoted in the PR
  (L025) — expected: stages ✅ without `Closed by` show as `claimed`; the PR lists them and does not
  backfill evidence it cannot prove.
- SC-4 (S2, consolidation): a test in `templates/scaffold-orchestrate/tests` (run by the `ci.yml` step S1 adds)
  feeds the real `dkify feature verify F --json` output for a fixture feature to the Plane client's stage
  reader and asserts it reads `task_ids` and `closure` — the two-repo-layer contract between S2 and S1 is
  tested, not assumed. The test ships with **whichever of S1/S2 merges second** (it needs both S1's `ci.yml`
  step and S2's verb); `tasks.md` lists it in S2's phase with a note to move it into S1's phase if S2 merges first.
#### Exit gate — DKOSPLAT-77b (written into the repo)
In the addendum plan, a `## Exit gate (DKOSPLAT-77b)` section with:
- **Probe:** `pytest tests/test_stage_evidence.py -q` green on main, and
  `dkify feature verify --strict` exits 0 on a fixture feature whose Stage 1 carries real evidence
  (a SHA on the fixture repo's `main`, `success`).
- **Planted violation:** the same fixture with Stage 1 marked ✅ and `**Closed by**:` naming a SHA
  that exists only on a side branch (or conclusion `failure`) → `verify --strict` exits 1 and names
  the stage and why; a second fixture with ✅ and no evidence → `claimed`, exit 1 under `--strict`.
  Both in `tests/`, run on `pull_request`.
- Phase 2's gate is DK-OS-side and is stated there (below), not claimed here.
- **S7 (dkify side), in the same addendum plan:** Probe — new `v3`-named cases in the existing `tests/test_run_sync.py` and `tests/test_schemas.py`
  (`pytest tests/test_run_sync.py tests/test_schemas.py -k v3 -q`, which must select ≥ 1 test — a selection of 0 is a failure) green: a binding whose `dk.capabilities.v1` lists `dk.run.sync.v3` gets a v3 envelope whose
  `feature.stage_status` validates against `dk.stage-status.v2`; a binding that does not gets a v2 envelope
  byte-identical to today's fixture. Planted violation — a monkeypatched `run_sync_schema` that returns v3
  without the capability → the byte-identity test fails. DK-OS's half (its own gate, below) is an honest
  unchecked box until DK-OS ships.
#### Reuse map (verified; `[NODUP]`)
| Need | Resolution | Existing artifact (path) | Verified contract | Action |
|---|---|---|---|---|
| Stage parser | extend | `src/dkify/pipeline/stage.py` | `read_stage_status(feature_dir) -> StageStatus`; `Stage(number, title, mark, …)`, `Stage.closed -> bool` (`mark == "✅"`); `StageStatus.to_dict(feature) -> dict` (`dk.stage-status.v1`); `_HEADING`, `_ENTRY_GATE`, `_EXIT_GATE` regexes | add `_CLOSED_BY` regex, `Stage.evidence`, `Stage.closure`, `Stage.verified`; `to_dict` unchanged; new `to_dict_v2` |
| Stage-status schema builder | extend | `src/dkify/feature_sync.py:170-230` | builds `dk.stage-status.v1` JSON schema in code (`STAGE_STATUS_SCHEMA = _stage.SCHEMA`) | add the v2 builder beside it; generator `scripts/generate_v2_contracts.py` writes the files |
| Envelope + negotiation | extend | `src/dkify/run_sync.py:213` `envelope(run, *, binding, mutation_id, version, feature)`; `_WIRE[version]`; `src/dkify/enrollment.py:165` `run_sync_schema(binding) -> str`; `src/dkify/operational_sync.py:62` `feature_accepted = binding.get('run_sync') == 'dk.run.sync.v2'` | version-keyed wire table; capability-gated `feature` | add `_WIRE[3]`; `run_sync_schema` returns `dk.run.sync.v3` only when `schemas` lists it; `enqueue` builds v3 only for that binding |
| Frozen-schema guard | reuse-as-is | `.dk/scripts/check-frozen-schemas.py` | sha256 pins for `dk.run.sync.v2.json` etc. | untouched; add the two new files to `PINNED` once DK-OS pins them (Phase 2 exit) |
| Evidence source | reuse-as-is | `gh` CLI (already the repo's GitHub path: `templates/commands/reference/dk-sweep/loop.md` uses `gh pr checks`, `gh pr merge`) | `gh pr view N --json mergeCommit,url`; `gh run list --commit SHA --json url,conclusion,workflowName` | call via `subprocess` with timeout; `[LOUD]` on absence |
| SHA-on-main test | reuse-as-is | `src/dkify/pipeline/gitops.py:728` | `is_ancestor(root, commit, rev="HEAD") -> bool` | call with the default branch ref |
| CLI home | extend | `src/dkify/feature_cli.py` (`feature_app`: `publish`, `sync`) | typer sub-app | add `evidence` and `verify` verbs |
| `/dk-stage close` body | extend | `templates/commands/dk-stage.md` (`close` mode, line ~49) | agent-executed prose | `close` calls `dkify feature evidence …` and refuses to write ✅ when it exits non-zero |
| Stage template | extend | `templates/scaffold/stage-status-template.md`, `templates/scaffold/example-stage-status.md` | shows `**PR**`/`**Evidence**` | add the `**Closed by**:` line format |
| Plane client's own stage parser | coordinate | `templates/scaffold-orchestrate/plane/local/artifacts.py:26` `STAGE_RE`, `plane/sync/hydrate.py:407` `_stage_status` | separate venv, cannot import dkify | §DKOSPLAT-60 (S1) owns it; it must read `closure` from `dkify … --json` output rather than a third emoji parser |

Genuine-gap proof (searched `src/`, `schemas/`, `templates/`, `tests/`, `.dk/scripts/`, `.github/workflows/`):
- `grep -rn "Closed by\|closing_sha\|ci_conclusion\|conclusion" src/dkify schemas` → 0 in stage code.
- `grep -rn "gh run\|gh pr view" src/dkify` → 0 (only command-body prose uses `gh`).
- `ls schemas | grep "stage-status.v2\|run.sync.v3"` → 0.
New magic values: NONE (conclusion vocabulary is GitHub's `success|failure|cancelled|…`, passed through).

Stage assignment: rows **"Envelope + negotiation"** and **"Frozen-schema guard"** are S7; every other row is
S2. The "Plane client's own stage parser" row is owned by §DKOSPLAT-60 (S1).
#### Cross-repo dependency — DK-OS consumer change (S7's external half, owned in `data-kinetic/dk-os`)
Verified against dk-os `a7e2304`:
1. Vendor `dk.run.sync.v3.json` + `dk.stage-status.v2.json` into `packages/contracts/dkify/schemas/`, re-pin `dkify-pin.json` (`node scripts/check-dkify-contracts.mjs --write`) to the dkify commit that ships them.
2. `apps/api/src/capabilities/capabilities.controller.ts` `SERVICE_SUPPORTED_SCHEMA_NAMES` gains `dk.run.sync.v3` and `dk.stage-status.v2` (the file refuses unpinned names at load).
3. `/v1/run-sync` accepts v2 **and** v3 (discriminated by `schema`); `features.service.ts` stores `stage_status` jsonb as sent (no DB migration: the column is jsonb).
4. DK-OS exit gate: a v3 envelope with a `contradicted` stage is stored and readable; a v3 envelope sent before step 2 is 400 (proves negotiation matters).
Until DK-OS advertises v3, dkify sends v2 byte-identically (acceptance 7) — no breakage window.
#### Environment matrix (`[ENVSEP]`)
| Environment | Reached? | State | Correct? |
|---|---|---|---|
| Local checkout / scaffolded projects | Phase 1 | `stage-status.md` authored by `/dk-stage` | yes — v1 output unchanged |
| GitHub Actions (this repo's `ci.yml`, scaffold `github-ci.yml`) | Phase 1 (`verify --strict` available; not wired as a required step here) | `GITHUB_*` env | yes |
| DK-OS staging / prod | Phase 2 only, after DK-OS advertises v3 | today advertises `dk.run.sync.v2` (+ `runSyncFeature`) | yes — negotiated per binding at `mesh enroll` |
**Asymmetries**: a binding enrolled before DK-OS ships v3 keeps `run_sync: dk.run.sync.v2` until re-enrolled → document `dkify mesh enroll` as the upgrade step (existing #400 behaviour, same remedy). **Cross-env reachability**: bindings are per `api_base|org|profile`; unchanged.
#### Runtime & health contract
N/A — CLI + contract change; no backend process in dkify; no telemetry added.
#### Item-specific constraints
- `[FROZN]` never edit `dk.run.sync.v2.json` / `dk.run.v2.json`; new shapes are new files (the repo rule in
  `check-frozen-schemas.py`: "A change that needs a new shape ships a NEW schema version file").
- Additive on the wire: v3 = v2 + optional fields; sent only where advertised; v2 senders/receivers unaffected.
- `[NODUP]` one stage parser in dkify; the dkify version stays in `User-Agent` only.
- `[LOUD]` no evidence is ever guessed; missing `gh` → exit 2 with the remedy.
- `[GATENEG]` planted-violation fixtures in `tests/`.
#### Out of scope
- Making `verify --strict` a required CI step in scaffolded projects (opt-in via a tag later).
- Backfilling evidence for historical stages.
- DK-OS UI for evidence.
#### Assumptions
- A1: the default branch is resolved as `origin/HEAD`, falling back to `main`.
- A2: "CI conclusion" is the aggregate of required checks on the closing SHA as `gh` reports it; when several workflows ran, record the one named by `--workflow` or the aggregate `statusCheckRollup` state.
- A3: `dk.stage-status.v2` keeps every v1 field and meaning, so DK-OS can render both with one code path.
- A4: offline closure stays possible and honest: `dkify feature evidence F --stage N --sha S --ci-url U --ci-conclusion C` records operator-supplied evidence (marked `source: manual` in the line), and `/dk-stage close --no-evidence` writes ✅ that `verify` reports as `claimed`. Nothing is blocked; nothing is mislabelled verified.
#### Verification
- `pytest tests/test_stage_evidence.py tests/test_schemas.py tests/test_feature_sync.py -q`; `check-frozen-schemas.py`.
- On this repo: `dkify feature evidence 015-app-harness --stage 1 --pr <n>` in a scratch clone after 015 S1 merges; quote the line written; `dkify feature verify --strict` before/after.
- Phase 2 (after DK-OS): contract fixture interaction with a v3 envelope against the loopback stub; live check deferred to DK-OS's own exit gate.

### Part A — Make "plan before code" a real gate for code paths: tie `src/`/`tests/` edits to the plan for THIS work
**Stage S3 · wave 2 (after S2: shared `feature_cli.py`) · backlog block B10 · extends**: spec 010
(`.dk/specs/010-runtime-split`) T130–T132 — add a **T133–T136** block under the same "plan gate" heading; no new
spec. Call it DKOSPLAT-77 (part A) in the repo.

#### What & why
`.claude/hooks/plan-before-edit.sh` (rendered from `PLAN_BEFORE_EDIT_HOOK` in
`src/dkify/agents/claude.py`) was fixed in 010 T130 to judge an edit under `.dk/specs/<f>/` by
**that** feature's `plan.md`. For every other path — `src/`, `tests/`, `templates/`, … — it
still asks "does any plan exist anywhere?" (T131 kept that deliberately), and its own header says
so: *"The hook is now a real gate for spec artifacts and remains advisory for code."* In any repo
with one old plan, every code edit passes forever — the exact D209 defect T130 fixed for spec
paths. The generated context block tells every agent "an edit without a plan file is blocked",
which is false for code. Code edits must be tied to the plan that governs **this** work.
#### User stories
- **US-1 (P1)**: As a maintainer, an agent editing `src/**` on a feature branch whose feature
  has no `plan.md` is blocked, with the feature and the wanted plan path named.
- **US-2 (P1)**: As an implementer on ad-hoc work (no feature), a code edit passes only if a plan
  for this branch exists — an `.dk/plans/*.md` or `.dk/bugs/*/report.md` **added or modified on
  this branch** relative to its merge-base with the default branch — not any plan ever written.
- **US-3 (P2)**: As `dkify implement`, when I run a task agent I export `DK_FEATURE` and
  `DK_TASK_ID`, so the hook judges by the task's feature without guessing, and warns (not blocks)
  when the edited path is outside the task's declared outputs.
#### Acceptance scenarios
1. Given branch `feature/014-example`, `014-example` has no `plan.md`, when the hook sees an
   edit to `src/x.py`, then exit 1 and stderr names `014-example` and `.dk/specs/014-example/plan.md`.
2. Given the same branch and `.dk/specs/014-example/plan.md` exists, then exit 0.
3. Given branch `fix/foo` (no feature resolvable), `.dk/specs/001-other/plan.md` exists on the
   default branch, and nothing under `.dk/plans/` or `.dk/bugs/` differs from the merge-base,
   when `src/x.py` is edited, then exit 1 ("no plan for this branch") — **this is the D209
   regression the old rule passes; it is the planted violation.**
4. Given branch `fix/foo` and `.dk/plans/2026-09-30-foo.md` added on this branch (committed or
   in the working tree), then exit 0.
5. Given `DK_FEATURE=015-app-harness DK_TASK_ID=T009` in the environment and a plan for 015,
   when an edit targets a path not in T009's declared outputs, then exit 0 with a stderr warning
   naming T009 and its declared paths (the engine's G3 rule, `declared_outputs`, stays the judge).
6. Given feature resolution is a guess (`source: latest` — several spec dirs, non-feature branch),
   then the hook does NOT treat the newest directory as the active feature; it falls through to
   the branch-plan rule (3/4).
7. Given no `git` repository, or `dkify` not on PATH, then the hook degrades to the T130/T131
   behaviour (never blocks every edit because it cannot compute a merge-base), and says so once on stderr.
8. The spec-path behaviour of T130 (planning artifacts exempt; `tasks.md` gated) is unchanged —
   all existing `tests/test_plan_hook.py` cases pass unmodified except
   `test_outside_dk_specs_the_project_wide_check_still_applies`, which is rewritten to scenario 3/4.
9. The generated context block (`_discipline_lines` in `src/dkify/scaffold/context.py`) states
   the rule truthfully: code edits need the active feature's plan or a plan added on this branch.
#### Success criteria
- SC-1: planted violation (scenario 3) exits 0 on `origin/main` today (quote it) and 1 after.
- SC-2: `tests/test_plan_hook.py::test_every_scaffolded_hook_on_disk_matches_the_constant_it_renders_from` green — `.claude/hooks/plan-before-edit.sh` equals `PLAN_BEFORE_EDIT_HOOK`.
- SC-3: `dkify upgrade --check` on a 3.0.0rc3 scaffold fixture reports the hook as updated (it is a generated, manifest-tracked file), and a hand-edited copy is left alone per the existing upgrade rules.
- SC-4: hook wall time < 300 ms p95 on this repo (it runs on every Edit/Write) — measured with 20 runs, quoted.
#### Exit gate — DKOSPLAT-77a (written into the repo)
Add to `.dk/specs/010-runtime-split/tasks.md`, under the T130–T132 block:
`- [ ] T136 Exit gate (DKOSPLAT-77a): tests/test_plan_hook.py passes on main, including
test_a_code_edit_on_a_branch_without_its_own_plan_blocks (planted violation) and its control.`
- **Probe:** `pytest tests/test_plan_hook.py -q` green on main; plus a scratch `dkify init`
  project where the scenario-4 edit passes.
- **Planted violation:** the test fixture reproduces scenario 3 (old plan on main, none on the
  branch, code edit) and asserts exit 1 + the message; a paired control (scenario 4) asserts exit 0.
  Both run on `pull_request` (they are in `tests/`).
#### Reuse map (verified; `[NODUP]`)
| Need | Resolution | Existing artifact (path) | Verified contract | Action |
|---|---|---|---|---|
| The hook body | extend | `src/dkify/agents/claude.py` `PLAN_BEFORE_EDIT_HOOK`, listed in `CLAUDE_HOOK_SCRIPTS` (line ~351) | `(filename, constant name, body)` tuples; init and upgrade both render from this one list | edit the constant; regenerate `.claude/hooks/plan-before-edit.sh` in this repo from it |
| Feature resolution | reuse-as-is (rule) | `src/dkify/mcp/tools.py:43` `feature_context(project_root, feature=None) -> dict` (`source ∈ {requested, branch, only, latest, unknown, none}`); its bash twin `.dk/scripts/bash/common.sh` `check_feature_branch` / `get_feature_name` (`feature/<name>` → `<name>`) | the hook runs on every edit, so it resolves in bash with the SAME rules: `DK_FEATURE` (= `requested`) > `feature/<name>` branch whose dir exists (= `branch`) > exactly one spec dir (= `only`); it NEVER uses `get_feature_dir`'s `ls -td … \| head -1` fallback (= `latest`, a guess) | a parity test runs both on the same fixtures and asserts identical answers for requested/branch/only/latest→none |
| Task declared paths | extend | `src/dkify/feature_cli.py` (`feature_app`: `publish`, `sync`) | typer sub-app | new `dkify feature context --json [--task T]` returning `feature_context(...)` plus the task's `declared_paths`; called by the hook ONLY when `DK_TASK_ID` is set (headless runs), so interactive edits pay no Python start-up |
| Task-agent env | extend | `src/dkify/runtime/invoke.py:211` | `child_environment(overrides=None) -> dict[str, str]` (env for agent CLIs) | callers in `pipeline/implement.py` pass `DK_FEATURE`/`DK_TASK_ID` (already computed for gates at `implement.py:1524`: `gate_env = {**gate_env, "DK_TASK_ID": task_id, "DK_FEATURE": feature, …}`) |
| Declared outputs of a task | reuse-as-is | `src/dkify/graph/build.py:101` `declared_paths(text) -> list[str]`; `templates/scaffold-distributor/src/dkd/declared_outputs.py` `satisfied(declared, touched)`, via `dkify.pipeline.retry_policy.declared_outputs()` | the one declared-output rule (#435) | the hook's warning in scenario 5 asks `dkify feature context --json --task T009` for the declared paths; no second parser in bash |
| Branch-plan test | genuine-gap | — | — | inside the hook: `base=$(git merge-base HEAD origin/HEAD 2>/dev/null \|\| git merge-base HEAD main)`; `git diff --name-only "$base" -- .dk/plans .dk/bugs` + untracked files there (`git ls-files -o --exclude-standard`) |
| Tests | extend | `tests/test_plan_hook.py` (`run(project, edited)` helper, `project` fixture) | invokes the hook as Claude does (payload on stdin, cwd = root) | add a git-initialised fixture for scenarios 1–7 |
| Truthful context line | extend | `src/dkify/scaffold/context.py:193` `_discipline_lines(owners) -> list[str]` | the claude line claims "an edit without a plan file is blocked" | reword per scenario 9; `tests/test_context.py::test_block_states_plan_before_edit_for_agents_that_cannot_enforce_it` updated |

Genuine-gap proof (searched `src/`, `templates/`, `.claude/hooks/`, `.dk/scripts/bash/`, `tests/`):
- `grep -rn "merge-base" .claude/hooks src/dkify/agents` → 0.
- `grep -rn "DK_FEATURE" src/dkify --include='*.py'` → only `pipeline/implement.py:1524` (gate env), so the agent process does not receive it today (`runtime/invoke.py` has no DK_ key).
- `grep -n "command(" src/dkify/feature_cli.py` → `publish`, `sync` only; no context verb. The MCP tool exists but a bash hook cannot call MCP.
New magic values: NONE (default-branch fallback order `origin/HEAD` then `main` is the same the repo's git helpers use; no new config key).
#### Environment matrix (`[ENVSEP]`)
| Environment | Reached? | Difference | Correct there? |
|---|---|---|---|
| dkify repo (dogfood) | yes — `.claude/hooks/plan-before-edit.sh` regenerated | branches are `feat/NNN-…`, not `feature/NNN-…` → `feature_context` returns `latest`, so the branch-plan rule (3/4) governs | yes — and it is stricter than today, deliberately |
| Scaffolded projects with `claude` configured | yes — via `upgrade` (generated file) | some have no `origin` remote | yes — `main` fallback; no git → T131 behaviour + one stderr line (scenario 7) |
| Projects where Claude Code runs headless under `dkify implement` | yes — `DK_FEATURE`/`DK_TASK_ID` present | resolution is exact | yes |
| codex / goose / others | not reached | no PreToolUse surface | unchanged; the context block already says they cannot enforce it |

**Asymmetries**: claude enforces; other agents cannot (existing, stated in the context block) — deliberately not changed. **Cross-environment reachability**: none (local file hook).
#### Runtime & health contract
N/A — a local PreToolUse hook; no backend process, no telemetry. Performance budget SC-4 is the operational
constraint because the hook runs on every edit.
#### Item-specific constraints
- `[GATENEG]` planted violation + control in `tests/`, run on `pull_request`.
- `[NODUP]` one feature-resolution rule set (`feature_context`, mirrored in `common.sh` and pinned by a parity
  test), one declared-output parser (`declared_paths`, reached via `dkify feature context`).
- `[LOUD]` every block names the missing plan path and the command that creates it (`/dk-plan` or
  `.dk/plans/<date>-<topic>.md`).
- Planning artifacts stay exempt exactly as T130 made them (no deadlock of `/dk-specify`/`/dk-plan`).
- Never block because the hook cannot compute something (no git, no dkify): degrade to T131 and say so.
#### Out of scope
- Non-Claude agents' enforcement (no hook surface).
- `sed -i`/shell writes that bypass `Edit|Write` (documented limit; `tag-check.sh` is the per-change backstop).
- Changing `check-prerequisites.sh`'s `latest` fallback (the MCP tool already flags it as a guess).
#### Assumptions
- A1: a plan "for this branch" = any `.dk/plans/*.md` (not `README.md`) or `.dk/bugs/*/report.md` that differs from the merge-base or is untracked. A plan committed on the default branch earlier does not count for new branches — that is the point.
- A2: `.claude/plans/*`, `todo.md`, `*.plan.md` stay accepted but only under the same "changed on this branch" test, for consistency.
- A3: `feat/NNN-slug` branches are NOT mapped to spec `NNN-…` in this section (that would change `check-prerequisites.sh` semantics across all commands); logged as a follow-up decision for 010.
#### Verification
- Red-before-green: scenario 3 on `origin/main` hook (exit 0 — quote) vs branch hook (exit 1 — quote).
- `pytest tests/test_plan_hook.py tests/test_context.py -q` output quoted.
- Run the new hook against this branch's own edits (L025) and against a `dkify init` scratch project; quote both.
- Timing: `for i in $(seq 20); do /usr/bin/time -p bash .claude/hooks/plan-before-edit.sh < payload.json; done`.

---

## DKOSPLAT-75 — Run sync speaks DK-OS v3 without losing or mis-stating a run: close #483 and #484, prove it live against staging
**Stage S4 · wave 1 · backlog block B9 · extends**: plan `.dk/plans/2026-09-28-480-dkos-run-sync.md` (#480) —
add a "Follow-ups (DKOSPLAT-75)" section; no new spec or plan. #481 is merged (`a035f2d`, shipped in
v3.0.0rc3). **External**: the live recording needs a human-held staging enrollment; prod evidence is
DKOSPLAT-76 (gated on DK-OS #36 flip / #37 soak). S7 follows this stage in `run_sync.py`/`operational_sync.py`.

### What & why
Since #481, `dkify runs sync` posts `dk.run.sync.v2` to DK-OS `POST /v1/run-sync` with
`X-DKOS-Org`, `Idempotency-Key = mutation_id` and RFC 8785 bytes, and treats a replay as
synced and a 409 as held. Two correctness holes remain, both found in the #481 review:
**#483** — a run whose feature snapshot goes X → Y → X after both X and Y were accepted leaves
DK-OS on Y forever (the third save matches X's accepted row, so nothing is queued);
**#484** — if `.dk`'s SQLite store is locked longer than `busy_timeout` (5 s) when an ended run
is saved, `enqueue` raises, `LedgerStore.save` prints "Operational export is pending" and the
run's sync entry is lost for good. DK-OS is the v3 control plane; a mirror that is silently
stale or silently missing a run is worse than none. "Done" needs a recorded live exchange
against DK-OS staging (accepted / replayed / 409), not just the loopback stub.
### User stories
- **US-1 (P1)**: As an operator, after tasks are ticked then unticked, DK-OS shows the feature
  state my checkout actually has (#483).
- **US-2 (P1)**: As an operator, a run saved while the store was busy still reaches DK-OS the
  next time `dkify runs sync` runs, exactly once (#484).
- **US-3 (P1)**: As the validator, I can replay a recorded live staging exchange showing
  accepted, replayed and 409 outcomes with the client that shipped.
### Acceptance scenarios
1. (#483) Given a run whose feature section was accepted as X, then as Y, when the checkout's
   state returns to X and the run is saved again, then a new row is queued whose
   `mutation_id` differs from X's first key, and after `dkify runs sync` DK-OS's Feature
   `content_hash` equals X's.
2. (#483) Given an identical re-save (no intervening accepted Y), then no second row is queued.
3. (#483) Stored keys are never recomputed: rows already queued or accepted keep their
   `mutation_id` byte-for-byte (the #480 upgrade path and the contract fixture stay valid).
4. (#484) Given another connection holds `BEGIN IMMEDIATE` on the store for longer than 5 s
   while an ended run is saved, when the lock is released and `dkify runs sync` runs, then the
   run is queued and sent exactly once, and stderr said so at save time with the remedy
   `dkify runs sync`.
5. (#484) The recovery pass is idempotent: running `dkify runs sync` twice queues nothing new
   (same bytes → same key → dedupe in `_already_queued`).
6. Live: against `https://api.staging.datakinetic.com` with an enrolled checkout holding
   `dkos:runs:write`, a recorded session shows (a) first send → 200 `replayed: false`,
   (b) identical re-send → 200 `replayed: true`, (c) same `mutation_id` with another body →
   409 `idempotency_key_reused`, and the report's `held` names it.
### Success criteria
- SC-1: `tests/test_operational_sync.py` gains the #483 and #484 cases; both fail on `main`
  (quote the red run) and pass after.
- SC-2: `tests/test_dkos_run_sync_contract.py` still passes against the unchanged
  `fixtures/contracts/dkos-run-sync/v1.json` for every interaction that does not involve a
  recurrence (keys of existing rows unchanged); a new interaction "recurrence X→Y→X" is added
  by regeneration with `DKIFY_REGENERATE_CONTRACT_FIXTURES=1` and reviewed.
- SC-3: a live staging recording exists at
  `fixtures/contracts/dkos-run-sync/live-staging-<YYYY-MM-DD>.json`, same redaction rules as
  `v1.json` (bearer → `<REDACTED>`, keys → `<mutation:N>`), plus a README row stating date,
  DK-OS image SHA observed, and dkify version.
- SC-4: `check-frozen-schemas.py` passes (no schema change: `dk.run.sync.v2` stays byte-identical).
### Exit gate — DKOSPLAT-75 (written into the repo)
Append to the #480 plan a `## Exit gate (DKOSPLAT-75)` section with exactly:
- **Probe (must pass on main):** `pytest tests/test_operational_sync.py -k "recurrence or locked"
  tests/test_dkos_run_sync_contract.py -q` → green; and the live recording file exists and its
  test (`tests/test_dkos_run_sync_live_fixture.py`, offline: validates the recording's shape,
  that interaction (c) is a 409 `idempotency_key_reused`, and that (b) carries `replayed: true`)
  passes.
- **Planted violation (must be rejected):** the test suite includes a deliberately broken
  variant (monkeypatched `envelope` that derives the recurrence key without the counter) and
  asserts the X→Y→X test **fails** under it; and a variant of the recovery pass that skips runs
  with a `superseded` row asserts #484's test fails under it. Both negative controls run in PR CI.
### Reuse map (verified; `[NODUP]`)
| Need | Resolution | Existing artifact (path) | Verified contract | Action |
|---|---|---|---|---|
| Key derivation | extend | `src/dkify/run_sync.py:213` | `envelope(run, *, binding="", mutation_id=None, version=1, feature=None) -> dict`; key = `uuid5(NAMESPACE_URL, binding + keyed)`, `keyed = content_hash([run, feature])` | add an optional `recurrence: int = 0` folded into `keyed` only when `> 0` (so every existing key is unchanged — acceptance 3) |
| Dedupe / supersede logic | extend | `src/dkify/operational_sync.py:100` | `_already_queued(connection, destination, payload) -> bool`; revives `superseded`, marks stale `pending` rows `superseded` | when the matching key's row is `accepted` AND a later accepted row (higher `rowid`; the table has no timestamp) for the same run+destination has a different `mutation_id`, return a signal to re-envelope with `recurrence = n` (count of accepted rows for that run+destination); identical re-save with no later accepted row stays deduped |
| Enqueue | extend | `src/dkify/operational_sync.py:56` | `enqueue(root, run, *, detach=True) -> bool`; reads `run.ended_at`, `run.dry_run`, `run.feature` | accept `Run \| Mapping` (as `run_sync.project_sync_run(run: Run \| Mapping, …)` already does) so the recovery pass can enqueue from the ledger |
| Save path that swallows the error | extend | `src/dkify/ledger/store.py:80-91` | `save(run, *, export=True)`; `except Exception: sys.stderr.write("fleet: Operational export is pending; local run retained\n")` | keep the local run (correct), change the message to name the remedy `dkify runs sync` (it now works) — `[LOUD]` |
| Recovery pass | extend | `src/dkify/operational_sync.py:257` | `sync(root) -> dict` (counts accepted/pending/stranded/conflicted/rejected/unconfirmed) | before draining, enqueue (with `detach=False`) every ended, non-dry-run ledger run from `LedgerStore(root).index()` (`src/dkify/ledger/store.py:207`, `index() -> list[dict]`) that has no `operational_run_sync` row for the bound destination; report `recovered: N` |
| Store lock timeout | reuse-as-is | `src/dkify/store/db.py:55` | `PRAGMA busy_timeout = 5000` | unchanged — the recovery pass, not a longer timeout, is the fix (a longer timeout only moves the cliff) |
| CLI | reuse-as-is | `src/dkify/runs_cli.py:120` | `sync(quiet, discard, retry)`; exits 1 while anything is pending/held | print `recovered` in the JSON report; no new flag |
| Loopback DK-OS | extend | `tests/dkos_run_sync_stub.py` | implements T028 replay + 409 + scope/UA checks | add Feature upsert-on-`content_hash`-change so X→Y→X convergence is asserted on the stub's state |
| Contract fixture | extend | `fixtures/contracts/dkos-run-sync/v1.json` + `README.md`, `tests/test_dkos_run_sync_contract.py` | regenerated only via `DKIFY_REGENERATE_CONTRACT_FIXTURES=1` | add the recurrence interaction; README documents it |
| Live recording | genuine-gap | — | — | `scripts/record-dkos-run-sync-live.py` (opt-in, needs `DK_API_BASE`, an enrolled checkout) that drives the real `operational_sync.sync` and writes the redacted recording; offline shape test next to the contract test |

Genuine-gap proof (searched `src/`, `tests/`, `scripts/`, `fixtures/`, `.github/workflows/` content):
- `grep -rln "staging.datakinetic\|live-staging\|DKIFY_RECORD_LIVE" src tests scripts fixtures .github` → 0.
- `grep -rn "recurrence" src/dkify/run_sync.py src/dkify/operational_sync.py` → 0.
- `grep -rn "index()" src/dkify/operational_sync.py` → 0 (no pass over the ledger exists; #484 is "absent", not "present but inert").
New magic values: NONE. The staging base URL is supplied via the existing `DK_API_BASE` override (documented in the carbon/dkify context), never committed in code.
### Environment matrix (`[ENVSEP]`)
| Environment | Reached? | Topology / state there | Design correct there? |
|---|---|---|---|
| Local checkout (SQLite `.dk` store) | yes — enqueue/recovery | single writer + detached `runs sync` child; 5 s busy timeout | yes |
| DK-OS staging `api.staging.datakinetic.com` | yes — live recording only | **Observed 2026-09-28, unauthenticated:** `POST /v1/run-sync` → 401 `{"error":"unauthorized"}` (route live); `GET /v1/capabilities` → **404**; `GET /v1/session` → 401 | yes for run-sync; the 404 on `/v1/capabilities` must be re-checked authenticated before recording — if still 404 the staging image predates DK-OS #23 (capabilities, `013a253`), `mesh enroll` cannot capture `runSyncFeature`, and the `feature` section will never be sent there (then the recording covers bare-run envelopes and says so) |
| DK-OS prod `api.datakinetic.com` | yes — any enrolled user | same code path | yes; no prod recording in this section (Nick's DKOSPLAT #36 flip / #37 soak gate prod evidence; that is DKOSPLAT-76's job) |

**Asymmetries**
| Thing | staging | prod | Decision |
|---|---|---|---|
| `/v1/capabilities` route | 404 unauthenticated (observed) | not probed | re-check with auth; record the observed DK-OS image SHA in the fixture README |
| Evidence recorded | this section | not here | tracked as DKOSPLAT-76 (depends on #36/#37) |
**Cross-environment reachability**: a checkout is bound to exactly one `api_base|org|profile`; rows for another binding are `stranded`, never sent (existing `_enrolled_with`). The recording script refuses unless `DK_API_BASE` contains `staging`.
**Checks assert their environment**: the live fixture carries `api_base` host and date; the offline test asserts it is the staging host.
### Runtime & health contract
N/A for a cluster workload — dkify is a local CLI; the "background process" is the detached
`dkify runs sync` child (`_spawn_sync`), which already exits 1 while anything is pending or held.
Failure semantics are the point of this section: #484 turns a silent loss into a recoverable
pending row (`[LOUD]`: stderr at save + `recovered` in the report). No telemetry is added
(`[OBSTK]` not engaged); DK-OS's own observability of `/v1/run-sync` is DK-OS's.
Cluster reality: kit access ladder failed (`kq.sh`/`tunnel.sh` abort sourcing the kit `.env`);
staging rows above come from direct HTTPS probes and are **unverified** beyond the status codes quoted.
### Item-specific constraints
- `[FROZN]` `dk.run.sync.v2` and every pinned schema stay byte-identical.
- `[NODUP]` one key derivation (`envelope`), one dedupe (`_already_queued`); no second queue.
- Stored keys are never recomputed; featureless keys are unchanged.
- `[NOSECRET]`/`[NOLOG]` the recording redacts the bearer; the script never prints it.
- `[GATENEG]` negative controls in `tests/`, run on `pull_request`.
- Tick the #480 plan's follow-ups; `Closes #483`, `Closes #484` in the PR body.
### Out of scope
- DK-OS changes (none required: DK-OS already upserts Feature only when `content_hash` differs — issue #483 text).
- Prod evidence (DKOSPLAT-76), telemetry export on `/orgs/:org/runs/sync` (still Carbon, per the #480 plan).
### Assumptions
- A1: `recurrence = count of accepted rows for (run_id, destination)` is monotone and local; two checkouts of one run are not a supported case (a run has one checkout).
- A2: The live recording needs a human-held enrollment on the staging org with `dkos:runs:write`; the brief ships the script and the offline test, and the recording is committed by whoever holds that credential. Until then the exit gate's live half is an honest unchecked box.
### Verification
- Red-before-green for both issues on `origin/main`, quoted.
- Hold a write lock in a second process for 6 s during `ledger.save`, then `dkify runs sync` → quote the report (`recovered: 1`, `accepted: 1`), run again → `recovered: 0`.
- Live: `DK_API_BASE=https://api.staging.datakinetic.com python scripts/record-dkos-run-sync-live.py` → commit the redacted recording; quote the three outcomes in the PR.

---

## DKOSPLAT-61 — Enforce the attribution rule at every commit dkify writes, at every commit an agent writes, and in CI
**Stage S5 · due 2026-10-09 · wave 2 (after S1: shared `ci.yml`, `upgrade_steps.py`) · extends**: spec 011
(`.dk/specs/011-identity-and-attribution`) **Phase 4 (T230–T233)** — no new spec. Phases 1–3 are merged (#220,
#221, #436). **011 T244 moved to §DKOSPLAT-64 (S6)** — consolidation decision C3: both source briefs claimed it;
the Plane item text lists T244 under DKOSPLAT-64. **External**: DKOSPLAT-50 (Nick, "dkify S2 fail-closed",
due 2026-10-03) makes the scaffold CI backstop real; dk-os #62 and dk-alchemy #63 are the sibling enforcement
items (alchemy brief 01 is held until this stage merges).

### What & why
`.dk/memory/attribution.md` says banned phrases (`Co-Authored-By: Claude …`, `🤖 Generated with …`,
`Written by <agent>`) must never reach a commit or PR body. Since Phase 1, dkify parses that list
(`attribution.banned_phrases()`), but **nothing calls it** — the rule is read and then ignored.
Agents that commit on their own (a Claude Code session running `git commit`) are not covered by
anything at all, and CI cannot tell a violating branch from a clean one. The v3 exit rule is
"Done = SHA on main + validator probe passes + a planted violation fails", so the enforcement
must be mechanical at three layers: construction (dkify's own commits), the local git hook
(agent commits), and a CI-runnable check (PR commits + PR body). Issue #438's detector false
positives ship in the same arc because they decide whether a project is in `attribution: dkify`
mode at all.
### User stories (prioritized, independently testable)
- **US-1 (P1)**: As a maintainer, no commit dkify itself creates (implement, auto, swarm, mesh,
  worker, project bootstrap, adopt/tick commits) can carry a banned trailer, and each carries the
  configured trailer exactly once.
- **US-2 (P1)**: As a maintainer of a scaffolded project, an agent's own `git commit` that
  carries a banned trailer is rewritten (banned trailer stripped, warning printed naming the
  phrase and `.dk/memory/attribution.md`) by a `commit-msg` hook dkify installed.
- **US-3 (P1)**: As a reviewer, CI fails a PR whose commits or body contain a banned trailer,
  with the offending commit SHA, line and rule file named.
- **US-4 (P2)**: As an owner of a repo with its own authorship policy, `dkify init` does not
  misread a sentence that *requires* co-author trailers, or bans something else, as a ban (#438).
### Acceptance scenarios
1. Given `attribution: dkify` and a task whose description ends with `Co-Authored-By: Claude
   Opus 5 <noreply@anthropic.com>`, when `dkify implement` commits it, then `git log -1
   --format=%B` has no `co-authored-by: claude` line (any case) and exactly one
   `Co-Authored-By: Dkify <dkify@datakinetic.com>` line; stderr names the phrase and the rule file.
2. Given a commit message whose BODY prose quotes `Co-Authored-By: Claude …` (explaining the rule)
   and whose trailer block is clean, when it passes through the stripper, then the message is
   byte-identical (plan V6: strip only the trailer block as `git interpret-trailers --parse`
   defines it; whole-message scan only warns).
3. Given a squash of six branch commits each ending with the trailer, when the message is
   finalized, then the trailer appears once (T233, plan V5).
4. Given a scaffolded project after `dkify init` (or `dkify upgrade`) with no existing hook
   manager, when an agent runs `git commit -m "x" -m "Co-authored-by: Claude <c@a>"`, then the
   commit lands without that line and with the configured trailer; `.git/hooks/commit-msg`
   exists and invokes dkify.
5. Given a repo using husky / lefthook / `core.hooksPath`, when init/upgrade runs, then dkify
   does NOT overwrite the manager's hook; it prints the one line to add and `dkify doctor`
   reports the hook as not installed (warn), naming that line.
6. Given `attribution: none`, then the hook is a no-op, construction adds no trailer, and the
   CI check passes any trailer — the repository's own policy governs (#434).
7. Given a branch with one commit carrying `Co-authored-by: GPT-4 <x>` in its trailer block,
   when `dkify attribution check --range origin/main..HEAD` runs, then exit 1 and the output
   names the commit SHA, the line, and `.dk/memory/attribution.md`; `--pr-body-file body.md`
   applies the same check to a PR body.
8. Given `attribution.md` present but malformed, when `dkify doctor` runs, then a finding
   (new code, next free after DK056 at implementation time) reports the parse error — the
   generated context block already promises "`dkify doctor` reports this" and today it does not.
9. (#438.1) Given `AGENTS.md` containing "Keep Co-authored-by trailers; never edit
   CHANGELOG.md" or "do not strip co-author trailers", when `detect_conflict` runs, then it
   returns None.
10. (#438.2) Given an edited §6 in `principles.md`, when `dkify upgrade` runs twice, then the
    warning prints once (recorded in the manifest) and names the real remedy: replace §6 with
    the pointer line.
11. (#438.3) Given `.github/workflows/x.yml` whose step runs `./scripts/check-trailers.sh` and
    that script does `grep -qi co-authored-by "$1" && exit 1`, when `detect_conflict` runs,
    then it reports the script line (one level of `run:` script following).
### Success criteria
- SC-1: `grep -rn "banned_phrases\|finalize_message" src/dkify --include='*.py'` shows callers in
  every construction site listed in the Reuse map (today: 0 callers of `banned_phrases`).
- SC-2: the planted-violation test (below) fails on `main` today and passes after; the
  positive control passes both before and after.
- SC-3: editable and wheel-mode suites green; `check-frozen-schemas.py` passes; `dkify tag check
  --severity error` green on this tree with the new ATTRB tag active.
- SC-4: 011 `tasks.md` T230–T233 ticked with the PR number (T244 is ticked by §DKOSPLAT-64, S6 — decision C3); 011 plan Phase 4 gate text
  unchanged (it already states the right gate).
### Exit gate — DKOSPLAT-61 (written into the repo, checkable by the validator)
Add to `.dk/specs/011-identity-and-attribution/tasks.md` under Phase 4 a line
`Exit gate (DKOSPLAT-61): tests/test_attribution_enforce.py passes on main, incl. the planted
violation` and implement:
- **Probe (must pass on main):** `pytest tests/test_attribution_enforce.py -q` AND, in a scratch
  project scaffolded by `dkify init`, `git commit` with a clean message succeeds and `dkify
  attribution check --range HEAD~1..HEAD` exits 0.
- **Planted violation (must be rejected):** the test commits
  `Co-authored-by: Claude Opus 5 <noreply@anthropic.com>` (GitHub's lower-case form, verified
  string from commit `1a46420`) through (a) `gitops.commit`, (b) the installed `commit-msg` hook,
  and runs (c) `dkify attribution check` on a fixture commit that bypassed the hook
  (`--no-verify`). (a)/(b) must strip it; (c) must exit 1. A fourth case plants
  `🤖 Generated with [Claude Code]` in a PR-body fixture → `--pr-body-file` exits 1.
- The negative tests run in PR CI (they are pytest tests in `tests/`, which `ci.yml` runs on
  `pull_request`), never only post-merge (L014).
### Reuse map (verified against the code — nk.reuse output; `[NODUP]`)
The implementer MUST build on these; creating a parallel artifact for any row is a defect.
| Need | Resolution | Existing artifact (path) | Verified contract | Action |
|---|---|---|---|---|
| Banned-phrase matchers | reuse-as-is | `src/dkify/attribution.py` | `def banned_phrases(project_root=".") -> tuple[re.Pattern[str], ...]` (case-insensitive, placeholder-aware `_compile`) | call it; do not write a second regex list |
| Configured trailer / identity / mode | reuse-as-is | `src/dkify/attribution.py` | `trailer(root)`, `identity(root)`, `load(root) -> Attribution(identity, trailer, banned, source, error, mode)` | read through these only |
| One finalizer for messages | extend | `src/dkify/attribution.py` | new `finalize_message(message: str, root) -> tuple[str, list[str]]` next to `banned_phrases` | strip banned lines **from the trailer block only** (parse with `git interpret-trailers --parse` semantics, plan V6), de-dup the configured trailer to exactly one (V5), return warnings; whole-message scan → warnings only |
| Central commit | extend | `src/dkify/pipeline/gitops.py:350` | `commit(root, message, *, author, paths=None, committer=None) -> str\|None` | call `finalize_message` before `_git(... "commit" ... "-m", message)`; call-sites inherit it: `implement_cli.py:582`, `pipeline/swarm.py:141`, `pipeline/auto.py:668`, `pipeline/implement.py:1421,1626,1715,1863` |
| Saved attempts | extend | `src/dkify/pipeline/gitops.py:382` | `save_attempt(root, base, ref, message, *, identity, paths) -> str\|None` | finalize before `commit-tree -m message`; call-site `implement.py:1180` |
| Lane merges | extend | `src/dkify/pipeline/gitops.py:646` | `merge(root, branch, message, *, keep_ours=(), identity=None) -> tuple[bool, list[str]]` | finalize the merge message; call-sites `swarm.py:405`, `implement.py:1983` |
| Message builder | reuse-as-is | `src/dkify/pipeline/implement.py:315` | `task_commit_message(root, task_id, description, run_id, *, suffix="") -> str` | unchanged — finalization happens at the commit layer, so descriptions carrying a banned line are covered |
| Raw `git commit` sites outside gitops | extend | `src/dkify/execution/worker.py:170-180`, `src/dkify/project_cli.py:96-99`, `src/dkify/mesh/backends/git.py:160` | each builds `message` then runs `git commit --author=… -m message` | pass `message` through `finalize_message` (3 call-sites) |
| Repo-policy detector (#438) | extend | `src/dkify/attribution_policy.py` | `detect_conflict(project_root) -> str\|None`; `_bans(unit, lead_in)`, `_checks(root)`, `_rejects_trailer(line)` | #438.1 bind prohibition to the co-author term / treat "don't remove/strip/drop" as a requirement in `_bans`; #438.3 follow `run:` script paths one level in `_checks` |
| §6 edited warning (#438.2) | extend | `src/dkify/scaffold/upgrade_steps.py:1634`, `src/dkify/attribution.py` `migrate_principles(...) -> (changed, warning)` | warning text built in `migrate_principles` | record "warned" in the manifest entry for `principles.md`; print once; remedy text = replace §6 with the pointer line |
| Doctor registry | extend | `src/dkify/doctor_checks/__init__.py` (`Check(codes, run)`, `DoctorCtx`), `src/dkify/doctor_checks/agents.py` | `def x(ctx: DoctorCtx) -> list[Finding]`; `Finding(level, code, title, detail, remedy)` | add `attribution(ctx)` check: malformed rule file (from `load().error`); parses-but-wrong (L036: the `**Author identity**` line carries more than one backticked value — `_IDENTITY_RE` silently takes the first, as dk-alchemy #2467 showed); hook not installed / shadowed by husky/lefthook/`core.hooksPath` |
| CI entry point | extend | `.dk/tags.yaml` (tag catalog, `enforce: kind: command`), `templates/scaffold/tags.yaml`, `.github/workflows/ci.yml:110` (`dkify tag check --severity error`), `templates/scaffold/github-ci.yml:60` | tag check already runs pre-merge in both | add tag `ATTRB` (`kind: command`, `run: dkify attribution check --range "${DK_BASE_REF:-origin/main}..HEAD"`), active in this repo, available in the scaffold catalog. Both workflows check out shallow (no `fetch-depth` in either file): the step that runs tags must fetch the base (`git fetch --depth=200 origin "$GITHUB_BASE_REF"` on `pull_request`), and `attribution check` must exit 2 with a named error — never 0 — when the base ref is missing (a gate that passes because it saw nothing is L014's vacuous gate) |
| Check verb | genuine-gap | — | — | new `dkify attribution check [--range R] [--pr-body-file F] [--commit-msg FILE --fix]` in a new `src/dkify/attribution_cli.py`, registered in `cli.py` beside `tag_app`; the hook calls `--commit-msg "$1" --fix` |
| commit-msg hook body | genuine-gap | — | — | new constant beside the other rendered hooks (pattern: `agents/claude.py` `PLAN_BEFORE_EDIT_HOOK` rendered + manifest-tracked) written to `.dk/hooks/commit-msg`; installer writes a 3-line shim at `$(git rev-parse --git-path hooks)/commit-msg` (correct in linked worktrees, where `.git` is a file) only when no hook manager is present; the shim exits 0 when `dkify` is not on PATH, with one stderr line (never blocks a commit because dkify is absent — CI is the backstop) |
| dkd's own stripper | out of scope (see below) | `templates/scaffold-distributor/src/dkd/git/commit.py:17-38` | `_strip_banned_trailers(text)` hardcoded list, whole-message | not reused (stdlib-only, cannot import dkify); recorded as a follow-up |

Genuine-gap proof (searched: `src/`, `templates/`, `tests/`, `.claude/`, `.github/workflows/` content):
- `grep -rn "commit-msg\|commit_msg" src templates tests .claude` → only `gitops.py:44` (comment), dkd `commit.py:125` (comment), and `test_init_existing_repo.py` fixtures that *detect* other repos' hooks. 0 installers.
- `grep -rn "hooksPath\|\.git/hooks\|githooks" src --include='*.py'` → 0.
- `grep -rn "banned_phrases" src --include='*.py'` → definition only (attribution.py). 0 callers.
- `grep -rn "attribution" src/dkify/doctor.py src/dkify/doctor_checks/` → one DK028 remedy string; 0 attribution checks (so acceptance 8 is a real gap, not present-but-inert).
- `grep -rn '"pr", "create"\|gh pr create' src templates/commands` → 0: dkify constructs **no PR body in Python**; PR bodies are agent-written. T231 is therefore implemented as the CI check (`--pr-body-file`) plus the command-body instruction already rendered from `attribution.md`, not as a Python construction site. Stated, not hidden.
New magic values introduced: NONE — the ban list, trailer and identity come only from `attribution.load()`; the hook path `.dk/hooks/commit-msg` follows the existing `.claude/hooks/` rendered-and-manifested pattern.
### Environment matrix (`[ENVSEP]`)
No Kubernetes overlays are touched. The "environments" this change reaches are:
| Environment | Reached? | What differs there | Design correct there? |
|---|---|---|---|
| dkify's own repo + its CI (`ci.yml` on `pull_request`) | yes — `.dk/tags.yaml` ATTRB active | dkify dogfoods `attribution: dkify` | yes |
| Scaffolded projects, `attribution: dkify` | yes — via `dkify init` / `dkify upgrade` | may use husky/lefthook/`core.hooksPath` | yes; never overwrite a hook manager (acceptance 5) |
| Scaffolded projects, `attribution: none` | yes — same render path | repo's own policy governs | yes; all three layers are no-ops (acceptance 6) |
| Remote runners (E2B `dkos-*` templates running `python -m dkify.execution`) | yes — `execution/worker.py` commit | no `.git/hooks` installed by init; worker commits via code path | yes — covered by construction-time finalization, not by the hook |
| GitHub squash-merge on `main` | NOT controllable | GitHub synthesizes `Co-authored-by:` from the branch commit *author* after dkify exits (011 plan V2) | scoped: the CI check covers branch commits + PR body; the author half is already Phase 2 (`--author` = configured identity) |

**Asymmetries**
| Thing | dkify-run commits | agent-run commits | Decision |
|---|---|---|---|
| Stripping | at construction (code) | at `commit-msg` hook | both required; CI check is the backstop for `--no-verify` |
| dkd lane commits (distributor) | own hardcoded stripper, whole-message | n/a | deliberately not changed: distributor is off by default and being retired (plan `2026-09-27-task9-retire-distributor.md`); file a follow-up issue linking this section |

**CI backstop in scaffolded projects is only as real as their tag step (L033).** `templates/scaffold/github-ci.yml:54-57` exits 0 with "dkify unavailable; tag checks not installed" when dkify is absent — a skip that renders green, and the generated dk-os CI shows it firing on every run. Making that step fail closed is **DKOSPLAT-50 (Nick, "dkify S2 fail-closed", due 2026-10-03)** — a dependency, not duplicated here. Until it lands, the ATTRB tag is a real gate in this repo (`ci.yml:110` installs dkify and runs `dkify tag check` directly) and a best-effort one in scaffolded projects; the PR says so.

**Where `main`'s bytes come from (L034).** `gh api repos/data-kinetic/dkify` → `squash_merge_commit_message: COMMIT_MESSAGES`: a squash concatenates every branch commit message and GitHub appends `Co-authored-by:` lines from branch authors. So the PR branch commits and the PR body are the enforcement points (this section), and switching the repo to `PR_BODY` would make `main` carry exactly the checked PR body. That setting is repository governance (Nick) — recommended in the PR body, not changed by the implementation.

**Cross-environment reachability**: none — local git and CI only; no network.
**Checks assert their environment**: the ATTRB tag's command reads `DK_BASE_REF` (CI sets it to the PR base) and defaults to `origin/main`; its message says which range it judged.
### Runtime & health contract
N/A — CLI + git hook + CI check; no backend process, no telemetry emitted. The only output is stderr warnings
and exit codes. `[NOLOG]` still applies to `attribution_cli.py` (names/emails are public by design; no secrets).
### Item-specific constraints
- `[NODUP]` one `finalize_message`, one ban list (`banned_phrases`).
- `[ATTRB]` repo rule: `.dk/memory/attribution.md` is the source; `attribution: none` disables every layer.
- `[GATENEG]` the planted violation ships in `tests/` and runs on `pull_request`.
- `[LOUD]` stripping always warns on stderr with the phrase + rule file; a malformed rule file is a doctor
  finding, never silent.
- Plan V6: strip only the trailer block; body prose that quotes the rule is untouched.
- Never overwrite an existing hook manager's `commit-msg`; never write the user's global git config (D306/FR-206).
- Spec discipline: tick 011 T230–T233 in `tasks.md`; add the DKOSPLAT-61 exit-gate line; no new spec directory.
### Out of scope
- dkd's `_strip_banned_trailers` (distributor, retiring) — follow-up issue.
- 011 Phase 5 T240–T243 (credential doctor checks) — not part of DKOSPLAT-61.
- Rewriting history of commits already on `main`.
- Server-side rulesets / GitHub branch protection (Nick's governance).
### Assumptions
- A1: `git interpret-trailers --parse` is available wherever dkify commits (git ≥ 2.x, already required).
- A2: (executed in S6 — §DKOSPLAT-64 acceptance 8; kept here because it governs what S5 may assume about `attribution.md`) T244 is applied **as rewritten by 011 plan V3**: record in `attribution.md` (template
  `templates/scaffold/attribution.md` and this repo's copy, which are byte-identical today) that
  the author field does not survive a squash merge but GitHub synthesizes a `Co-authored-by:`
  from it — so `--author` is the only lever over that line. Not T244's original wording.
- A3: next free doctor code is taken at implementation time (DK057 today; PR #488 is open and may claim codes).
- A4: the ATTRB tag is `active: true` in this repo and `active: false` in the scaffold catalog
  until a project opts in, so existing projects' CI does not change behaviour on upgrade.
### Verification
- `pytest tests/test_attribution.py tests/test_attribution_enforce.py tests/test_init_existing_repo.py -q` — quote output in the PR.
- Red-before-green: run the planted-violation test on `origin/main` first and quote the failure.
- Scratch project: `dkify init /tmp/p --ai claude` → planted agent commit → `git log -1 --format=%B` quoted.
- `dkify attribution check --range origin/main..HEAD` on this branch itself (L025: run the new gate against your own branch).
- `dkify doctor` on a scratch project with a malformed `attribution.md` → the new finding quoted.

---

## DKOSPLAT-64 — Context files and memory say only what is true: fix #462, #461, #430, 011 T244, and check the claims
**Stage S6 · wave 3 (after S3 and S5) · backlog block B5 · extends**: #462 and #461 extend the
`dkify implement recover` / `record_blockers` work from #427; #430 extends the #426/#299 CLAUDE.md pointer
work; T244 is **spec 011 Phase 5 T244** (as rewritten by 011 plan V3); the claim check is a new doctor rule in
the existing registry. **Anything spec 015 Stage 6 owns stays with 015** — T023 (`## App commands` in
`render_generated_block`) and the 015 context/doc tasks; do not touch that section.
**Consolidation decision C4**: the source brief allowed "up to four small PRs (one per issue)"; here it is one
stage, one PR, so DKOSPLAT-64 moves once. If review finds the PR too large, `/dk-stage defer` splits it and every
part keeps the `[DKOSPLAT-64]` title (part k of n; the item moves on the last merge).

### What & why
The files agents read first — `AGENTS.md`/`CLAUDE.md`'s generated block and `.dk/specs/*/memory/`
— are where a false statement does the most damage, because an agent acts on it without checking.
Four known defects make them lie or lose data:
- **#462** `dkify implement recover --adopt-file T:path` does a whole-file `shutil.copy2`
  (`src/dkify/implement_cli.py:740`), so adopting a retained `memory/blockers.md` or
  `context.md` erases every entry merged since the task's base.
- **#461** an agent that writes `## B076 — …` into `blockers.md` itself bypasses id allocation
  (`record_blockers` only allocates for notes in the result payload), so two blockers share one id
  (observed: DK-OS-v3 T094, `0171025`).
- **#430** the "replacing a hand-edited dkify block" warning compares the whole-file hash
  (`src/dkify/scaffold/upgrade_steps.py:1041-1043`), so it fires whenever user notes sit outside an
  unedited block; and a symlinked `CLAUDE.md` whose target holds the full pre-3.0 block is never flagged.
- **011 T244** `attribution.md`'s rationale omits the squash-merge fact (plan V1–V3).
And one systemic gap: the generated block makes claims that nothing checks. Verified example:
`_attribution_lines` (`src/dkify/scaffold/context.py:346-417`) tells every agent "`dkify doctor`
reports this" for a malformed `attribution.md` — doctor has **no** attribution check
(`grep -rn attribution src/dkify/doctor.py src/dkify/doctor_checks/` → one remedy string).
### User stories
- **US-1 (P1)**: As an operator, adopting a retained memory file merges it; nothing recorded since is lost (#462).
- **US-2 (P1)**: As an operator, every blocker id in a `blockers.md` on the default branch is unique and task-scoped, whoever wrote it (#461).
- **US-3 (P2)**: As a maintainer, `dkify upgrade` warns about a hand-edited block only when the block was edited, and flags a stale block behind a symlink (#430).
- **US-4 (P2)**: As an agent, every factual claim the generated block makes about enforcement is backed by a check that exists; `dkify doctor` reports a claim that is not.
### Acceptance scenarios
1. (#462) Given task T rejected with work retained whose worktree appended `## T-B001` to
   `memory/blockers.md`, and later `main` appended `## T090-B001`, when
   `dkify implement recover --adopt-file T:.dk/specs/F/memory/blockers.md`, then the file holds
   both entries (3-way `git merge-file`, base = the task's base version, ours = HEAD, theirs = retained).
2. (#462) Given overlapping edits to the same lines, then recover refuses with the conflict hunks
   printed and the file unchanged (exit 1); `--adopt-file` on non-memory paths keeps today's copy semantics.
3. (#461) Given a task diff that adds `## B076 — x` to `blockers.md` while `B076` is already
   defined, when the engine commits the task, then the agent's section is re-numbered to
   `<task>-B<next>` (same allocator as `record_blockers`) and the rewrite is reported on stderr.
4. (#461) Given an unscoped new `## B077 — y` (no collision), then it is re-scoped to `<task>-B<next>` too.
5. (#461) The command body `templates/commands/dk-implement.md` step 6 says: report blockers in
   the result payload; the engine writes the file — agents must not allocate ids.
6. (#430) Given `CLAUDE.md` = user notes + an unedited dkify block, when `dkify upgrade` runs,
   then no "hand-edited" warning; given the block itself edited, then the warning prints.
7. (#430) Given `CLAUDE.md` is a symlink to a file carrying the full pre-3.0 block, then
   `dkify doctor` reports DK028 (stale content behind a symlink) and `upgrade` still never writes through it.
8. (T244) `templates/scaffold/attribution.md` and this repo's `.dk/memory/attribution.md`
   (byte-identical today) gain the corrected rationale: the author field does not survive
   `gh pr merge --squash`; GitHub synthesizes a `Co-authored-by:` from it, so `--author` is the
   only lever over that line. `attribution._parse` still parses both (identity, trailer, ban list unchanged) — proven by running the consumer, not by reading the prose (L036): the PR quotes `python3 -c "from dkify import attribution as a; print(a.load('.'))"` before and after, and a test asserts the template's `load()` equals `(DEFAULT_IDENTITY, DEFAULT_TRAILER, DEFAULT_BANNED)`.
9. (claim check) `dkify doctor` gains a rule that verifies each enforcement claim the rendered
   block makes, against the artifact that makes it true: (a) "claude enforces plan-before-edit
   with a PreToolUse hook" ⇒ `.claude/settings.json` wires `bash .claude/hooks/plan-before-edit.sh`
   AND the file exists; (b) "`dkify doctor` reports this" (attribution) ⇒ a doctor check for it is
   registered (§DKOSPLAT-61 (S5) adds it; until then this rule reports the claim as unbacked); (c) every
   active tag listed in the block ⇒ `.dk/tags.yaml` has it active with a runnable `enforce`;
   (d) the configured-agents sentence ⇒ `.dk/config.yaml` `ai:`. A false claim is a `warn`.
10. Rendered-block drift itself stays `dkify upgrade --check`'s job (verified today: it reports
    context files among "unchanged: 138" and exits non-zero on drift) — not duplicated.
### Success criteria
- SC-1: each issue's red test fails on `origin/main` (quoted) and passes after; `Closes #462`,
  `Closes #461`, `Closes #430` in the PR bodies; 011 T244 ticked.
- SC-2: `dkify doctor` on this repo reports zero unbacked claims after §DKOSPLAT-61 (S5) lands; before
  it, exactly one (the attribution claim) — quoted.
- SC-3: editable + wheel suites green; `dkify upgrade --check` output unchanged except the
  intended `attribution.md` update.
### Exit gate — DKOSPLAT-64 (written into the repo)
Add to `.dk/specs/011-identity-and-attribution/tasks.md` after T244:
`Exit gate (DKOSPLAT-64): tests/test_memory_hygiene.py and tests/test_context_claims.py pass on main,
including their planted violations.` (011 is the spec that owns "what agents are told";
#461/#462/#430 tests live in their existing files and are referenced from this line.)
- **Probe:** `pytest tests/test_memory_hygiene.py tests/test_context_claims.py tests/test_plan_hook.py -q` green; `dkify doctor` on a fresh `dkify init` project reports no unbacked claim.
- **Planted violations (must be rejected):** (i) a fixture whose `blockers.md` diff defines a
  duplicate `## B076` → after the task commit, `grep -c "^## .*B076"` on the committed file is 1
  and the second is `T…-B…`; (ii) a fixture project whose `.claude/settings.json` has the
  PreToolUse hook removed while `CLAUDE.md` still claims enforcement → the doctor claim rule
  reports it; (iii) the #462 fixture with the old copy semantics (monkeypatched) → the merge
  test fails. All in `tests/`, run on `pull_request`.
### Reuse map (verified; `[NODUP]`)
| Need | Resolution | Existing artifact (path) | Verified contract | Action |
|---|---|---|---|---|
| Adopt a retained file | extend | `src/dkify/implement_cli.py:727-742` (loop over `adopt_file`, `shutil.copy2(source, destination)`) | `TASK_ID:path`; source under `record["worktree"]` | for `.dk/specs/*/memory/*.md`: `git merge-file` 3-way; else unchanged |
| Task base version | reuse-as-is | `src/dkify/implement_cli.py:590` `_saved_attempt(root, record) -> dict` (`recovery.ref`/`commit`, built by `gitops.save_attempt` on top of `base`) | the saved attempt's parent is the task's base | base blob = `git show <recovery.commit>^:<path>`; fallback `git merge-base HEAD <worktree HEAD>` |
| Blocker id allocation | reuse-as-is | `src/dkify/pipeline/implement.py:334` `record_blockers(project_root, feature, blockers, task_id=None, ids=None) -> int`; `_DEFINED_BLOCKER_RE` (line 275) | allocates/rescopes ids for payload notes | at task commit, parse the diff of `memory/blockers.md` with `_DEFINED_BLOCKER_RE`; rewrite newly defined unscoped/duplicate ids via the same allocator (one allocator) |
| Agent instruction | extend | `templates/commands/dk-implement.md:49-58` | tells agents to write blockers.md directly with an id | change to "report in the result payload" |
| CLAUDE.md hand-edit warning | extend | `src/dkify/scaffold/upgrade_steps.py:1038-1049`; `src/dkify/scaffold/context.py:1027` `_generated_block(text) -> str\|None` | compares `entry.sha256` (whole file) to `mf.sha256_file(...)` | compare the block between markers against the recorded block hash (record it in the manifest entry when the block is written) |
| Symlink stale block | extend | `src/dkify/scaffold/context.py:1052` `claude_md_status(project_root, agents) -> str\|None` (returns None for a link); `src/dkify/doctor_checks/agents.py:249` `claude_pointer(ctx)` (DK028) | links are "the project's choice" | doctor-only: resolve the link target and report DK028 when it carries the full block; never write |
| Attribution rationale | extend | `templates/scaffold/attribution.md`, `.dk/memory/attribution.md`; parser `src/dkify/attribution.py` `_parse(text) -> (identity, trailer, banned)` | regexes read only identity/trailer/ban sections | edit `## Rationale` only; `tests/test_attribution.py` still green |
| Claim check | genuine-gap (new rule in existing registry) | `src/dkify/doctor_checks/__init__.py` `Check(codes, run)`; `src/dkify/doctor_checks/agents.py` `context_files(ctx)` | `def x(ctx: DoctorCtx) -> list[Finding]` | new `context_claims(ctx)` in `agents.py`, registered after `context_files`; claims read from the render functions themselves (`_discipline_lines`, `_attribution_lines`, `active_tags`), not by regex over the file |
| Block drift | reuse-as-is | `dkify upgrade --check` | reports and exits non-zero on drift | not re-implemented |

Genuine-gap proof (searched `src/dkify/doctor.py`, `src/dkify/doctor_checks/`, `src/dkify/check.py`, `tests/`):
- `grep -rn "settings.json" src/dkify/doctor_checks` → 0 (no check that the claimed hook is wired).
- `grep -rn "attribution" src/dkify/doctor.py src/dkify/doctor_checks/` → 1 remedy string, 0 checks.
- `grep -rn "merge-file" src/dkify` → 0.
New magic values: NONE. Doctor code: DK028 reused for the symlink case; the claim rule takes the
next free code at implementation time (§DKOSPLAT-61 (S5) takes one too — allocate in merge order).
### Environment matrix (`[ENVSEP]`)
| Environment | Reached? | Difference | Correct? |
|---|---|---|---|
| dkify repo (dogfood) | yes | `attribution.md` is also its own rule | yes |
| Scaffolded projects via `upgrade` | yes — `attribution.md` is generated (manifest source `templates/scaffold/attribution.md`) | `attribution: none` projects render `NONE_RULE_FILE` instead | yes — T244 text lives only in the dkify-mode template; `none` unchanged |
| Projects with a symlinked CLAUDE.md | yes — doctor only | never written through | yes |
| Remote runners | not reached | — | — |
**Asymmetries**: none new. **Cross-env reachability**: none.
### Runtime & health contract
N/A — CLI/doctor/file-merge changes; no backend process, no telemetry.
### Item-specific constraints
- `[NODUP]` one blocker allocator; one block hash; drift detection stays in `upgrade --check`.
- `[LOUD]` refusals print the conflict hunks / the rewritten ids.
- `[GATENEG]` planted violations in `tests/`.
- Never write through a symlink; never touch bytes outside the `dk:generated` markers.
- L036: the `attribution.md` edit is proven by running its consumer (acceptance 8), not by reading the prose.
### Out of scope
- `--adopt-patch` (issue #462's optional idea) and adopting deletions (#380).
- Re-rendering memory seeded files (`principles.md`, `constitution`) — project-owned.
- #438 (§DKOSPLAT-61 (S5)).
### Assumptions
- A1: "append-style memory files" = every `*.md` under `.dk/specs/*/memory/`.
- A2: if §DKOSPLAT-61 (S5) has not merged, claim (b) is reported as unbacked — correct behaviour, not a failure of this section; SC-2 states both states.
### Verification
- Reproduce #462 with a real retained worktree in a scratch project; quote file before/after.
- `pytest tests/test_memory_hygiene.py tests/test_context_claims.py tests/test_attribution.py tests/test_context.py -q`.
- `dkify doctor -v` on this repo before/after; `dkify upgrade --check` output quoted.

---

## Feature-wide out of scope
- Every dk-os, dk-alchemy, dk-roadmap and dk-proof change (named per section as cross-repo dependencies).
- Repository governance owned by Nick: squash-merge message setting, branch protection/rulesets, org grants.
- The validator that sets Done (dk-proof, DKOSPLAT-57).

## Feature-wide assumptions (consolidation)
- C-A1: one `/dk-auto` run produces `030-dkv3-fortnight`; its `spec.md` references the owning specs/plans
  above instead of restating them, and the section requirements here are the acceptance criteria.
- C-A2: within a section, unprefixed ids (US-1, SC-2, A3, "acceptance 5", "scenario 3/4") refer to that
  section; across sections they are cited as `§DKOSPLAT-n/US-1` (part A/B named for DKOSPLAT-77, e.g. `§77b/SC-2`).
- C-A3: stage dependencies are file-level (from the map in "Staging") plus the two functional ones
  (S1 consumes S2's JSON with a stated fallback; S6's claim (b) consumes S5's doctor check with a stated
  fallback), so no stage waits on another for correctness — only for merge order.

## Open items that need a human (carried from the six briefs)
- Live staging recording (§DKOSPLAT-75) needs a human-held enrollment with `dkos:runs:write`;
  `/v1/capabilities` returned 404 unauthenticated on staging — re-check with auth.
- §DKOSPLAT-77 part B's DK-OS half needs the DK-OS consumer change.
- §DKOSPLAT-61's scaffolded-project CI backstop depends on DKOSPLAT-50 (Nick).
- Rotate the Plane API key that was partially echoed into a session transcript while the kit `.env` line 36
  was diagnosed (the line itself is fixed).
