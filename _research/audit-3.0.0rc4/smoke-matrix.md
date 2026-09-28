# dkify 3.0.0rc4 smoke matrix (2026-09-28)

Binary: /Users/nick/Code/dkify/.dk/.venv/bin/dkify (editable, stale 2.5.1 metadata, **ruamel.yaml missing**). HOME=scratch/home, DK_API_BASE=http://127.0.0.1:9.

## 1. init

| project | flags | rc | wall | result |
|---|---|---|---|---|
| a empty | --no-interactive --no-runtime | 1 | 0.31s | TRACEBACK sparse_migrate.convert:100 `ValueError: comment-preserving YAML rendering refused; original retained`; leaves partial .dk/ (config.yaml, sqlite, dirs) so retry says '.dk/ already exists. Use --force' |
| a empty | + --profile minimal / --distributor off / --force / --ai claude,codex,goose / --jev off --no-github-ci | 1 | ~0.3s | same crash; no flag works around it |
| a empty | PYTHONPATH=ruamel.yaml | 0 | 0.50s | OK, 97 files |
| b node | --no-interactive --no-runtime | 1 | 0.29s | same crash |
| b node | PYTHONPATH=ruamel.yaml | 0 | 0.45s | OK, 97 files |
| c python | --no-interactive --no-runtime | 0 | 0.41s | OK, 97 files (summary says 'Created 44 files'; 'Project: .') |
| c2 python | --no-interactive (runtime) | 0 | 9s | OK; .dk/.venv with ruff/mypy/pytest + project editable |
| d empty | uv-tool dkify (~/.local/bin, 3.0.0rc4, has ruamel) | 0 | 0.58s | OK — crash is venv-specific |

Root cause: pyproject declares `ruamel.yaml>=0.18.6,<0.20`, but .dk/.venv has an editable dkify installed with 2.5.1 metadata that predates it. render_yaml degrades to a plain write with a stderr warning; convert() (called only for non-python stacks, init_steps.py:505) treats any warning as fatal.

## 2. Commands (project c, round 1)

