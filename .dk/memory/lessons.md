# Lessons Learned

> Mistakes, surprises, and non-obvious fixes worth remembering.
> Consulted before starting similar work. Managed by the `lessons-learned` skill.

<!-- Append entries below using the format:

## YYYY-MM-DD — Short Title

**Context**: What were you trying to do?
**What happened**: What went wrong or was surprising?
**Root cause**: Why did it happen?
**Lesson**: What should be done differently next time?
**Tags**: comma-separated keywords

-->

## 2026-09-05 — Swarm worker can ledger "done" with zero artifacts; a `.dk/` blanket gitignore starves worktrees

**Context**: Running `/dk.swarm` for Stage 1 (T003–T009) of feature 001-phase7-telemetry, goose workers in git worktrees.

**What happened**: Two surprises. (1) The first swarm run died instantly: every worker failed because the fresh worktree had no `.dk/commands/dk.implement.md` — the whole `.dk/` tree was excluded by a blanket `.gitignore` entry and nothing under it was tracked, so a worktree (a clean checkout of HEAD) had no command files, no specs, no memory, no scripts. (2) On the successful re-run, T006's worker was recorded `outcome: done` with zero artifacts — no files touched, no commit, no result — and the wave table showed it ✓. The `validate_payload()` file T006 owned was then recovered inside T009's worker (which declared `[needs:T004,T006]` and found the dependency unmet), recorded as blocker B001.

**Root cause**: (1) `git worktree add` materializes tracked files only; `.dk/` operating state (commands, specs, memory, scripts, templates, config/gates/models/tags) was gitignored and therefore absent from HEAD, while `build()` resolves the command body at `<worktree>/.dk/commands/<cmd>.md`. (2) In `src/dkify/pipeline/swarm.py`, a worker with no changes commits nothing, then merges cleanly (no-op), which is recorded as `merged` — success. There is no gate on "did the worker actually produce a commit / result file?" A `no_result` outcome inside the worker's run.json was not propagated to the swarm's decision.

**Lesson**: 
- Track the operating `.dk/` state (commands, specs, memory, scripts, templates, gating config) and keep only genuinely local state (`.dk/runs/`, `.dk/graph/`, `.dk/telemetry/`, venvs, caches) ignored — the scaffold's own `GITIGNORE_ENTRIES` already encodes this split. This also makes `stage-status.md`/`tasks.md` mergeable, which the stage contract requires.
- Treat a swarm worker with `files_touched == []` (or no commit sha) as failed/`no_result`, not merged — either in `run_swarm` or in the downstream stage check. A wave table ✓ is only trustworthy when the worker actually committed work.
- Verify the merged tree yourself (full suite) rather than trusting worker summaries; worker ledger records on this path carried `gates: []` even for tasks whose summaries claimed green.

**Tags**: swarm, worktree, gitignore, b001, no_result, verify-before-done

## 2026-09-06 — B001 failure class recurred: a worker can record "done" with commit_sha null (T016)

**Context**: Stage 3 swarm (T015-T018). T016's worker (run 12-16-38Z) implemented
`telemetry enable` but recorded `outcome: done` with `commit_sha: null` and a
`result_channel: file` — the same "no-op worker treated as merged" failure as B001 in
Stage 1.

**What happened**: The wave table showed T016 ✓ and no note, but there was no T016
commit, no merge, and the work survived only as uncommitted changes in the working tree
(post-stash-restore). Recovered by committing as `42205c8` with tests green.

**Root cause**: Same as B001 — the swarm's success decision does not require that a
worker actually produced a commit. `result_channel: file` can be recorded even when the
commit step found nothing to commit (the agent wrote files but the runner's commit
produced no sha). A worker whose work was NOT merged is indistinguishable from a merged
one at the wave-table level.

**Lesson**: B001's guidance was advisory, not enforced — it recurred one stage later.
This needs a HARD check, not a post-hoc audit: the orchestrator must refuse to mark a
stage close / advance when any worker in the wave has `commit_sha is null` (or
`files_touched == []`). Recommend a guard in `run_swarm`/`close` that fails the wave if
any `done` worker lacks a commit sha, so a stranded worker is caught at the source, not
recovered by hand. Also: the T016 recovery demonstrates the correct response (verify the
stranded diff, run its tests, commit with Dkify identity + trailer, update the run record)
— but that should be the exception, not the normal path.

**Tags**: swarm, b001, b002, commit_sha, no_result, verify-before-done, guard

## 2026-09-07 — A red gate's `git clean -fd` deleted the pipeline's own untracked plan; the ledger's "done" hid absent work

**Context**: Feature 002 (telemetry-flip-on) `dkify implement run`. T001 failed its gates (venv 127) and the engine's rollback — `git reset --hard` + `git clean -fd` — deleted the ENTIRE untracked feature-002 artifact tree (spec, plan, tasks, contracts, memory, graph.json, prior memory edits) because `dk.auto` had never committed any of it. Recovery required reconstructing everything byte-for-byte from the goose session DB. Separately, T021–T030 were ticked `[x]` while their work was absent — the implementing agents had honestly stopped on the open G2 gate (blockers B002–B011) but the engine recorded `done`.

**What happened**: (1) `rollback_to`'s blanket `clean -fd` treats every untracked file as disposable — but a pipeline's planning artifacts are untracked by design (dk.auto phases never commit them). (2) implement_task treated `blocked` as safe-to-commit like `done` — the ledger said done, the tree said not.

**Root cause**: (1) no scoped rollback: the engine never distinguished "files THIS task created" from "pre-existing pipeline state". (2) no honest `deferred` outcome: blocked was coerced into done.

