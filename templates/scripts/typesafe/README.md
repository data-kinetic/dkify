# dk_jev — TypeSafe Jev semantic gate

Shipped by dkify (`templates/scripts/typesafe/`); `dkify upgrade` refreshes this
directory, so local edits here are reported as drift.

A cheap negative filter that runs as the last gate in `.dk/gates.yaml`. It splits a
task's diff into files and asks TypeSafe's Jev (via OpenRouter), in one call:

- `implements` (noul) and `completeness` (choice) over all the changes;
- `scope_Fn` (noul), for each file the task row does **not** list: does it serve the task?
- `stub_Fn` (noul), for every file: does it add stub code where working logic is asked for?

Which files the task lists (`listed_in_task`) is decided in code, from the backticked
paths of the task row; Jev is never asked. Listed files get no scope question.

**Verdict** (every number in `THRESHOLDS` in `dk_jev.py`):

| decision | when |
|---|---|
| `fail` | `implements` < 0.15 (unless Jev is confident the work is `partial`), or any `stub_Fn` ≥ 0.85 |
| `uncertain` | `implements` < 0.80; any unlisted file with `scope` < 0.30 (`unlisted and not for this task: <paths>`); any `stub_Fn` ≥ 0.30; `completeness` not `complete` or its confidence < 0.60 |
| `pass` | none of the above. An unlisted file with `scope` in [0.30, 0.70) adds a `notes` entry (`unlisted, relation unclear: <paths>`) and does not hold the task |

Reasons and notes name files.

**Why per file** (v2, replacing four whole-diff questions). On 40 DK-OS-v3 tasks, the
whole-diff questions gave 30 `uncertain` and 4 `pass`, and 6 docs tasks were never
reviewed because their `.dk/**` deliverables were filtered out. The per-file questions
gave 15 `uncertain` and 25 `pass` at the same cost per call — 10 of those 15 only for an
unlisted file whose relation was unclear, which is now a note on a pass.

**What is reviewed.** Every file except pipeline state (`.dk/`, `.claude/`, `.goose/`),
lockfiles (`*.lock`, `*lock.json`, `pnpm-lock.yaml`, `yarn.lock`, `go.sum`) and minified
assets — and a file the task row lists is never dropped, so a docs task's `.dk/specs/**`
deliverable is reviewed.

**Question budget.** Jev takes at most 64k tokens of questions per call. Past that
(hundreds of files), the per-file questions are kept by priority: scope questions for
unlisted files first, then stub questions for the largest code files. The rest are
listed in the row's `skipped_questions` and named in `notes`.

- **Never an approver.** `pass` means "no negative signal". In the live walk Jev
  passed work the LLM judge rightly rejected, and caught scope creep the judge missed.
- **Modes:** `off` (no API call), `shadow` (log only, default), `enforce` (exit 1 on a
  confident fail; uncertain and partial go to the reviewer).
- **Settings** (per key): `DK_JEV_*` env, then the `jev:` block of `.dk/config.yaml`,
  then defaults. Toggle with `dkify config set jev.mode off|shadow|enforce`; `dkify init`
  writes the block (`--jev` picks the mode) and `dkify upgrade` backfills it. The
  prototype's interim `.dk/jev.yaml` is no longer read — `dkify upgrade` migrates it.
- **Key:** `OPENROUTER_API_KEY`, from the environment or `.env.local`. Missing, the gate
  fails open (or blocks, with `on_error: block`); `dkify check` warns unless mode is off.
  While Jev is on, `.env.example` names the key (`dkify init` writes it, `dkify upgrade`
  backfills it); `dkify config set jev.mode off` turns the gate off and needs no key.
- **Launcher:** gates.yaml runs `python3 .dk/scripts/typesafe/jev_gate.py`, a
  stdlib-only front for `uv run --script dk_jev.py gate`. It answers `off` without uv,
  and turns "uv not found" or "uv could not start the script" into `on_error`
  (open 0, block 1). It never exits anything but 0 or 1.
- **Log:** `.dk/telemetry/jev/gate.jsonl` in the main checkout (also from dkd worktrees).
  Each row's `decision` is one of `pass`, `fail`, `uncertain` (Jev answered), `error`
  (Jev unreachable or the call failed), `skipped_too_large` (see below) or `skipped`.
  A reviewed row also has `reasons`, `notes`, `answers` (keyed `implements`,
  `completeness`, `scope_Fn`, `stub_Fn`), `files` (`{"F1": path, …}`, to read the
  per-file answers), `listed` and `unlisted` (paths), `questions` (how many were asked)
  and `skipped_questions` (keys dropped by the question budget).
- **Size budget:** the diff is cut to 40k chars (20k tokens at a pessimistic 2 chars per
  token, under jev-1.13's 32k context), per file: every file keeps its header and the head
  and tail of its hunks. When something is cut, the state carries a `note` saying what the
  elision marker means. If Jev still answers `400 max_tokens_exceeded`, the gate retries
  once at a quarter of that (`retried: true` in the row). A second overflow is logged as
  `skipped_too_large`, not as an outage, and prints `jev: skipped_too_large — …`;
  `on_error` still decides the exit code (open 0, block 1).
- **Cost:** about $0.00003 per task (Jev 1.13, $0.042 per Mtok input).

```
uv run --no-project --with pytest pytest -q .dk/scripts/typesafe
uv run --quiet --script .dk/scripts/typesafe/dk_jev.py calibrate .dk/scripts/typesafe/cases
```
