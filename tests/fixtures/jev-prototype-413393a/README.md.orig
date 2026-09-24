# dk_jev — TypeSafe Jev semantic gate

A cheap negative filter that runs as the last gate in `.dk/gates.yaml`. It asks
TypeSafe's Jev (via OpenRouter) four literal questions about a task's diff:
does it implement the task, is every change needed, is logic left as a placeholder,
and how complete is it.

- **Never an approver.** `pass` means "no negative signal". In the live walk Jev
  passed work the LLM judge rightly rejected, and caught scope creep the judge missed.
- **Modes:** `off` (no API call), `shadow` (log only, default), `enforce` (exit 1 on a
  confident fail; uncertain and partial go to the reviewer).
- **Settings** (per key): `DK_JEV_*` env > `dkify config get jev.<key>` > `.dk/jev.yaml`
  > defaults. Toggle with `dkify config set jev.mode off` once dkify ships the `jev:`
  block; until then edit `.dk/jev.yaml`.
- **Log:** `.dk/telemetry/jev/gate.jsonl` in the main checkout (also from dkd worktrees).
- **Cost:** about $0.00003 per task (Jev 1.13, $0.042 per Mtok input).

```
uv run --no-project --with pytest --with 'typesafe-sdk>=0.7.1' pytest -q .dk/scripts/typesafe
uv run --quiet --script .dk/scripts/typesafe/dk_jev.py calibrate .dk/scripts/typesafe/cases
```
