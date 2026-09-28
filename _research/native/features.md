# dkify 3.0.0rc4 — feature essences for the lightweight rebuild

Source tree: `/Users/nick/Code/dkify`. Every section: problem → rules/algorithm → formats →
I/O → valuable vs overbuilt → minimal re-implementation spec. Line counts are current.

---

## 0. The one grammar everything reads: the tasks.md row

Sources: `templates/scaffold/tasks-template.md`, `src/dkify/graph/fingerprint.py` (276 L),
`src/dkify/graph/build.py` (489 L), `templates/scripts/typesafe/dk_jev.py::parse_task_row`.

```
- [ ] [glyph?] T012 [P] [US2] [needs:T004,T007] [kind:code] [model:mid] [fallback:premium] [intent:change] Add the refresh endpoint — `src/api/refresh.py`, `tests/test_refresh.py`
```

Regexes (exact, from fingerprint.py / build.py):

```python
TASK_LINE_RE = r"^-\s+\[(?P<done>[ xX])\]\s+(?:(?P<glyph>[⏸⛔⏳✅])️?\s*)?(?P<rest>.+)$"
ID           = r"^(?P<id>T\d+)\b"             # T033a -> GRAPH-TASK-ID-SUFFIX error, row skipped
NEEDS        = r"\[needs:(?P<ids>[^\]]+)\]"   # comma list
PARALLEL     = r"\[P\]"
STORY        = r"\[(?P<story>US\d+)\]"
MODEL        = r"\[model:(?P<alias>[a-zA-Z0-9_.\-]+)\]"
ROUTING      = r"\s*\[(?:needs|model|model-auto|fallback|reviewer|kind):[^\]\n]*\]"
INTENT       = r"\[intent:(?P<intent>change|verify)\]"
DOCS         = r"\[(?:kind:)?docs\]"
PHASE        = r"^##\s+Phase\s+(?P<num>\d+)\s*(?:[—\-–]\s*)?(?P<label>.*)$"   (case-insens.)
DECLARATION  = r"\s+(?:—|–|--)\s+(?=`)"   # LAST such separator starts the declaration clause
PATH         = r"`([^`\n]+)`"              # only inside the declaration clause
DEFERRAL     = r"^(?P<id>T\d+)\b\s*\(deferred\b[^)\n]*\)"   # stripped only when glyph is ⏸
```

Rules that matter (each learned from a production bug):
- Markers are searched **outside backtick spans** (a row may quote `[needs:…]` literally).
- Only the **declaration clause** (after the last ` — ` followed by a backtick) declares files.
  Paths quoted in the description are NOT outputs (else false conflicts + "declared output
  not touched" rejections).
- A backtick span counts as a path only if `_looks_like_path`: not matching
  `^(?:[A-Z_]+=|\$|/|-|\./)|[\s|;&<>]`, and has `/` or `.` — OR is a dotfile (`.gitignore`)
  or a bare filename (Makefile, Dockerfile, Justfile, LICENSE, CODEOWNERS, …).
  Trailing `/` = directory ("any file beneath").
- Wrapped rows: an indented continuation line carrying the declaration clause folds into
  the row (#267).
- Strip a leading BOM before parsing (else T001 silently vanishes).
- Glyphs: `⏸` deferred, `⛔` blocked = HELD (never dispatched, never satisfy a dependency);
  `⏳`/`✅` are decoration — the checkbox decides. A ticked row is done whatever its glyph.
- Ids must be `T` + digits; zero-padding (T001) is advised (info diagnostic if not).
- Duplicate id → GRAPH-DUP-ID error, first row wins.
- `[intent:verify]` rows may change nothing but must return evidence; `[docs]`/`[kind:docs]`
  rows may complete with only pipeline-file changes.

Kind inference (dkd `tasks.py::infer_kind`, when no `[kind:]`): `[kind:]` marker →
`[docs]` → `[intent:verify]`=test → Setup phase heading = setup → all declared paths are
docs (`.md` etc.) = docs (unless leading verb says implement/test) → all tests = test →
description's LEADING verb ("Refactor…", "Write tests…", "Document…") → else `code`.
Never `review`. Substring match anywhere was a bug ("Add code review checklist" → judge).

Minimal re-impl: ONE parser module (~120 L Python or ~80 L if rows only) shared by every
consumer. This is the single highest-leverage thing to keep verbatim.

---

## 1. Jev — TypeSafe semantic gate + planning pre-passes

Sources: `src/dkify/jev.py` (283 L, config/scaffold glue), `templates/scripts/typesafe/`
`dk_jev.py` (1537 L), `jev_gate.py` (383 L), `jev_run.py` (124 L), `README.md` (the best
doc), tests ~1900 L. Commits: `8ebe10ad` (#322 ships in dkify), `11114960`/`e7e53497`
(#392/#394 token budget), `ed210f05` (#357 every run logs), `ccd7d06b`/`03aac9db` (#399
per-file fan-out), `c4a96cb7`/`067d1dcd`/`d35b426d` (#401 coverage + kinds).

### What it is
Jev is TypeSafe's "System One" **decision model**, called via OpenRouter
(`https://openrouter.ai/api`, `typesafe-sdk>=0.7.1`, `client.system_one(state, questions,
model=…)`). It does not generate text: it answers typed questions about a JSON `state`:
- `noul` → P(yes) in [0,1] with `criteria: {true: "...", false: "..."}`
- `choice` → `{choice, confidence}` over `criteria: {option: description|None}`

Models: `~typesafe/jev-latest` (default), fallback `typesafe/jev-1.13` on a fast NotFound.
Cost: **$0.042 / Mtok input, output free** → ~$0.00003 per task gate; coverage ~$0.008 for
154 rows × 65 FRs (4 calls, ~197k tokens, ~4 s); kinds ~$0.001 for 53 rows.
Context: jev-1.13 allows 32k tokens for state + longest question; ≤64k tokens of questions
per call.

**Principle: a negative filter, never an approver.** `pass` = "no negative signal". In the
live walk it passed work an LLM judge rightly rejected, and caught scope creep the judge
missed.

### 1a. The gate (last entry of gates.yaml)
Input: `DK_TASK_ID`, `DK_FEATURE`, `DK_PRE_SHA` env (the engine exports these to every
gate) → task row parsed from tasks.md (description with markers/paths stripped; files =
backticked paths) + `git diff DK_PRE_SHA` (incl. untracked).

State shape:
```json
{"task": {"description": "Add the refresh endpoint", "files": ["src/api/refresh.py"]},
 "changes": {"F1": {"path": "src/api/refresh.py", "listed_in_task": true, "diff": "..."},
             "F2": {"path": "src/util/x.py", "listed_in_task": false, "diff": "..."}},
 "note": "A line `… [N chars of this file elided …] …` marks text removed only to fit …"}