| # | command | rc | s | outcome |
|---|---|---|---|---|
| 1 | `dkify --version` | 0 | 0.15 | OK — dkify v3.0.0rc4 |
| 2 | `dkify --help` | 0 | 0.17 | OK — ╰─────────────────────────────────────────────────────────────────────────────── |
| 3 | `dkify check` | 1 | 0.47 | FAIL-expected: 3 gates FAIL because --no-runtime left no .dk/.venv (doctor calls same thing WARN) |
| 4 | `dkify check --verbose` | 1 | 0.48 | same as check |
| 5 | `dkify doctor` | 0 | 1.54 | OK — 0 to fix, 3 to look at (-v for detail) |
| 6 | `dkify doctor --verbose` | 0 | 1.47 | OK — 0 to fix, 3 to look at |
| 7 | `dkify doctor --deprecations` | 0 | 0.16 | OK — packs/__init__.py: The standalone pack-add flow is scheduled for removal in 4.0. |
| 8 | `dkify upgrade --check` | 0 | 0.95 | OK — Up to date. |
| 9 | `dkify upgrade --check --diff` | 0 | 0.99 | OK — Up to date. |
| 10 | `dkify migrate --check` | 0 | 0.19 | OK — `dkify upgrade` is the command for ongoing updates. |
| 11 | `dkify configure --list` | 0 | 1.45 | OK — change dkify config set jev.on_error <open/block> |
| 12 | `dkify configure --list --json` | 0 | 1.29 | OK — } |
| 13 | `dkify upgrades scan` | 0 | 1.36 | OK — run `dkify upgrades scan --verbose` for details, or `dkify upgrade --check` insi |
| 14 | `dkify upgrades scan --json` | 0 | 1.3 | OK — } |
| 15 | `dkify agents list` | 0 | 0.19 | OK — Everywhere else dkify enforces it around the run, and a timeout is the hard stop |
| 16 | `dkify agents conformance` | 0 | 0.35 | OK — 3 agent(s) conform. |
| 17 | `dkify agents plan claude dk-specify --arguments demo` | 0 | 0.25 | OK — claude -p '<6355 chars>' --output-format json --dangerously-skip-permissions |
| 18 | `dkify auth status` | 1 | 0.16 | OK (not logged in, correct) |
| 19 | `dkify auth token --quiet` | 1 | 0.2 | OK-ish: rc=1 silent (not logged in) |
| 20 | `dkify secrets status` | 1 | 0.18 | OK: no secrets.yaml yet (clear message) |
| 21 | `dkify secrets check` | 1 | 0.18 | OK: same |
| 22 | `dkify secrets init` | 0 | 0.19 | OK — Fill in each `why`, and check `secret:` — it decides what may be rendered. |
| 23 | `dkify secrets sync --dry-run` | 1 | 0.19 | OK: no store declared |
| 24 | `dkify fleet watch --offline --list` | 0 | 0.14 | OK — uncommitted |
| 25 | `dkify fleet watch --offline` | 1 | 0.3 | OK: 3 findings, rc=1 by design |
| 26 | `dkify fleet baseline --offline` | 1 | 0.18 | OK: unconfirmed, no manifest configured |
| 27 | `dkify fleet stability --offline` | 1 | 0.29 | MISLEADING: 'git rev-list failed (exit 128)' on a valid repo with commits but no upstream |
| 28 | `dkify fleet schedule` | 2 | 0.2 | USAGE: requires --manifest (rc=2) |
| 29 | `dkify fleet prepare-artifact --help` | 0 | 0.18 | OK — ╰─────────────────────────────────────────────────────────────────────────────── |
| 30 | `dkify auto show` | 0 | 0.21 | OK — └───┴────────────┴──────────┴───────────────────────────────────────┘ |
| 31 | `dkify auto status` | 0 | 0.22 | OK — No pipeline runs recorded. |
| 32 | `dkify auto run --dry-run` | 2 | 0.21 | USAGE: --agent required even for --dry-run; brief arg missing |
| 33 | `dkify implement status` | 0 | 0.19 | OK — 001-demo-feature — 3 pending task(s) |
| 34 | `dkify implement advise` | 1 | 0.18 | ORDER: needs graph build first (clear msg); OK in round 2 |
| 35 | `dkify implement next --help` | 0 | 0.17 | OK — ╰─────────────────────────────────────────────────────────────────────────────── |
| 36 | `dkify implement begin --task T001 --agent claude` | 1 | 0.26 | TRACEBACK: RefinementRequired raised uncaught (full rich traceback) instead of clean error; message itself is actionable |
| 37 | `dkify implement status` | 0 | 0.19 | OK — 001-demo-feature — 3 pending task(s) |
| 38 | `dkify implement abandon --reason smoke` | 0 | 0.17 | OK — No open interactive run. |
| 39 | `dkify implement status` | 0 | 0.18 | OK — 001-demo-feature — 3 pending task(s) |
| 40 | `dkify swarm plan` | 1 | 0.18 | ORDER: needs graph build (clear msg); OK in round 2 |
| 41 | `dkify tag list` | 0 | 0.17 | OK — hard: refused at the point of spending. scored: measured afterwards from the run |
| 42 | `dkify tag check` | 2 | 0.19 | MISLEADING-ish: rc=2 'zero tag checks ran' on a fresh project with no active tags |
| 43 | `dkify tag check --json` | 2 | 0.2 | same |
| 44 | `dkify tag render` | 0 | 0.19 | OK — updated .dk/memory/tags.md |
| 45 | `dkify tag migrate --dry-run` | 0 | 0.18 | OK — Replace each `manual` with a real check: dkify tag check --lint |
| 46 | `dkify context refresh` | 0 | 0.21 | OK — unchanged AGENTS.md |
| 47 | `dkify namespace show` | 1 | 0.14 | ERROR: no ~/.dk/namespace.yaml; points to 'section 4.2 of the agent-naming plan' (a doc users don't have) |
| 48 | `dkify namespace name --focus smoke` | 1 | 0.28 | TRACEBACK: rich MarkupError printing the registry snippet (path in [..] parsed as markup). This is the command AGENTS.md tells every agent to run |
| 49 | `dkify namespace roster` | 0 | 0.24 | OK — No live agent sessions (or no `claude` on PATH). |
| 50 | `dkify namespace ledger` | 0 | 0.14 | OK — No records in /private/tmp/claude-501/-Users-nick-Code-dkify/9780b867-04a5-4305- |
| 51 | `dkify namespace resolve` | 1 | 0.31 | TRACEBACK: same MarkupError as namespace name |
| 52 | `dkify namespace check dk/x/smoke` | 0 | 0.15 | OK — dk/x/smoke — registered and within budget. |
| 53 | `dkify namespace owns .dk/config.yaml` | 2 | 0.15 | SILENT: rc=2 with no output (documented 'unknown', but nothing printed) |
| 54 | `dkify namespace record done --ref smoke1 --name dk/x/smoke` | 0 | 0.15 | OK — 2026-09-28T18:08:30Z done [smoke1] dk/x/smoke |
| 55 | `dkify graph build` | 0 | 0.18 | OK — .dk/graph/graph.json — 3 task(s), 3 declared dependency(ies), 0 inferred conflic |
| 56 | `dkify graph build --check` | 0 | 0.22 | OK — Graph is up to date. |
| 57 | `dkify graph waves` | 0 | 0.21 | OK — 3 task(s) in 3 wave(s) |
| 58 | `dkify graph waves --json` | 0 | 0.19 | OK — [["T001"], ["T002"], ["T003"]] |
| 59 | `dkify graph critical-path` | 0 | 0.18 | OK — 3 deep: T003 <- T002 <- T001 |
| 60 | `dkify graph cycles` | 0 | 0.2 | OK — No cycles. |
| 61 | `dkify graph orphans` | 0 | 0.2 | OK — All 3 task(s) declare a file or a dependency. |
| 62 | `dkify graph why T002` | 0 | 0.19 | OK — src/x/greet.py |
| 63 | `dkify graph blast-radius src/x/greet.py` | 0 | 0.17 | OK — T003 Write tests for greet |
| 64 | `dkify graph declarations` | 0 | 0.17 | OK — Every row that declares code declares its tests, and every new package its manif |
| 65 | `dkify graph render` | 0 | 0.17 | OK — task_001_demo_feature_T002 --> task_001_demo_feature_T003 |
| 66 | `dkify graph render --format mermaid` | 0 | 0.16 | OK — task_001_demo_feature_T002 --> task_001_demo_feature_T003 |
| 67 | `dkify graph triage` | 0 | 0.17 | OK — Use graph refine <intent-id> to enter specify → clarify → plan → tasks. |
| 68 | `dkify graph adopt --help` | 0 | 0.18 | OK — ╰─────────────────────────────────────────────────────────────────────────────── |
| 69 | `dkify profile show` | 0 | 0.19 | OK — dkify profile set <minimal/dev/full> · dkify profile add/remove <command> |
| 70 | `dkify profile add dk-plane` | 0 | 0.21 | OK — dkify upgrade |
| 71 | `dkify profile remove dk-plane` | 0 | 0.2 | OK — dkify upgrade |
| 72 | `dkify profile set dev` | 0 | 0.21 | OK — dkify upgrade |
| 73 | `dkify commands show dk-specify` | 0 | 0.19 | OK — You **MUST** consider the user input before proceeding (if not empty). |
| 74 | `dkify commands show dk-specify --source` | 0 | 0.21 | OK — You **MUST** consider the user input before proceeding (if not empty). |
| 75 | `dkify config validate` | 0 | 0.63 | OK — 8 file(s) resolve. |
| 76 | `dkify config get distributor.mode` | 0 | 0.29 | OK — on |
| 77 | `dkify config explain distributor.mode` | 0 | 0.3 | OK — env DK_DISTRIBUTOR_MODE |
| 78 | `dkify config set jev.mode off` | 0 | 0.32 | OK — .dk/config.yaml jev.mode: 'shadow' -> 'off' |
| 79 | `dkify config get jev.mode` | 0 | 0.29 | OK — off |
| 80 | `dkify mcp tools` | 0 | 0.15 | OK — args: feature, pending_only |
| 81 | `dkify mcp tools --call dk_tasks` | 0 | 0.17 | OK — } |
| 82 | `dkify mesh status` | 1 | 0.17 | rc!=0: mesh.mode is 'off' — `dkify mesh init --mode on-local` to enable it |
| 83 | `dkify mesh check` | 1 | 0.18 | rc!=0: mesh.mode is 'off' — `dkify mesh init --mode on-local` to enable it |
| 84 | `dkify mesh publish --notes smoke` | 1 | 0.18 | rc!=0: mesh.mode is 'off' — `dkify mesh init --mode on-local` to enable it |
| 85 | `dkify mesh prune --dry-run` | 1 | 0.18 | rc!=0: mesh.mode is 'off' — `dkify mesh init --mode on-local` to enable it |
| 86 | `dkify mesh migrate --dry-run --to on-local` | 1 | 0.17 | ERROR: only --to http supported (help doesn't say) |
| 87 | `dkify distributor status` | 0 | 0.62 | OK — bootstrap with bash .dk/scripts/bash/distributor-bootstrap.sh or dkify distribut |
| 88 | `dkify distributor status --brief` | 0 | 0.62 | OK — distributor: on (5 aliases, 1 providers) · missing env: OPENROUTER_API_KEY · ven |
| 89 | `dkify distributor check` | 0 | 0.62 | OK — · env var unset: OPENROUTER_API_KEY |
| 90 | `dkify distributor drift` | 2 | 0.86 | SKIPPED-NETWORK-ish: needs OpenRouter catalogue, fails cleanly |
| 91 | `dkify distributor report` | 1 | 0.21 | ORDER: needs distributor bootstrap; OK after |
| 92 | `dkify distributor route --task T002` | 1 | 0.22 | same |
| 93 | `dkify distributor allocate` | 1 | 0.22 | same |
| 94 | `dkify distributor run --dry-run` | 2 | 0.33 | ERROR: --dry-run refuses on dirty tree (dry-run should not care) |
| 95 | `dkify distributor run --estimate` | 0 | 0.99 | OK — · prices hand-verified 2026-09-22 (6 days ago) |
| 96 | `dkify distributor prune-telemetry --keep-days 30` | 0 | 0.18 | OK — pruned 0 run records older than 30 days |
| 97 | `dkify distributor bootstrap` | 0 | 22.9 | OK but SLOW: 22.9s, builds ~/.dk/runtimes venv (network pip) |
| 98 | `dkify distributor disable` | 0 | 0.21 | OK — distributor: off |
| 99 | `dkify distributor enable` | 0 | 0.18 | OK — distributor: on |
| 100 | `dkify services status` | 0 | 0.18 | OK — └──────────────┴──────────────────────────────────────────────────────────────── |
| 101 | `dkify pack list` | 0 | 0.22 | OK — `dkify pack info <slug>` for the full manifest |
| 102 | `dkify pack info gtm` | 0 | 0.21 | OK — runtime gtm |
| 103 | `dkify pack validate --shipped` | 0 | 0.22 | OK — ok pitch |
| 104 | `dkify pack refresh --all --check` | 0 | 0.26 | OK — kept: 0 (yours) |
| 105 | `dkify pack new smokepack` | 0 | 0.18 | BUG: `pack new` wrote the skeleton into the dkify source tree (/Users/nick/Code/dkify/templates/packs/smokepack), not the project, whatever the cwd, with no warning (help: 'under templates/packs/<name>/ for authoring'). On a uv-tool install this would write into site-packages. Removed by me |
| 106 | `dkify telemetry status` | 0 | 0.2 | OK — entries 0 |
| 107 | `dkify telemetry preview smoke` | 1 | 0.2 | OK: no such run |
| 108 | `dkify telemetry audit smoke` | 1 | 0.23 | OK: no such run |
| 109 | `dkify telemetry disable` | 0 | 0.2 | OK — Telemetry disabled for all sinks; pending deliveries retained. |
| 110 | `dkify store status` | 0 | 0.19 | OK — tasks.md and the store agree |
| 111 | `dkify store init` | 0 | 0.18 | OK — store /private/tmp/claude-501/-Users-nick-Code-dkify/9780b867-04a5-4305-9a15-2e0 |
| 112 | `dkify store migrate` | 0 | 0.18 | OK — schema version 2 |
| 113 | `dkify store ingest` | 0 | 0.19 | OK — 3 row(s) backfilled |
| 114 | `dkify store remaining` | 0 | 0.18 | OK — └──────────────────┴──────┴───────┴──────────────┴───────┘ |
| 115 | `dkify store errors` | 0 | 0.19 | OK — no errors recorded |
| 116 | `dkify store query "select name from sqlite_master where type='table' limit 5"` | 0 | 0.18 | OK — └───────────────────┘ |
| 117 | `dkify store recover` | 0 | 0.21 | OK — invalid: 0 |
| 118 | `dkify store repair` | 0 | 0.18 | OK — repaired: 0 |
| 119 | `dkify store reconcile 001-demo-feature T001 --done --reason smoke` | 2 | 0.22 | USAGE: --actor required |
| 120 | `dkify models scorecard` | 0 | 0.17 | OK — no scores yet — `dkify models review` |
| 121 | `dkify models schedule` | 0 | 0.19 | OK — Linux: a systemd user timer with `dkify models review --dry-run` |
| 122 | `dkify routing preview dk-specify` | 2 | 0.2 | USAGE: --agent required |
| 123 | `dkify runs list` | 0 | 0.19 | OK — └─────┴─────────┴───────┴─────────┴──────┘ |
| 124 | `dkify runs list --json` | 0 | 0.18 | OK — [] |
| 125 | `dkify harness verify` | 0 | 0.19 | OK — No harness under harness/ and no app: owner in the manifest. |
| 126 | `dkify fidelity report` | 0 | 0.18 | OK — } |
| 127 | `dkify worker disable` | 2 | 0.21 | OK: requires enrollment (rc=2 usage-style error) |
| 128 | `dkify worker enable` | 2 | 0.2 | same |
| 129 | `dkify conductor status smoke` | 1 | 0.18 | SILENT: rc=1 with no output for unknown run id |
| 130 | `dkify implement verify --help` | 0 | 0.18 | OK — ╰─────────────────────────────────────────────────────────────────────────────── |

