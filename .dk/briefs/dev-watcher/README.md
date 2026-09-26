# dev-watcher brief

Capturing detailed, agent-readable feedback from dkify runs during development: for filing issues, for review logs, and for waking a controller when something settles.

| File | What it is |
|---|---|
| `00-plan.md` | The plan: capture bundle per run, `dkify watch`, `dkify capture issue`, `dkify capture log`, MCP/`--json` surfaces, retention. Four phases, tests that define done, 5 open questions. |
| `01-emit-map.md` | Evidence: every emit dkify makes today (ledger, run dirs, gates, telemetry, Jev, SQLite, hooks, MCP) with file:line, consumers and retention, plus the 15 gaps. |
| `02-watch.sh` | The PR watcher shell used in the maintenance session (polls `gh pr checks`, one block per settled head, Bugbot findings per commit). The prototype for `dkify watch pr`. |
| `03-watch-output-samples.md` | Seven real watcher outputs from that session, verbatim, including the one that surfaced findings on non-head commits. |
| `04-round-protocol.md` | The controller / implementer / reviewer / watcher loop and merge gate as practised across ~20 fix rounds, and how each practice maps to a plan item. |

Related: `../v3-optimization-plugs-flows/` (scaffold footprint, plugins/harnesses, clean-up). Phases P0–P1 of this plan are independent of that work and fit the 3.0.x hygiene batch.