**Lesson**: 
- Rollback must be scoped to the task's own files, never blanket `git clean -fd`. `rollback_scoped` + the keep-set (.dk/specs|graph|memory|plans|bugs|packs) is now the guard, and dk.auto checkpoints artifacts after each phase so a later rollback can never erase the plan (commit 67bf5d1).
- A deliberate stop on an external gate is `deferred`, not `done`, and must not tick/commit (3929bdb). The ledger must never outrun the tree: no op-worker "done" (B001/B002) and no gated-work "done" (T021–T030) — both now hard-checked.
- `dkify agents conformance` now runs in CI so a misdeclared adapter fails the build (87d4b45); goose session names carry the repo so concurrent pipelines are distinguishable (b1e18e3).

**Tags**: rollback, clean-fd, sev1, deferred, ledger-truth, dk.auto, conformance, verify-before-done

## 2026-09-08 — G1/G2/G3 fixes shipped: deferred diffs are preserved, blockers are harness-written, empty "done" is rejected

**Context**: 002-conductor-finalization implemented the outcome-handling fixes D013–D018:
`real_diff()`/`PIPELINE_PATHS` (G1), `record_blockers()` (G2), empty-done rejection (G3),
ledger task-state injection (G4), resume/interrupt (G5), declared-edge wave tests (G6).

**What happened**: (1) A deferred task with a real diff is now COMMITTED (no tick, no
gates) — the old `test_a_blocked_task_is_deferred_not_ticked_and_not_committed` asserted
the G1 bug and was rewritten. (2) An engine PATH gotcha: the repo's own scaffold uses
`~/.local/bin/dkify` (a stale installed build reading older templates) on PATH while the
editable dev install lives at `.venv/bin/dkify` — running `dkify upgrade` through the
former reported "0 updates" and left the rendered recipes stale; the venv binary reports
the real 18 (conductor+implement across the seven agents).

**Lesson**:
- A deferred task's completed half is committed with `(deferred)` subject + Run-Id; no
  diff → no commit. Gates do not run against an open external blocker.
- Blockers are written by the harness into `memory/blockers.md`, idempotent by `B\d+`;
  the file is under `PIPELINE_PATHS` so a later red task's rollback cannot erase it.
- "done" touching only pipeline files, or missing a declared backtick output, is
  `rejected` before tick/commit; `[docs]` on the row whitelists doc-only completions.
- When a repo dogfoods dkify, run `dkify upgrade`/`check` with the venv binary
  (`.venv/bin/dkify`), not a PATH-installed one — the two can drift.

**Tags**: g1, g2, g3, deferred, rejected, blockers, pipeline_paths, dogfood, verify-before-done

## 2026-09-09 — Carbon 401s Python-urllib User-Agent; same bearer via curl is 200

**Context**: `dkify auth login` stored a Clerk org API key (`ak_…`, last-4 `9ES9`) for `org_36l9oJ4UmMJNa2HRVgGJBRCNlev`. `dkify auth status` reported 401.
**What happened**: curl `--ipv4` with `User-Agent: curl/8.7.1` got HTTP 200 and `[]` on `GET /orgs/…/mesh/projects`. urllib with the default `Python-urllib/…` User-Agent got 401 `{message: Unauthorized}` on the same URL and token. Clerk's API had already banned that urllib signature (Cloudflare 1010).
**Root cause**: Carbon's edge treats Python's default urllib User-Agent as a banned client. The token was fine. An earlier "health ok" from a save script was a false pass: it treated any HTTP 200 as success without requiring a JSON mesh body (`content-type: text/event-stream`).
**Lesson**: Send `User-Agent: dkify/<version>` on HttpBackend (do not keep Python-urllib). Health checks must require a JSON body, not just status 200. Verify `auth status` with the venv binary after a local fix — PATH `dkify` will not have it.
**Tags**: auth, urllib, user-agent, carbon, clerk, 401

## 2026-09-10 — User-facing auth docs described the retired API-key prompt flow after OAuth shipped

**Context**: Consistency review of the dkify repo surfaced that `README.md` and `docs/user-guide/auth.md` still described `dkify auth login` as "prompts for the token" / "a Clerk API key".

**What happened**: The CLI had shipped OAuth-first in v2.0.1 (`3c1f501` browser sign-in — authorization code + PKCE, refresh lifecycle, revoke-on-logout), but both user-facing docs still told readers the login was an interactive API-key prompt, that `logout` does not revoke, and that an API key is "the right shape for a CLI". Docs and shipped behavior told opposite stories about the most-used credential path.

**Root cause**: The docs were written for the pre-#88 flow and were never reviewed when the OAuth change landed — nothing in the change forced a doc sweep, and the old text was plausible enough to read past.

**Lesson**: When a CLI's auth shape changes (login mode, logout semantics, env-var precedence), sweep every user-facing doc in the same PR: README, docs/user-guide/*, and the dk.mesh template. Cross-check docs against `src/` behaviors (`_login_browser` vs `_login_api_key`, revoke-on-logout, the `DK_API_TOKEN` footgun warning) rather than against memory. The shipped `--help` text was already correct — it is the cheapest source of truth for a rewrite.
**Tags**: docs, auth, oauth, api-key, consistency, dogfood

## 2026-09-11 — Malformed gate fixtures hid missing verification, and blocked resume skipped refinement

**Context**: Unified runtime review added explicit reviewer consent and refinement prerequisites to implement and swarm.

**What happened**: A gate test built YAML using Python `repr()` around a shell command containing quotes. The YAML was invalid, but `load_gates()` swallowed the parse error and returned no gates, so the test reported a verified success without running a check. Auto also treated a blocked clarification as completed during resume, allowing later phases to proceed.

