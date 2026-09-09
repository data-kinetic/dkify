# Open-issue triage and fix order — batch 2026-09-09

**Scope**: every open issue on `data-kinetic/dkify` as of 2026-09-09, reviewed against the
code at `ba01a84` (v2.0.1, branch `main`, clean tree).

**Batch**: issues **#55, #58, #57, #43, #44** are picked up here. Issues **#48, #42, #13,
#28** are triaged and explicitly deferred — see [Out of batch](#out-of-batch).

Every claim below marked **CONFIRMED** was reproduced against this checkout, not inferred
from the report. Reproductions are recorded inline so a reviewer can re-run them.

---

## Contents

- [Verification summary](#verification-summary)
- [Fix order](#fix-order)
- [1 — #55: rollback still destroys untracked data](#1--55-rollback-still-destroys-untracked-data-sev-1)
- [2 — #58: a resolved blocker discards a successful task](#2--58-a-resolved-blocker-discards-a-successful-task)
- [3 — #57: bootstrapping gates on a fresh non-pack project](#3--57-bootstrapping-gates-on-a-fresh-non-pack-project)
- [4 — #43: stale rendered command bodies](#4--43-stale-rendered-command-bodies)
- [5 — #44: `--dry-run` writes `outcome:done`](#5--44---dry-run-writes-outcomedone)
- [6 — D3: a reviewer on the interactive path](#6--d3-a-reviewer-on-the-interactive-path)
- [7 — #63: a gate that cannot run must not roll back work](#7--63-a-gate-that-cannot-run-must-not-roll-back-work)
- [8 — #64: the triage ordering is a graph with nowhere to live](#8--64-the-triage-ordering-is-a-graph-with-nowhere-to-live)
- [Out of batch](#out-of-batch)
- [Decisions taken](#decisions-taken)
- [Open questions](#open-questions)
- [Incidental findings](#incidental-findings)

---

## Verification summary

| # | Title | Reported severity | Verified severity | Root cause is as reported? |
|---|---|---|---|---|
| [#55](https://github.com/data-kinetic/dkify/issues/55) | rollback deletes untracked dirs | SEV-1 | **SEV-1 — still live** | **No — worse.** The shipped *fix* (`rollback_scoped`) has the same defect |
| [#58](https://github.com/data-kinetic/dkify/issues/58) | resolved blocker downgrades `done` | high | high | Yes, plus blocker payloads are lossy |
| [#57](https://github.com/data-kinetic/dkify/issues/57) | fresh-project gate bootstrap (5 parts) | medium ×5 | 1 high, 3 medium, 1 low | Yes for 4/5; part 3's root cause is different from the report |
| [#43](https://github.com/data-kinetic/dkify/issues/43) | stale `.claude/skills` bodies | medium | medium | Yes; exact reason `check` misses it now identified |
| [#44](https://github.com/data-kinetic/dkify/issues/44) | dry run writes `done` | low | low | Yes |

The single most important finding of this review is **not** in any issue as filed:

> **#55 was closed in spirit but not in fact.** `rollback_scoped` — the function written
> to fix the feature-002 SEV-1 — deletes *every* pre-existing untracked file in the repo,
> exactly as the blanket `git clean -fd` it replaced did. Its docstring says it removes
> "only the untracked files that THIS task actually created". That is false, and it cannot
> be true as written, because the set it iterates is computed *after* the rollback and
> cannot distinguish task-created from pre-existing. Three further defects fall out of the
> same root cause (see [§1](#1--55-rollback-still-destroys-untracked-data-sev-1)).

---

## Fix order

Ordered by *risk retired per unit of work*, then by dependency. Items in the same stage
are independent and can be parallelised.

| Stage | Issue | Change | Why here |
|---|---|---|---|
| **S1** | #55 | Snapshot the untracked set before the agent runs; scope rollback, `real_diff` and the deferred commit to it | Live data-loss path. Nothing else should ship before it, because every other fix increases the number of `dkify implement` runs people make |
| **S2** | #58 | Only downgrade `done` → `blocked` on an *active* blocker; stop stringifying structured blockers | Silently discards verified work on every run. Cheap, self-contained |
| **S3** | #57.5 | Catch `GitError` around the final commit | Same class as S1/S2: a run that did real work ends with no ledger record and a ticked `tasks.md`. One `try/except` |
| **S3** | #57.3 | Fail loudly in `gate-changed.sh` when git errors | A gate that reports green without running is worse than a red one. Independent of S1 |
| **S3** | **#63** (defect half) | Exit 127 must not roll back; preflight gate tools before the first dispatch | Same SC-001 family as S1/S2: work destroyed because a *checker* was missing. `EXIT_NOT_FOUND` already exists and `implement.py` never consults it |
| **S4** | #57.1, #57.2 | `setup-runtime.sh` works with zero packs and installs ruff/mypy; pytest gate tolerates exit 5 | Bootstrap ergonomics. Only reachable once the above stop eating the runs |
| **S4b** | **#63** (feature half) | Provision-on-demand + doctor finding keyed on `DK_VENV`, not on packs; first-run prompt vs regression-doctor; conductor surfaces it | Depends on #57.1 — `setup-runtime.sh` is the provisioning implementation and must work with zero packs first |
| **S5** | #43 | `dkify check` compares rendered content, not just existence; fails non-zero | Detection, not correction. Lower blast radius than S1–S4 |
| **S6** | #44 | `dry_run: true` on `dk.run.v1` | Honest ledger; smallest impact of the batch |
| **S7** | **#62** | **Build a reviewer into `dkify implement`** (decision D3, split from #57.4) | Now a feature, not a docs fix. Depends on S1 (it adds a rollback path) and S2 (it emits blockers). See [§6](#6--d3-a-reviewer-on-the-interactive-path) |

**Rationale for the ordering.** S1 and S2 are both *silent* failures that destroy work
already done. S3 is the same category at lower frequency. S4 is the difference between "a
new project can run gates" and "a new project cannot", but it is not destructive. S5 is a
detector for a class of drift that has already been observed in the field but which does
not itself lose anything. S6 is a correctness nit in an otherwise honest record.

**Suggested PR shape**: S1 alone; S2+S3 together (both in the implement/result path); S4
together (all template files); S5 alone; S6 alone; **S7 alone, and last** — it is a feature
with its own spec, not a defect fix, and it should not delay the five destructive-bug PRs
in front of it. Six PRs.

**Hard ordering constraints**: S1 before everything (it is the live data-loss path, and S2
routes *into* it). S1 and S2 before S7 (the reviewer adds a third rollback trigger and a
new blocker producer; both must be correct before a new caller arrives).

---

## 1 — #55: rollback still destroys untracked data (SEV-1)

**Issue**: [#55](https://github.com/data-kinetic/dkify/issues/55) — *SEV-1:
/dk.implement rollback's `git clean -fd` deletes untracked project-specific directories*

### What the issue reports

A `gate_failed` rollback deleted an 8.6 GB untracked evidence corpus (`_pooman-data/`),
and — per the follow-up comment — the entire untracked `.claude/` tree and `.mcp.json`.
The reporter attributes it to the blanket `git clean -fd` in `rollback_to`, with
`rollback_scoped` + `_PIPELINE_ARTIFACT_DIRS` as a partial mitigation whose hardcoded
keep-list cannot name a project-specific directory.

### What the code actually does — CONFIRMED

`dkify implement` **never calls `rollback_to`**. All three of its rollback sites call
`rollback_scoped` (`src/dkify/pipeline/implement.py:268`, `:329`, `:353`).
`rollback_to` is dead code in this path — `src/dkify/pipeline/gitops.py:118` is not the
line that caused the incident.

The line that caused it is `src/dkify/pipeline/gitops.py:143`:

```python
_git(root, "reset", "--hard", sha, check=False)
touched = changed_files(root, sha)  # includes untracked files created by the task
```

`changed_files` (`gitops.py:41`) runs `git add -N .` and then `git diff --name-only <sha>`.
After a `reset --hard`, *every* untracked file in the tree is intent-to-added and shows in
that diff — whether the task created it a minute ago or it has been sitting there for a
year. The loop at `gitops.py:156` then runs `git clean -fd -- <rel>` on each one.

**The keep-list is not the problem; the touched-set is.** Making `PIPELINE_PATHS`
configurable (the issue's suggestion 2) would let a project name `_pooman-data/`, but
would leave every *unnamed* untracked path exposed — which is the actual failure the
follow-up comment describes for `.claude/`.

### Reproduction — CONFIRMED

```
$ git init rbtest && commit a tracked file        # pre_sha
$ mkdir precious && echo "8GB of evidence" > precious/data.csv    # pre-existing, untracked
$ mkdir -p .claude/skills/dk.plan && echo skill > .../SKILL.md    # pre-existing, untracked
$ echo taskwork > newfile.py                                      # the task's own work
>>> gitops.rollback_scoped(root, pre_sha, keep=PIPELINE_PATHS)

touched set rollback_scoped iterates: ['.claude/skills/dk.plan/SKILL.md',
                                       'newfile.py',
                                       'precious/data.csv']
precious/data.csv survived?                False
.claude/skills/dk.plan/SKILL.md survived?  False
newfile.py (the actual task work) removed? True
```

### Three further defects from the same root cause

The mis-scoped touched-set is consumed in two other places, so the blast radius is wider
than data loss:

1. **A deferred task can commit unrelated untracked files.**
   `implement.py:282` computes `real = real_diff(root, pre_sha)` — the same set, minus
   pipeline paths — and `implement.py:287` passes it to `gitops.commit(..., paths=real)`,
   which `git add`s each path. On the reporter's project that is `git add _pooman-data/`:
   an 8.6 GB commit nobody asked for. This is the *opposite* failure from the same bug and
   is arguably worse than the deletion, because it is not recoverable by "restore from a
   sibling copy" — it rewrites history.

2. **The empty-`done` rejection (G3) is defeated by any pre-existing untracked file.**
   `implement.py:319-324` rejects a `done` whose changes are pipeline-only. With a stray
   untracked file present, `real` is non-empty regardless of what the agent did, so an
   agent that wrote nothing passes G3 and gets ticked and committed. The guard added in
   #56 does not hold on a real working tree.

3. **`run.files_touched` is wrong for every run.** `implement.py:378` records the same
   over-broad set into the ledger, so the audit trail attributes unrelated files to the
   task — and telemetry projects from that ledger.

### Recommended fix

**Snapshot the untracked set before the agent runs, and make it the boundary for all
three consumers.** `implement_task` already takes `pre_sha` before dispatch
(`implement.py:243`), which is the right place.

1. Add to `gitops.py`:
   ```python
   def untracked_files(root: Path) -> set[str]:
       """Untracked, un-ignored paths right now. The 'before' half of a scoped rollback."""
       out = _git(root, "ls-files", "--others", "--exclude-standard", check=False).stdout
       return {line.strip() for line in out.splitlines() if line.strip()}
   ```

2. Widen `rollback_scoped` with a `created_after: set[str] | None` parameter. An untracked
   path that is **not** in `touched - created_after` is never cleaned. Keep `keep=` as the
   belt-and-braces second guard.

3. In `implement_task`, capture `pre_untracked = gitops.untracked_files(root)` beside
   `pre_sha` at `:243`, and thread it into all three `rollback_scoped` calls, into
   `real_diff`, and into the `files_touched` assignment at `:378`.

4. **Fix the docstring at `gitops.py:132-136`.** It currently asserts a property the code
   does not have. A comment that lies is how this bug survived a SEV-1 post-mortem.

5. **Delete or quarantine `rollback_to`.** It is unreachable from `implement`, still
   carries the blanket `git clean -fd`, and its existence invites the next caller to use
   it. If it must stay for `dkd` parity, mark it `# DO NOT USE — see rollback_scoped`.

6. **Second guard — warn, then refuse with an override (decision D2).** Before cleaning,
   measure the set to be removed. Print what is about to go regardless (the warn half —
   silence is what made both incidents invisible). Above the threshold, **refuse**: leave
   the tree untouched, record `outcome = "failed"` with the reason, and tell the operator
   the two ways forward — `--force-rollback` to proceed, or add the path to
   `protected_paths:` / `.gitignore` so it is never in scope again.

   Defaults: **100 files or 100 MB**, whichever trips first, overridable per project via
   `.dk/config.yaml`. Refusal leaves the task's work *in* the tree — strictly recoverable,
   unlike the deletion, which is the whole point.

   The threshold guards the case the snapshot cannot: a task that legitimately created a
   huge tree (a build output, a fetched corpus) and then failed its gates. The snapshot
   correctly identifies those as the task's own, and cleaning them is correct in principle
   but catastrophic if the classification is ever wrong again. Given this bug class has now
   recurred twice through two different mechanisms, a second independent guard is cheap
   insurance.

**Not recommended**: the issue's suggestion 4 (`git stash -u` instead of clean). A stash is
reversible, but it also picks up the pre-existing untracked state, and a failed
`stash pop` on a later task is a worse state than a scoped clean. The snapshot approach
gives the same safety without a second stash to reconcile against `dk.swarm`'s.

**Partially recommended**: the issue's suggestion 2 (`protected_paths:` in config). Worth
adding *after* the snapshot fix, as a declaration a project can make for its own comfort —
but it must not be the primary mechanism, or the next unnamed directory dies the same way.

### Tests to add (`tests/test_implement_engine.py`)

- `test_rollback_preserves_preexisting_untracked_files` — the reproduction above.
- `test_deferred_commit_excludes_preexisting_untracked_files` — defect 1.
- `test_empty_done_is_rejected_despite_preexisting_untracked_files` — defect 2.
- `test_files_touched_excludes_preexisting_untracked_files` — defect 3.
- `test_oversized_rollback_refuses_without_force` and
  `test_oversized_rollback_proceeds_with_force` — D2's threshold, both directions.

### Also worth shipping (from the #55 follow-up comment)

`dkify init` / `upgrade` should warn when `.claude/` and `.mcp.json` are neither tracked
nor gitignored — the exact state that made every dkify + Claude Code project vulnerable.
This repo closed its own exposure in `ba01a84` by committing them (confirmed:
`git ls-files .claude` returns the full tree here); other projects have not.

**Effort**: M. **Risk of the fix**: low — additive parameter, existing call sites keep
working.

---

## 2 — #58: a resolved blocker discards a successful task

**Issue**: [#58](https://github.com/data-kinetic/dkify/issues/58) — *A resolved blocker in
a result.json downgrades a successful task to blocked/deferred, discarding real work*

### What the code does — CONFIRMED

`src/dkify/runtime/result.py:115-120`:

```python
blockers = [str(b) for b in (data.get("blockers") or [])]
if blockers and outcome == "done":
    outcome = "blocked"
    ok = False
```

Reproduced against this checkout:

```python
>>> _coerce({'ok': True, 'outcome': 'done', 'summary': 'verified byte-identical rebuild',
...          'blockers': [{'id': 'B004', 'title': '...', 'status': 'Resolved'}]}, ...)
outcome: blocked | ok: False
blockers as stored: ["{'id': 'B004', 'title': '...', 'status': 'Resolved'}"]
```

`implement_task` then takes the `blocked` branch (`implement.py:271`), never runs gates,
and rolls back — which, per [§1](#1--55-rollback-still-destroys-untracked-data-sev-1),
also deletes unrelated untracked files. **#58 is the trigger and #55 is the weapon**; that
is why #55 goes first.

### Second defect not in the issue — CONFIRMED

`str(b)` on a structured blocker stores a **Python dict repr** in `run.blockers`, which
`record_blockers` (`implement.py:151-166`) then writes verbatim into `blockers.md`:

```
- {'id': 'B004', 'title': 'gate-changed.sh argv bug', 'status': 'Resolved'}
```

Structured status is destroyed at the boundary, so *no* downstream consumer can act on it —
the fix for the primary defect is impossible without fixing this first. The id dedup in
`record_blockers` survives only by accident (`_BLOCKER_ID_RE` happens to match `B004`
inside the repr).

### Recommended fix

1. **Parse before stringifying**, in `_coerce`:
   ```python
   raw = data.get("blockers") or []
   def _is_active(b) -> bool:
       if isinstance(b, dict):
           return str(b.get("status", "active")).strip().lower() not in ("resolved", "closed", "done")
       return True   # a bare string carries no status; assume active
   active = [b for b in raw if _is_active(b)]
   blockers = [_render(b) for b in raw]   # human-readable, not repr()
   if active and outcome == "done":
       outcome = "blocked"
       ok = False
   ```
   `_render` should produce `"B004 — <title> (Resolved)"`, not `str(dict)`.

2. **A bare string stays "active" (decision D1)** — the conservative reading. It preserves
   the original anti-rubber-stamping intent, and does not silently change behaviour for
   agents that report blockers as prose today. The consequence to document loudly: an agent
   that wants its resolved blocker recorded *without* losing its `done` must report the
   structured form with `"status": "Resolved"`. Prose alone is still read as "I am stuck".

3. Update the agent-facing template at `result.py:227-234` to state the rule explicitly:
   *"A blocker you resolved yourself should carry `\"status\": \"Resolved\"` and does not
   change your outcome. An unresolved blocker with `outcome: done` will be treated as
   `blocked`."* The current template's silence is what made two good-faith agents lose
   their work.

4. Keep recording **all** blockers (resolved included) to `blockers.md` — the
   `/dk.implement` skill asks for that deliberately, and future tasks read it for context.

### Tests to add (`tests/runtime/test_report.py`)

- `test_resolved_blocker_does_not_downgrade_done`
- `test_active_blocker_still_downgrades_done`
- `test_bare_string_blocker_is_treated_as_active`
- `test_structured_blocker_is_rendered_not_repred`

**Effort**: S. **Risk**: low, but see [decision D1](#decisions-required) — this is a
behaviour change to a guard that exists for a real reason.

---

## 3 — #57: bootstrapping gates on a fresh non-pack project

**Issue**: [#57](https://github.com/data-kinetic/dkify/issues/57) — five sub-items, all
CONFIRMED. Handled here as one issue with five commits; the reporter offered to split and
that is unnecessary — they share a template surface.

### 57.1 — `.dk/.venv` cannot be bootstrapped with zero packs

`templates/scripts/setup-runtime.sh` ends with an assertion that `dk_runtime` imports, and
exits 1 with *"is .dk/runtime-base/ present? (it is vendored when the first pack is
installed)"* when it does not. A project with `packs: []` — a supported configuration —
therefore cannot build the venv the stock `gates.yaml` requires.

**Additional finding not in the issue**: even *with* packs, the script installs only
`pytest` (and `pytest-asyncio` for the distributor). It **never installs `ruff` or
`mypy`**, which `gate-changed.sh` resolves from `${DK_VENV}/bin/`. So the documented
bootstrap path does not satisfy the shipped gates on *any* project, packed or not.

**Fix**: make the `dk_runtime` assertion conditional on `.dk/runtime-base` existing (a
zero-pack project is a success, not a failure), and add `ruff mypy pytest` to the always-
installed set. Print what was installed so the operator can see the gate's tools are there.

### 57.2 — pytest gate fails every task before the first test exists

`templates/scaffold/gates.yaml` ships
`bash -c '"${DK_VENV:-.dk/.venv}/bin/pytest" -x -q'` with `must_exit: 0`. pytest exits **5**
on "no tests collected", so every task before the first test-writing task fails its gate,
is rolled back (see §1) and never lands.

**Fix**: ship the reporter's workaround in the template, with the reasoning in a comment:

```yaml
  # Exit 5 is "no tests collected" — true of every project before its first test file
  # exists, and not a failure of the task under gate. Every other non-zero still fails.
  - name: pytest
    command: "bash -c '\"${DK_VENV:-.dk/.venv}/bin/pytest\" -x -q; ec=$?; [ \"$ec\" = 5 ] && exit 0 || exit \"$ec\"'"
```

### 57.3 — `gate-changed.sh` swallows git failures and reports green

The report attributes this to `:!pattern` pathspec magic failing on git 2.50.1. **I could
not reproduce that specific parse failure** — on git 2.50.1 (Apple Git-155) here, `:!path`
parses fine. The underlying defect is real and worse than reported, and reproduces with
*any* git failure:

```
$ bash -c 'set -euo pipefail; CHANGED=(); while ...; done < <(
    { git diff ...; git ls-files ... ":(bogusmagic)x"; } | sort -u )
  if [ "${#CHANGED[@]}" -eq 0 ]; then echo "no Python files changed"; exit 0; fi'
fatal: Invalid pathspec magic 'bogusmagic' in ':(bogusmagic)x'
gate-changed: no Python files changed — nothing to check
SCRIPT EXIT CODE: 0      <- a gate that reports GREEN
```

`set -euo pipefail` does not apply inside a `<(...)` process substitution, so **every**
git failure — bad pathspec, not a repo, corrupt index, a `safe.directory` refusal —
degrades to "nothing changed, exit 0". ruff and mypy then never run, on every task, with
no visible error. This is the most dangerous item in #57: it silently disables two of the
three shipped gates.

**Fix**: collect into a temp file with the exit status checked, rather than a process
substitution:

```bash
_tmp="$(mktemp)"; trap 'rm -f "$_tmp"' EXIT
if ! { git diff --name-only --diff-filter=d HEAD -- '*.py'
       git ls-files --others --exclude-standard -- '*.py'; } > "$_tmp"; then
  echo "gate-changed($TOOL): git failed to enumerate changed files — refusing to report green" >&2
  exit 2
fi
while IFS= read -r _f; do [ -n "$_f" ] && CHANGED+=("$_f"); done < <(sort -u "$_tmp")
```

Also adopt the reporter's secondary suggestion: prefer the long-form `:(exclude)path`
over `:!path` in any documented example, since it is unambiguous across git versions.

**Also fix**: `templates/scripts/gate-changed.sh:55` tells the operator to run
`pip install -e 'src/gladys[dev]'` — a hardcoded path from an unrelated project, shipped to
every dkify install. Replace with the project-neutral remedy.

### 57.4 — `--allow-self-review` is documented as a flag that does not exist

CONFIRMED. `--allow-self-review` is a **`dkd`** flag
(`templates/scaffold-distributor/src/dkd/cli.py:101`, `:347`). `dkify implement run` has no
such option (`src/dkify/implement_cli.py:79-85`).

**Additional finding not in the issue**: `dkify implement run` does not read the
`reviewer:` block of `gates.yaml` **at all**. `load_gates` (`src/dkify/pipeline/gates.py:36`)
parses only `data.get("gates")`; `grep -n reviewer src/dkify/pipeline/{gates,implement}.py`
returns nothing. So on the interactive path there is no reviewer, self- or otherwise, and
`reviewer.allow_self_review` is inert — the workaround the reporter was steered toward does
nothing either.

**Decision D3: build the reviewer.** The `reviewer:` block becomes documentation of a real
feature rather than dead configuration, and `--allow-self-review` becomes a flag that
exists. Design in [§6](#6--d3-a-reviewer-on-the-interactive-path); scheduled as **S7**,
last and separate, because it is a feature and must not delay the five defect fixes.

The docs half still ships in S4, because it is true for the interval between S4 and S7:
`templates/scaffold/gates.yaml` and `templates/commands/dk.distribute.md` currently promise
a flag that does not exist. S4 corrects them to describe today's behaviour; S7 rewrites
them again to describe the reviewer. Two small doc edits beat shipping a known-false
statement for however long S7 takes.

### 57.5 — missing git identity crashes with a raw traceback

CONFIRMED by inspection. `gitops.commit` (`gitops.py:105`) calls `_git(..., check=True)`,
which raises `GitError`. `implement_task` does not wrap `gitops.commit`
(`implement.py:371`), and `cmd_implement` catches only `KeyboardInterrupt`
(`implement_cli.py:105`).

**The consequence is worse than an ugly traceback**, and this is not in the issue: the
order at `implement.py:366-379` is `mark_done()` → `commit()` → `ledger.save(run)`. A
`GitError` from `commit` therefore leaves:

- `tasks.md` **ticked** for a task that was never committed,
- **no ledger record at all** for the run (`ledger.save` is never reached),
- the work uncommitted in the tree.

The ledger is documented as the source of truth and the resume substrate; this path
produces a task that is invisible to it while visibly ticked in the human view. That is the
exact inversion #56 was written to prevent.

**Fix**: wrap both `gitops.commit` call sites (`:287` deferred, `:371` done) in
`try/except GitError`; on failure, un-tick (`mark_done` is not idempotent-reversible — add
`mark_pending`), set `run.outcome = "failed"`, `run.error = str(exc)`, `ledger.save(run)`,
and return a `TaskOutcome(status="failed")` so the CLI table and exit code report it like
any other failure. Additionally, pre-flight the identity in `implement_feature` and fail
fast with a remedy (`git config user.email …`) before spending a single agent dispatch.

**Effort**: 57.1 S · 57.2 S · 57.3 S · 57.4 S (docs) or M (flag) · 57.5 M.

---

## 4 — #43: stale rendered command bodies

**Issue**: [#43](https://github.com/data-kinetic/dkify/issues/43) — *Skill tool loads STALE
command bodies*

### Why nothing detects it — CONFIRMED, and now precisely explained

The issue asks why `dkify check` passes 91/91 while six commands are stale. The answer is
at `src/dkify/check.py:213`:

```python
cmd_path = integration.command_path(project_root, cmd_name)
if cmd_path.is_file():
    checks_passed += 1
```

**`dkify check` is an existence check.** It never reads the file. A `SKILL.md` from three
versions ago passes identically to a current one. That is the whole explanation for
91/91 with six divergent commands.

`dkify doctor` *does* compare content — `build_core_plan` includes every agent's rendered
command path (`src/dkify/scaffold/artifacts.py:280-299`) and `refresh.classify` returns
`Status.UPDATE` for an unmodified file whose template moved
(`src/dkify/scaffold/refresh.py:215`), surfaced as a `warn`/`DK003`
(`src/dkify/doctor.py:283-290`). But there is a gap that matters for exactly the projects
most likely to be stale: a file with **no manifest entry** — i.e. one rendered by a dkify
predating the manifest — classifies as `Status.UNTRACKED` (`refresh.py:208`) and is
reported at **`info`** severity (`doctor.py:299-306`), which does not read as a problem.

So: `check` cannot see it, and `doctor` sees it as informational precisely when the project
is an old one. `dkify check --updates` (added in v2.0.1) is the only surface that reports
it plainly, and nothing points an operator at it.

### Recommended fix

1. **Make `dkify check` compare content, not existence.** In the loop at `check.py:210`,
   render the expected body (`integration.render_command(spec.name, spec.summary, spec.body)`)
   and compare bytes. Report three states, not two: `OK` / `MISSING` / `STALE`, and make
   `STALE` an issue so the exit code is non-zero. This is the highest-value half of the fix
   and is ~15 lines.
2. **Raise the `UNTRACKED` doctor finding from `info` to `warn`** when the artifact is an
   agent command surface. "dkify cannot tell whether this is its output or your edits" is
   informational for a config file and load-bearing for a command body an agent will
   execute.
3. **Point at the remedy in the failure text**: `dkify upgrade` (not `--adopt`, which would
   bless the stale bytes as canonical).
4. Adopt the issue's suggestion 3 as documentation regardless: `.dk/commands/<name>.md` is
   canonical; the rendered per-agent surface is derived. Add this to `AGENTS.md`'s
   generated block so every agent reads it.

**Not recommended for this batch**: the issue's suggestion 2 (render the skill as a pointer
to the canonical body). It is the structurally correct answer, but each agent CLI loads its
own file automatically and a pointer trades a certainty for a hope — the same argument
`CLAUDE.md` already makes for why the per-agent copies are not pointers. Detection first;
revisit indirection when there is evidence that detection is not enough.

### On the issue's "related" note

The hand-authored dk-alchemy family (`dk.drive`, `dk.po`, …) having no `.dk/commands/`
counterpart is correct and should stay that way — but the reporter is right that it is
undocumented. One sentence in the layout docs closes it.

**Effort**: S–M. **Risk**: the content check will light up drift in existing projects the
first time it runs. That is the point, but see [decision D4](#decisions-required).

---

## 5 — #44: `--dry-run` writes `outcome:done`

**Issue**: [#44](https://github.com/data-kinetic/dkify/issues/44)

### What the code does — CONFIRMED

`src/dkify/pipeline/auto.py:236` records each dry-run phase as `status="skipped"`. The
parent close at `auto.py:301` is:

```python
outcome="done" if all(o.status in ("done", "skipped", "blocked") for o in outcomes) else "blocked",
```

All-skipped therefore satisfies "all done" and the parent row reads `done`. The issue's
analysis is exactly right, including the observation that `_completed()` (`auto.py:132`)
is saved only by the *absence of children*, not by any property of the dry run.

### Recommended fix

Take the issue's **option 1**: add `dry_run: bool = False` to the `Run` dataclass
(`src/dkify/ledger/schema.py`), set it in `run_pipeline`, surface it in the `index.jsonl`
row, and regenerate the committed schema (`python -m dkify.schemas` — `tests/test_schemas.py`
gates the drift). Backward compatible; the record stays and stops claiming to be something
it is not.

Then harden the consumer regardless: `_completed()` should skip rows with `dry_run` true,
so the guard is a property of the record rather than of child-counting luck.

**Rejected**: option 2 (a `"dry_run"` outcome value) widens the `Outcome` literal, which is
consumed in the ledger, the store schema, the CLI `_MARK` table and telemetry — a large
blast radius for a field that is orthogonal to outcome. Option 3 loses the audit signal the
issue itself argues is worth keeping.

**Effort**: S. **Risk**: low; one schema regeneration.

---

## 6 — D3: a reviewer on the interactive path

**Tracked as**: [#62](https://github.com/data-kinetic/dkify/issues/62), split out of
[#57](https://github.com/data-kinetic/dkify/issues/57) item 4 and escalated by decision D3
from a docs fix to a feature. **Stage S7 — last, and its own PR.**

This section is a design sketch sufficient to size the work and to argue the one structural
choice that matters. It is **not** a spec; S7 should get a real `/dk.specify` pass before
any code, because it adds a new failure mode to the one command people actually use.

### The structural choice: reuse the agent runtime, not dkd's provider registry

`dkd`'s reviewer talks to provider SDKs directly — `client.chat.completions.create` with
OpenAI Structured Outputs, falling back to defensive JSON parsing
(`templates/scaffold-distributor/src/dkd/verify/reviewer.py:56`). Porting that into
`dkify implement` would give dkify a hard dependency on provider API keys and SDKs, which
is precisely what the distributor exists to contain and what is off by default today.

**`dkify implement` already has a review mechanism it is not using: the headless agent
runtime.** `run_headless(agent, command, ...)` (`src/dkify/runtime/invoke.py:108`) takes an
arbitrary agent and command, and `result_schema` (`agents/runtime.py:125`, plumbed to
codex's `--output-schema` at `agents/codex.py:53`) already types an agent's JSON reply. A
reviewer is therefore *a second dispatch of a `dk.review` command body to a different
agent*, and it needs no new transport, no new credential, and no new dependency.

### `[FAMLY]` on the interactive path means a different **agent**

dkd enforces family difference through a model registry with an explicit `family` field
(`registry.py:130`). dkify has no such field: `.dk/models.yaml` maps one alias to one model
*per agent* (`agents/models.py:45`). The natural and correct reading is that **the agent is
the family** — `claude`, `codex`, `gemini`, `goose` and `qwen` are different vendors' CLIs
running different vendors' models. So:

> The reviewer agent MUST differ from the implementer agent, unless `--allow-self-review`.

This is stronger than dkd's rule, cheaper to implement, and needs no new configuration.

### Selection comes from the project's own `ai:` list

The candidate set is `.dk/config.yaml`'s `ai:` — the agents the project already declares
(this repo: `claude, codex, cursor, gemini, goose, opencode, qwen`). Policy, in order:

1. **Explicit wins.** `--reviewer <agent>` on `dkify implement run`, or `reviewer.agent:` in
   `gates.yaml`. An agent named there but absent from `ai:` is an **error**, not a silent
   fallback — the whole point of the alias/agent layer is that a run never quietly used
   something other than what was asked for.
2. **Otherwise auto-pick** from `ai:`, excluding the implementer, preferring an agent whose
   CLI is **actually installed** — `shutil.which(integration.cli_binary)`, the same probe
   `dkify agents` uses (`agents_cli.py:50`). This is not hypothetical: #57 item 5 came from a
   project listing `goose` in `ai:` without having it installed, so every dispatch needed an
   explicit `--agent claude`. Auto-picking an uninstalled reviewer would turn every task into
   a `reviewer_unavailable`.
3. **`--allow-self-review`** permits the implementer's own agent — for a single-agent project
   or a deliberate benchmark comparison.

**A project with exactly one agent in `ai:` has no eligible reviewer.** Proceeding on the
assumption that this **skips the pass with a one-line notice** and names the two remedies
(`--allow-self-review`, or add a second agent) — a missing reviewer is not a task failure.
To be confirmed in the S7 spec.

### Sketch

1. **`templates/commands/dk.review.md`** — a new command body, `dev` profile. Reads the
   task description and `git diff <pre_sha>`, returns a verdict. Declares `result_schema`:

   ```json
   {"type": "object", "additionalProperties": false,
    "required": ["score", "approved", "blockers", "nits"],
    "properties": {"score":    {"type": "integer", "minimum": 1, "maximum": 5},
                   "approved": {"type": "boolean"},
                   "blockers": {"type": "array", "items": {"type": "string"}},
                   "nits":     {"type": "array", "items": {"type": "string"}}}}
   ```

   Deliberately the same shape as dkd's `REVIEWER_JSON_SCHEMA` and `ReviewerVerdict`
   (`dkd/telemetry/schema.py:59`), including its invariant that `approved` requires no
   blockers and `score >= 3`. Two reviewer verdict shapes in one tool would be a mistake;
   the leaderboard and the store should be able to read both without branching.

2. **`src/dkify/pipeline/review.py`** — `load_reviewer_config(root)` (parses the `reviewer:`
   block `load_gates` currently ignores) and `review_task(...) -> ReviewVerdict`, which
   resolves the reviewer agent, dispatches `dk.review` through `run_headless`, and coerces
   the reply.

3. **`implement_task`** — a new step between the gate pass and the tick, i.e. after
   `gates_mod.passed(...)` and before `mark_done` (`implement.py:366`). On rejection:
   `rollback_scoped` (with S1's snapshot and D2's threshold), `run.outcome =
   "reviewer_rejected"` — **the `Outcome` literal already carries this value**
   (`ledger/schema.py:32`), so no schema change — verdict blockers into `run.blockers` and
   `blockers.md` via `record_blockers`, no tick, no commit.

4. **`--allow-self-review` on `dkify implement run`** — the flag the docs have promised
   since before this batch. Also `--no-review` to skip the pass entirely for a fast local
   loop, since a second dispatch per task is real time and real money.

5. **Failure is not rejection.** A reviewer that times out, errors or returns unparseable
   output must record `reviewer_unavailable` and **not** roll back — dkd already draws this
   line (`dkd/agent/executor.py:248`) and it is the right one. A tool that deletes work
   because its reviewer was offline is worse than a tool with no reviewer.

6. **Off by default.** `reviewer.enabled` already defaults to `true` in the shipped
   `gates.yaml`, which today means nothing and after S7 would silently double every project's
   per-task cost on upgrade. **It ships `false`, opt-in** — settled, see D3 below.

### Cost and blast radius, stated honestly

This roughly **doubles dispatches per task** and adds a third way for a task to be rolled
back. It is the largest behavioural change in the batch by a wide margin, on the command
with the most users. That is why it is last, why it is alone in its PR, and why it should
get a spec rather than going straight to code.

### Incidental finding folded in here

`templates/scaffold/gates.yaml:73` points `prompt_template` at
`.dk/templates/reviewer-prompt.md`. **No such template ships** — `find templates -name
'reviewer-prompt*'` returns nothing. Today that is harmless because nothing reads the key;
after S7 it would be a dangling reference on every project. S7 ships the template or drops
the key.

**Effort**: L. **Risk**: high relative to the rest of the batch — hence the spec gate.

---

## 7 — #63: a gate that cannot run must not roll back work

**Tracked as**: [#63](https://github.com/data-kinetic/dkify/issues/63). Found while running
`/dk.conductor status` on this repo. **Defect half in S3; feature half in S4b.**

### The principle

> A gate that cannot run is an environment fault, never a code fault. Environment faults get
> diagnosed and offered a repair. They must never roll back work.

### Verified state on this repo

`.dk/gates.yaml` has one gate, resolved through `${DK_VENV:-.dk/.venv}/bin/pytest`.
`.dk/.venv` is absent. `implement_task` sets `DK_VENV` only `if venv.is_dir()`, so the path
resolves to nothing, the shell exits **127**, `passed()` scores `127 != 0` as red, and
`rollback_scoped` discards the work — **every task, unconditionally**. A full run here would
spend 21 dispatches and roll back all 21.

### Three defects

1. **127 destroys good work.** `gates.EXIT_NOT_FOUND` was defined for exactly this
   distinction (#38). It is consulted once, in `swarm.py:235`, and only to append a message —
   the worktree is still discarded. **`implement.py` never consults it.** So a missing
   interpreter deletes work that was fine: an **SC-001 violation**, same family as #55/#58.
   *Fix*: on 127, record `gate_unavailable`, leave the tree alone, do not tick.
2. **No preflight.** Gate commands are known before the first dispatch, so the spend is
   avoidable. *Fix*: resolve every gate's tool up front; unresolvable → stop, print the
   remedy, spend nothing.
3. **Nothing offers to fix it — though dkify already knows how.** `DK034` warns that the
   *distributor's* venv is not bootstrapped, calls it "the single most common state of a
   fresh clone", and every distributor command takes `--bootstrap` to build it in passing.
   The right pattern, applied to the optional off-by-default subsystem and not to the venv
   the project's own gates depend on — `.dk/.venv` is checked only *inside* the
   `installed_packs` loop (`doctor.py:399`), so a `packs: []` project is checked by nothing.
   *Fix*: trigger the check on **"do this project's gates reference `DK_VENV`?"**, not on
   whether packs are installed.

### First run vs regression — the ledger already knows

The ledger stores `gates: list[GateResult]` per run, so the two cases are distinguishable and
deserve different answers:

| Ledger evidence | Meaning | Response |
|---|---|---|
| No prior green gate | **First run** | **Prompt** to provision (`--provision` non-interactively) |
| A prior green gate exists | **Regression** | Do not offer to build what used to exist — run `dkify doctor` and surface why it stopped working |

Provisioning installs packages: prompt interactively, explicit flag otherwise, never silent.

### Correction to this plan's own sequencing

`.dk/.venv` (#48 §3) was filed here as "setup for S4". **It is not** — it is a precondition
for using `dkify implement` at all, and #63 is the reason it never announced itself.

**Effort**: S (defect half) · M (feature half). **Risk**: low — the defect half strictly
reduces destruction.

---

## 8 — #64: the triage ordering is a graph with nowhere to live

**Tracked as**: [#64](https://github.com/data-kinetic/dkify/issues/64). Found by running
`/dk.conductor` against this very plan. **Not in the batch** — larger than the defects it came
from, and it must not jump the queue ahead of S1.

### The gap

`/dk.conductor` ranks `implement` / `swarm` / `distribute` / `stage` / `analyze` /
`checklist` / `hold`. **Every option presupposes a `tasks.md` that already exists** — the
conductor is structurally downstream of the graph. But work in a maintained project starts at
the tracker, and the first real delivery decision is *which issues, in what order, under what
constraints*. That decision has no home.

Verified at `ba01a84`:

1. `build_graph`'s docstring is the complete input set — *"Walk `.dk/specs/*/tasks.md`"*.
2. `NodeType` (`graph/model.py:11`) has no `issue`. `EdgeType` **does** have `blocked-by`
   ("waiting on something outside the graph's control") — the slot exists with **no node type
   to point it at**.
3. `dk.conductor.md` contains zero mentions of `issue`, `gh` or `GitHub`; so do `graph/` and
   `pipeline/` outside comments citing dkify's own issue numbers.
4. Traffic is **one-way**: `dk.taskstoissues` does tasks → issues. Nothing does issues →
   tasks — the direction that actually starts work.

### This document is the evidence

The fix order in this plan is a dependency graph:

```
S1 (#55) ─┬─> S2 (#58) ──> S7 (#62)
          ├─> S3 (#57.5, #57.3, #63-defect)
          └─>   S4 (#57.1) ──> S4b (#63-feature)
```

Nodes, edges, a critical path, safe parallel groupings — and the constraints that make it
*correct* ("S1 before everything, because S2 routes into the bug S1 fixes"). dkify has nowhere
to put any of it. It is prose, invisible to `dkify graph`, unexecutable, and re-derived by
hand every session — which is the exact problem the conductor exists to solve, one layer up.

### Design (summary; full version in #64)

1. **`issue` as a node type** — attrs `number, repo, title, severity, state`; `blocked-by`
   finally has a target.
2. **A machine-readable triage artifact** (`.dk/triage/<date>.yaml`) that `build_graph`
   ingests alongside `tasks.md`, so `waves` / `critical-path` / `blast-radius` work across a
   batch of issues.
3. **A conductor `triage` mode** that emits that artifact instead of prose, ranking on
   verified severity, risk-per-unit-work, hard constraints, blast radius, and
   destructive-defects-before-features.
4. **Issues → tasks** — the reverse of `taskstoissues`, carrying the triage ordering through
   as `[needs:]` markers so `swarm` waves honour it.
5. **Severity as data**, recorded with who verified it and against which sha — four of five
   issues in this batch were re-scored against their reports, one upward.

**Effort**: L. Wants its own `/dk.specify`. **Priority**: after the defect batch.

---

## Out of batch

| Issue | Status | Reason |
|---|---|---|
| [#48](https://github.com/data-kinetic/dkify/issues/48) | **Partly actionable now** | §3 (`.dk/.venv` absent) is confirmed true of this checkout right now — `ls .dk/.venv` → absent. It is a prerequisite for verifying #57's gate fixes, so it gets done as *setup* for S4 rather than as issue work. §1 (`/dk.updates` command) and §2 (`upgrades scan --remote`) are enhancements, not defects, and are deferred |
| [#42](https://github.com/data-kinetic/dkify/issues/42) | Blocked, external | Needs dk-alchemy#1597 (OTLP tenancy partition) and a carbon harness route returning 401. No dkify-side work is unblocked |
| [#13](https://github.com/data-kinetic/dkify/issues/13) | Blocked, external | The tracker for #42. Closes when #42 closes |
| [#28](https://github.com/data-kinetic/dkify/issues/28) | Blocked, external | Needs an authenticated staging session token. Not a dkify code change |

---

## Decisions taken

Settled by the maintainer on 2026-09-09. Recorded in `.dk/memory/decisions.md` as
D021–D024, and reflected in the fix order above.

**D1 — #58: a bare-string blocker is ACTIVE.**
A blocker with no parseable status is treated as unresolved and still downgrades `done` →
`blocked`. Conservative: preserves today's behaviour for prose blockers and keeps the
anti-rubber-stamping guard closed. *Consequence to document loudly in the agent-facing
template*: an agent that resolved a blocker itself must report the structured form with
`"status": "Resolved"` to keep its `done`. Prose alone still reads as "I am stuck".

**D2 — #55: warn always, refuse above the threshold, `--force-rollback` to override.**
Both halves ship. The set about to be deleted is always printed (silence is what made both
incidents invisible); above 100 files or 100 MB the rollback **refuses**, leaves the tree
untouched, records `failed` with the reason, and names the two ways forward. Threshold is
config-overridable. Refusal leaves the task's work in the tree — recoverable, unlike the
deletion.

**D3 — #57.4: build the reviewer into `dkify implement`.**
Option (b), the larger one. `gates.yaml`'s `reviewer:` block becomes documentation of a real
feature and `--allow-self-review` becomes a real flag. Design in
[§6](#6--d3-a-reviewer-on-the-interactive-path); scheduled **S7, last, own PR, spec first**.
The docs correction still ships in S4 so the interval between now and S7 does not carry a
knowingly false statement.

**Reviewer selection** (settled with the same decision): the reviewer is a sub-process
running **one of the other agents the project already lists in `.dk/config.yaml`'s `ai:`**.
Explicit `--reviewer <agent>` / `reviewer.agent:` wins; otherwise auto-pick from `ai:`,
excluding the implementer and preferring an agent whose CLI is actually installed. Naming an
agent absent from `ai:` is an error, not a silent fallback.

**`reviewer.enabled` ships `false`** — opt-in, so upgrading a project does not silently
double its per-task cost.

*This decision changed the shape of the batch*: 57.4 moved from the cheapest item to the most
expensive. **Resolved by splitting it** into [#62](https://github.com/data-kinetic/dkify/issues/62)
(done), so #57 closes on its other four items and is not held open behind a feature. The docs
correction for the absent flag stays in S4.

**D4 — #43: the staleness check fails immediately.**
`dkify check` exits non-zero on stale rendered content from the first release, with no grace
period. Rationale accepted: a warning that does not fail is exactly what let six commands
diverge unnoticed. *Consequence*: the release notes must lead with this, because it will
break CI for projects carrying drift on upgrade — which, by #43's own evidence, is most of
them. The remedy is one command (`dkify upgrade`), and that remedy must be in the failure
text, not only in the notes.

## Open questions

These follow *from* the settled decisions and do not block starting S1.

0. **D3's remaining sub-question — for the S7 spec (#62), not for now.**
   **A project with exactly one agent in `ai:` has no eligible reviewer.** Proceeding on the
   assumption that this skips the pass with a one-line notice naming the two remedies
   (`--allow-self-review`, or add a second agent), since a missing reviewer is not a task
   failure. Alternatives: fail the task, or allow same-agent/different-model as a weaker form
   of the rule. Confirm in the spec.

   *(Settled since the first draft: reviewer selection comes from `ai:` with an explicit
   override; `reviewer.enabled` ships `false`; 57.4 is split out to #62.)*

1. **#55 — was the `git clean -fd` in `rollback_to` ever actually the incident path?**
   The reporter names it, but `implement` only calls `rollback_scoped`. Either they were on
   a build predating #56's rollout, or the deletion came from `rollback_scoped` as
   reproduced above. Worth one comment on the issue to confirm which — it changes whether
   any v2.0.0 install is at greater risk than the analysis here assumes.

2. **#55 — should `dk.swarm` get the same treatment?** `swarm` runs in worktrees, which
   have their own untracked state. Not reviewed in depth for this batch; flagging it as a
   likely sibling of the same bug.

3. **#43 — should `dkify upgrade` become mandatory before a skill is usable?** The issue
   suggests it. It would work, and it would also make every stale project fail closed
   rather than silently wrong. Not costed here.

4. **Spec 002 hygiene (not an issue)** — `.dk/specs/002-conductor-finalization/tasks.md`
   has **22 tasks all unticked**, but the work landed in `ca846fe` / PR #56 (spot-checked:
   T004's `run.blockers = list(result.blockers)` is present at
   `src/dkify/runtime/invoke.py:199`). Anyone running `dkify implement run` on this repo
   would re-dispatch all 22 — the ledger guard (`landed_task_ids`) only holds if
   `.dk/runs/` still carries those records, and `.dk/runs/` is gitignored, so a fresh clone
   has no protection. Should the checkboxes be reconciled, or is the ledger considered
   sufficient? This is precisely the "ledger vs checkbox" divergence #56 set out to fix,
   showing up in this repo's own artifacts.

---

## Incidental findings

Not filed as issues; noted so they are not lost. None are blocking.

1. `templates/scripts/gate-changed.sh:55` ships a remedy naming `src/gladys[dev]` — a path
   from an unrelated project. Every dkify install carries it. *(Folded into S4.)*
2. `gitops.rollback_to` is dead code on the implement path but retains the blanket
   `git clean -fd`. *(Folded into S1.)*
3. `gitops.py:132-136`'s docstring asserts a scoping property the function does not have.
   *(Folded into S1.)*
4. `setup-runtime.sh` never installs `ruff` or `mypy`, which the shipped gates require.
   *(Folded into S4 / 57.1.)*
5. `dkify implement run` silently ignores the `reviewer:` block of `gates.yaml`.
   *(Settled as [D3](#decisions-taken) — the block gets a real implementation in S7.)*
6. `templates/scaffold/gates.yaml:73` points `prompt_template` at
   `.dk/templates/reviewer-prompt.md`, which **does not ship**. Harmless today because
   nothing reads the key; a dangling reference on every project after S7.
   *(Folded into S7.)*
7. `.dk/.venv` is absent in this checkout, so this repo's own gates cannot run as declared.
   *(#48 §3; done as setup for S4.)*

---

## Provenance

Reviewed at `ba01a84`, tree clean, git 2.50.1 (Apple Git-155), macOS 25.5.0.
Reproductions run against a scratch git repo and this checkout's `src/` on Python 3.12.
Issues #55, #58, #57, #43, #44 were commented on GitHub to mark them as picked up in this
batch.
