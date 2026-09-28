# Quickstart: 015-app-harness

This quickstart covers two audiences. Part 1 is for a dkify contributor implementing the feature. Part 2 is for an app team adopting it, with dk-data as the pilot.

## 1. Working on the feature (dkify repo)

```bash
cd dkify
uv sync --all-extras                           # or: make setup — creates .dk/.venv
.dk/.venv/bin/pytest -q tests/test_app_harness_*.py   # the feature's suites
.dk/.venv/bin/pytest -q                        # full suite before a PR
.dk/.venv/bin/python -m dkify.schemas --check  # exported schemas match the source
.dk/.venv/bin/dkify tag check                  # [NOLOG], [FROZN]
```

Where things live:

| Concern | Module |
|---|---|
| Model, validation, grammar, CI-skip tokens | `src/dkify/app_harness/{model,validate}.py` |
| Discovery, and plan building with collisions | `src/dkify/app_harness/{discover,plan}.py` |
| Verify | `src/dkify/app_harness/verify.py` and `src/dkify/harness_cli.py` |
| Body resolution (the `app` source) | `src/dkify/command_bodies.py` (`app_body`) |
| Command registry and IDs | `src/dkify/command_registry.py` (`Registry`, `APP_COMMAND_LOCAL_ONLY`), `src/dkify/command_names.py` (`command_id`) |
| App invocation into the ledger | `src/dkify/runtime/invoke.py` (`build`) |
| Pack command ID migration | `src/dkify/scaffold/upgrade_steps.py` (the `pack_command_ids` step), `src/dkify/config/migrate.py` |
| Upgrade and init block steps | `src/dkify/scaffold/upgrade_steps.py`, `init_steps.py` (the `app_harnesses` step) |
| Pruning a vanished harness | `src/dkify/scaffold/refresh.py` (`reconcile_dropped(reconcile_owners=...)`) |

To build a fixture harness in a test, use `tests/app_harness_fixtures.py::make_harness(root, name="dataset", verbs=("onboard","status","doctor","retire"), cli=None)`. It writes `harness.yaml` and one SKILL.md per verb into a `scaffold_factory` project.

## 2. Adopting it in an app (dk-data pilot)

1. Declare the harness.

   ```text
   harness/dataset/
   ├── harness.yaml
   ├── RULES.md
   └── skills/{onboard,status,doctor,retire}/SKILL.md   # each with frontmatter `description:`
   ```

   ```yaml
   name: dataset
   version: 0.1.0
   requires:
     dkify: ">=3.1.0rc1,<4"     # a pre-release needs an explicit pre-release floor
   cli:
     command: ["uv", "run", "dk-data"]
     contract: dk.app-harness-cli.v1
   skills:
     - {verb: onboard, source: skills/onboard/SKILL.md}
     - {verb: status,  source: skills/status/SKILL.md}
     - {verb: doctor,  source: skills/doctor/SKILL.md}
     - {verb: retire,  source: skills/retire/SKILL.md}
   rules: RULES.md
   ```

2. Implement `uv run dk-data --describe --json` so that it prints `{"contract": "dk.app-harness-cli.v1", "commands": [{"name": "..."}]}`.
3. Render the harness, then commit the source and the renders together.

   ```bash
   dkify upgrade            # 12 renders: .claude/skills/dataset-<verb>/, .codex/skills/dataset-<verb>/, .goose/recipes/dataset-<verb>.yaml
   dkify upgrade --check    # exits 0
   git add harness .claude .codex .goose .dk/manifest.json AGENTS.md && git commit
   ```

4. Add the check to CI, in the existing `unit` job:

   ```yaml
   - run: dkify upgrade --check && dkify harness verify
   ```

5. Invoke the commands as `/dataset-onboard` (claude and goose) or `$dataset-onboard` (codex). The ledger, reports and AGENTS.md use the same ID, `dataset-onboard`. App runs stay local: `dkify runs sync` reports them as withheld (`app-command-local-only`).

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `upgrade --check` names `dataset-onboard` renders as stale | SKILL.md changed. Run `dkify upgrade` and commit the renders. |
| verify check (c) fails with status `local` | A render was edited by hand. Move the edit into SKILL.md and run `dkify upgrade --force`, which backs up the file first. |
| `requires.dkify ">=3.1" not satisfied by 3.1.0rc1` | Pre-release semantics. Use `>=3.1.0rc1`. |
| `name "slack" is reserved for a plugin` | Rename the harness directory and its `name` field. |