**Root cause**: Configuration errors and legitimate empty configuration shared one return value. Pipeline completion queries counted `blocked` alongside `done`, losing the difference between an acknowledged stop and successful refinement.

**Lesson**: Invalid gate declarations must fail before dispatch; use YAML serialization for shell-command fixtures. Resume only skips successful, non-dry phases. An execution certificate requires ordered successful specify, clarify, plan and tasks evidence plus artifact hashes. A blocked phase must retain its state and be retried, never become parent success.

**Tags**: gates, yaml, fixtures, refinement, blocked, resume, sqlite, verify-before-done


## 2026-09-11 — A durable acknowledgement must describe the bytes actually sent

**Context**: The unified Carbon/dkify transport introduced named run envelopes and standard OTLP encoding.

**What happened**: The audit compared the new wire hash correctly but still displayed the old projection. Existing verification fixtures also wrote archive JSON after SQLite became authoritative, and sorted Python JSON could not reproduce JavaScript floating-point hashes.

**Lesson**: Golden fixtures must cross the actual language boundary using JCS. Receipt acceptance, journal byte hashes and audit rendering must use the same sink encoding. Tests create records through the authoritative store; an archive is not an execution result. Capture organization, profile, endpoint and comparison base before the first send, and never replace them while replaying a lost response.

**Tags**: contracts, jcs, sqlite, telemetry, receipts, idempotency, migration, audit
## 2026-09-11 — Composed execution must export only final verification evidence

**Context**: One worker now executes pinned tasks locally, through E2B, and through the authenticated ARC protocol.

**What happened**: Task publication used `sha256:<hex>` artifact digests while the first worker expected bare hex. Separately, `run_headless` exported `done` before implement's gates, reviewer, commit and hosted artifact publication finished. A later gate failure would then conflict with the immutable terminal record already delivered to Carbon.

**Lesson**: Load task publication's canonical schema instead of rebuilding a similar shape. Composed invocations suppress intermediate terminal exports, retain their local evidence, and export once after verification and returned-artifact validation. Cross-provider tests must launch a real child process, execute a gate, check the committed diff and decode returned artifact bytes; a simulated provider success is insufficient evidence.

**Tags**: execution, schemas, receipts, gates, telemetry, sqlite, verify-before-done

## 2026-09-11 — Reusable profiles do not identify the actor that received a grant

**Context**: Final unified credential review tested logout followed by another actor
logging into the same profile and organization.

**What happened**: OAuth credentials were removed, but broker grant tokens survived
in the shared store. Destination validation alone allowed the next actor to recover
the previous actor's grant.

**Lesson**: Bind derived credentials to the issuing actor as well as destination.
Logout must revoke derived grants before the primary session and remove usable
local tokens even when revocation is uncertain. Retain the grant ID and expiry as
evidence without retaining a usable secret. Test account replacement as well as
ordinary refresh and direct logout.

**Tags**: credentials, logout, broker, actor, revocation, NOLOG

## 2026-09-12 — Image provenance must be verified across the actual build boundary

**Context**: The first unified runner image failed after source CI passed: the
builder copied `.git`, then provenance stamping invoked Git in a Python image
that did not contain it. A local worktree would also copy a pointer to metadata
outside the container, and a hosted checkout can contain credential headers.

**Lesson**: Verify the clean checkout and requested SHA on the trusted host, then
exclude Git and machine state from the container context. Seal the packaged and
build inputs with a digest and verify that digest inside the builder. Explicit
SHA arguments must reject dirty source too. Check the installed wheel's source
and version against the actual runner pin, and exercise the real image build on
PRs before publishing the exact scanned image from main. Unit tests and a wheel
suite alone cannot establish that the Docker packaging path works.

**Tags**: provenance, docker, runner, worktree, wheel, CI, NOLOG

The actual build also found that Debian's Perl-removal step uninstalled Git as a
dependency, a defect `dkify --version` could not detect. The runtime now uses
Python 3.12 Alpine with Git and Make installed without optional Perl helpers;
image verification checks those executables as well as the Python package. The
critical scan remains mandatory, and publishing reads back the exact tag's
registry digest after pushing the already scanned image.

## 2026-09-12 — Codex final-message capture can overwrite the structured report

**Context**: DK-ops' live pilot wrote a structured blocked task result, followed by an ordinary final response.
**What happened**: `codex exec -o result.json` replaced the agent-written JSON with final prose. The harness observed `no_result` and rolled back work that should have been preserved as deferred.
**Lesson**: CLI final-message output and the agent's explicit structured report are different channels. Capture them at separate paths; never infer completion from prose. Regression tests must model the actual write order with a child process, including blocked partial work and prose-only output.
**Tags**: codex, result, blocked, rollback, runtime, verify-before-done

## 2026-09-12 — An omitted pack plan is not a removal plan

**Context**: DK-ops standalone pilot tested upgrading a wheel-installed scaffold with installed domain packs.

**What happened**: Bare `dkify upgrade` built only the core artifact plan, then reconciled all generated command paths. Untouched pack commands were deleted because they were absent from that intentionally partial plan.

**Lesson**: Reconcile dropped generated files only for owners represented in the supplied plan. Preserve commands and manifest records for omitted or unavailable packs. Test bare, check-only, and pack-aware upgrades on multiple agent surfaces; a successful exit alone cannot establish a safe upgrade.

**Tags**: scaffold, packs, ownership, upgrade, NOLOG

## 2026-09-12 — Task ownership starts before dispatch

