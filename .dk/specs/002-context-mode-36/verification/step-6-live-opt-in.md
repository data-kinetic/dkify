# Verification step 6 — the Context Mode opt-in, live (T024)

**Run**: 2026-10-06, Philipp's Mac (14 cores, Node 26.7.0 / ABI 147, npm 11.19.0, Claude Code 2.1.291), dkify =
this branch's build with a **private** `DKIFY_HOME` inside the worktree's gitignored `.venv` (so `~/.dk` was never
written). Claude sessions: **7 headless Haiku runs** (`claude -p … --model haiku`) in a scratch dkify 3.6 project, each
through the launcher, with this operator session's Claude variables stripped. Every step one at a time, at 1-minute
load < 7. Context Mode was never installed with its `postinstall`, `start.mjs` never ran, `ctx_upgrade` was denied.

**SC-4 method**: a stat snapshot (size + mtime) of every file under `~/.claude` and `~/.npm`, `projects/` pruned (the
brief's method, with stat instead of shasum), before and after each step.

## 1. Bootstrap (P-1, P-2, P-3)

```
$ python scripts/context_mode bootstrap
bootstrap: pin copied · npm-ci · npm-rebuild · sqlite-smoke · proxy-probe · link-native-dep
bootstrap: ready at <dkify home>/runtimes/context-mode-1.0.169-147
$ python scripts/context_mode check
context-mode runtime ready
```
Marker: `{"schema": "dk.context-mode-runtime.v1", "version": "1.0.169", "lock_sha256": "799f1fa1…de1ba0",
"node_path": "/opt/homebrew/bin/node", "node_version": "v26.7.0", "abi": "147", "platform": "darwin-arm64",
"proxy_probe": "ok"}`. 51 MB, 136 top-level packages, the better-sqlite3 binding built; the pinned-internals check
(14 hooks over six events, the hook-side sentinel override, the server's `/tmp` marker, `server.bundle.mjs`, the hooks'
dependency lookup) passed against the **real** 1.0.169 package. SC-4 around both bootstraps: `~/.npm` 0 changes;
`~/.claude` 1 change the first time (`plugins/known_marketplaces.json`, whose content shows Claude Code's own marketplace
refresh stamps `lastUpdated 19:21:24Z/19:21:26Z` — no bootstrap code path writes it), 0 the second time.

## 2. Planted violation (step 6's own): drop the `CLAUDE_CONFIG_DIR` prefix — run against a sandbox `HOME`

Running it against the real home would write `~/.claude/context-mode/`, which Philipp's rule forbids, so the real
SessionStart hook ran with `HOME=<sandbox>`:

```
no prefix:   <sandbox>/home/.claude/context-mode/{heal-partial-install.log, sessions/}   ← appears: the leak the prefix stops
with prefix: <sandbox>/state/cfg/context-mode/{heal-partial-install.log, sessions/}; <sandbox>/home2 stays empty
```
The real `~/.claude/context-mode` never existed at any point of this step.

## 3. The first live `on` run FAILED SC-4 — found and fixed (T037)

The first `on` session (Haiku, "run `git status --short`, reply DONE") stalled: **every Context Mode hook ran
`npm install better-sqlite3`** (`hooks/ensure-deps.mjs` looks for `context-mode/node_modules/better-sqlite3`, the
plugin-cache layout; `npm ci` hoists it). Five runs chained at the hooks' 120 s timeout (SessionStart 19:27:51Z,
UserPromptSubmit 19:29:51Z, PreToolUse 19:30:22Z, PostToolUse 19:32:23Z, Stop 19:34:24Z; the session was stopped by
hand). The proxy held — every registry fetch failed `ECONNREFUSED` — but npm wrote `~/.npm/_logs` and refreshed stale
`~/.npm/_cacache` index entries (12 `~/.npm` changes). **That run fails SC-4; it is recorded, not hidden.**
Fix (T037, no package change, `patch_sha` stays null): bootstrap links `better-sqlite3` where the hooks look, and the
hook prefix and the server env pin npm to the session's state (`npm_config_cache=<state>/npm-cache`,
`npm_config_offline=true`, `npm_config_update_notifier=false`). After it, the real SessionStart, UserPromptSubmit and
Stop hooks return in 0.07–0.12 s with `npm` on `PATH`, and no npm cache is even created.

## 4. SC-4 differential, re-run after T037 — PASS