```
`listed_in_task` is decided **in code** (exact path or directory prefix), never asked.

Excluded from review: `.dk/`, `.claude/`, `.goose/`, lockfiles (`*.lock`, `*lock.json`,
`pnpm-lock.yaml`, `yarn.lock`, `go.sum`), `*.min.js|css` — except a file the row lists.

Questions, ONE call:
- `implements` (noul): "Do the diffs in `changes` make the change that `task.description`
  asks for?"
- `completeness` (choice: complete / partial / unrelated)
- `scope_Fn` (noul) for each UNLISTED file: "Does the change in `changes.Fn.diff` serve the
  work that `task.description` describes?" (true = part of the work, or a test/export/
  dependency/config/doc entry it needs)
- `stub_Fn` (noul) for every file: "Does `changes.Fn.diff` add stub code where
  `task.description` asks for working logic?" (criteria list TODO/FIXME, `pass`, `...`,
  NotImplementedError, empty body, skipped test, hard-coded return; a stub the task asks
  for is not a placeholder)

Thresholds (`THRESHOLDS`):
```
implements_fail 0.15   below → fail (unless completeness=partial with conf ≥ 0.60)
implements_pass 0.80   below → uncertain
scope_out       0.30   unlisted file below → uncertain ("unlisted and not for this task: …")
scope_in        0.70   [0.30,0.70) → NOTE only on a pass ("unlisted, relation unclear")
stub_flag       0.30   ≥ → uncertain;   stub_fail 0.85  ≥ → fail
completeness_conf 0.60 not complete or conf < 0.60 → uncertain
```
Evidence for per-file design: on 40 real tasks, whole-diff questions gave 30 uncertain /
4 pass; per-file gave 15 uncertain / 25 pass at the same cost.

Budgets: diff cut to 40k chars (20k tok at 2 chars/token — a 71,820-char diff overflowed
32k tokens, #392); per file keep header + head/tail of hunks with an elision marker; on
`400 max_tokens_exceeded` retry ONCE at 10k chars; second overflow → `skipped_too_large`.
Questions over 64k tokens are dropped by priority (scope for unlisted first, then stubs for
the largest code files) and listed in `skipped_questions`.

Modes (`jev:` in `.dk/config.yaml`, env `DK_JEV_*` overrides):
```yaml
jev:
  mode: shadow          # off (no call, no SDK import) | shadow (log only, exit 0) | enforce (exit 1 on confident fail)
  model: ~typesafe/jev-latest
  fallback_model: typesafe/jev-1.13
  on_error: open        # open (outage → exit 0) | block (→ exit 1)
```
In enforce, `uncertain`/`partial` go to the reviewer, only `fail` blocks. Key:
`OPENROUTER_API_KEY` from env, else `.env.local` of the MAIN checkout (worktrees have no
.env.local — a parallel-mode bug).

Launcher `jev_gate.py`: stdlib-only, runs `uv run --quiet --script dk_jev.py gate`; turns
"uv missing / uv could not resolve SDK" into on_error; never exits other than 0/1 (never
127); 80 s deadline inside the 90 s gate timeout (HTTP 25 s, retry budget 30 s).

Output: stdout line `jev[shadow] T012: uncertain — possible stub in src/x.py (0.41)
[notes: …]` and a JSONL row in `.dk/telemetry/jev/gate.jsonl` (main checkout):
```json
{"ts":"…","task_id":"T012","mode":"shadow","decision":"pass|fail|uncertain|error|skipped_too_large|skipped",
 "reason":"no_task_context|task_not_found|no_reviewable_diff|no_api_key",
 "reasons":[…],"notes":[…],"answers":{"implements":{"noul":0.93},…},"files":{"F1":"src/…"},
 "listed":[…],"unlisted":[…],"questions":7,"skipped_questions":[],"diff_chars":12345,
 "truncated":false,"retried":false,"model":"…","input_tokens":812,"cost_usd":0.000034,"latency_ms":900}