A deferred task included an earlier local telemetry configuration edit because `diff HEAD` was treated as task ownership. Preserve both tracked dirty and untracked preexisting state, including staging. Diff inspection must be read-only; scoped commits must exclude unrelated staged files. If execution changes a preexisting dirty path, preserve the conflict for explicit reconciliation. Detached workers must use the current interpreter, not a potentially older `dkify` on PATH.

**Tags**: git, runtime, ownership, rollback, telemetry, NOLOG

## 2026-09-12 — Shared execution must include the process and ledger boundaries

**Context**: Unifying direct-provider execution with native agent phases and task gates.
**What happened**: The first adapter lost typed budget failures, ignored requested timeouts, and could import a repository module instead of the invoking engine.
**Root cause**: In-process mocks did not exercise interpreter ABI, import precedence, result-file synchronization, or durable parent ancestry.
**Lesson**: Test real child processes with fake provider calls; pin the invoking engine before repository paths, validate ABI, propagate typed result files, and resolve shared budgets through the authoritative ledger.
**Tags**: runtime, subprocess, imports, budget, ledger, regression

## 2026-09-14 — Release suites need isolated filesystem and credential assumptions

The full reconciliation suite encountered a preexisting `/tmp/.git` marker and exhausted
`/tmp`'s inode quota while repeatedly scaffolding projects. Negative root-discovery tests
must hide external ancestor markers, and broad scaffold suites should use a dedicated
`TMPDIR`/`--basetemp` on storage with sufficient inodes. Telemetry queue unit tests must
stub credential identity rather than discovering the developer's OS keyring. Actual Goose
rendering also caught carriage-return and Unicode YAML separators escaping literal-block
instructions; quote and escape every dynamic scalar, not only the prompt.

Tags: tests, filesystem, credentials, Goose, NOLOG

## 2026-09-14 — Shared HTTP transport must preserve endpoint idempotency contracts

Installed rc2 staging enrollment and Fleet sessions succeeded, but an offline run
remained pending after network recovery. Operational run synchronization reused the
task-publication transport's content-hash Idempotency-Key; Carbon requires that
header to equal the run envelope's mutation_id. Mocked transport tests missed the
wire-level mismatch. Keep endpoint identity explicit and test real HTTP requests,
including unavailable responses and identical retries, before release acceptance.

Tags: operational-sync, contracts, idempotency, regression, NOLOG

## 2026-09-14 — Storage watchdogs must distinguish directory churn from unreadable storage

An os.walk error callback that raises every OSError turns ordinary removal of an
agent's temporary directory into a resource-limit cancellation. Ignore only a
vanished descendant (ENOENT); missing roots, EACCES and I/O errors remain failures.
Test deletion at traversal time and retain real byte/file-count enforcement. A
reported limit outcome alone does not prove the numeric limit was reached.

Tags: execution, ARC, resource-budgets, NOLOG

## 2026-09-14 — Prepare scoped credentials for nested reviewer agents

The agent running a task may differ from its independent reviewer. Set headless
Goose and Claude updater controls for every job, and derive Codex's API-key alias
from the already-scoped OpenAI key. Do not add arbitrary control variables to the
ARC credential allowlist or inherit credentials from the daemon environment.

Tags: reviewers, execution, credential-isolation, NOLOG
## 2026-09-14 — Internal commands need adapter-independent explicit bodies

Independent review supplies dynamic task context and a verdict schema; it has no
catalog recipe. Goose's static recipe assumption discarded that body and failed
before review. Track caller-supplied bodies explicitly, render them as per-run
artifacts with tools and reporting instructions, and test the real template renderer.
Do not add a dummy fixture command that hides dropped context or a missing schema.

Tags: agents, review, runtime, contracts, NOLOG

## 2026-09-14 — Attempt ownership must survive detached descendant sessions

A timely process-group kill is not proof that a delegated attempt stopped. Real agent tools can call setsid and double-fork: rc5 lease-loss testing left nested gate processes alive past expiry. Keep a dedicated subreaper ownership boundary alive until every adopted descendant is killed/reaped; signal verified pidfds rather than UID-wide or stale-PID selections. Test real nested sessions and orphan adoption, including controller death, and preserve unrelated-process survival as part of the regression.

Tags: execution, local-worker, ARC, lease-loss, process-isolation, NOLOG

## 2026-09-14 — A completed negative review is not an unavailable reviewer

A real reviewer returned a valid negative verdict and repeated its findings in envelope blockers. Generic blocker normalization changed done to blocked; the review adapter then skipped the verdict and reported unavailable. Preserve normalization provenance privately and require zero process exit plus a valid negative verdict before recognizing this narrow review result. Never let approval, timeout, operational failure or an agent-provided normalization flag bypass the existing safeguards. Test the actual retained envelope through result parsing and the task rollback path.

Tags: review, results, rollback, NOLOG

## 2026-09-14 — Exercise the CLI boundary, not only browser and raw API dispatch

Published rc6 carried enrollment and worker execution, but runs submit omitted
featureId and parentRunId. Browser/raw API acceptance supplied both, hiding the CLI
user-story gap. Add explicit feature and retry-parent flags; verify actual CLI
parsing through the real Nest schema/auth/controller, alongside service lifecycle
tests. Preserve parent/source identity and keep retries distinct from continuation.

Tags: CLI, contracts, dispatch, lineage, NOLOG

## 2026-09-14 — Negative reviewers may explicitly report gate_failed

A previous regression covered only done normalized to blocked. Real rc6 Goose also expressed a complete negative verdict as okfalse/gate_failed while exiting0. Recognize semantic rejection only with validated negative verdict and clean identity/channel/process evidence, never by failure status alone. Replay both retained envelope shapes through task rollback.


## 2026-09-15 — Resume must retain input without blessing partial output [NOLOG]