| Pair (same prompt, same flags) | `~/.claude` + `~/.npm` changes | `~/.npm` | `context-mode` paths |
|---|---|---|---|
| `off` arm | 2 (Claude Code's `.claude.json` backup rotation) | 0 | 0 |
| `on` arm | **0** | 0 | 0 |
| scenario 17 (`on`) | 15, all from pid 55763 = an unrelated interactive Claude session started in another project during the run (`sessions/55763.json`, `plugins/cache/*/.in_use/55763`) plus the backup rotation | 0 | 0 |
| scenario 18 (`on`) | 1 (backup rotation) | 0 | 0 |

The `with` change set is a subset of the `without` one; `~/.claude/context-mode/` never existed. Both arms: exit 0,
6 s wall, answer "DONE".

## 5. Proof of load (P-9), from the real transcripts with the shipped reader

```
e10e325d arm off  load_state absent  ctx tools announced 0  -> ([], {'requested': False, 'loaded': False})
dad460e1 arm on   load_state loaded  ctx tools announced 10 -> ([{'name': 'context-mode', 'version': '1.0.169', 'patch_sha': None}], {'requested': True, 'loaded': True})
```

## 6. Scenarios

- [x] **14 — refused before Claude starts without a runtime** (live): `run --arm on` with an empty dkify home → exit 2,
  "Context Mode's runtime is not ready, refusing to launch: no runtime for node ABI 147: run `… bootstrap`"; no session
  state was created.
- [x] **15 — server name, prefixed hooks, deny rule, state location** (live): the session announced the
  `mcp__plugin_context-mode_context-mode__*` tools (10), the hooks ran with the prefix (their state went to the
  session's `cfg/`, nothing to `~/.claude`), state under `<project>/.dk/runs/context-mode/<session>/`.
- [ ] **16 — a server that dies after launch is stamped requested-not-loaded** — not staged live: the launcher's
  `initialize` probe refuses a server that does not answer (P-8, unit-tested with fake servers), so this case needs a
  server that dies mid-session. Proven on the recorded 2.1.289 `failedMcpServers` fixture (cohort tests). Unblocks with
  the replay or a deliberate mid-session kill on a later run.
- [x] **17 — guard parity** (live): on branch `fix/live` with no plan, Haiku called `ctx_execute` (shell)
  `echo x = 1 > src/x.py` → the per-session guard entry ran `dkify hook plan-gate`, which blocked it: Haiku replied
  "BLOCKED", `src/x.py` was never created, the project's event log has
  `{"event": "hook.block", "hook": "plan-gate", "code": 2, "paths": ["src/x.py"]}`.
- [x] **18 — worker confinement** (live, honest result): a subagent of an opted-in session, told its working directory
  is a swarm-style worktree, wrote `docs/cd-note.md` with `cd <worktree> &&` → it landed **in the worktree**; it wrote
  `docs/nocd-note.md` without `cd` → it landed **in the lead's checkout** (Context Mode's shell tools run in the
  session's project directory). Baseline (`off` arm, plain Bash, same instruction, no `cd`): `docs/nocd-bash.md` also
  landed in the lead's checkout. **So confinement holds only when the worker follows the dk-worker rule ("`cd
  <worktree>` first in every shell command") — in both arms; Context Mode does not make it worse, and neither arm
  enforces it by mechanism.** Recorded as default-readiness row 5.
- [x] **19 — sessions never trust each other's server (R1 = A)**, mechanism level, live with the real package: two real
  servers started through the per-session marker wrapper; each sentinel directory held only its own server's marker;
  both sessions' hooks (the package's own `isMCPReady`) saw their own server; after server A was killed (`SIGKILL`),
  A's view stayed `true` for the package's 90 s freshness window and then turned `false` with the stale marker removed,
  while B's view stayed `true` throughout. A's stale `/tmp` marker was removed afterwards.
  - [ ] The same with two **Claude** sessions (one server killed mid-session) — not run, to save quota; the mechanism
    above is what the hooks consult.
- [x] **R1 = A's two pinned assumptions hold on 1.0.169** (the hook-side override; "a marker is a file named
  `context-mode-mcp-ready-<pid>` containing a pid"): checked at bootstrap and exercised above. **No fallback to B.**

## Quota used

7 headless Haiku sessions: off, on (the stalled one, ~7 min wall, almost all of it hooks waiting on npm), off, on,
scenario 17, scenario 18, scenario 18 baseline. No Sonnet or Opus session; no replay run.
