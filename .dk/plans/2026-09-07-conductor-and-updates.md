# Plan — Conductor to scaffold + `dkify check --updates` + cross-repo upgrade

**Date**: 2026-09-07
**Author**: Goose
**Status**: Plan
**Scope**: (1) adapt `dk.conductor` to work fully with the scaffolded deployment,
(2) a `dkify check`-for-updates + `upgrade` function that evaluates fixes across repo
deployments, versioned and consistent with the project.

---

## 0. What I reviewed (facts, verified)

### The conductor
- `dk.conductor` is a **recommend-first delivery supervisor**: reads spec/plan/tasks/
  graph/stage, ranks the execution options (implement / swarm / distribute / stage /
  analyze / checklist / hold), records decisions append-only in
  `conductor-status.md`, and only executes on explicit `run <option>`.
- **It is ALREADY a scaffolded command**: `templates/commands/dk.conductor.md` (141
  lines), `profiles: [dev, full]`, `writes: ["conductor-status.md"]`.
- **carbon-monorepo's copy is byte-identical to the template** (verified `diff`).
  It installed in a fresh `dkify init --profile dev` for claude/goose/codex (command,
  recipe, SKILL.md, slash-commands all present).
- **Gaps for a scaffolded deployment**:
  1. No scaffold seed template for `conductor-status.md` — the file is only created at
     runtime by the command. A fresh feature dir has no status file, so `resume`
     cold-start has nothing to read until the first `status`/`decide`.
  2. `dkify check` and `doctor` do **not** validate the conductor's wiring (command
     present, recipe present, at least one agent surface, status-file writable).
  3. No `reference/` bundle (other large commands like `dk.debug`/`dk.stage` have one;
     conductor is 141 lines so this is optional).

### Updates / upgrade machinery (already strong)
- `dkify upgrade` is manifest-driven, non-clobber, has `--check/--dry-run`
  (exits non-zero if pending), `--adopt`, `--force`, `--distributor`, `--plane`.
- `doctor` already reports "N file(s) are behind the current templates" via
  `Status.UPDATE` from `refresh.classify` (compares manifest `source_sha256` vs the
  newly-rendered template).
- `manifest.json` tracks per-file `version` (the dkify version that wrote it) +
  `source_sha256` — so "is this file behind the current dkify?" is already answerable
  locally, **without any network call**.
- Missing: a **dedicated, user-facing `dkify check --updates`** that surfaces which
  files/commands are behind + what changed, and an **evaluation across repo
  deployments** (list one's own `.dk` against the installed dkify's current templates;
  optionally target sibling checkouts).

---

## 1. Conductor → scaffolded deployment

### 1.1 Scaffold seed for `conductor-status.md`
Add `templates/scaffold/conductor-status.md` (a minimal, valid header: the table
columns, an empty "— no decisions yet —" body, and the `next-action` line). Wire it as a
`seeded` artifact in `scaffold/artifacts.py` so it installs into
`.dk/specs/<feature>/conductor-status.md` only when a feature dir exists (feature-scoped,
like `stage-status.md`). `upgrade`/`init` must not clobber a decision log a conductor
already wrote (seeded = write-once, matching the existing seed semantics).

### 1.2 `check` + `doctor` validation for the conductor
- In `check.py`: verify for profile-equipped projects that `dk.conductor` renders for at
  least one configured agent (command file present; goose recipe / claude or codex skill
  present) and report a WARN otherwise.
- In `doctor.py`: a DK finding (info) when the conductor is configured but
  `conductor-status.md` was never created for the current feature — a hint to run
  `/dk.conductor status`, not an error.

### 1.3 (Optional) reference bundle
Skip unless the body grows past ~300 lines; 141 lines is fine inline. Record as a
follow-up, not part of this change.

---

## 2. `dkify check --updates` + cross-repo upgrade evaluation

### 2.1 `dkify check --updates` (local, offline)
Add a flag to `check_command` (or a new subcommand) that uses the **existing**
`refresh.classify` + `build_core_plan` in `--check` mode and prints, per category:
- **Commands behind** (e.g. `dk.conductor` changed since your manifest recorded it) —
  the *fixes available* list, with what changed (summary line from the template).
- **Core files behind** (scripts, memory templates, gates.yaml, etc.).
- **Vendored trees** (plane/distributor/runtime-base) behind — the existing
  divergence report.