The auto parent did not retain its brief, so retrying a failed specify passed
empty arguments to Goose. Persist private local input before child execution,
restore it on resume, and exercise real headless startup. Goose rejects --text
and --system alongside --recipe; use its supported recipe parameters. Never
turn an unacknowledged feature stub into a completed phase. Preserve unknown
legacy boundaries across repeated refusals and stop retry/loop/continue paths
when specify creates unacknowledged work. Startup checks do not prove why an
older process failed to write a result.

## 2026-09-15 — Blocked phase recovery needs parent-validated evidence [NOLOG]

A phase summary in result.json is not an operator-visible boundary. Persist the
question in the parent ledger and feature memory, pass it into the next attempt,
and require a changed specification plus explicit resolution evidence. A raw agent
done must not close the boundary if the parent dies before validation. Scope user
answers to the original question and never silently reuse them on later attempts.
Model/provider configuration belongs to per-process invocation, not writes to a
shared credential-bearing Goose configuration. Native session pointers preserve
local diagnostics without copying raw private conversations into telemetry.

## 2026-09-20 — A baseline taken on another OS is not a baseline

009's sequencing plan recorded `pytest -q` as 2599 passed / 52 skipped. On Linux
the same commit gives 9 failures. Seven are phantoms: `dkify.execution.limited`
sets `RLIMIT_FSIZE` on its children, those children import `rich`/`typer`/
`pygments` and write truncated `.pyc` into the *shared* venv, and every later
test that imports one dies with `EOFError: marshal data too short`. Every corrupt
file is exactly 4096 bytes — the limit the ARC tests use. The macOS measurement
never saw it because `requires_delegated_execution` skips those tests there, which
the 52-vs-28 skip count says out loud if anyone reads it.

Record the platform and the skip count beside any baseline figure, because the
skip count is what exposes a platform mismatch. Pre-warm bytecode with
`compileall` before trusting a local suite, and treat CI as the authority when a
local run disagrees. `PYTHONDONTWRITEBYTECODE=1` across the whole suite is not
the workaround — it propagates to children and breaks 28 other tests. The right
scope is the process that holds the limit: fixed in #204 (#201) by running the
ARC worker with `-B` and that variable in *its* environment only.

Tags: testing, verification, execution

## 2026-09-20 — Stacked PRs lose work silently in a squash-merge repo

009 Phase 1 was opened against Phase 0's branch so each PR would show one phase.
Phase 1 merged into that branch at 10:35:39; Phase 0 squash-merged into main at
10:35:40, using the head it had recorded *before* Phase 1 landed. The branch was
then auto-deleted. Both PRs reported merged; only Phase 0 reached main.

Nothing caught it. Main stayed green — Phase 0's reproductions are
`xfail(strict=True)` and legitimately still fail without Phase 1's fix — so CI,
the PR state and the checkbox file all agreed that work which was not there had
landed. A squash merge takes the PR's recorded head, so anything merged into the
base branch after that head is outside the squash.

A squash merge resolves the PR's head and squashes *that*; anything merged into
the base **branch** afterwards is outside it. So the rule is to branch each unit
of work from the default branch and merge it before the next one opens.

Stacking is for getting parallel review of work that can be judged
independently. Where the units are gate-dependent — each one's design follows
from the last — that review is not available, so stacking buys nothing and pays
for it with this. Weigh it that way rather than as a blanket ban: the question
is whether the child could actually be reviewed before the parent lands.

Whatever the choice, verify a squash merge by file — `git cat-file -e
origin/main:<a file the PR added>` — never by the merged flag, and never by CI
being green: a suite whose reproductions are `xfail` is green precisely when the
fix is the part that went missing. Recovered as #202.

Tags: git, review, verification

## 2026-09-20 — A serialization flag must not share a writer with prose [NOLOG]

`--json` went through rich's `Console`, which honours `FORCE_COLOR` whether or not
stdout is a TTY. Correct for prose, fatal for a payload: `json.loads` got ANSI
escapes and raised `Expecting value: line 1 column 1`, which reads like empty output
and points nowhere near the cause. Machine output gets its own writer that cannot be
styled, not a flag on a shared one. The same console also ate `[["T001"]]` as markup,
so two different symptoms had one root.

Rich decides colour ONCE — `no_color` in `Console.__init__`, `is_terminal` memoised
on first access — and every CLI module builds its console at import. A monkeypatched
env fixture lands too late to change anything; prove colour behaviour in a real
subprocess, or pin the environment before the first import.

A suite whose verdict depends on the caller's `FORCE_COLOR` is not a suite. CI was
green while a local bare `pytest` showed 42 failures, and 29 of them were prose
assertions with nothing wrong. Normalise colour in `conftest.py` so the suite tests
the code, and assert the product property separately where it actually lives.

Tags: CLI, contracts, output, testing, NOLOG

## 2026-09-26 — Isolate local machine settings before measuring the test baseline

**Context**: Hygiene-batch baseline on macOS with an agent filesystem sandbox.
**What happened**: Fixture commits inherited GPG signing, runtime tests hit the real updater lock, and PTY tests failed in the sandbox. Later, `PYTHONPATH` selecting a clean checkout shadowed a subprocess's dependency-free fixture wheel.
**Root cause**: Test processes inherited machine settings, process restrictions, and import paths that crossed isolation boundaries.
**Lesson**: Disable signing only for fixture processes, isolate `DKIFY_UPDATE_HOME`, and distinguish sandbox failures with a targeted permitted rerun. Give a disposable checkout its own editable test environment instead of exporting its source through `PYTHONPATH`; child wheel tests must import their installed package. Never change global Git settings or label harness failures product regressions.
**Tags**: testing, baseline, git, sandbox, PTY, imports, wheel, NOLOG


