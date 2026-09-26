# Dev Feedback Capture Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every dkify run leaves a redacted, size-capped capture bundle an engineer or agent can turn into an issue or a review log; a controller is woken by watchers instead of polling.

**Architecture:** The SQLite `runs` row stays the source of truth. Capture is a side effect of the existing save/gate/escalation paths, written as files under `.dk/runs/<run_id>/capture/` and pointed at by `result.capture`. Read surfaces (`--json`, MCP `dk_runs`) and `dkify watch` read the ledger; `dkify capture issue|log` render from it. Nothing leaves the machine except an additive counts-only telemetry field.

**Tech Stack:** Python 3.11+, typer CLI, SQLite store (`src/dkify/store/`), Rich console, `output.emit_json`, pytest (CI-form suite), `gh` for the PR watcher.

**Spec:** `.dk/briefs/dev-watcher/00-plan.md` (design) and `01-emit-map.md` (evidence, file:line). Round protocol: `04-round-protocol.md`.

## Global Constraints

- Redaction: every bundle file passes through `ledger.store.redact()` before write; a test greps bundles for the fixture secret.
- Bundles live only under `.dk/runs/` (gitignored, `scaffold/init.py:250-257`); never under a tracked path.
- Size cap `capture.max_mb` (default 20) per run; truncation keeps head and tail and writes a marker naming the omitted byte range.
- No schema change to the `runs` table; new data goes in `result.capture` (JSON payload column) and files.
- Vendored dkd stays standalone: dkd writes its own bundle with stdlib only; dkify imports from dkd, never the reverse. `scripts/verify-installed-standalone.py` must still pass.
- CI-form suite must pass: only `test_doctor::test_a_venv_behind_the_declared_dependencies_is_reported` may fail locally.
- Attribution on every commit: author `Dkify by Data Kinetic <dkify@datakinetic.com>`, message ends with `Buy the ticket. Take the ride.` / `Co-Authored-By: Dkify <dkify@datakinetic.com>`. Never write the CI-skip token.
- Each task's new tests fail on the previous task's HEAD and pass after.

## Review Focus

1. A gate that prints a secret in its output: the secret must not appear in `capture/gates/*.log` (Task 3 test).
2. A swarm lane whose worktree is deleted after success: its bundle and transcript must exist in the main tree (Task 5 test).
3. A run whose gate output is 200 MB: the bundle stays under `capture.max_mb` with a marker, and the run still completes (Task 3 test).
4. `dkify watch pr` on a PR whose Bugbot comments sit on a non-head commit: every comment appears exactly once (Task 9 test).
5. `capture issue` on a run with no failure and no diff: renders without empty-section crashes and says so (Task 11 test).

---

## Phase P0 — capture the facts

### Task 1: Capture config keys and the bundle writer

**Files:**
- Modify: `src/dkify/config/registry.py` (execution block, near `timeout_s` ~:423)
- Create: `src/dkify/capture/__init__.py`, `src/dkify/capture/bundle.py`
- Test: `tests/test_capture_bundle.py`

**Interfaces:**
- Produces: `capture.bundle.Bundle(run_dir: Path, max_bytes: int)` with `write_json(name, obj)`, `write_text(name, text)`, `open_stream(name) -> BoundedWriter`, `finalize() -> dict` (returns the `result.capture` pointer: `{"dir": "capture", "files": {...}, "truncated": [...], "bytes": n}`).
- Consumes: `ledger.store.redact` (existing), `config.registry` values `capture.mode` (`off|failures|all`, default `failures`), `capture.max_mb` (int ≥1, default 20).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_capture_bundle.py
from dkify.capture.bundle import Bundle

def test_bundle_redacts_and_caps(tmp_path):
    b = Bundle(tmp_path / "capture", max_bytes=1000)
    b.write_text("agent.stdout.log", "token=sk-live-SECRET123 " + "x" * 5000)
    ptr = b.finalize()
    text = (tmp_path / "capture" / "agent.stdout.log").read_text()
    assert "SECRET123" not in text
    assert "[… bytes" in text and "omitted …]" in text
    assert ptr["truncated"] == ["agent.stdout.log"]
    assert ptr["bytes"] <= 1000