```
Every run writes a row, even skips (#357).

### 1b. `coverage` — /dk-analyze pre-pass
`python3 .dk/scripts/typesafe/jev_run.py coverage --feature <f> [--json] [--with-sc]`
State: every task row keyed by id with `[kind:]`,`[model:]`,`[needs:]`,`[P]`,`[US]` and all
FR/SC refs **removed** (so Jev can't read the answer off the row) + FR definitions from
spec.md (`--with-sc` adds SCs).
1. Per FR, a choice over row ids: "Which task row in `rows` does the work that requirement
   `requirements.FR-x` asks for?" (batched to budget: ≤32k state + longest q, ≤60k total,
   3.0 chars/token estimate, `--max-usd` 0.05 default).
2. For each FR's top 3 candidates, pair noul: "Does task row `rows.T` do the work that
   requirement `requirements.FR-x` asks for?" (true = builds/configures/tests/documents it
   in whole or substantial part; false = touching a related topic is not enough).
Score = max pair noul → `gap` < 0.50 ≤ `weak` < 0.70 ≤ `covered`. Also lists FRs cited by
no row, and citations Jev doesn't match (context, not findings). Saved to
`.dk/specs/<f>/coverage.jev.json`. Evidence: citing row top-1 for 92% of FRs, top-3 98%;
hold-out AUROC 0.95; <0.5 caught 6/10 gaps with 1/55 false alarms; <0.7 caught 9/10 with
7/55. A single "does any row do FR-x?" noul caught only 2/10 — not used.
Never fails the caller: off/no key/no uv/timeout (150 s)/error → ONE `jev: …` note, exit 0.

### 1c. `kinds` — task-kind classification for lane allocation
One choice per open row without `[kind:]`/`[docs]`/`[intent:verify]` over
setup/test/docs/refactor/code (criteria text in `KIND_CRITERIA`). Used only at confidence
≥ 0.80. Accuracy 0.93 overall, 0.95–0.97 at ≥0.8 on 85–93% of rows; regex was 0.65;
Jev choosing the lane directly scored 0.63 — so lane stays a rule table over kind. Cached
in `kinds.jev.json` keyed by tasks.md hash.

### Valuable vs overbuilt
Valuable: the per-file question design and thresholds; code-decided `listed_in_task`;
fail-open, never-127 launcher; one JSONL row per run; coverage's strip-the-refs + two-stage
(choice → pair noul) design; shadow default. Overbuilt: 283-line config glue (legacy
`.dk/jev.yaml` migration, `.env.example` backfill, preset interplay), two launchers with a
duplicated YAML parser, the question-budget priority dropper (rare), 1900 L of tests.

### Minimal re-impl (~350 L total)
`jev.py` as one `uv run --script` file with subcommands `gate` and `coverage` (+ optional
`kinds`), inline deps `typesafe-sdk`. Reads `jev.mode/on_error` from the harness config
(one flat YAML read) or env. Gate ≈ 200 L (parse row, split diff, cut to budget, one call,
decide, log JSONL, print verdict). Coverage ≈ 120 L. Wrap in a 20-line bash shim that
exits 0 in off mode and maps missing uv/key to on_error. Emit the verdict line on stdout
(the harness streams it).

---

## 2. dk-analyze — cross-artifact audit

Source: `templates/commands/dk-analyze.md` (168 L). No reference bundle.

Order: **decided checks first, judged checks second.**
1. Prereqs: `check-prerequisites.sh --json --require-tasks --include-tasks`; load spec,
   plan, tasks.
2. Decided (tool output, cite ids verbatim):
   - `graph cycles` → CRITICAL (`GRAPH-CYCLE`); `GRAPH-MISSING-DEP` ([needs:] to a
     nonexistent task) also critical.
   - `graph orphans` (no file, no dep).
   - `graph declarations` (warnings, always exit 0), each reported as `low` with task id:
     `TASK-NO-TEST` (row declares Python/TS-JS/Go code but no test file and no row declares
     a test with the same file stem; exempt: `__init__.py`, `index.*`, `.d.ts`,
     `*.config.*`, `setup.py`, `doc.go`, `*.gen.*`, `generated/`, `migrations/`);
     `TASK-NEW-PKG-NO-MANIFEST` (code in a new monorepo member — from workspaces globs
     else `packages|apps|services|libs/x` — with no row declaring package.json/pyproject);
     `TASK-NEW-PKG-NO-TSCONFIG`; `TASK-NEW-PKG-NO-INIT` (new `src/<pkg>/` without
     `__init__.py`). Two `[P]` rows declaring the same manifest are already a
     conflicts-with edge — don't double report.
3. Jev coverage pre-pass (when on) → verify by reading only `weak`/`gap`/uncited FRs;
   if a `jev:` note was printed instead, do the full manual pass.
4. Judged passes:
   - Coverage gaps: requirements with zero tasks; tasks with no mapped requirement; user
     stories without acceptance criteria.
   - Inconsistencies: terminology drift; task file paths not matching plan's structure;
     conflicting requirements.
   - Underspecification: vague requirements without measurable criteria; missing
     acceptance scenarios; undefined error handling.
   - Dependency errors: tasks referencing artifacts not yet created; ordering
     contradictions; circular deps.
   - Missing dependencies: packages referenced but not in setup tasks; services referenced
     but not provisioned.
5. Severity: critical / high / medium / low / info. Concrete fixes (file+line) for
   critical/high. `--fix` applies fixes; re-analyze after fixing, max 2 iterations.
   Never invent requirements.

Output:
```
Analysis Report:
  CRITICAL: n  HIGH: n  MEDIUM: n  LOW: n  INFO: n
  <findings with suggested fixes>
```
Machine-readable (`dk.findings.v1`), required for `auto`'s `loop_until: no_high`:
```json
{"id":"A1","severity":"high","title":"FR-004 has no task",
 "location":{"path":".dk/specs/<f>/spec.md","line":42},"source":"dk-analyze"}
```
Stable ids across re-runs. External analyzers may drop `.dk/specs/<f>/findings/<tool>.json`
in the same schema: cite them, they can block but never approve.

Keep: the whole body is ~100 lines of good prompt. Drop: the result-file envelope
plumbing; keep the findings list as a JSON file the skill writes
(`.dk/specs/<f>/analysis.json`) so auto/loop can read "no high".
Minimal re-impl: skill markdown (~90 L) + `dk graph check <feature>` (cycles, missing
deps, orphans, sparse, declarations) emitting JSON findings.

---

## 3. Dependency graph

Sources: `src/dkify/graph/model.py` (348), `build.py` (489), `fingerprint.py` (276),
`declarations.py` (324), `triage.py` (358), `render.py` (103), `graph_cli.py` (431),
`templates/commands/dk-graph.md`.

### Model (`dk.graph.v1`)
Nodes: feature, task (`task:<feature>/T012`), file (`file:<path>`) (+ stage, decision,
tag, run, handoff, issue, intent, batch — mostly unused). Edges:
- `depends-on` — declared (`[needs:]`) or **inferred from phase order**
- `touches-file` — declared (declaration clause)
- `conflicts-with` — inferred: two tasks writing the same file (`why: "both write X"`)
- `belongs-to` task→feature. Each edge has `source: declared|inferred` and `why`.

**Phase order is structural:** every task in phase N depends-on every task in the nearest
preceding non-empty phase (`why: "phase order: <label>"`). Consequence: waves never cross a
`## Phase` heading; `[P]` is informational — parallelism comes only from tasks in the same
phase that don't conflict and whose [needs:] are satisfied. (`[P]` is recorded as
`attrs.parallel` but waves don't read it.)

Diagnostics: `GRAPH-CYCLE` (error), `GRAPH-MISSING-DEP` (error), `GRAPH-DUP-ID` (error),
`GRAPH-TASK-ID-SUFFIX` (error, row skipped), `GRAPH-TASK-ID` (info, not zero-padded),
`GRAPH-SPARSE` (warn, >50% of tasks are orphans), `TRIAGE-INVALID`.

