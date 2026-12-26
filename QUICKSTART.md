# Quickstart: one verified feature

This is the short path. It installs dkify, writes one intent, plans it, implements it and verifies it. The fuller
walkthrough is in [GETTING_STARTED.md](GETTING_STARTED.md); the product map is [docs/README.md](docs/README.md).

You need Git, [uv](https://docs.astral.sh/uv/getting-started/installation/) and one supported agent installed and
authenticated: **Claude Code**, **Codex**, **OMP** or **Google Antigravity**. dkify needs Python 3.12+; uv supplies
3.14.

## 1. Install

```bash
git clone https://github.com/data-kinetic/dkify.git
cd dkify
bash install.sh
export PATH="$(uv tool dir --bin):$PATH"
dkify --version          # dkify 3.26.x (<commit>)
```

To install a tag instead of `main`: `DKIFY_REF='v3.27.0' bash install.sh`. To install from a local checkout:
`DKIFY_SOURCE="$PWD" bash install.sh`. The installer writes `~/.dk/share`, writes a hook shim and syncs registered
projects; it does not need DK-OS, a marketplace or an agent executable.

## 2. Initialize your repository

Use the application's checkout, with an initial commit and a Git author identity.

```bash
cd /path/to/your-repo
dkify init --agents omp          # or claude, codex, agy, or a comma-separated list
dkify doctor
git status --short
```

`init` writes `.dk/config.toml`, project memory, the agent skills and hooks, and managed instruction blocks. Read
`doctor`'s findings and fix the named prerequisite; then open or reload the agent in this repository and trust the
hooks in its UI. **Codex requires approving the current hooks in `/hooks`.** If you change hooks later, approve them
again.

Commit the reviewed setup before starting a feature.

## 3. Write the intent

An intent is the brief the work starts from. `intent create` writes the next numbered file from the packaged
template; you fill in the outcome and the limits.

```bash
dkify intent create --kind feature --slug add-rate-limiting
$EDITOR .dk/intents/001-add-rate-limiting.md   # or your editor
dkify intent check .dk/intents/001-add-rate-limiting.md
```

Keep it concrete:

- **Outcome** — what is true afterwards, and who notices.
- **Appetite** — the budget, not an estimate (for example `one stage`).
- **Workstreams** — one per shippable piece: problem, do, don't, done when, risk.
- **Out of scope** — the tempting things this brief will not do.
- **Decisions only a person makes** — the stop points.
- **Open questions** — at most three, each with a default.

`intent check` names the first shape violation and its fix. Fix the brief, not the gate. When it passes,
`dkify intent submit .dk/intents/001-add-rate-limiting.md` marks it ready and commits it; planning also accepts a
checked draft.

## 4. Plan it

Enter the planning skill in your agent. It runs specify → clarify (recording assumptions) → plan → tasks → graph
check → analyze, and stops before implementation.

| Client | Command |
|---|---|
| OMP (default) | `/dk-auto .dk/intents/001-add-rate-limiting.md` |
| Claude Code | `/dk-auto .dk/intents/001-add-rate-limiting.md` |
| Codex / Antigravity | `$dk-auto .dk/intents/001-add-rate-limiting.md` |

Review what it produced in `.dk/specs/001-add-rate-limiting/`:

- `spec.md` — the what and why, plus every clarification it answered with an assumption.
- `plan.md` — the design, files and tests.
- `tasks.md` — dependency-ordered tasks, each declaring the files it may touch.
- `analysis.json` — consistency findings; `/dk-auto` fixes critical and high ones before it stops.

If the brief or the plan is wrong, fix it now. Implementation is deliberately downstream of an approved plan.
`/dk-auto --resume` continues a stopped run from its checkpoint.

## 5. Group the work (larger features only)

A single small feature can go straight to implementation. For anything that needs more than one PR:

```text
/dk-stage init      # group tasks.md into 4–7 PR-sized stages with entry and exit gates
/dk-stage status    # current stage, its rows and the Next action
/dk-stage next      # the runnable tasks of the current stage
```

`init` writes `stage-status.md`, the checkpoint a cold session resumes from. Modes also include `defer`, `close`,
`replan` and `resume`; `dkify stage status --json` is the machine-readable reader.

## 6. Implement and verify

A task is done when its gates pass, not when the code is typed. `dkify task verify` runs the configured gates,
commits only the task's declared files on green, and on red saves the attempt under `refs/dkify/attempts/…` and rolls
back what the task created.

| Client | One task at a time | Whole feature |
|---|---|---|
| OMP (default) | `/dk-implement` | `/dk-build` |
| Claude Code | `/dk-implement` | `/dk-build` |
| Codex / Antigravity | `$dk-implement` | `$dk-build` |

- `/dk-implement` takes the first runnable task, does exactly that task, verifies, and stops on a red gate after the
  allowed retries. `--stage` limits it to the current stage; `T012` or `T010-T017` limits it to a range.
- `/dk-build` drives every stage through implement or swarm, reviews the result and closes each stage. It writes
  `memory/build.json` so a dead session resumes.
- `/dk-swarm` runs a wave of independent tasks in parallel worktrees, then merges the wave in order. Conflicts are
  never auto-resolved.

Do not commit, tick `tasks.md` or roll back by hand: `task verify` owns all three. Keep unrelated edits out of the
task; verification can roll a failed attempt back.

## 7. Check and look at it

From the repository root, at any point:

```bash
dkify tasks                 # every task: landed, runnable, or waiting with the reason
dkify graph waves           # the dependency waves
dkify stage status          # current stage and the Next action
dkify report log            # what happened, from .dk/runs/events.jsonl
dkify dashboard --serve --open
```

The dashboard serves on loopback (`--port 0` asks for a free port) and reads the same event log. `Ctrl-C` stops it.

Before merge, run the feature checklist (`/dk-checklist`) and review the final diff, the test evidence and any
pre-merge checklist. `/dk-land` turns leftover work into issues and drives the PR; it requires an authenticated `gh`.

## Set the project's quality bar

Do this once, before the first feature. In the agent, run `/dk-constitution` (Codex: `$dk-constitution`) with the
project's real conventions and constraints. Then confirm the gates in the terminal:

```bash
dkify gates list
dkify config explain gates.preset
dkify config explain gates.extra
dkify gates run
```

`dkify check` validates configuration, sync, tags and contracts; it is **not** a replacement for your tests and
builds. Add `dkify tag add MEMHY` if the project wants the shipped memory/context-hygiene rule, then `dkify sync`
and `dkify tag check`.

## Troubleshooting

| Symptom | Do |
|---|---|
| `dkify: command not found` | `export PATH="$(uv tool dir --bin):$PATH"`, then persist it in your shell profile |
| Agent does not see the skills | `dkify sync`, reload the client, then `dkify doctor` |
| Hooks are not running | approve/trust the repository hooks in the client; Codex: `/hooks` |
| `doctor` reports a missing or unexpected CLI | fix the named prerequisite; do not work around it |
| A stale scaffold after an upgrade | `dkify sync` |
| A task went red | read the gate log `task verify` names, fix the cause, verify again; after the retry limit the task is abandoned, not forced green |
| A legacy `.dk/config.yaml` | use the [3.x migration route](UPGRADING.md#a-project-already-on-dkify-3x-dkconfigyaml-dkmanifestjson) |

## Next

- [GETTING_STARTED.md](GETTING_STARTED.md) — the beta walkthrough and access notes.
- [docs/README.md](docs/README.md) — the full product map and topic guides.
- [UPGRADING.md](UPGRADING.md) — moving an installation, tags, and legacy routes.
- [CONTRIBUTING.md](CONTRIBUTING.md) — working on dkify itself.
