# Quickstart — working on `002-conductor-finalization`

> Set up, verify, and exercise the conductor finalization locally.
> For a developer (human or agent) who has **not** worked in this repo before.

## 1. Prerequisites

- Python ≥ 3.11
- [`uv`](https://docs.astral.sh/uv/) — the repo is uv-managed (`uv.lock` at root)
- git (the tests create and drive throwaway repos)
- `git` config is not required: tests set per-repo user.name/email themselves

## 2. Get the environment working

```bash
cd /Users/nick/Code/dkify
uv sync                              # installs the dkify package + dev deps
uv run pytest -q tests/test_graph.py tests/test_commands_catalog.py   # smoke: ~1 min
```

Baseline expectation: **128 passed** in the five files this feature touches
(`test_implement_engine.py`, `test_graph.py`, `test_commands_catalog.py`,
`test_goose.py`, `test_check.py`) — verified 2026-09-08, before any change.

## 3. Where the work lives

| Piece | Files |
|-------|-------|
| G1/G2/G3/G5 core | `src/dkify/pipeline/implement.py`, `src/dkify/pipeline/gitops.py`, `src/dkify/ledger/schema.py`, `src/dkify/runtime/invoke.py`, `src/dkify/implement_cli.py` |
| G4 (context injection) | `src/dkify/pipeline/implement.py` (no adapter changes) |
| G6 (declared edges) | `src/dkify/graph/` — **tests + docs only** (parse/order already exist) |
| Registration | `templates/commands/dk.conductor.md` (exists), rendered recipe `.goose/recipes/dk.conductor.yaml` |
| Docs | `templates/commands/dk.implement.md`, `templates/scaffold/tasks-template.md`, `docs/user-guide/implement.md` |
| Tests | `tests/test_implement_engine.py` (FR-015), `tests/test_graph.py` (G6), `tests/test_goose.py` + `tests/test_commands_catalog.py` (FR-012/13) |

Read before starting:

- `.dk/memory/principles.md` — **simple, complete, senior**, plan before code, verify
  before done
- `.dk/memory/lessons.md` — two prior failures (B001/B002) teach the no-op-commit
  hazards this feature's G3 guards
- `.dk/specs/002-conductor-finalization/research.md` — R1–R10 are the code-level
  answers to the spec's clarifications

## 4. Fast feedback loops

```bash
# The core suite for this feature (fast, no network):
uv run pytest tests/test_implement_engine.py tests/test_graph.py -q

# One new test, red-green:
uv run pytest tests/test_implement_engine.py::test_deferred_task_with_a_diff_is_committed -q

# Full suite (CI parity) — run before finishing:
uv run pytest -q

# Schema drift gate: after widening the Outcome union, REGENERATE the committed schema:
uv run python -m dkify.schemas            # then commit schemas/dk.run.v1.json with the change
```

## 5. Exercises (what "done" looks like interactively)

Create a scratch project and drive the pipeline by hand:

```bash
SCRATCH=/tmp/dk-conductor-sandbox && rm -rf "$SCRATCH" && mkdir -p "$SCRATCH"
cd "$SCRATCH" && git init -b main && uv run --project /Users/nick/Code/dkify \
  dkify init demo --ai goose --profile dev --no-git --distributor off
# → a real .dk/ with commands, memory, gates, specs, .goose/recipes/
```

1. **Catalog registration (FR-012/FR-013)**: `dkify profile show` lists `dk.conductor`;
   `dkify check` reports no missing `dk.conductor` files (recipe included).
   `ls .goose/recipes/ | grep conductor` → `dk.conductor.yaml` exists.
2. **G6 waves (US-6)**: put two tasks in `.dk/specs/<f>/tasks.md`, one with
   `[needs:T001]`; `dkify graph build && dkify swarm plan` — T001 appears in an earlier
   wave than T002.
3. **G1 deferred-diff (US-1)**: run `dkify implement run --task T00X` against a fake
   agent; record `deferred`; confirm `git log` shows the code commit, `tasks.md` row
   still `[ ]`, and the ledger holds `deferred` + `commit_sha`.
4. **G5 interrupted batch (US-5)**: interrupt a multi-task run (Ctrl-C); confirm the
   parent record reads `interrupted` and the CLI prints the resume line; re-run the
   same `--task` list and watch landed tasks skipped.

## 6. Before you finish

1. `uv run pytest -q` — full suite green (CI runs 3.11/3.13/3.14 + wheel-install +
   scaffold e2e; Docker-gated tests are `live`-marked and skip locally).
2. `dkify check` on **this repo** — no `[red]MISSING[/red]` entries for `dk.conductor`.
3. Commit with the project's attribution: author
   `Dkify by Data Kinetic <dkify@datakinetic.com>`, Dkify trailer block, no
   third-party tool trailers (`.dk/memory/attribution.md`).
4. Run `/dk.tasks` to generate the task breakdown from `plan.md`, then note any
   surprise in `.dk/memory/lessons.md`.