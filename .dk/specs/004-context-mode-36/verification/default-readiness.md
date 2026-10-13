# Default readiness — the state on 2026-10-09, before the verdict (T029, FR-030, US6)

The brief's "Default readiness" table (US6), filled row by row with today's state and its evidence. Each row is
**ticked** (proved, with evidence), **failed** (with evidence) or **not yet, because …**. None is blank. T034 fills the
same table again at the verdict; until then a tick here means "proved on the dkify side", and a row whose approver is
Nick is not closed by this file.

Context for every row: the branch is ported to dkify 3.7.2 (Philipp moved every `config.toml` project to 3.7.2 on
2026-10-08). The dkify-side evidence below was produced on the 3.6 base on 2026-10-06 (steps 4 and 6) and on the
3.7.2 port on 2026-10-09 (step 7, the unit suite); the opt-in, guard and capture code did not change in the port
except two fixes the port made (the session's `DKIFY_VERSION` follows the launcher's line; a red plugin
gate's entry names its command).

| # | Condition for "make it a dkify default" | Proved by | Approver | State on 2026-10-09 |
|---|---|---|---|---|
| 1 | DK-OS's rule reports `dkify_default_recommended` | 012's `pilot-report.json` | Philipp | **not yet, because there is no data**: DK-OS stores no `dk.run.v3` record of any lane. On 2026-10-09 staging answers 404 for `/v1/capabilities`, `/v1/run-records` and `/v1/run-sync` (unauthenticated GETs; `/v1/runs` exists, 401), and dk-os `main` advertises only `dk.run.sync.v2` (012 S1-deploy and S2 not done). The replay's 3.x-era selection (dk-os 012 T059/T021, X-C) is not built, and the live week has not started. |
| 2 | R3's ruling recorded | `.dk/memory/decisions.md` | Philipp | **not yet, because the ruling is not in**: D011 records R3 = B (seek the Elastic-2.0 ruling in parallel; internal pilot use proceeds). No ruling is recorded in this repository or in any data-kinetic issue or PR found on 2026-10-09. The package stays out of the repo and the wheel by test (`tests/unit/test_context_mode_no_package.py`, FR-024). |
| 3 | Isolation holds (SC-4) | the differential change sets | Nick reviews | **ticked on the dkify side (after a recorded failure); Nick's review pending.** The first live `on` run FAILED SC-4: Context Mode's hooks ran `npm install better-sqlite3` and wrote `~/.npm` (step 6 §3). After T037 (bootstrap links the dependency where the hooks look; npm pinned to the session's state, offline) the differential passed: `on` arm 0 changes to `~/.claude` + `~/.npm`, `~/.claude/context-mode/` never existed (step 6 §4). The planted violation (no `CLAUDE_CONFIG_DIR` prefix) makes `context-mode/` appear in a sandbox home (step 6 §2). |
| 4 | Guard parity holds (scenario 17) | the planted shell write is blocked | Nick reviews | **ticked on the dkify side; Nick's review pending.** Live: a Haiku session's `ctx_execute` shell write `echo x = 1 > src/x.py` on a branch with no plan was blocked by `dkify hook plan-gate` and never created (step 6 §6, scenario 17); tests `tests/unit/test_context_mode_guards.py` with the planted write. **Caveat for a default:** the guard is core code (`hooks.is_shell` / `edited_paths`, +4 lines) that only a session whose `dkify` contains this branch has; the machine's 3.7.2 install (the v3.7.2 tag) does not, until this PR merges and that install is updated (owner step, X-G). |
| 5 | Workers stay confined (scenario 18) | lead's `git status` after a worker run | Nick reviews | **failed as a mechanism; holds only by the worker's own discipline, in both arms.** Live: a subagent of an opted-in session wrote into its worktree when it ran `cd <worktree> &&` first, and into the **lead's checkout** when it did not; the `off` arm's plain Bash did the same (step 6 §6, scenario 18). Context Mode does not make it worse; neither arm enforces confinement. A default needs a mechanism (e.g. the plan gate refusing a worker's write outside its worktree), which is not built. |
| 6 | Sessions do not trust each other's server (scenario 19) | the two-session test under R1 = A | Philipp | **ticked at the mechanism level; the two-Claude-session run not yet.** Live with the real 1.0.169 package: two servers behind per-session marker directories; each session's hooks saw only their own server; after one was SIGKILLed its view turned false after the package's 90 s freshness window while the other stayed true (step 6 §6, scenario 19). The same with two real Claude sessions was not run (quota); it is what the 012 live week exercises. |
| 7 | No fork is required, or the upstream change has merged | `patch_sha` is `null`, or the upstream PR link | Philipp | **ticked.** R1 = A held on 1.0.169 with no package change: every `on` record carries `extensions: [{"name": "context-mode", "version": "1.0.169", "patch_sha": null}]` (step 6 §5; step 7's dry-run `on` row), and the pinned-internals check passed at bootstrap. No fallback to B. |
| 8 | The connector is sized and filed | the dk-harnesses issue | Philipp | **not yet, because a connector only follows a keep verdict (D011: R2 = C, a project-wide surface only on "dkify default")**; nothing is filed. The size is measured here so the verdict can price it: `scripts/context_mode/` is 1,626 non-blank lines (runtime 387, replay 886 incl. the harness, launch 263, wiring 233, CLI 106) and the usage capture it depends on, `scripts/run_usage/`, is 1,498 (dkify#615 moves it into core; core has 667 non-blank lines free on this branch (11,433 of 12,100), so it does not fit yet). |

## What would change a row before the verdict

- Rows 1 and 6 (Claude sessions): 012 S1-deploy and S2 on staging, the read key (O-2), the 3.x-era replay selection
  (X-C), and the live week with Context Mode on the `dkos-session` lane from 10-15.
- Row 2: the licence ruling, recorded as a decision.
- Rows 3 and 4: Nick's review of step 6.
- Row 5: a confinement mechanism, if a default is wanted; otherwise it stays failed and says so at the verdict.
- Row 8: a keep verdict.
