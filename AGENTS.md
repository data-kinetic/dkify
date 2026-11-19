# dkify — working in this repo

This repo is **the dkify tool**. Start with [the development guide](docs/development.md), `.dk/memory/principles.md` and `.dk/memory/lessons.md`. Current behavior is defined by the implementation, tests and supported contracts; owner rulings live in `.dk/memory/decisions.md`. Historical research and briefs are retained in Git, outside the current source tree. Local agent/editor/diagram output is ignored; required distributable templates remain in `src/dkify/share/`.

## Conventions (every module)

- **Python ≥ 3.12, stdlib only** (dkify runs on 3.14: `.python-version`, `install.sh`), plus PyYAML (import it lazily, inside functions, and only to read harness/plugin/marketplace YAML). No other dependency without the owner's approval.
- **Startup budget.** `dkify --version` < 60 ms, hooks < 80 ms. Module top-levels import only stdlib and other dkify modules; anything heavy goes inside functions.
- **Commands register themselves.** A command module exposes `register(sub)` (argparse subparsers) and sets `fn=` handlers returning an int exit code. `cli.COMMAND_MODULES` lists the modules. Never add a flag without `--help` text.
- **Emit, never hide** (`dkify/emit.py`): `emit.event(kind, human_line, **data)` for every state change (it also appends to `.dk/runs/events.jsonl`); `emit.result(payload, human)` for the final answer; `emit.warn`. Every command works with the global `--json` (NDJSON).
- **Shared files** resolve through `paths.resolve(rel, project)` (override > machine > central > packaged). Never read `src/dkify/share/` directly.
- **Features** resolve through `features.resolve(project, name)` — never guess.
- **tasks.md** is parsed only by `dkify/tasks.py`.
- **Task attempts** are recorded only through `runlog.record_attempt()` (`dk.task-attempt.v1`; add fields, never rename).
- **Config** through `config.load(project)`; new keys go in `share/config.defaults.toml` with a comment above them (that comment is `dkify config explain`).
- **The DK-OS connection** (`.dk/runs/ops/`, dkify-ops writes it) is read only at `config.ops_dir(project)` (`paths.connection_root`): a git worktree's is its main checkout's, and nothing of it is copied into a worktree or back.
- **Exit codes:** 0 ok, 1 finding/failure, 2 usage or precondition, 3 "nothing to check" where a command defines it, 4 a wait that timed out (`dkify watch`, `dkify task wait`), 128 + n when signal n stopped it.
- **Children:** a project's or a plugin's command, or a git call that runs hooks, starts through `proc.run()` (`dkify/proc.py`), never `subprocess.run`: it leads its own session, a signal to dkify or a timeout ends its whole group, and a watchdog does it if dkify is killed (`watchdog=False` only for git, which is short).
- **Tests:** `uv run pytest`. Unit tests in `tests/unit/`, black-box tests (run the `dkify` binary in a temp repo with `DKIFY_HOME` set to a temp dir) in `tests/acceptance/`. Every behaviour you port gets the test that proves it. Never touch the real `~/.dk`.
- **Writes** go through `scaffold.Transaction` or write-temp-then-`os.replace`. Nothing half-written.

## Versions and releases

- The version is `pyproject.toml`'s, mirrored in `src/dkify/__init__.py` for the `--version` fast path (a test holds them equal); `dkify --version` adds the commit. **Bump it only when asked:** `uv run scripts/bump_version.py patch|minor|major|X.Y.Z --dry-run`, then the same with `--pr`. When that PR merges, `.github/workflows/tag-version.yml` tags `main` `vX.Y.Z`.
- **Releases.** GitHub Releases are cut from the tag: `v3.22.0` (2026-11-16) was the first, and it carries the
  package's changelog section as its notes plus the image digest. The 2026-10-05/2026-10-21 freeze on GitHub Releases
  is **lifted** (owner, 2026-11-16). The `package-release` workflow stays disabled until it is re-enabled
  deliberately, so no wheel assets are attached: installs come from `main` (or `DKIFY_REF=vX.Y.Z`) through
  `install.sh`.