## 3. Round 2 (corrected args / after graph build + bootstrap)

| # | command | rc | s | outcome |
|---|---|---|---|---|
| 1 | `dkify secrets status` | 0 | 0.18 | OK — 0/0 bound |
| 2 | `dkify secrets check` | 0 | 0.17 | OK — no missing required credentials |
| 3 | `dkify implement advise` | 0 | 0.19 | OK — Next: dkify implement run --agent claude --stage |
| 4 | `dkify swarm plan` | 0 | 0.18 | OK — 3 task(s) in 3 wave(s) |
| 5 | `dkify swarm plan --max-workers 2` | 0 | 0.18 | OK — 3 task(s) in 3 wave(s) |
| 6 | `dkify graph adopt --feature 001-demo-feature` | 1 | 0.17 | ERROR (actionable): needs a Clarifications section; after adding one, adopt OK |
| 7 | `dkify implement begin --task T001 --agent claude` | 1 | 0.26 | TRACEBACK: same uncaught RefinementRequired (before adopt); after adopt: OK, opened run |
| 8 | `dkify implement status` | 0 | 0.19 | OK — 001-demo-feature — 3 pending task(s) |
| 9 | `dkify implement abandon --reason smoke` | 0 | 0.17 | OK — No open interactive run. |
| 10 | `dkify implement next --agent claude` | 1 | 0.27 | TRACEBACK: same as begin (before adopt); OK after |
| 11 | `dkify implement abandon --reason smoke` | 0 | 0.17 | OK — No open interactive run. |
| 12 | `dkify auto run $S/brief.md --dry-run --agent claude` | 0 | 0.2 | OK — Run without --dry-run to start. |
| 13 | `dkify routing preview dk-specify --agent claude` | 0 | 0.22 | OK — } |
| 14 | `dkify store reconcile 001-demo-feature T001 --done --reason smoke --actor smoke` | 0 | 0.17 | OK — recorded 001-demo-feature T001 -> done (smoke) |
| 15 | `dkify store status` | 0 | 0.17 | OK — tasks.md and the store agree |
| 16 | `dkify distributor report` | 0 | 0.8 | OK — wrote /private/tmp/claude-501/-Users-nick-Code-dkify/9780b867-04a5-4305-9a15-2e0 |
| 17 | `dkify distributor route --task T002` | 0 | 0.52 | OK — reviewer: judge → openai/gpt-6-sol (provider: openrouter) |
| 18 | `dkify distributor allocate` | 2 | 0.53 | USAGE: allocate needs --feature |
| 19 | `dkify distributor run --dry-run --allow-dirty` | 2 | 0.27 | USAGE: needs task id or --feature |
| 20 | `dkify distributor run --dry-run --task T002 --allow-dirty` | 0 | 0.3 | OK — (dry-run) no API calls, no file writes. |
| 21 | `dkify fleet schedule --manifest $S/none.json` | 0 | 0.16 | OK — } |
| 22 | `dkify namespace owns .dk/config.yaml --from dk/x/smoke` | 2 | 0.14 | SILENT: rc=2 no output |
| 23 | `dkify mcp serve` | 0 | 0.14 | OK —  |
| 24 | `dkify check` | 1 | 0.48 | same as check (no runtime) |
| 25 | `dkify tag check --lint` | 2 | 0.19 | same as tag check |
| 26 | `dkify implement status` | 0 | 0.2 | OK — 001-demo-feature — 2 pending task(s) |