## 2026-09-26 — Generated markers do not authorize deleting local edits

**Context**: Retiring unsupported agent context files during scaffold upgrade.
**What happened**: Review caught deletion of edits inside generated markers; a later ownership preflight found legacy whole-file hashes could also authorize deletion of user keys in shared MCP settings.
**Root cause**: Marker syntax and historical full-file hashes were mistaken for complete ownership. Legacy extras even classified shared settings as generated.
**Lesson**: Generated markers identify a region, not pristine content. Require path-specific trusted hashes for whole-file/block retirement; shared paths must remove only recognized contributions even if a legacy manifest class says generated. Hook contribution matching must include enclosing matcher/metadata and preserve unrelated empty groups. Match makefile registrations exactly, never by a substring that can occur in user recipes. Test in-marker edits, preexisting user keys with matching legacy hashes, missing/corrupt manifests, and CHECK/apply preservation.
**Tags**: scaffold, upgrade, retirement, provenance, preservation, testing, NOLOG


## 2026-09-26 — Execute installed optional-feature commands

**Context**: Pruning disabled mesh files while preserving Claude hooks and Goose status recipes.
**What happened**: String assertions passed, but executing the installed recipe revealed that quoted `off` values triggered a brief; an inline YAML comment exposed the same error.
**Root cause**: Shell mode parsing treated every value other than literal `off` as enabled and the mesh reader could select another feature's mode.
**Lesson**: Execute installed command text in isolated enabled/disabled/transition fixtures. Read the intended stanza, handle serialized quotes and comments, and run only recognized enabled modes. Assert output, exit status, and stderr without calling live providers.
**Tags**: scaffold, hooks, goose, shell, yaml, testing, NOLOG


## 2026-09-26 — Golden capture needs behavioral gates

**Context**: Expanding scaffold ownership and updating historical upgrade/doctor snapshots.
**What happened**: Snapshot capture could accept a nonconverged upgrade or a swallowed comparison error. Retired-agent init setups also failed silently or left cached fixture destinations that caused misleading later collisions.
**Root cause**: Snapshot equality and fixture setup were treated as sufficient evidence without explicit success assertions.
**Lesson**: Assert setup success, post-upgrade CHECK exit zero, and absence of swallowed diagnostic errors before capturing goldens. Preserve historical input bytes, review output deltas by path, and rerun contaminated fixture modules in a fresh process after fixing the original setup failure.
**Tags**: scaffold, goldens, fixtures, testing, upgrade, NOLOG


## 2026-09-26 — Validate the complete backup path

**Context**: Backing up edited retired scaffold files before removal.
**What happened**: Review reproduced a write outside the project through a linked `.dk`, despite checks on `.upgrade-backup` and its children.
**Root cause**: The ancestry check began below the first project-relative component.
**Lesson**: Validate every component from the project root and resolved containment before creating backup directories or retiring files. Cover linked `.dk`, backup-root and intermediate links, and preexisting backup collisions; byte verification alone does not establish a safe destination. Bind verification to the same held parent descriptor used for copy, unlink, rename or rmdir, and compare parent identity: a pathname reopened after a concurrent directory swap can validate one file while the held descriptor deletes another. Exercise that actual rename interleaving, including identical hardlinked files, rather than only symlink swaps.
**Tags**: scaffold, backup, symlink, retirement, preservation, NOLOG


## 2026-09-26 — Lazy imports can capture a temporary test patch

**Context**: Shared scaffold steps and moved dkd tests joined the main suite.
**What happened**: Pack catalog and template override tests passed alone but failed together; a lazy step-module import had captured an earlier test's patched finder.
**Root cause**: Import-time alias binding outlived the monkeypatch that supplied it; process-wide imported dkd modules could also retain an earlier vendored source.
**Lesson**: Resolve patchable template owners dynamically and exercise the leaking test order in one process. Tests comparing packaged and standalone dkd must establish explicit import provenance rather than trust an arbitrary cached module.
**Tags**: imports, monkeypatch, isolation, templates, testing, NOLOG

## 2026-09-26 — A central runtime still needs explicit import provenance [NOLOG]

**Context**: Replacing project-vendored dkd with immutable shared runtimes.
**What happened**: Doctor's successful legacy import remained in `sys.modules` and `sys.path`; host site-packages could also shadow the selected runtime in a child.
**Root cause**: Import success was mistaken for correct lifetime and provenance. Selecting an interpreter alone does not choose every package it imports.
**Lesson**: Load packaged schemas in a private namespace without changing public dkd imports; put the immutable generation's site-packages before per-invocation engine paths. Test doctor-to-direct order, two engine roots, and actual child imports.
**Tags**: runtime, imports, provenance, doctor, direct, NOLOG

## 2026-09-27 — Capture configuration behavior before migration projections

**Context**: Converting full configuration to sparse overrides after lane migration.
**What happened**: Historical audits passed, but a partial native model map plus a recognized distributor alias gained an unrequested Claude lane.
**Root cause**: Equivalence was checked after an earlier migration stage had copied a complete default row; replacement mode preserved the already-changed behavior.
**Lesson**: Capture old runtime behavior before every transforming stage, including roster refresh and lane projection. Exercise partial, empty-map, empty-file and missing documents separately; compare native results and error arguments as well as standalone IDs, routing and warnings. Retain distributor entries when moving them would create native choices.
**Tags**: config, migration, sparse, defaults, preservation, baseline, testing, NOLOG

## 2026-09-27 — Bind cached metadata to the final selected identity

