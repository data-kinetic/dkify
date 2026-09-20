# 009 first — sequencing, and what 009 must decide for everything behind it

**Date:** 2026-09-20 · **Repo:** dkify · **Baseline:** `origin/main` at `d870f92`
**Status:** proposed. Nothing here is executed by this document.
**Companions:** `2026-09-20-telemetry-storage-authority.md` (item 5),
`2026-09-20-agent-session-lifecycle.md` (item 6).

## Verification record

Handed to me as a proposal set with the instruction to re-verify rather than trust.
Every claim below was checked against `origin/main` today. All held:

| claim | verified |
|---|---|
| PR #197 open, MERGEABLE | yes |
| `src/dkify/output.py` absent from main | yes — `fix/json-force-color` is new, not superseded |
| `fleet-watch.sh` on main is a 36-line shim; branch is 282 | yes, exactly |
| detectors ported into `src/dkify/fleet.py` (709 lines) | yes; the shim's header cites the D9 `-maxdepth 2` bug by name |
| `fleet.py` carries the `git cherry` bug forward | yes — line 559 |
| 009 declares *Depends on: nothing* / *Blocks: 010* | yes |
| `probes.py`: 34 lines SQLite on main vs 269 lines JSONL on branch | yes |
| 013 `vocabulary.md` normative; defines **Session** as pack resume identity | yes, line 18 |
| 013 `run_id` = `2026-09-14T07-10-00Z-ci-run-ab12cd` | yes, `contracts/runs-api.md:59` |
| `Registry.load` refuses on version mismatch | yes — **and worse than reported, see below** |

**One correction, in dkify's favour for once and against it in another.** `namespace.py:40`
documents the rule as *"A reader that finds a **higher** number refuses"*. The code at
`namespace.py:313` is `if version != VERSION` — an exact inequality, which refuses a **lower**
version too. So an older registry file fails closed against a newer dkify, which the comment
does not claim and which no migration path covers. The implementation is stricter than its own
stated intent, and both directions are wrong in different ways: refusing a newer file is
correct-but-terminal, refusing an older one is simply a missing upgrade path.

**Working caution, confirmed independently.** `tasks.md` checkboxes across 009/010/011/013 all
read zero regardless of completion, and I hit the same `git cherry` false-positive in carbon
earlier today: both repos squash-merge, so `git cherry` reports every merged multi-commit
branch as unmerged. **Neither signal may be used to decide whether work is pending.** Verify
against `src/` and the merge-base.

---

## The disease, in four live instances

One shape, four places, all present on main right now:

1. **`.dk/memory/attribution.md`** declares itself canonical and is parsed by nothing; the
   identity it describes is hardcoded across 8 modules.
2. **Agent session naming** is policed by a join that is already broken and currently masked —
   the rows in `~/.dk/sessions.jsonl` were hand-typed by an agent, not written by the hook, and
   DK053's join in `doctor.py` matches only because of that truncation.
3. **The fleet** has three hand-maintained registries that disagree: `fleet.py`'s repo table,
   `~/.dk/namespace.yaml`, and D9's `$HOME/Code` walk.
4. **Telemetry probes** exist twice with different storage authorities (item 5).

009's own summary states the disease about a fifth pair: *"Nothing declares what a value is, so
nothing can check one… task state lives in committed markdown and run state lives in
git-ignored SQLite… The two disagree as a matter of course."*

That is why 009 goes first. It is not merely unblocked — it is the thing that makes the rest
**decidable rather than arguable**. Items 5 and 6 each contain a storage-authority question, and
if they are implemented first, whoever rebases decides it by accident.

---

## What 009 already has — do not rewrite it

009 ships a complete kit: `spec.md` (FR-001…FR-012+), `plan.md` (133 lines, seven phases with
estimates, risks, out-of-scope), `data-model.md`, `research.md`, `quickstart.md`, and 47 tasks
in `tasks.md` across Phase 0–6. **This document does not restate any of it.** Execute 009 from
its own plan. What follows is only what its kit does not cover.

## The gap: 009 is scoped to `.dk/`, the disease is machine-global

009 addresses *"`.dk/` holds sixteen configuration files"* — project-local config and project
state. But **three of the four instances above are machine-global**: `~/.dk/namespace.yaml`,
`~/.dk/sessions.jsonl`, `~/.dk/credentials.json`. These are loaded ad hoc, untyped, versioned
by the exact-inequality gate above, and shared across every project on the machine — which
makes them strictly worse than the `.dk/` files, because a bad value is not contained to one
repo.

**Proposal — extend 009's registry to machine-global files as a declared tier**, rather than
letting a second scheme grow beside it. Concretely, added to Phase 1 alongside FR-001/FR-004:

- The schema registry gains a `scope` on every entry: `project` (`.dk/…`) or `machine` (`~/.dk/…`).
- FR-004's declared precedence extends to say which scope wins where they overlap, and
  `config explain` names the scope as well as the file.
- **A version gate that degrades in one direction.** A file declaring a *lower* version is
  migrated forward by a declared migration, not refused. A *higher* version still refuses — that
  half is correct, because a newer writer may have used a field this reader would silently drop.
  Fixing `namespace.py:313` is the first instance; the registry owns the rule thereafter.

This is the single highest-leverage addition to 009, and it is why items 5 and 6 wait.

## The two decisions 009 must make on behalf of items 5 and 6

Both are storage-authority questions. Neither belongs to the feature that trips over it.

**D-A — SQLite or JSONL for machine-global append-only records.** `sessions.jsonl` is JSONL;
`store/db` is SQLite; the telemetry probes exist as one of each (item 5). 009 should rule once,
with the reason recorded. The relevant asymmetry: JSONL survives a partial write and can be
appended by a shell hook with no dependency, which is exactly what a SessionStart hook needs;
SQLite gives transactions and joins, which is what a reconciliation query needs. A defensible
outcome is **both, with a declared direction** — hooks append JSONL, a reprojection owns the
SQLite side, and the registry names which is authoritative for each record type. What must not
happen is two authorities and no declaration, which is today.

**D-B — what a typed record's identity looks like.** 013 already mints system-owned,
time-ordered identity for runs (`2026-09-14T07-10-00Z-ci-run-ab12cd`), carrying pack and
command. Agent-session identity in item 6 should be **the same shape, not a new one**. 009
declares the shape; 013 and item 6 consume it.

---

## Order of work

| # | item | shape | gate before the next |
|---|---|---|---|
| 1 | Merge PR #197 | no plan needed | merged |
| 2 | Merge `fix/json-force-color` | execution note below | merged, suite green |
| 3 | Delete `feat/004-fleet-watcher`, file the `cherry` bug | execution note below | branch gone, bug filed |
| 4 | **Implement 009** from its own kit + the additions above | its plan.md | Phase 5 merged |
| 5 | Telemetry storage-authority reconciliation | companion plan | D-A applied |
| 6 | Agent-session lifecycle | companion plan | — |

