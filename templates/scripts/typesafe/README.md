# dk_jev — TypeSafe Jev semantic gate

Shipped by dkify (`templates/scripts/typesafe/`); `dkify upgrade` refreshes this
directory, so local edits here are reported as drift.

A cheap negative filter that runs as the last gate in `.dk/gates.yaml`. It asks
TypeSafe's Jev (via OpenRouter) four literal questions about a task's diff:
does it implement the task, is every change needed, is logic left as a placeholder,
and how complete is it.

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
- **Launcher:** gates.yaml runs `python3 .dk/scripts/typesafe/jev_gate.py`, a
  stdlib-only front for `uv run --script dk_jev.py gate`. It answers `off` without uv,
  and turns "uv not found" or "uv could not start the script" into `on_error`
  (open 0, block 1). It never exits anything but 0 or 1.
- **Log:** `.dk/telemetry/jev/gate.jsonl` in the main checkout (also from dkd worktrees).
- **Cost:** about $0.00003 per task (Jev 1.13, $0.042 per Mtok input).

```
uv run --no-project --with pytest pytest -q .dk/scripts/typesafe
uv run --quiet --script .dk/scripts/typesafe/dk_jev.py calibrate .dk/scripts/typesafe/cases
```