def test_registry_validates_capture_keys():
    from dkify.config.registry import validate_value
    assert validate_value("capture.mode", "failures") == "failures"
    for bad in ("sometimes", 0):
        with pytest.raises(ValueError):
            validate_value("capture.mode", bad)
    with pytest.raises(ValueError):
        validate_value("capture.max_mb", 0)
```

- [ ] **Step 2: Run to verify they fail** — `uv run pytest tests/test_capture_bundle.py -q` → ImportError / unknown key.
- [ ] **Step 3: Implement** `Bundle` (bounded writer keeps the first 60% and last 40% of the cap per file, writes the marker, redacts each chunk with `redact()`); register `capture.mode` (`Enum`) and `capture.max_mb` (`Int(minimum=1)`) in the registry with docstrings.
- [ ] **Step 4: Run to verify they pass.**
- [ ] **Step 5: Commit** `feat(capture): bundle writer with redaction and size cap`.

### Task 2: Identity, invocation and config snapshot on every run

**Files:**
- Modify: `src/dkify/runtime/invoke.py` (run start, ~:297), `src/dkify/release_baseline.py` (reuse `installed_identity()` ~:128-150), `src/dkify/config/registry.py` (add `effective_with_defaults()` if absent)
- Create: `src/dkify/capture/facts.py`
- Test: `tests/test_capture_facts.py`

**Interfaces:**
- Produces: `facts.identity() -> dict` `{dkify:{version,sha,provenance,dirty}, agent:{name,binary,version}, host:{os,python,git,tools:{uv,gh,node}}}`; `facts.invocation(argv, cwd, feature, task_id, lane) -> dict`; `facts.config_snapshot(project_root) -> {"effective":{…},"diff_from_defaults":{…}}`.
- Written at run START (so a crashed run still has them), always, regardless of `capture.mode`.

- [ ] **Step 1: Failing tests** — a fixture run has `capture/identity.json` with `dkify.version == dkify.__version__`, `capture/invocation.json.argv == sys.argv` as seen by the CLI (use `CliRunner`), and `config.snapshot.json.diff_from_defaults == {"execution.timeout_s": 5}` after `dkify config set execution.timeout_s 5`.
- [ ] **Step 2: Verify fail.** — [ ] **Step 3: Implement**; agent version via `<binary> --version` with a 3 s timeout, cached per process. — [ ] **Step 4: Verify pass.** — [ ] **Step 5: Commit** `feat(capture): identity, invocation and config snapshot at run start`.

### Task 3: Full gate and agent output

**Files:**
- Modify: `src/dkify/pipeline/gates.py` (`:355-381`, where tails are cut), `src/dkify/runtime/invoke.py` (`:337` capture, `:431-439` diagnostics)
- Test: `tests/test_capture_output.py`

**Interfaces:**
- Gate runner receives an optional `bundle: Bundle | None`; when present it streams stdout/stderr to `capture/gates/<name>.stdout.log` / `.stderr.log` and writes `capture/gates/<name>.json` `{cwd, env_names, exit, elapsed_ms, timed_out}`. Tails in the run payload are unchanged.
- Agent output streams to `capture/agent.stdout.log` / `.stderr.log`; `diagnostics.native_session` gains `log_path` when the agent's session log location is known (claude: `~/.claude/projects/<slug>/<id>.jsonl`).
- Full streams are written only when `capture.mode == "all"`, or on finalize when the outcome is not `done` and mode is `failures` (buffer to a temp file, then move or delete).

- [ ] **Step 1: Failing tests** — a gate printing 200 MB completes and the log is capped with a marker; a gate printing `sk-live-SECRET` yields a log without it; mode `failures` + outcome `done` leaves no `gates/` dir; mode `failures` + outcome `failed` keeps it; the 4 KB tail in `run.gates[]` is byte-identical to before.
- [ ] **Step 2–5** as above. Commit `feat(capture): full gate and agent output under the cap`.

### Task 4: Spans, verdicts and diff at failure

**Files:**
- Modify: `src/dkify/pipeline/implement.py` (`implement_task` ~:1055-1670: mark phases; `_save_attempt` ~:1183), `src/dkify/pipeline/escalation.py` (`:594-637`), `src/dkify/pipeline/worktree_setup.py`
- Test: `tests/test_capture_spans.py`

**Interfaces:**
- `capture/spans.jsonl`: one line per phase `{phase: setup|agent|gate:<name>|review|commit|rollback|queue, start, end, ms}`; the transcript also gets a `span` event per phase.
- `capture/verdicts.json`: `{attempts:[{n, lane, model, outcome, reason}], environment:{category,signature,reason}|null, reviewer:{…}|null, stopped_reason}` — every attempt, not only the final.
- `capture/diff-at-failure.patch`: `git diff` of retained work when outcome ∈ {failed, rejected, reviewer_rejected, timeout, environment}; header line names the attempt ref if one was saved.
- Task row gains `result.capture` (pointer from `Bundle.finalize()`).

- [ ] **Step 1: Failing tests** — a task with 2 gates produces spans `setup, agent, gate:lint, gate:test, commit` whose ms sum ≤ run duration; a 2-attempt escalation yields `attempts` of length 2 with the environment verdict on the stopping attempt; a rejected run has a non-empty patch mentioning the attempt ref; a `done` run has no patch.
- [ ] **Step 2–5.** Commit `feat(capture): spans, every attempt's verdict, diff at failure`.