- **Release images.** From the first release after feature 675, tag-version dispatches release-image to publish a digest-pinned GHCR image with provenance and SBOMs. The digest and notes go to the run summary and the 90-day release-image-record artifact. Every PR builds and smoke-tests both platforms. See `containers/dkify/README.md` for the owner’s release steps and consumer pins.
- **3.x is frozen:** `release/3.0` takes security fixes only. Work goes to `main`, under epic #553.

## Commits

Author `Dkify by Data Kinetic <dkify@datakinetic.com>`. End every commit message with:

```
Buy the ticket. Take the ride.

Co-Authored-By: Dkify <dkify@datakinetic.com>
```

No `Co-Authored-By: Claude/GPT/Codex…` or "Generated with" lines.

<!-- dk:generated:start -->
## dkify

This repo uses dkify: spec-driven development where **the agent does the work and `dkify` reports and verifies**. Agents configured: claude, codex. Stack: python.

**Before non-trivial work** read `.dk/memory/principles.md` and `.dk/memory/lessons.md`. Plan before code when a change takes three or more steps.



### Workflow

`/dk-specify` → `/dk-clarify` → `/dk-plan` → `/dk-tasks` → `/dk-analyze` → `/dk-stage` → `/dk-implement` (one task at a time) or `/dk-swarm` (parallel waves) → `/dk-checklist`. `/dk-auto` runs the planning half from a brief; `/dk-build` runs the rest — every stage implemented, reviewed and closed. Each feature lives in `.dk/specs/NNN-name/`.

`dkify tasks`, `dkify graph waves`, `dkify stage status` and `dkify task verify` tell you what is true; add `--json` to read them as data.

If dkify itself misbehaves, record it: `dkify feedback add "<what it did, what you expected>"`; it stays on this machine.

### Commands

In Codex, type `$dk-<name>` instead of `/dk-<name>` (Codex runs skills as `$name`): `$dk-plan`, `$dk-auto <brief>`. Read every `/dk-…` below and in dkify's output that way.

