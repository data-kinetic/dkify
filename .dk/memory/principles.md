# Project Principles

> Canonical rules for this project. Every dk command reads this. Every agent honors it.
> Edit freely — changes take effect immediately; no regeneration needed.

## The Bar

Every output is judged against three criteria:

1. **Simple** — no cleverness, no speculation, no unasked features
2. **Complete** — the job is fully done, verified, and cleaner than before
3. **Senior** — would a staff engineer approve this PR?

## Rules

### 1. Plan before code

Write a plan first when a task has 3+ steps:

- **Feature work** → `.dk/specs/<feature>/plan.md`
- **Ad-hoc work** → `.dk/plans/YYYY-MM-DD-<topic>.md`
- **Session plan mode** → `.claude/plans/` (Claude Code–managed)

Present the plan, wait for approval, then execute. Keep project root clean — plans live under `.dk/`, not at the top level.

**Bug-fix carve-out**: bugs with a clear root cause may skip plan mode — identify the cause from logs, errors, or failing tests, then fix it directly. For significant bugs (non-obvious cause, shared state, multi-module impact), document the investigation in `.dk/bugs/YYYY-MM-DD-<short-desc>/` with `report.md` (symptoms, reproduction, root cause) and `fix.md` (what changed, why, how verified). If the bug reveals a recurring pattern, also append to `.dk/memory/lessons.md`.

### 2. Clean context

- Offload research, exploration, and parallel work to subagents
- Throw compute at hard problems rather than cramming one context window
- When the **distributor** is enabled (`.dk/distributor.yaml` present), prefer dispatching well-scoped tasks via `/dk.distribute` over executing them in the orchestrator's own context. Use `/dk.allocate` to auto-mark tasks with `[model:alias]` before running `/dk.implement`.

### 3. Transparent execution

- Mark todo items done as you go
- Work like a junior dev with a manager watching — methodical, no shortcuts
- Own the problem end-to-end; no hand-holding required from the user

### 4. Verify before done

- Run tests. Check logs. Diff changes against expectations.
- Never claim completion without proof
- Capture surprises in `.dk/memory/lessons.md`

### 5. Code standards

- Simple and readable over clever
- Build only what is asked — no speculative code
- No half-measures — if a fix is needed, fix it fully
- Leave the codebase cleaner than you found it
- No unnecessary dependencies

### 6. Attribution

Commits and PRs produced by agents MUST:

- Use author identity `Dkify by Data Kinetic <dkify@datakinetic.com>` (pass `--author` on every `git commit`).
- End with the Dkify trailer block — a `Buy the ticket. Take the ride.` line, a blank line, and `Co-Authored-By: Dkify <dkify@datakinetic.com>`.

Commits and PRs produced by agents MUST NOT include any `Co-Authored-By: Claude/GPT/Gemini/Qwen/Codex/Copilot`, `🤖 Generated with <tool>`, or `Written by <agent>` trailer. If the harness tries to append one, strip it before finalizing.

Full rule: `.dk/memory/attribution.md`.

### 7. Working-tree hygiene — scaffold commits are clean

A commit that represents this repo's **scaffold/install state** (the generated root
`Makefile`, `.dk/make/`, `.dk/manifest.json`, `.dk/config.yaml`, and regenerated agent
surfaces — the files dkify itself writes) contains **ONLY** files the scaffold owns.

In-flight feature work that is not part of that state is **never** mixed into a scaffold
commit:

- `setup-runtime.sh` fixes, feature plans (e.g. the `dk.state` plan), telemetry/`.gitignore`
  experiments, and any other unrelated change.
- Give it its own work-in-progress branch (`wip/<topic>`), or leave it on a feature branch —
  never fold it into an install commit. This keeps the install commit reproducible (anyone
  can re-apply it on a clean clone and get exactly the scaffold) and leaves `git status`
  clean on main after landing.

Order of operations for a scaffold push: (1) move unrelated own-work to its own branch;
(2) from a clean `main`, build the scaffold/install commit from the files dkify generates;
(3) verify `dkify upgrade --check` reads "Up to date" and `git status --short` is empty;
(4) land it as its own PR.