**Context**: Layering shared model metadata and prices below project overrides.
**What happened**: An environment-selected model retained another model's cached context and prices; file-based identity tests passed.
**Root cause**: Cache binding preceded typed environment/flag overrides and selected provider-source resolution.
**Lesson**: Resolve identity-bearing dependencies through the authoritative resolver with cache disabled, then project only matching metadata. Test environment and flag overrides for IDs, providers and configuration paths, explicit field precedence, and each runtime's actual supported override semantics.
**Tags**: config, cache, identity, precedence, overrides, provenance, testing, NOLOG

## 2026-09-27 — Shared eager helpers need a lightweight package locator

**Context**: Task 17 moved ledger and mesh helpers to standalone packaged dkd modules.
**What happened**: Eager helper aliases exposed loader -> scaffold.init -> mesh -> loader during module initialization; the first post-edit test run failed collection.
**Root cause**: The prior lazy loader obtained its template path through the full scaffold module, which imports helper consumers before declaring its constants.
**Lesson**: Keep package location independent of scaffold/CLI imports. Extract the existing resolver unchanged, retain its compatibility alias, and test override/editable/wheel lookup plus cold concurrent imports. Preserve wrapper keyword signatures when replacing implementations with aliases.
**Tags**: imports, circular-import, loader, standalone, compatibility, testing, NOLOG

## 2026-09-27 — Sanitize diagnostics before building an exception chain

**Context**: Sharing reviewer validation while retaining redacted public contract errors.
**What happened**: The outer error hid a synthetic secret, but its newly chained ValueError exposed the value in formatted tracebacks and cause inspection.
**Root cause**: Validation built an unredacted diagnostic before the adapter sanitized its own message; tests inspected only the outer exception text.
**Lesson**: Sanitize secret-bearing diagnostic values before constructing exceptions. Test the public message, formatted traceback and retained cause/context with both synthetic token shapes and secret-named environment values; preserve nonsecret messages and exception types.
**Tags**: redaction, exceptions, traceback, reviewer, shared-helpers, testing, NOLOG

## 2026-09-27 — Root options must not hide pin recovery commands

**Context**: Adding a global no-refresh option alongside version-pin enforcement.
**What happened**: A mismatched installed wheel refused upgrade, diagnosis and nested help when the root flag preceded the command.
**Root cause**: Exemption matching and safe command discovery used raw argv prefixes, assuming the command was first.
**Lesson**: Discover commands from the parsed root context and remaining tail, retaining raw argv only for consumers that need it. Test global flags with recovery, nested help and ordinary refusal; never reconstruct diagnostics from arbitrary argument values.
**Tags**: cli, pin, click, recovery, argv, testing, NOLOG

## 2026-09-27 — A probe's silence is not a pass

**Context**: Closing out the hygiene batch; the one "permitted local failure" (DK048) had been carried through six CI gates.
**What happened**: The doctor probe ran `.dk/.venv/bin/python -c PROBE <dists>` and read stdout only. On macOS a copied uv-managed CPython launcher died in dyld before printing a byte, so an unusable venv was reported as healthy, and the test that should have caught it was written off as a machine artifact.
**Root cause**: A subprocess that did not run was indistinguishable from one that found nothing. The exit code and stderr were never read, and the standing exception stopped anyone asking why the test failed here and nowhere else.
**Lesson**: Every probe checks its return code before trusting its output, and reports "did not run" as its own finding. A test that fails on exactly one platform is a bug report about that platform until someone reads the traceback; do not carry an exception across gates without a root cause. Build fixture venvs with `symlinks=True` on macOS.
**Tags**: doctor, subprocess, venv, macOS, uv, testing, NOLOG

## 2026-09-27 — Test the install mode users get before the tag, not after [NOLOG]

**Context**: v3.0.0rc1 and v3.0.0rc2 were both tagged, then failed their release runs; rc3 became the next candidate.
**What happened**: Eight tests failed only against the non-editable wheel: there a version-pin mismatch refuses, while editable only warns. PR CI ran the suite editable only, so the first wheel-mode run was release.yml, serial (~40 min), after the tag. Tests also read the developer's real `~/.dk`; a bootstrapped dkd runtime changed doctor goldens and was stubbed reader by reader.
**Root cause**: The gate that exercised the shipped artifact ran after the irreversible step (a published tag is never moved). Machine state was isolated per symptom instead of per cause.
**Lesson**: Run the suite against the exact non-editable wheel on every PR, dispatch `release.yml` on the merged SHA, and tag only that SHA after it passes; the tag run enforces this. Give every test an empty HOME (conftest `_hermetic_home`) rather than stubbing each reader of `~/.dk`, and prove a removed stub is redundant by running with a populated real HOME and the fixture disabled.
**Tags**: release, wheel, install-mode, editable, tags, ci, hermetic, home, testing, NOLOG

## 2026-09-28 — A signal handler that raises can lose the signal [NOLOG]

**Context**: The release run failed `test_serve_sigterm_closes_cleanly` once (TimeoutExpired). It passed in every PR shard and is skipped on macOS.
**What happened**: `dkify.execution serve` stopped by raising `KeyboardInterrupt` from its SIGTERM handler. Under CPU contention it sometimes never exited (2/100 at 8x oversubscription). A faulthandler dump showed the handler had run inside `WeakSet._remove`, a weakref callback, while a finished request thread was collected. The exception was "ignored", and `serve_forever` kept polling.
**Root cause**: Python runs a signal handler at the next bytecode boundary in the main thread, which can be inside a weakref callback, `__del__` or GC. Exceptions raised there are discarded, and the signal is consumed.
**Lesson**: A signal handler only records the request (set an Event or flag). Something that owns the loop acts on it: here, a waiter thread calls `server.shutdown()`. Never raise from a handler to unwind a server. When a shutdown test times out only under load, dump the stacks (`-X faulthandler` + SIGABRT) before calling it starvation. A regression test can make the lossy interleaving deterministic with `signal.raise_signal` inside a weakref callback.
**Tags**: signals, sigterm, shutdown, threading, weakref, execution, arc, flaky, NOLOG