### Queries
- **cycles()**: iterative DFS (white/grey/black, sorted adjacency) over depends-on; each
  cycle deduped by node set; returns `[a, b, c, a]`. Iterative because long chains hit
  Python recursion limit (#402).
- **waves(feature, max_size)**: returns [] if any cycle. Pending = tasks not done and not
  held (and in feature). Loop: `ready = sorted(t in pending with deps ⊆ satisfied ∪
  (tasks − pending))`; if none ready → stop (remaining are blocked, never emitted as a
  final wave); greedily add ready tasks in id order, skipping any that conflicts with one
  already in the wave, stop at max_size; emit; mark wave satisfied. Conflicting tasks spill
  to the next wave.
- **blast_radius(path)**: tasks with touches-file → path, plus everything that
  transitively depends-on them (BFS over reverse depends-on). Sorted.
- **critical_path()**: longest depends-on chain (memoized post-order, iterative).
- **orphans()**: tasks with no touches-file and no depends-on.
- **why T012**: explains edges with source/why.
- **render**: mermaid.

Plus in fingerprint.py: `waiting_on_held(rows)` (unticked rows whose [needs:] reach a held
row transitively), `held_back` (also by phase order), `refusal_for(rows, id)` ("T005 is
deferred (⏸) — un-defer it first" / "waits on held row(s): …").

### Persistence / fingerprint / staleness (overbuilt)
`.dk/graph/graph.json` is committed, deterministic (sorted, no timestamps).
`built_from: {path: digest}`; for tasks.md the digest is `graph_fingerprint` =
sha256(`GRAPH_PARSER` salt + canonical text with checkbox/glyph/deferral-note/CRLF/trailing
whitespace normalized and `[model-auto|fallback|reviewer|kind:]` stripped). So ticking a
box does not stale the graph (DK-OS item 19: every tick used to), but a `[needs:]` edit
does. `load_graph` overlays live checkbox/held state. `--strict` refuses a stale graph;
swarm refuses stale/erroring/cyclic graphs. `certificate_fingerprint` additionally strips
all routing markers — used by the refinement certificate ("tasks content came out of
refinement"). "Adopt" (auto adopt) walks existing artifacts into a run.
→ **Drop all of it.** Parsing a 300-row tasks.md takes milliseconds; compute the graph on
every call. No committed graph.json, no staleness, no fingerprints, no certificates.

### Minimal re-impl (~300 L Python, stdlib)
`dk graph {check,waves,blast <path>,path,why <id>} --feature F [--json] [--max N]`.
Parse rows (§0) → edges (needs, phase order, file conflicts) → the five queries +
declarations lint (TASK-NO-TEST, NEW-PKG-NO-MANIFEST/INIT; skip TSCONFIG/workspace glob
parsing initially). Emit JSON and a human table; exit non-zero on cycle/missing-dep for
`check`.

---

## 4. Stage and conductor

Sources: `templates/commands/dk-stage.md` (81), `reference/dk-stage/{modes,conventions,
example}.md`, `templates/scaffold/stage-status-template.md`, `gate-vocabulary.md`,
`templates/scripts/read-stage-status.sh`, `src/dkify/pipeline/stage.py` (203);
`templates/commands/dk-conductor.md` (144), `src/dkify/pipeline/conductor.py` (143),
`advise.py` (193).

### Stage — problem
A 150-row tasks.md is not one PR. Stages bundle phases into PR-sized units with explicit
entry/exit gates and a checkpoint file a cold session can resume from. Phase (structure,
from dk-tasks) ≠ stage (PR, from dk-stage) ≠ wave (parallel batch, from graph).

Modes: `init | status (default) | next | exec [--parallel] | defer <TID> "<tag>: reason" |
close | replan --note | resume`. Never writes code, never invokes another skill (emits the
command to run), never touches spec/plan/research/data-model/contracts.

Init heuristics: Phase 1 Setup + Phase 2 Foundational = Stage 1, always; hardware/
procurement-blocked phases → own ⛔ stage; stories sharing foundational code bundle;
operator-sign-off tasks split to N+1 with Stage N `code-only-safe`; hardening + polish =
final two stages; aim for 4–7 stages.

`stage-status.md` format (the parser in stage.py reads these exact lines):
```markdown
# Feature 012-auth-refresh — Stage Status (as of 2026-09-28)

**Branch**: feature/012-auth-refresh
**Feature dir**: .dk/specs/012-auth-refresh/
**Pipeline state**: init | in-progress | closing | done
**Current stage pointer**: Stage 2
**Last updated by**: /dk-stage close at 2026-09-28T10:00Z

## Dashboard

Stage 1 ✅  Stage 2 ⏳  Stage 3 ⏳

---

## Stage 2 — Refresh endpoint + client ⏳

**Entry gate**: Stage 1 merged + post-merge validation passed
**Exit gate type**: runtime-green | code-only-safe
**Exit gate**: all tests pass + PR merged
**Task range**: T018-T031,T040
**Delegated via**: /dk-implement | /dk-swarm
**PR**: not opened

- ⏳ T018 — Add refresh token table
- ✅ T019 — …

**Deferred from Stage 2** (with explicit reason + natural reschedule):
- ⏸ T043 — operator-sign-off: Doppler token scope per D012 — natural reschedule: after ops approves — preconditions doc: verification/T043.md

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|
| no runtime state changed | — | — |

## New decisions by stage
## Recommended pre-merge actions
## Replan history

## Next action

Run `/dk-stage exec` to start Stage 2.
```
Parser regexes: pointer `^\*\*Current stage pointer\*\*:\s*Stage\s*(\d+)`; heading
`^##\s+Stage\s+(\d+)\s*[—\-–]\s*(title)\s*([✅⏳⏸⛔])?$`; range `^\*\*Task range\*\*:`
(spans `T010-T017`, commas); rows `^-\s*([✅⏳⏸⛔])\s*(T\d+)`.

Invariants: "Next action" line always last and non-empty (cold-resume contract; if unsure
write `Run /dk-stage status --repair`); stage numbers never change; closed stages
immutable (replan rewrites only ⏳/⏸/⛔); every defer = what + tagged why + when;
production-state table append-only, each close adds ≥1 row or the sentinel.
Defer tags (closed vocabulary): `hardware-block:`, `operator-sign-off:` (also writes
`verification/<TID>.md` stub with `**Signed-off-by**:` line; stage can't close until
filled), `dependent-task:`, `scope-split:`, `risk-defer:`. Defer also rewrites the tasks.md
row: `- [ ] ⏸ T043 (deferred — operator-sign-off) …original…`.
Close: all rows ✅/⏸ (refuse on ⏳/⛔); ask one yes/no exit-gate question
(runtime-green: tests green AND PR merged AND reachable end-to-end; code-only-safe: safe
behind documented fallback AND merged AND follow-up tracked); append decisions (D-numbered)
to `.dk/memory/decisions.md`; production-state rows; mark ✅, advance pointer or
`Pipeline state: done`; update Next action; append a line to
`<feature>/memory/changelog.md`.
`read-stage-status.sh FEATURE_DIR` → JSON `{stage_status_exists, feature_dir,
pipeline_state, current_stage, dashboard, next_action}` (grep/awk; ~50 L). Engine
`--stage` flag scopes implement/swarm to the current stage's range strictly.

Keep: the file format, the invariants, defer tags, the Next-action contract, `--stage`
scoping. Drop: `dk.stage-status.v1` wire schema/feature_sync, gate-type/gate-state
modelling in Python, the distributor sandbox table in gate-vocabulary.md.
Minimal: skill (~120 L incl. modes inline) + template + `dk stage json` (~60 L, or keep
the bash script) + `--stage` filter in `dk graph waves`/`dk next`.

### Conductor — problem
Choose the next move for a feature and verify it, with an append-only decision log
(`conductor-status.md`). Modes: triage, refine, status, plan, decide, run, hold, resume,
close. Options ranked for the current frontier: implement <range> / swarm / distribute /
stage init|replan / analyze / checklist / hold — each with fit, product, verification gate,
blast. Hierarchy: spec = what done means; plan = sequence; tasks = queue; stage-status +
graph + ledger = ground truth. Never implements or commits; a rollback is a decision, not a
failure; feature closes only when every US/SC in spec has evidence.
`advise.py` (deterministic executor choice per wave): one task → implement; wide wave and
serial cost < parallel cost with a live session → interactive; else swarm. Crossover
calibrated from ledger medians (defaults headless 420 s, interactive 90 s; min 3 samples;
ignore runs < 1 s).
Verdict: **overlaps the new swarm lead-agent role.** Fold "rank options → pick → verify →
log" into the swarm/implement lead skill's opening step; keep the append-only decision log
idea (one line per decision in stage-status or a `decisions` section). Drop triage/refine
(intent/issue graph), the Python conductor loop and the calibrated advisor (replace with the
one-task/wide-wave rule).

---

## 5. Implement loop

Sources: `src/dkify/pipeline/implement.py` (2046), `gates.py` (405), `gate_presets.py`
(122), `gitops.py` (745), `escalation.py` (638), `reviewer.py` (399),
`templates/scaffold/gates.yaml`, `templates/scripts/gate-changed.sh`,
`templates/commands/dk-implement.md` (213), dkd `declared_outputs.py`, `runtime/result.py`.

### Cycle (per task)
1. Refuse if a `[needs:]` dependency hasn't landed (named, with remedy), or row is held.
2. Snapshot BEFORE the agent writes: `pre_sha = HEAD`, `preexisting_untracked =
   git ls-files --others --exclude-standard`, dirty tracked snapshot (content fingerprints).
3. Agent does ONE task, does not commit, does not tick.
4. **G3 empty-done check**: task changes excluding pipeline paths must be non-empty (unless
   `[docs]`/`[kind:docs]`, `[intent:verify]`, or `already_satisfied` with evidence). A
   `change` row that touched NONE of its declared outputs is rejected; touched ≥1 → judged
   by gates, untouched ones recorded as `untouched_declared` warning (#435). Directory
   declarations (trailing `/`) match any file beneath.
5. Preflight gates (tool resolvable?) — an unresolvable tool is `gate_unavailable`, an
   ENVIRONMENT fault; stop before spending an agent.
6. Run gates in order, **stop at first failure**, env: `DK_TASK_ID DK_FEATURE DK_PRE_SHA
   DK_RUN_ID DK_VENV`, engine PYTHONPATH scrubbed.
7. Green → (optional reviewer) → commit only the task's paths with subject
   `T012: <description ≤72 chars, markers stripped>`, trailer `Run-Id: <id>` + attribution;
   tick the row (`- [x]`, glyph preserved byte-exact).
8. Red → **save attempt** to `refs/dkify/attempts/<run_id>/<task>` (commit of task paths,
   pipeline and protected paths excluded; message "T012: preserve gate_failed attempt …
   never merged"), then **scoped rollback**: `reset` tracked files to pre_sha, delete only
   untracked files NOT in preexisting_untracked, never anything under PIPELINE_PATHS
   (`.dk/runs/ .dk/telemetry/ .dk/specs/ .dk/graph/ .dk/memory/ .dk/plans/ .dk/bugs/
   .dk/packs/ .dk/gates.yaml`) or `rollback.protected_paths`; D022 guard refuses to clean
   > `max_files` 100 or > `max_bytes` 100 MB (config `rollback:` block). Origin: a blanket
   `git clean -fd` deleted an 8.6 GB evidence corpus and `.claude/` (SEV-1).
   `recover <run> --adopt|--discard <task>` brings a saved attempt back or throws it away.
9. Deferred with real code half written → commit real diff, no tick, no gates, record sha.

### gates.yaml
```yaml
gates:
  - name: ruff
    command: "bash .dk/scripts/bash/gate-changed.sh ruff check"
    must_exit: 0
    timeout_s: 60
  - name: mypy
    command: "bash .dk/scripts/bash/gate-changed.sh mypy --strict"
    must_exit: 0
    timeout_s: 120
  - name: pytest
    command: '"${DK_VENV:-.dk/.venv}/bin/pytest" -x -q'
    must_exit: 0
    timeout_s: 180
    min_tests: 1              # sum of "\d+ passed" in ANSI-stripped output
    max_skips: 0              # sum of "\d+ skipped"
    forbid_output: ["no tests ran", "collected 0 items"]
  - name: jev                 # keep LAST
    command: "python3 .dk/scripts/typesafe/jev_gate.py"
    must_exit: 0
    timeout_s: 90
reviewer:
  schema: dk.reviewer.v1
  enabled: false
  allow_self_review: false
  timeout_s: 300
```
Presets (`gate_presets.py`): python (above), ts (`pnpm lint` 60 / `pnpm tsc --noEmit` 120
/ `pnpm test --run` 180), go (`go vet ./...` 60 / `go test ./...` 180), none. Unknown keys
under `gates:` are errors; names unique; no gates = reported, not defaulted.
Policy failure (forbid/min/max) → exit_code 3 with reasons in stderr. Timeout → exit -1,
stderr tail ends `TIMEOUT after 180s`, partial output kept (#364). 127 = never ran.
`failure_reason`: "pytest timed out after 180s (ran 3m00.1s)" / "ruff: exit 1".

**gate-changed.sh** (valuable): lint/typecheck only files this task changed (staged +
unstaged + untracked `*.py`, deletions excluded); exit 0 "nothing to check" when none;
exclude `vendor/* third_party/*` + `.dk/gate-exclude` globs; **refuses green if git fails**
(temp file + status check, not process substitution — #57.3); bash 3.2 safe; 127 with a
remedy if the venv tool is missing. Why: repo-wide `ruff .` had 781 pre-existing findings →
a gate that can't go green gets waived.

Gate log capture: stdout/stderr tails of 4096 chars each, secrets redacted, stored on the
run and shown to the reviewer/next attempt. Planned (not landed): full logs + argv + diff
at failure ("capture bundle").

### blockers.md (`.dk/specs/<f>/memory/blockers.md`, pipeline path, survives rollback)
Agent-facing format:
```markdown
## T004-B002 — Doppler token not provisioned (2026-09-28)
**Workaround**: 503 fallback
**Status**: Active
**Affects**: T004, T009
```
Harness appends (idempotent) from the agent's result: `- T004-B003 — <text>`. Ids are
**task-scoped** `T004-B002` (#358: per-file numbering collided across parallel lanes and
`merge=union` kept one line). A defining line starts with the id (`- T004-B001 — …` or
`## B001 — …`); ids mentioned elsewhere are references, rewritten to the scoped id, never
renumbered. Result blockers: `{"id","title","status"}`; any status other than
resolved/closed/fixed/done = ACTIVE, and an active blocker downgrades `done` → `blocked`.

### Task state (#256, #330, #427) — `task_view`, the single reader
Outcome per task = its LATEST ledger record (task or worker kind; last wins):
- `LANDED = {done, deferred, blocked}` → skipped by a plain run (tick or no tick);
  `HELD_OUTCOMES = {deferred, blocked}` re-run only with `--rerun`.
- `discarded` → pending again. `dependency_unmet` → not landed, not held, nothing ran.
- `awaiting_merge`: a swarm lane `done` whose commit is not in HEAD history and whose row
  is not ticked — **not landed** (dependents wait) and **not runnable** (don't redo work
  waiting to merge).
`TaskView(runnable, landed, waiting, out_of_stage)`: runnable = pending rows (unticked,
not held, not behind a held row by [needs:] or phase order), minus landed, minus rows whose
dependency can't land in a plain run (transitively; a dependency that is itself runnable
does NOT make a row wait). `waiting` maps row → [(dep, why)] e.g. `("T005","deferred")`,
`("T009","not landed")`. Read ONCE per view. Consumers: status, next, run, conductor,
MCP tasks tool, swarm planner, dkd walk — they cannot disagree.
Perf (#427 rounds 7–8): "is lane commit merged?" was one `merge-base --is-ancestor` per
row = 600 git calls for 300 tasks (12 s). Now: check tick first (no git); ≤N candidates →
per-commit; more → `git merge-base --octopus <bases>` then ONE `git rev-list HEAD --not
<common>`; never date filters (skewed committer dates hid merged lanes); git failure raises.
→ 0.5 s.

### Escalation (#405/#414) — see §7.

### Result protocol (dk.result.v1)
Agent writes `.dk/runs/<run_id>/result.json` last, always:
```json
{"schema":"dk.result.v1","run_id":"…","command":"dk-implement","ok":true,"outcome":"done",
 "summary":"one sentence","artifacts":[{"path":"…","action":"created"}],
 "blockers":[{"id":"B004","title":"…","status":"Resolved"}],"next_command":null,"payload":{}}
```
outcome ∈ done|blocked|deferred|gate_failed|timeout|agent_error|no_result. Channels in
order: file → native JSON envelope (telemetry only) → `DK_RESULT_V1:{…}` stdout sentinel
(recorded as degraded) → artifact inspection → `no_result`.

### Interactive mode (the one that maps onto "native to the agent")
`dkify implement next` (snapshot + open run; refuses a second open run) → agent writes code
in-session, uncommitted → `dkify implement verify` (gates → commit|rollback) →
`implement abandon` (close run, leave tree). Appends one JSON line per finished task to
`.dk/specs/<f>/runs.jsonl` (in git, diffable in the PR).

### Valuable vs overbuilt
Keep: snapshot-before, gates stop-at-first-fail with DK_* env, gate-changed.sh, policy
fields (min_tests/max_skips/forbid_output), commit-on-green scoped to task paths, attempt
ref before rollback, scoped rollback with pipeline + preexisting protection and size guard,
G3 declared-output rule, task-scoped blockers, latest-record-wins state, awaiting_merge,
interactive next/verify, runs.jsonl. Drop: sqlite ledger + store + telemetry export,
reviewer via second headless agent (make it a native subagent), 4-channel result
detection (native skill = the agent itself reports), headless transport for all 7 CLIs.

### Minimal re-impl (~450 L Python + 110 L bash)
`dk task next|verify|abandon|recover|status` + `dk gates run`. State: tasks.md ticks +
append-only `.dk/specs/<f>/runs.jsonl` (`{run_id, task_id, outcome, commit_sha, base_sha,
attempt_ref, gates:[{name,exit,elapsed_ms,tail}], untouched_declared, ts}`) — latest line
per task wins. Open run in `.dk/runs/current.json` (pre_sha, untracked list). Stream every
gate's name/command/exit/elapsed and the tail on failure to stdout (EMIT). Full gate logs
to `.dk/runs/<run>/gates/<name>.log` on failure (cheap and fixes the 4 KB complaint).

---

## 6. Swarm → multi-agent coordinated swarm

Sources: `src/dkify/pipeline/swarm.py` (448), `worktree_setup.py` (97) + dkd
`worktree_setup.py`, `gitops.py`, `templates/commands/dk-swarm.md` (139),
`tags/budgets.py::max_workers`.

### Current algorithm (`run_swarm`)
1. `require_refinement`; cap = min(`--max-workers` default 4, PARLL `max_workers`).
2. `plan_waves`: load graph; refuse if missing, stale, has error diagnostics, or cycle;
   `graph.waves(feature, max_size=cap)`; filter to `task_view().runnable_ids`; with
   `--stage`, filter to current stage range; drop empty waves.
3. Preflight lanes resolvable for the agent (models.yaml) and gate tools; read
   `execution.worktree_setup` (malformed → refuse before anything runs).
4. **Stash, don't commit** the user's tree: named stash `dkify swarm pre-flight <run_id>`,
   recorded; restored in `finally` (old version force-committed the user's work).
5. Per wave, three phases:
   - worktrees **serially** (`git worktree add` races on .git metadata):
     branch `dkify/wt/<run_id>-<task>`, path `.dk/runs/<run_id>/worktrees/<task>`.
   - agents **in parallel** (ThreadPool, lanes = min(cap, len)): each lane runs worktree
     setup then `implement_task_escalating(wt, tick=False, gate_root=root)` — gates,
     scoped rollback, escalation all inside the lane; Ctrl-C terminates all agents.
   - integration **serially, in wave order** (reproducible): import lane ledger record as
     `worker`; `done` with no commit (already satisfied / verify) → tick + remove worktree;
     failure → keep worktree + branch, record retained path; success → `git merge` into
     root with message `Swarm: merge T012 (wave 2)\n\nRun-Id: …` + trailer,
     **`keep_ours` for `.dk/specs/<f>/tasks.md`** (lanes branch from one tip; a lane's
     tasks.md would conflict — #384), then tick in a tasks.md-only commit immediately
     (so the stash restore can't conflict with it and a later failure can't lose it).
   - **Conflict → `git merge --abort`, surface paths, keep branch; never auto-resolve.**
     Operator: re-run the loser sequentially or merge by hand.
6. Any wave not clean (conflict or non-done lane) → halt after that wave.

### Worktree setup hook (#424/#450)
```yaml
execution:
  worktree_setup: pnpm install --prefer-offline && pnpm -r build   # or a list of commands
  worktree_setup_timeout_s: 600
```
Runs in every fresh task worktree after `worktree add`, before the agent. Tracked state
(HEAD + every `git status` path with content hash) is snapshotted before/after; ANY change
fails the setup (outputs must be gitignored), so the task diff/Jev/rollback only see work
after setup. Failure/timeout/dirtying = ENVIRONMENT failure: blocker to the target's
blockers.md (committed immediately), no agent, no escalation. Output tail logged to the
run transcript.

### Caps (PARLL)
`budgets: - id: PARLL, enforcement: hard, limits: {max_workers: 4, max_worktrees: 4}`,
optionally scoped to commands. `--max-workers` can only lower it. Waves already never
contain a file conflict, so the cap is machine capacity, not a safety guess.

### Rebuild as native lead + workers
Lead (the user's Claude Code / Codex session, running the `dk-swarm` skill):
1. `dk graph waves --feature F --stage --json` (refuses on cycle/missing dep; says
   SPARSE). `dk stash save` (named).
2. For each wave: `dk swarm prepare <task…>` (serial worktree add + setup hook + writes
   `.dk/runs/<run>/lanes/<task>.json` brief: row, acceptance lines from spec.md for cited
   FR/SC ids ≤20 lines/4 KB, blockers, prior attempts).
3. Spawn one worker subagent per task, in parallel (Claude Code: Agent tool with
   `isolation: worktree` or cwd = prepared worktree; Codex: its native subagent/exec per
   worktree). Worker skill: implement ONE task, then `dk task verify` inside its worktree
   (gates, commit-on-green on the lane branch, attempt ref + rollback on red), report
   result JSON. Worker never merges, never ticks.
4. `dk swarm merge <task>` serially in wave order: merge lane branch with keep-ours
   tasks.md → tick commit → remove worktree; on conflict abort + print paths + keep branch.
   Lead decides: re-run sequentially or hand-merge. Never combine both sides.
5. Escalation: lead re-dispatches a failed lane one rung up (worker subagent model choice =
   lane → per-agent model via models.yaml), with the "What went wrong on prior attempts"
   section; environment failures stop with a blocker.
6. `dk stash restore`. Print the wave table.
CLI surface ≈ 200 L; lead skill ≈ 120 L; worker skill ≈ 60 L. Emit: every step prints a
structured line (`wave 2/5: T012,T013` / `lane T012: gates ruff✓ mypy✓ pytest✗ (exit 1)` /
`merge T013: conflict src/x.py`) — JSON with `--json`.

---

## 7. Tags, budgets, lanes, escalation

### Tags (`.dk/tags.yaml`, `dk.tags.v1`) — sources `src/dkify/tags/{model,check,budgets}.py`
```yaml
version: 1
tags:
  - id: NOLOG
    title: No secrets, tokens, or credentials in logs
    category: security
    severity: error            # error | warn | info
    active: true
    scope:
      include: ["src/**/*.py", "src/**/*.ts"]
      exclude: ["**/tests/**", "**/*.test.*"]
    enforce:
      - kind: grep             # regex per line over in-scope files
        pattern: '(?i)\b(log|logger|logging|console|print)\b\s*[\.\(]…'
        must: absent           # absent | present
        message: "a credential-shaped identifier appears inside a log call"
      - kind: command
        run: ".dk/.venv/bin/pytest -q tests/test_leak_rule.py"
        must_exit: 0
      - kind: file_exists
        path: docs/SECURITY.md
        must: present
      - kind: pytest           # selector → `pytest <selector>`
        selector: tests/test_x.py
      - kind: manual           # migration debt: always SKIP, never PASS
        note: "no check written yet"
    guidance: |
      Redact before logging.
```
Rules: a tag with no enforcement is refused at load ("if you can't write a test for it,
it's a guideline" → constitution). Line-level opt-out: `# dk:allow NOLOG <reason>` exempts
that line for that tag only. Walk skips `.git .venv node_modules __pycache__ dist build
.dk/runs .dk/telemetry` etc. `--changed` = `git diff --name-only` scope → used by the
PostToolUse hook (`tag-check.sh`: `dkify tag check --changed --severity error --quiet`,
exit 1 blocks with "do not switch a tag off to land work"). Command checks time out at 300 s.
`.dk/memory/tags.md` is generated from tags.yaml for agent context.
Keep: grep/command/file_exists, severity, scope globs, dk:allow, --changed hook.
Drop: manual & pytest kinds (command covers pytest), migration from tags.md, inactive
catalogue shipping. Minimal: ~130 L.

### Budgets (same file)
SPEND (usd per run/feature/day; actually WARN only — only claude takes a budget flag),
MDLFL (tier floor/ceiling per kind: docs max cheap; test/setup max mid; code min mid max
premium; review min mid — hard, clamps model resolution), PARLL (max_workers/worktrees —
hard), CTXBG/REREAD/OFFLD (scored from transcripts). Verdict: keep PARLL as a config
number; MDLFL collapses into the lane table; drop SPEND/scored budgets (no ledger to score).

### Lanes & models.yaml (`dkd/lanes.py`, `.dk/models.yaml`)
Lanes: `fast` (bulk: setup/tests/mechanical) < `docs` (cheap) < `mid` (ordinary code) <
`premium` (design, refactor, high risk/complexity); `judge` = reviewer only (premium tier,
never an implementer). Tier order bulk < cheap < mid < premium.
```yaml
models:
  fast:    {tier: bulk,    claude: haiku,  codex: gpt-5.6-luna}
  docs:    {tier: cheap,   claude: haiku,  codex: gpt-5.6-luna}
  mid:     {tier: mid,     claude: sonnet, codex: gpt-5.6-terra}
  premium: {tier: premium, claude: opus,   codex: gpt-6-astra}
  judge:   {tier: premium, claude: opus,   codex: gpt-6-astra}   # repo maps judge only to dkd/openrouter gpt-6-sol
```
(codex ids are this repo's configured values; verify against current Codex model names.)
Legacy aliases → lanes: flash/bulk-mechanical→fast, docs-cheap→docs, sonnet/impl-mid→mid,
opus/impl-premium→premium. Allocation rule table (distributor.yaml `allocator.rules`,
first match): complexity high→premium; risk high→premium; setup→fast; test→fast;
docs→docs; refactor→premium; code→mid. `[model:<lane>]` on a row = first lane AND
starting rung, **not a pin**; only `--force-model` pins (and disables escalation).

### Retry / escalation policy (dkd `retry_policy.py`, 631 L; engine `escalation.py`)
```yaml
execution:
  escalate: 'off'          # on to enable
  max_escalations: 1       # 1 + 1 attempts, + one same-model quota retry = ≤3
  escalation_chain:
    setup: [fast, mid]
    test: [fast, mid]
    code: [mid, premium]
    docs: [docs, mid]
    refactor: [premium]
```
- Retryable outcomes: `gate_failed, reviewer_rejected, model_error, timeout, stuck_loop,
  turn_halt`. NOT: sandbox_violation, conflict, budget_halt, reviewer_unavailable,
  gate_unavailable, deferred, interrupted, config/auth errors.
- Target order: `--escalate-to <lane>` (one retry, never below first) → row
  `[fallback:<lane>]` if strictly above the failed lane → next entry AFTER the failed lane
  on `escalation_chain.<kind>` → if failed lane not on chain, lowest chain entry strictly
  above by tier. **One rung, never down**; unknown rank → no escalation (reason recorded).
  Target must resolve for the agent in models.yaml.
- Each attempt: own record; earlier gets `superseded_by`; attempt saved to ref and tree
  rolled back before retry; retry prompt gets `## What went wrong on prior attempts` —
  per attempt: `### Attempt N — alias \`mid\` → outcome=gate_failed`, numbered reviewer
  blockers or top error pattern, and the attempt's diff (truncated) with an explicit note
  "DISCARDED: the tree is back at the task's starting state (a copy is kept at <ref>)".
- **Environment failures stop, never escalate** (`classify_environment_failure`, named
  signatures only, anything else escalates):
  gate source — engine module missing (`No module named dkify|dkd`), a gate tool missing
  from venv, leaked interpreter (`SRE module mismatch`, `Could not find platform
  libraries`, traceback frame in a foreign site-packages), `<tool>: command not found` for a
  gate tool. Setup tasks never get import_path. agent source — quota/rate limit (402/429
  patterns) → back off 60 s, retry SAME model once, then stop; credentials (`*_API_KEY …
  not set`, 401 unauthorized, `please run /login`, `not logged in`); agent CLI not on PATH.
  Worktree setup failure. Each writes blocker `T012: environment failure (<category>) —
  <reason>; not escalated: no model can fix this. Signature: \`…\``.
Minimal re-impl: ~120 L (targets + classifier regexes + prior-attempt renderer); in the
native swarm the LEAD applies it when re-dispatching a worker.

---

## 8. Everything else — keep/drop, one line each

- **dk-auto** (`pipeline/auto.py` 1235 L, `pipelines/auto.yaml`): phases specify(abort,
  guard feature_absent, not idempotent) → clarify(continue) → plan(retry 1) → tasks(abort)
  → graph build(continue) → analyze(continue, loop_until no_high, max 2); ledger record at
  every phase boundary; `resume` from first incomplete phase, refuses live runs; headless
  clarify questions stop at `blocked` and resume with `--answer`. KEEP as a skill that runs
  the phases in-session with a tiny `.dk/specs/<f>/auto.json` checkpoint (phase → status);
  drop the headless phase runner and yaml DSL.
- **lessons-learned** skill (37 L): read `.dk/memory/lessons.md` before work, quote
  relevant lesson; append `## DATE — Title / Context / What happened / Root cause / Lesson /
  Tags`, 5–8 lines, update instead of duplicate. KEEP verbatim.
- **principles.md** ("simple, complete, senior"; plan before 3+ steps; verify before done)
  KEEP. **decisions.md** (D-numbered, newest first, Context/Decision/Rationale/Tags, `<!--
  Next ID: D001 -->`) KEEP (stage close writes it). **lessons.md** KEEP. **stack.md** KEEP
  (constitution fills it; gate preset derives from it). **tags.md** generated from
  tags.yaml — KEEP generated, or drop and render into AGENTS.md block.
- **attribution.md**: author `--author="Dkify by Data Kinetic <dkify@datakinetic.com>"`,
  trailer exactly `Buy the ticket. Take the ride.\n\nCo-Authored-By: Dkify <…>`, forbidden
  vendor trailers (Claude/GPT/Codex Co-Authored-By, "Generated with"). KEEP the file +
  one commit-msg hook that strips forbidden trailers/appends the right one; drop the 292 L
  attribution.py + policy module.
- **Session naming / namespace** (`~/.dk/namespace.yaml`, `<org>/[<program>/]<project>/
  <focus>[+role][#n]`, roster, lineage ledger, DK051–053; 900 L): DROP from the core
  harness; at most a one-paragraph convention in AGENTS.md.
- **plan-before-edit hook** (PreToolUse Edit|Write): edits under `.dk/specs/<f>/` need that
  feature's plan.md except spec/plan/research/data-model/clarify/README. KEEP (small, real
  gate for spec artifacts).
- **Prompt-cache ordering**: every command body puts `## User Input / $ARGUMENTS` LAST so
  the invariant prefix caches. KEEP as a rendering rule.
- **Reference bundles** (`.dk/commands/reference/<cmd>/*.md`, loaded on demand per mode):
  KEEP the pattern — maps directly onto skill supporting files.
- **Overrides** (`.dk/overrides/commands/<name>.md` replace a body) KEEP (tiny).
- **Distributor, dkd, routing.py (leaderboard/evidence), mesh, fleet, carbon/DK-OS sync,
  telemetry export, sqlite store, packs, marketplace, credential broker, MCP server**:
  DROP (per brief). The MCP server's `dk_tasks`/`dk_graph_query` tools become plain CLI
  calls with `--json`.

## 9. Other optimizations worth carrying

1. **One reader of task state** (`task_view`) — status/next/run/swarm/lead all call one
   function; latest-record-wins; awaiting_merge; waiting-with-reasons. 4 disagreeing
   readers → 1.
2. **Bounded git ancestry** for "is it merged" (octopus merge-base + one rev-list; no
   dates) — 300-task status 12 s → 0.5 s.
3. **Gates scoped to the diff** (gate-changed.sh) and **refuse green on git failure**.
4. **Gate policy checks** (min_tests, max_skips, forbid_output with ANSI stripped) —
   catches "0 tests collected = green".
5. **127 vs red vs timeout** are three different outcomes; preflight tools before
   dispatch; environment failures produce blockers not retries.
6. **Keep partial output on timeout** + redacted tails; target: full log files on failure.
7. **Attempt refs before rollback** + **scoped rollback** protecting pre-existing
   untracked and pipeline paths, with a size guard.
8. **Declared outputs**: reject a done that touched none; warn on untouched declared.
9. **Stash, never commit** the user's tree; tick in a tasks.md-only commit immediately
   after each merge; lanes' tasks.md is keep-ours.
10. **Worktree setup hook with tracked-state isolation check.**
11. **Task-scoped blocker ids** (T004-B002) for parallel writers; `merge=union` on
    blockers.md.
12. **Acceptance text for judges**: row + spec.md lines naming cited FR/SC/US ids only,
    ≤20 lines / 4 KB — exact, never a prose search.
13. **Prompt prefix caching** (volatile input last).
14. **Jev at ~$0.00003/task in shadow** as a cheap scope-creep/stub detector before an
    expensive judge.
15. **Deterministic, explained advice** ("because" column) rather than opaque model calls.