## 4. Interactive implement loop (c2, runtime built)

graph build -> graph adopt (needs Clarifications section) -> implement begin T002 -> write src/x/greet.py -> implement verify --no-review: rc=1 in 4s, `gate_failed T002 / pytest: exit 5` (no tests collected yet; test is T003), file rolled back correctly. Code-before-test task ordering cannot pass the pytest gate on a fresh project.

## 5. Not run

SKIPPED-NETWORK: auth login/logout/mcp, auth github *, connect gladys/mcp, execution-profile *, feature publish/sync, fleet run/snapshot/upgrade/rollback/prepare-artifact, project *, repository *, runs submit/status/cancel/sync, mesh init/enroll/sync/decision*/handoff/respond/close, models review, distributor sync-models, telemetry enable/flush/verify-live, services up/down/metabase/psql/provision (docker), worker start, store serve (long-running), secrets sync (no store).
SKIPPED-LLM: implement run, swarm run, distributor run (non-dry), auto run (non-dry), auto resume/adopt/reconcile, conductor run/resume/cancel, graph refine.

## 6. doctor / upgrade --check

| project | doctor | upgrade --check | check |
|---|---|---|---|
| a | rc0, 1 WARN (OPENROUTER key), 1 note | rc0 Up to date | rc0 |
| b | same as a | rc0 | rc0 |
| c (no runtime, after smoke) | rc0 '0 to fix, 2 to look at': DK016 .dk/.venv missing, DK033 key, DK037 snapshot | rc1 drift: `+ .env.example (manifest bookkeeping)` after distributor disable/enable | rc1 (gates FAIL) |
| c2 (runtime) | rc0, 1 WARN, 1 note | rc0 | rc0 |

## 7. Tests

Collection: 291 files, 6900 tests (4.3s). `-k init`: 325 selected. As-is: 185 failed, 131 passed, 9 errors in 40s — 176 log hits are the ruamel crash. With ruamel.yaml on PYTHONPATH: 325 passed in 133s. pytest-timeout not installed.