## 2026-10-05 — A headless worker ran in the developer's personal Claude config [NOLOG]

**Context**: DKOSPLAT-83. `ClaudeIntegration.headless_invoke` built `claude -p … --dangerously-skip-permissions` with no scope flags.
**What happened**: A worker on one developer's machine loaded 24 MCP servers, 5 user plugins, 142 tools (connected google-docs `delete-doc` among them) and `~/.claude/CLAUDE.md`, and auto-memory was on. `--setting-sources project,local` alone still left the claude.ai connectors and auto-memory. An explicit `--mcp-config` exits on a malformed or `{}` file, and it ignores `disabledMcpjsonServers`.
**Root cause**: `claude -p` is the developer's session minus the TTY. Every user-scope source is on unless a flag turns it off, and auto-memory is not a setting source at all.
**Lesson**: Read the stream-json `system/init` event and an `InstructionsLoaded` hook log to see what a run actually loaded; the argv alone does not say. A worker gets `--setting-sources project,local`, `--strict-mcp-config` with the project `.mcp.json`, and `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`. Probing hooks also showed dkify's own Claude hooks exit 1, which Claude Code treats as non-blocking. Only exit 2 blocks.
**Tags**: claude, headless, isolation, mcp, hooks, security, NOLOG

## 2026-10-05 — An agent spawned without input inherited dkify's stdin (DKOSPLAT-84)

**Context**: `agent_process.run` spawns every headless agent. The Claude adapter passes no `input`.
**What happened**: `echo 'Reply PINEAPPLE' | <anything that runs dkify>` made `claude -p ... --dangerously-skip-permissions` answer PINEAPPLE, because `claude -p` appends piped stdin to its prompt. On an open, empty pipe it stalled 3s and warned on stderr. No test had ever seen this.
**Root cause**: `stdin=None` means "inherit", not "nothing". pytest's fd capture puts /dev/null on fd 0, so a child that inherited the test's stdin read nothing, and tests passed either way.
**Lesson**: A child that has no input gets `stdin=subprocess.DEVNULL` explicitly. Only a deliberately interactive wrapper inherits it. To test fd inheritance, make the test process's own fd 0 a pipe that carries data (`os.dup2`, restored afterwards). Include a control test showing that a plain inheriting child does read that data, or the assertion passes vacuously.
**Tags**: runtime, subprocess, stdin, claude, prompt-injection, testing, pytest-capture

## 2026-09-28 — A uv overlay env is not the interpreter's site-packages

**Context**: Starting 030 with `dkify implement` on this repo. The gate in `.dk/gates.yaml` failed on `origin/main` with CI green.
**What happened**: 4 tests in `tests/test_dkd_runtime.py` failed locally on every gate run. Their fixture runtimes linked `sysconfig.get_path('purelib')` via a `.pth`. Under `uv run --with-editable`, that path is uv's throwaway overlay env, and the project's dependencies sit in `.venv`. The child raised `No module named 'typer'`. CI installs one env, so there `purelib` held everything. Separately, `uv.lock` still said rc1 after the rc4 bump, so every gate run rewrote it into the task's diff.
**Lesson**: To lend a child interpreter "my dependencies", link every `site-packages` dir on `sys.path`, not `purelib`. Measure a gate's baseline on the unchanged tree before the first task: a red baseline rolls back every task. A version bump must relock, or `uv run` dirties the tree.
**Tags**: testing, uv, gates, baseline, dkd, ci-parity

## 2026-09-28 — A gate_failed preserve drops a task's `.dk/plans` output

**Context**: 030 T038 (S4) failed its gate on an unrelated test. It declares both `tests/test_operational_sync.py` and a section in `.dk/plans/2026-09-28-480-dkos-run-sync.md`.
**What happened**: The retained attempt commit held only the test file. `implement.PIPELINE_PATHS` lists `.dk/plans/`, and the preserve path keeps only `real_diff`. The plan section the task was asked to write was gone, with nothing saying so. Adopting that commit would record the task done with half its deliverable.
**Lesson**: Before `recover --adopt-commit`, diff the preserved commit against the task row's declared outputs, not only against what the agent reported. A declared output under a pipeline path needs its own preservation rule.
**Tags**: implement, recover, preserve, pipeline-paths, verification

## 2026-10-05 — A scorer that counts an event nobody emits scores a perfect 0 [NOLOG]

**Context**: DKOSPLAT-87. CTXBG and REREAD are `enforcement: scored` in every shipped `tags.yaml`.
**What happened**: `score_run` counted `tool_call` events in the ledger transcript. The ledger never writes one (SC-013), so every run scored 0 files read and 0 re-reads. Its tests passed because they wrote the event they counted by hand. The docs called the numbers leaderboard columns, though nothing called the function.
**Root cause**: The source was taken from a docstring ("the transcript already records every tool call") and never checked against a real run. The fixture encoded the same assumption.
**Lesson**: Shape a measurement's fixture like the real source (here, a Claude session log), and run it once on real records before choosing the definition. Real logs showed that 38 of 63 by-file "re-reads" were chunks of large files, and that headless runs read mostly through `Bash`. Report "no source" as `unmeasured` with a reason and `None` counts, never 0, and report a partial source as a lower bound.
**Tags**: tags, budgets, scoring, fixtures, real-data, LOUD, NOLOG