### Task 5: Mirror worktree lanes into the main tree

**Files:**
- Modify: `src/dkify/pipeline/swarm.py` (`:387,414` before worktree removal), `src/dkify/pipeline/implement.py` (`:1680-1691, 1973-1995` where rows are copied), `templates/scaffold-distributor/src/dkd/git/worktree.py` (dkd lane end)
- Test: `tests/test_capture_worktree_mirror.py`, dkd `tests/test_worktree_mirror.py`

**Interfaces:** `capture.mirror_run_dir(src_root, dst_root, run_id)` copies `.dk/runs/<run_id>/` (transcript + capture) into the main tree if absent; called for every lane outcome before `git worktree remove`.

- [ ] **Step 1: Failing tests** — after a swarm run with one successful and one failed lane, both `.dk/runs/<lane_run_id>/transcript.jsonl` exist in the main tree and the worktrees are gone; dkd standalone does the same with dkify not importable.
- [ ] **Step 2–5.** Commit `fix(swarm): mirror lane run dirs before removing the worktree`.

### Task 6: dkd writes the same bundle (stdlib only)

**Files:**
- Create: `templates/scaffold-distributor/src/dkd/capture.py` (a copy of the Bundle contract with stdlib only; dkify's `capture/bundle.py` imports it via `packaged_dkd_module` the way `retry_policy` does at `pipeline/retry_policy.py:40-70`, so there is ONE implementation)
- Modify: dkd `agent/loop.py`, `telemetry/recorder.py` to write `capture/` next to its telemetry summary, keyed by the dkify `run_id` when dkd runs under the engine (`DK_RUN_ID`) and by its own id otherwise.
- Test: dkd `tests/test_capture.py`; `tests/test_capture_parity.py` (same fixture → same file set on both paths).

- [ ] **Steps 1–5.** Commit `feat(dkd): capture bundle, shared with the engine`.

**P0 exit gate:** CI-form suite green; `verify-installed-standalone.py` green; a DK-OS-shaped fixture project's failed run shows all seven bundle files; `git status` clean after a run (bundles are ignored).

---

## Phase P1 — read and watch

### Task 7: `--json` on the status commands

**Files:**
- Modify: `src/dkify/implement_cli.py` (`status` :458-500, `recover` :646-812, `next` :1052), `src/dkify/conductor_cli.py`, `src/dkify/auto_cli.py`, using `output.emit_json` (`src/dkify/output.py`)
- Test: `tests/test_status_json.py`

**Interfaces:** each command accepts `--json`; the object mirrors the Rich table rows plus `capture` pointers: `{"runs":[{run_id, task_id, kind, outcome, lane, source, capture:{dir,files}}], "waiting":[…]}`. No Rich output when `--json` is set.

- [ ] **Step 1: Failing tests** — `implement status --json` parses and its `runs` match the table's rows for a fixture ledger; `recover --json` lists retained work; `conductor status --json` includes `waiting`.
- [ ] **Steps 2–5.** Commit `feat(cli): --json on implement status/next/recover, conductor status, auto status`.

### Task 8: MCP `dk_runs` tool

**Files:**
- Modify: `src/dkify/mcp/tools.py` (`:336-400` tool registry)
- Test: `tests/test_mcp_runs.py`

**Interfaces:** `dk_runs(action: "list"|"get"|"issue_draft"|"log", feature?, since?, outcome?, run_id?)`; `list` returns the same rows as Task 7; `get` returns the run payload plus capture file list; `issue_draft` and `log` delegate to Tasks 11 and 12 (return "not available" until those land).

- [ ] **Steps 1–5.** Commit `feat(mcp): dk_runs tool`.

### Task 9: `dkify watch pr|ci`

**Files:**
- Create: `src/dkify/watch/__init__.py`, `src/dkify/watch/github.py`, `src/dkify/watch_cli.py`; register in `src/dkify/cli.py`
- Test: `tests/test_watch_pr.py` with recorded `gh` JSON fixtures (no network)

**Interfaces:**
- `dkify watch pr <n> [-R owner/repo] [--until settled|clean|merged] [--interval 30] [--timeout 3600] [--json]`.
- Events (JSONL to stdout and appended to `.dk/runs/watch/pr-<n>.jsonl`): `checks_settled {head, merge_state, behind, failed:[…]}`, `review_finding {commit, path, line, title, severity, author, comment_id}` — one per comment on ANY commit, deduped by `comment_id` across polls — `head_moved {from,to}`, `merged {sha}`, `timeout`.
- Exit codes: 0 clean/merged, 1 checks failed, 2 findings present, 3 timeout, 4 gh error.
- Transport: `gh pr view --json`, `gh pr checks`, `gh api …/comments`, `gh api compare`; all calls go through one `GhClient` so tests inject fixtures.

- [ ] **Step 1: Failing tests** — fixture with 2 Bugbot comments on commit A and 1 on head B emits exactly 3 `review_finding` events, none duplicated on a second poll; `--until clean` exits 2 when findings exist and 0 when none and checks pass; a `pending` check keeps polling until the fixture flips.
- [ ] **Steps 2–5.** Commit `feat(watch): dkify watch pr with per-commit findings`.

### Task 10: `dkify watch run|feature`

**Files:**
- Create: `src/dkify/watch/ledger.py`; extend `watch_cli.py`
- Test: `tests/test_watch_run.py`

**Interfaces:** `watch run <run_id>` polls the SQLite row and children; events `outcome {run_id, task_id, outcome, from}`, `gate {name, passed, exit, elapsed_ms}`, `waiting [...]`, `escalation {attempt, lane}`, `blocker {id}`; `watch feature <name>` diffs `task_view()` between polls: `landed`, `waiting`, `blocked`, `awaiting_merge`. Exit 0 when nothing runnable remains and nothing failed; 1 on any failed; 3 timeout.

- [ ] **Steps 1–5.** Commit `feat(watch): dkify watch run|feature`.

**P1 exit gate:** a controller can run `dkify watch pr N --until clean --json &` and read the JSONL instead of polling; `implement status --json` is used by the `dk-conductor` command body instead of parsing text.

---

## Phase P2 — export

### Task 11: `dkify capture issue <run_id>`

**Files:** Create `src/dkify/capture/issue.py`, extend a new `capture_cli.py`; modify `templates/commands/dk-debug.md:24-25` and `reference/dk-debug/phase-3-testing.md:70-105` to call it; test `tests/test_capture_issue.py`.

**Interfaces:** `capture issue <run_id> [--create -R repo] [--title] [--attach] [--dedupe]`. Renders sections From / Version / Repro / Expected–Actual / Diff at failure / Timeline / Retry ladder / Related; signature `sha256(command, outcome, normalised error, failing gate)` embedded as an HTML comment; `--dedupe` searches open issues for the signature and comments instead of creating; `--attach` builds `capture.tar.gz` (redacted) and refuses when the project's config declares a customer-scoped source; body ends with the attribution trailer per `attribution.md` mode.

- [ ] Tests: full render for a failed fixture (every section, exact argv, dkify SHA, config diff, no secret, trailer per mode); a `done` run renders "no failure recorded"; dedupe hits an existing issue by signature (recorded `gh` fixture) and comments; attach refused under customer scope.

### Task 12: `dkify capture log`

**Files:** Create `src/dkify/capture/log.py`; extend `capture_cli.py`; modify `src/dkify/sessions.py` (`run_ids[]` per event) and `templates/commands/lessons-learned` skill body (optional `run:` line); test `tests/test_capture_log.py`.

**Interfaces:** `capture log [--feature F] [--since 24h] [--session REF] [--json|--md]`: run tree, outcomes, lanes/models, cost/tokens, spans per phase, gates, escalations, blockers opened/closed, untouched-declared warnings, review verdicts, watch events from `.dk/runs/watch/*.jsonl`, lessons in the window.

- [ ] Tests: a 3-run fixture renders the tree and totals; `--json` round-trips; `--session` selects only runs whose ids are in the session's events.

### Task 13: SessionStart digest and the session→run hook

**Files:** modify `src/dkify/agents/claude.py` (`:20-56` brief injection; add a PostToolUse `Bash` hook body next to `:180-215`), `templates/scripts/…-status-brief.sh`; tests in `tests/test_claude_hooks.py`.

**Interfaces:** the brief gains up to 8 lines: failed runs since last session, lanes awaiting merge, open watch findings, new blockers. The hook records `{session_ref, argv, run_id, exit}` when a `dkify …` command ran, parsing `run_id` from the command's output.

- [ ] Tests: brief lines appear only when there is something to say; the hook appends one line per dkify command and ignores other Bash commands.

**P2 exit gate:** `dk-debug` files issues through `capture issue`; a review log for a feature is one command.

---

## Phase P3 — hygiene and platform

### Task 14: `dkify capture prune`
Create `src/dkify/capture/prune.py`; `--keep-days N --keep-failed M --check`; prunes bundles first, then transcripts, then run dirs, then `refs/dkify/attempts` whose run row is terminal (#333), then dkd rejected worktrees (#296). Tests: `--check` output equals the real run's deletions; a non-terminal run's ref survives.

### Task 15: counts-only telemetry summary
Modify `src/dkify/telemetry/project.py:72-114` and `run_sync.py`: additive optional `capture_summary {dkify_version, agent_version, outcome, gates:[{name,exit}], spans:{phase:ms}}`; never tails, never paths. Tests: the whitelist validator accepts the new field; a private/customer-scoped project sends no summary.

### Task 16: docs and command bodies
`docs/user-guide/capture.md` (new), `implement.md`, `upgrading-to-3.0.md` (new keys), `templates/commands/dk-conductor.md` and `dk-nudge.md` switched to `--json` and `watch`. Test: `tests/test_docs_config_keys.py` lists every new key.

---

## Ordering and sizing

| Task | Depends on | Size |
|---|---|---|
| 1 | — | S |
| 2 | 1 | S |
| 3 | 1 | M |
| 4 | 1, 3 | M |
| 5 | 4 | S |
| 6 | 1 (contract) | M |
| 7 | 4 | S |
| 8 | 7 | S |
| 9 | — | M |
| 10 | 7 | M |
| 11 | 4, 7 | M |
| 12 | 4, 7, 10 | M |
| 13 | 12 | S |
| 14 | 4 | S |
| 15 | 4 | S |
| 16 | all | S |

Tasks 1–6 are one PR (P0); 7–10 one PR (P1); 11–13 one PR (P2); 14–16 one PR (P3). Each PR follows `04-round-protocol.md`: watcher on every head, reviewer with fail-first verification, merge only on green + clean Bugbot + approve + up to date with main.

## Decisions (Nick, 2026-09-26, in-session) — all five assumptions confirmed

1. Default `capture.mode` = `failures` (identity, invocation and config snapshot always written).
2. Agents draft issues; only a human, or the conductor with an explicit `--create`, files them.
3. Counts-only summary to DK-OS is opt-in behind `telemetry.capture_summary: true` (Task 15).
4. The session→run bridge lives in `~/.dk/sessions.jsonl` (Task 13).
5. Retention: bundles 14 days (failed 60), transcripts 30, run rows never (Task 14).