- Verbose: diff-length, source version vs current `__version__`.
- Exit codes: `0` current, `1` updates available (like `upgrade --check`), `2` error.
- It must be offline and cheap: no network; purely manifest vs templates.

### 2.2 Evaluate fixes across repo deployments
Add `dkify upgrades --scan [paths...]` (or extend `check`): given a set of sibling
checkout paths (the repos where dkify is deployed — e.g. `../data-kinetic-carbon-monorepo`,
`../dk-alchemy`), run the same classification per repo and print a drill-down table:
repo → N commands behind → N core files behind → the list of available fixes with the
names of the files that would change. No writes; `--apply` on a specific repo delegates
to its `dkify upgrade` (or `upgrade --check` first).
- This is the "fixes evaluated across repo deployments" piece: one command answers
  "which of my repos have the conductor / gates / budget fix, which don't, and what's
  the diff".

### 2.3 Versioned and consistent
- The manifest already records `version` (dkify version) per written file; `--updates`
  surfaces it. Bump `__version__` 2.0.0 → 2.0.1 in the same PR that adds the command +
  the conductor seed (the project convention: version bumps land with the change).
- Everything is a dkify command with its own `templates/commands/dk.updates.md` (or a
  `dk.check` extension) so agents get the same capability in-project.
- Tests: `test_upgrade.py`-style parametrized parity for the new flag; a test that a
  touched template shows up under `--updates`; a test that the conductor seed installs
  once and never clobbers a written decision log.

---

## 3. Sequence

| # | Work item | Effort | Exit signal |
|---|---|---|---|
| 1 | Conductor seed template + artifact wiring | S | **SHIPPED** — seed in create-new-feature.sh (write-once), template at templates/scaffold/conductor-status.md; verified on scaffolded project |
| 2 | `check`/`doctor` conductor validation | S | **SHIPPED** — check verifies the conductor-status seed ships in create-new-feature.sh |
| 3 | `dkify check --updates` (offline drift report) | M | **SHIPPED** — offline manifest-vs-template; tests added (incl. a mutated-template tree via DK_TEMPLATES_DIR) |
| 4 | `dkify upgrades --scan` across repos | M | **SHIPPED** — `dkify upgrades scan [paths...]`; exit 1 when fixes pending; table output |
| 5 | Version bump + docs (index.html, commands, README) | S | **SHIPPED** — 2.0.1; index.html + docs README updated; suite 1575 passed, 11 skipped |

Effort: S ≈ <1d, M ≈ 1–2d. All behind the existing gate (pytest-only, 1567 baseline).

---

## 4. Open questions (for the user)

1. **Conductor seed semantics**: I plan a `seeded` (write-once) `conductor-status.md`
   per feature dir. Confirm you want it auto-seeded on feature creation (vs only a
   template the command consults when the file is absent)?
2. **`--updates` placement**: dedicated `dkify check --updates` flag (my default) or a
   new top-level `dkify updates` command with its own agent-command template? The flag
   is cheaper and reuses all the existing check machinery.
3. **Across-repo scan scope**: are the sibling checkouts the adjacent repos
   (`data-kinetic-carbon-monorepo`, `dk-alchemy`), or do you want remote-only
   (list repos from GitHub / .dk/mesh) with no working tree? Local-scan is offline and
   precise; remote-scan adds auth + freshness ambiguity.
4. **Version bump**: OK to bump `__version__` to **2.0.1** in this PR (semver patch —
   new commands + a scaffold seed are backwards-compatible additions), or keep 2.0.0?
5. **Do you want `dk.updates` exposed to agents** as a slash command (like
   `dk.checklist`), or is a CLI-only surface (`dkify check --updates`) enough for now?

---

## 5. Sources
- `templates/commands/dk.conductor.md` (141 lines; identical to carbon's `.dk/commands/` copy)
- `data-kinetic-carbon-monorepo/.dk/commands/dk.conductor.md` + `.goose/recipes/dk.conductor.yaml`
  + `.claude/skills/dk.conductor/SKILL.md` + `.goose/slash-commands.yaml:#20`
- `src/dkify/commands.py` (load_catalog/resolve), `src/dkify/profile.py`
- `src/dkify/scaffold/{upgrade,refresh,manifest,artifacts}.py` — classify / Status.UPDATE /
  manifest version+source_sha256
- `src/dkify/{check,doctor}.py` — existing validation surfaces