Item 4 status: Phase 0 merged (#199), Phase 1 merged (#202). Phase 2 is next.

### How 009's phases are merged — decided, not open

**One phase per PR, branched from `main`, merged before the next one opens.**
No stacking. This is a decision about 009 specifically, and the reason is worth
having because it is what makes it the right call here rather than a blanket
rule someone has to argue with later:

- **Stacking buys parallel review, and 009 has none to buy.** The phases are
  gate-dependent by construction — Phase 3's doctor check is generated from the
  registry Phase 2 migrates loaders onto, Phase 4 deletes what Phase 3's check
  proves dead, Phase 5's write-through needs Phase 2's loaders. A stacked child
  cannot be reviewed on its merits before its parent lands, so the thing
  stacking is for is not available.
- **What it costs instead is a failure mode that reports success.** A squash
  merge resolves the PR's head and squashes *that*; anything merged into the
  base **branch** after that resolution is outside the squash. Two merges
  seconds apart race, and the loser vanishes with both PRs showing "merged".
  That is not hypothetical — see risk 3.

Serialising costs a review round-trip per phase. That is the price, it is
small, and it is paid knowingly.

**The backstop applies whatever anyone decides later.** After any squash merge
of this feature, confirm the content by file rather than by the merged flag:

```sh
git fetch origin main
git cat-file -e origin/main:<a file the PR added> && echo present || echo LOST
```

`main` being green does not stand in for this. Phase 0's reproductions are
`xfail(strict=True)`, so a `main` carrying Phase 0 without Phase 1 is green and
wrong at the same time — which is exactly how #200 went unnoticed.

### Execution note — item 2, `fix/json-force-color`

One commit, `+310/-30`, 10 behind main, adds `src/dkify/output.py` (verified absent from main)
and touches 13 CLI modules. It does **not** touch `namespace.py`, `sessions.py` or `doctor.py`,
so it cannot collide with the lifecycle work. Rebase, run the suite, merge.

Its docstring names the failure: a coding-agent harness that exports `FORCE_COLOR` turns
`dkify --json` into a `JSONDecodeError` that *"reads like empty output rather than coloured
output"*. **State the limit honestly when merging:** the OQ4 hook design mostly reads
`claude agents --json` — Anthropic's CLI, which this cannot fix. So this removes the cheapest
class of silent failure; it is **not** a hard blocker for item 6, and should not be described as
one.

### Execution note — item 3, `feat/004-fleet-watcher`

**Delete it. It is dead, not deferred.** Main replaced its 282-line `fleet-watch.sh` with a
36-line shim forwarding to `dkify fleet watch`, and ported the detectors into `src/dkify/fleet.py`
as pure functions over a `FleetState`, with tests. Merging the branch would **revert that
refactor** and reintroduce the D9 bug the shim's own header cites by name.

**File its one surviving value separately.** `src/dkify/fleet.py:559` reads:

```python
if cherry.ok and not any(line.startswith("+") for line in cherry.stdout.splitlines()):
    merged.append(candidate)
```

`git cherry` prints `+` for a commit whose patch-id is not upstream — which is **every commit on
a squash-merged branch**. So `merged` never includes them, and the stale-branch detector
under-reports exactly the branches most worth deleting. I hit this independently in carbon
today; it is not a hypothesis. The fix is to compare against the merge-base, or match the
subject in `git log origin/main`, rather than trusting patch-ids in a squash-merge repo.

---

## Gates and verification

Every phase verifies against the real environment, not CI alone — but know what the real
environment does to you first. The baseline and the pre-warm requirement now live in
[009's plan.md](../specs/009-config-state-authority/plan.md#baseline), so there is one copy
to keep true. In short: on `main` at `a523ae9`, Linux, **bytecode pre-warmed**,
`.dk/.venv/bin/python -m pytest -q` → **2693 passed / 28 skipped / 3 xfailed**, plus two
environmental failures (an HTTPS clone, a missing `[runtime]` extra).

> **Correction.** This document originally recorded the baseline as *2599 passed / 52
> skipped*. That measurement was taken on macOS, where `requires_delegated_execution` skips
> the subreaper tests. On Linux the suite truncates its own `.pyc` via `RLIMIT_FSIZE`
> children (**#201**) and a cold run shows **9** failures, 7 of them phantoms — so the
> recorded figure was not reachable on Linux or on CI, and anyone verifying against it would
> have read seven unrelated failures as their own. Pre-warm with `compileall`, and treat CI
> as the authority when a local run disagrees.

- **Phase 0** is three reproduction *tasks* (T001-T003) yielding four tests — T001 is the
  fixture overlay, T002 is one test, T003 is three. They must **fail** before anything else is
  written; a Phase 0 that passes on arrival means the defect was mis-specified, not absent.
  They fail as `xfail(strict=True)`, which keeps the suite gate green while making the suite
  go red the day one starts passing — so the marker cannot outlive the defect.
- **Phase 1–2** (registry, resolver, 31 loader migrations) — the migration is the risk, not the
  registry. Migrate loaders in tranches with the suite green between each, never in one commit.
  Phase 1 landed in **#202** (see the merge note below); the untyped tranches it left are
  pinned by `UNTYPED` in `tests/test_config_registry.py`, which is Phase 2's progress bar.
- **Phase 3** (`dkify config`, doctor check) — the doctor check is the regression net for
  everything after; land it before Phase 4 deletes anything.
- **Phase 4** (dead config) deletes. Do it *after* Phase 3 so the check proves what is dead.
- **Phase 5** (state authority) is the gate item 5 waits on, and where D-A lands.
- **Phase 6** (migration, docs) closes out.

## Risks beyond those in 009's own plan.md

1. **Scope creep from the machine-global extension.** It is proposed as a `scope` field and a
   migration rule — two additions to Phase 1. If it starts growing a second registry file or its
   own CLI, it has become a separate feature and should be split rather than absorbed.
2. **The 31-loader migration is where a silent behaviour change hides.** Each loader carries its
   own idea of what a missing key means; a registry that defaults differently changes behaviour
   without failing a test. Phase 2 needs a per-loader note of the old default and the new one.
3. **Stacked PRs lose work silently in a squash-merge repo.** Phase 1 was merged as #200 into
   Phase 0's branch, and Phase 0 was squash-merged into `main` one second later using the head
   it had recorded *before* #200 landed. Both PRs reported merged; only Phase 0's content
   reached `main`, and nothing caught it — `main` stayed green, because Phase 0's tests are
   `xfail` and legitimately still fail without Phase 1. Recovered as #202.
   **Decided:** one phase per PR, branched from `main`, merged before the next opens — see
   *How 009's phases are merged* above for the reasoning and the by-file check that catches
   this regardless of what anyone chooses later.
4. **D-A is a decision, not a discovery.** If Phase 5 reaches its end without D-A written down,
   item 5 will decide it by rebase. That is the failure this ordering exists to prevent.