- `/dk-analyze` — Audit a feature's spec, plan and tasks for consistency — deterministic checks first, then Jev coverage, then judged passes — with concrete fixes for anything critical or high.
- `/dk-auto` — Run the whole planning pipeline in this session from a brief — specify, clarify (answered with recorded assumptions), plan, tasks, graph check, analyze — checkpointing each phase so a dead session resumes where it stopped.
- `/dk-build` — Build a planned feature to completion in this session — optimise the execution plan with /dk-analyze, then drive every stage through implement or swarm, review and close, checkpointing so a dead session resumes where it stopped.
- `/dk-checklist` — Generate the pre-merge checklist for a feature — every requirement, story and quality bar tied to the evidence that proves it — and fill in what can be checked now.
- `/dk-clarify` — Find the ambiguities in a feature spec that would cause rework, ask about them one at a time, and record the answers in the spec.
- `/dk-constitution` — Establish the project's principles, conventions and quality bar, and turn its non-negotiables into enforced tags.
- `/dk-debug` — Find and fix problems — a reported bug, a failed dkify run, or a whole-app audit — by reproducing first, fixing the cause, proving the fix, and drafting issues for what is left.
- `/dk-harness` — Author or extend this app's harness — the repo-local skills (and optional CLI) that teach every agent how to operate this app — then verify it renders and its CLI contract holds.
- `/dk-implement` — Implement a feature's pending tasks in this session, one at a time — begin, do exactly that task, verify. Green commits; red is rolled back and fixed or escalated.
- `/dk-intents` — Sweep the intents folder — every intent's status set from what the tree proves, the board written with its resume point, a dated cleanup note in each in-progress feature's memory, and the next intent to start named. Proposes; never starts, plans or merges.
- `/dk-land` — Land a feature in one step — its leftovers become phase-labelled GitHub issues, then its PR is pushed, enqueued and watched until it merges on green, with a fix loop bounded at three rounds.
- `/dk-memory-audit` — Audit project memories, principles, constitution, decisions, lessons, grounding and agent instructions for contradictions, stale claims and enforcement gaps; return evidence-linked recommendations without editing sources.
- `/dk-model` — Seed the product model of a project from its grounding notes and code (init), or bring the nodes a change touched up to date (update).
- `/dk-ntfy` — Bridge agents over an ntfy topic — create or confirm the topic, subscribe to it, and publish bounded lifecycle messages so a supervisor and its workers see the same feedback loop.
- `/dk-plan` — Turn a feature spec into a technical implementation plan — stack, structure, design, tests and decisions, with research where the answer is not known.
- `/dk-routine-ci` — Routine (daily) — file each flaky job on the default branch and each required check with no run on its head as exactly one issue per cause. Reads CI; never re-runs or edits it.
- `/dk-routine-digest` — Routine (daily) — turn the last 24 hours of routine records into one message (what each routine found and did, and what needs a person), print it, and send it only on configured channels.
- `/dk-routine-evals` — Routine (daily) — run the eval suites that are due and the running experiments inside the evals budget, and decide each experiment (graduated or failed) by one PR. Never edits a case or deletes an experiment.
- `/dk-routine-experiments` — Routine (daily) — propose bounded eval experiments from named evidence (a revert, a red gate, a routine finding, a drifting eval) by one PR, refusing repeats of failed experiments and anything past the experiments budget.
- `/dk-routine-hygiene` — Routine (daily) — add the missing kind appendix to intents by one PR, and file duplicate feature numbers, other intent shape errors and dkify health warnings once per cause. Renames nothing.
- `/dk-routine-prs` — Routine (3× daily) — classify every open PR, arm green non-draft PRs for the merge queue the base's ruleset declares, update a cancelled-only PR's branch once per head, and name stale and dirty PRs in one issue each.
- `/dk-routine-security` — Routine (weekly) — lead an adversarial security review of this repository, validate each finding by reproduction or a complete source trace, and file one reviewable GitHub issue per confirmed, independently actionable finding. Never edits application code.
- `/dk-routine-sweep` — Routine (weekly) — delete the remote branches the default branch provably contains and no open PR or worktree holds, spare merge-queue branches, and prune dead worktrees. Deletes nothing it cannot prove.
- `/dk-routine-triage` — Routine (daily) — file each finding from dkify's incidents, red workflows and unreadable sources as exactly one issue per cause, comment only when the evidence changes, and reopen a regression. A second run on the same facts writes nothing.
- `/dk-specify` — Write a feature specification (what and why, not how) from a brief or a description.
- `/dk-stage` — Group a large tasks.md into PR-sized stages with entry and exit gates, and keep stage-status.md as the checkpoint a cold session resumes from. Modes init, status, next, defer, close, replan, resume.
- `/dk-swarm` — Lead a coordinated swarm — run a feature's tasks in parallel waves, one dk-worker subagent per task in its own git worktree, then merge each wave back in order. Conflicts are never auto-resolved.
- `/dk-tasks` — Break a feature's plan into a dependency-ordered tasks.md that declares every file each task touches, then check it with the graph.
- `/dk-taskstoissues` — Turn a feature's open tasks into GitHub issues with their files, dependencies and acceptance criteria, linked in dependency order. Idempotent.
- `/dk-upgrade` — Move this machine's dkify to the build the pin names — check first, reinstall from the hub tree or a tag on the person's word, then prove what is running.
- `/lessons-learned` — Record a lesson after something went wrong or a tricky task finished, or consult past lessons before work that resembles something already attempted.

### What is enforced, and where

- Claude Code: hooks block (exit 2) edits without a plan and feed tag violations back.
- Codex: the same hooks, after you approve them once in `/hooks` (untrusted projects skip them).
- CI (`dkify check`) runs the same gates on every PR, whoever wrote it; it fails closed.

### Principle tags

No principle tags are active. `dkify tag list` shows what can be added.

### Attribution

Follow `.dk/memory/attribution.md` for commit and PR authorship; `dkify task verify` writes it into every commit it makes.

### Files

Content between the dk:generated markers is rewritten by `dkify sync`; everything else in this file is yours. To change a dkify command or template for this repo only, put your version at the same path under `.dk/overrides/` — it wins over the central copy. `dkify config explain <key>` documents every setting.
<!-- dk:generated:end -->
