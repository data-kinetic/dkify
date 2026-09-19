# Context — 009-config-state-authority

**Opened:** 2026-09-19
**Repo:** dkify (implementation home)
**Sibling specs:** [010-runtime-split](../../010-runtime-split/), and the pack
harness catalog kit that currently lives in `hydrogen/.dk/specs/001-pack-harness-catalog`
(research-only there; see its B001).

## Why this exists

Two defects share one root cause, and both were observed in a real project on
2026-09-19 rather than reasoned about.

1. **A rename broke a pipeline and no validator noticed.** `dkify upgrade` to
   2.5.1 renamed commands `dk.<verb>` -> `dk-<verb>`. It rewrote the rendered
   agent surfaces, `.dk/config.yaml` and `.dk/manifest.json`. It did not rewrite
   `.dk/pipelines/auto.yaml`, which is project-owned and names commands.
2. **Task state and run state disagree, routinely.** One is markdown under git,
   the other is SQLite that git ignores, and the join between them is a batch
   reprojection almost nothing calls.

Neither is a bug in a module. Both are the absence of a layer.

## Verified evidence (2026-09-19, against installed dkify 2.5.1)

### Config

- `config.py` is **105 lines** and owns exactly one file. Its own docstring
  claims "one reader, one writer, one place the defaults are stated" — true of
  `.dk/config.yaml`, and of nothing else.
- **31 modules** outside `templates/` call `yaml.safe_load` directly.
  22 import `dkify.config`.
- **16 config files** are referenced from code under `.dk/`: `config.yaml`,
  `gates.yaml`, `models.yaml`, `tags.yaml`, `routing.yaml`, `prices.yaml`,
  `secrets.yaml`, `distributor.yaml`, `extensions.yml`, `plane-bindings.yaml`,
  `pipelines/auto.yaml`, `integrations/plane/map.yaml`,
  `debug-e2e-config.json`, `debug-sweep-config.json`, `manifest.json`,
  `credentials.json`.
- `read_config()` returns a bare `dict`. Callers chain `.get()`. No schema, no
  types, no layering, no env override, no `dkify config` verb.

### The rename break, precisely

- `command_names.py` (new in 2.5.1) provides `normalize_command()`
  (`dk.x` -> `dk-x`) and `to_v1_command()` (back to dotted for the v1 wire).
- It is applied in exactly two modules: `runs_cli.py:33` and `commands.py:54,58`.
- `pipeline/auto.py:149` builds `Phase(command=str(entry["command"]))` from
  `.dk/pipelines/auto.yaml` **without normalizing**.
- Downstream compares dashed literals: `auto.py:345, 358, 359, 365, 435, 461`.
- Consequence with a dotted `auto.yaml`: `auto.py:358` gives specify
  `feature or ""` instead of the brief; the clarify body injection at `:365`
  never fires; the specify-resume guard at `:345` never fires.
- **Neither validator catches it.** Reproduced on 2026-09-19: with a dotted
  `auto.yaml` in place, `dkify check` reported `120/120 checks passed` and
  `dkify doctor` reported `0 to fix, 0 to look at`. `doctor.py` contains no
  reference to `pipelines/auto.yaml` or to command-name resolvability.

### Dead config that ships as a documented capability

- `.dk/extensions.yml` documents `hooks: { after_specify: { command: git.commit } }`.
  Nothing parses it. `check.py:190` only asserts the file exists;
  `scaffold/artifacts.py:46` lists it as seeded. There is no reader.
- `tags.yaml` `applies_to:` is parsed into the model at `tags/model.py:278`
  and read nowhere.

### State authority

- `store/work.py:1` — "Refresh work_items from tasks.md, stage-status.md, and
  sqlite runs." Markdown is authority for task state.
- `docs/unified-runtime.md:3` — "SQLite is the local run authority."
  SQLite is authority for run state.
- `ingest_work()` has **two call sites, both in `store/cli.py` (:99, :138)**.
  Nothing in `pipeline/implement.py`, `swarm.py` or `auto.py` calls it, so the
  read model is stale by default.
- `.gitignore` excludes `.dk/runs/` and `.dk/dkify.sqlite`. `tasks.md` is
  committed. Task state travels by git; run state travels by HTTP sync to
  Carbon. There is no transaction, and no shared identity, between them.
- Observed symptom, recorded independently in the hydrogen kit's
  `memory/blockers.md` B001: "`dkify implement status` reports 64 pending tasks
  because the ledger counts unticked rows."

## Constraints carried from dkify

- No new runtime dependency without a stated trade. `jsonschema` is dev-only;
  manifest validation is hand-rolled and stays that way.
- `additionalProperties: false` on manifests — a typo must be louder than silence.
- One interpreter: `.dk/.venv`.
- Secrets never under `.dk/`.
- The v1 wire contract is frozen. `dk.run.sync.v1` and `dk.execution.v1` keep
  dotted command ids via `to_v1_command()`. This spec does not touch the wire.
