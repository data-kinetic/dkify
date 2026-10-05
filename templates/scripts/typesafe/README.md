# dk_jev — TypeSafe Jev: the semantic gate, and two planning commands

Shipped by dkify (`templates/scripts/typesafe/`); `dkify upgrade` refreshes this
directory, so local edits here are reported as drift.

A cheap negative filter that runs as the last gate in `.dk/gates.yaml`. It splits a
task's diff into files and asks TypeSafe's Jev (via OpenRouter), in one call:

- `implements` (noul) and `completeness` (choice) over all the changes;
- `scope_Fn` (noul), for each file the task row does **not** list: does it serve the task?
- `stub_Fn` (noul), for every file: does it add stub code where working logic is asked for?

Which files the task lists (`listed_in_task`) is decided in code, from the backticked
paths of the task row; Jev is never asked. Listed files get no scope question.

**Verdict** (every number in `THRESHOLDS` in `dk_jev.py`):

| decision | when |
|---|---|
| `fail` | `implements` < 0.15 (unless Jev is confident the work is `partial`), or any `stub_Fn` ≥ 0.85 |
| `uncertain` | `implements` < 0.80; any unlisted file with `scope` < 0.30 (`unlisted and not for this task: <paths>`); any `stub_Fn` ≥ 0.30; `completeness` not `complete` or its confidence < 0.60 |
| `pass` | none of the above. An unlisted file with `scope` in [0.30, 0.70) adds a `notes` entry (`unlisted, relation unclear: <paths>`) and does not hold the task |

Reasons and notes name files.

**Why per file** (v2, replacing four whole-diff questions). On 40 DK-OS-v3 tasks, the
whole-diff questions gave 30 `uncertain` and 4 `pass`, and 6 docs tasks were never
reviewed because their `.dk/**` deliverables were filtered out. The per-file questions
gave 15 `uncertain` and 25 `pass` at the same cost per call — 10 of those 15 only for an
unlisted file whose relation was unclear, which is now a note on a pass.

**What is reviewed.** Every file except pipeline state (`.dk/`, `.claude/`, `.goose/`),
lockfiles (`*.lock`, `*lock.json`, `pnpm-lock.yaml`, `yarn.lock`, `go.sum`) and minified
assets — and a file the task row lists is never dropped, so a docs task's `.dk/specs/**`
deliverable is reviewed.

**Question budget.** Jev takes at most 64k tokens of questions per call. Past that
(hundreds of files), the per-file questions are kept by priority: scope questions for
unlisted files first, then stub questions for the largest code files. The rest are
listed in the row's `skipped_questions` and named in `notes`.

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
  While Jev is on, `.env.example` names the key (`dkify init` writes it, `dkify upgrade`
  backfills it); `dkify config set jev.mode off` turns the gate off and needs no key.
- **Launcher:** gates.yaml runs `python3 .dk/scripts/typesafe/jev_gate.py`, a
  stdlib-only front for `uv run --script dk_jev.py gate`. It answers `off` without uv,
  and turns "uv not found" or "uv could not start the script" into `on_error`
  (open 0, block 1). It never exits anything but 0 or 1.
- **Log:** `.dk/telemetry/jev/gate.jsonl` in the main checkout (also from dkd worktrees).
  Each row's `decision` is one of `pass`, `fail`, `uncertain` (Jev answered), `error`
  (Jev unreachable or the call failed), `skipped_too_large` (see below) or `skipped`.
  A reviewed row also has `reasons`, `notes`, `answers` (keyed `implements`,
  `completeness`, `scope_Fn`, `stub_Fn`), `files` (`{"F1": path, …}`, to read the
  per-file answers), `listed` and `unlisted` (paths), `questions` (how many were asked)
  and `skipped_questions` (keys dropped by the question budget).
- **Size budget:** the diff is cut to 40k chars (20k tokens at a pessimistic 2 chars per
  token, under jev-1.13's 32k context), per file: every file keeps its header and the head
  and tail of its hunks. When something is cut, the state carries a `note` saying what the
  elision marker means. If Jev still answers `400 max_tokens_exceeded`, the gate retries
  once at a quarter of that (`retried: true` in the row). A second overflow is logged as
  `skipped_too_large`, not as an outage, and prints `jev: skipped_too_large — …`;
  `on_error` still decides the exit code (open 0, block 1).
- **Cost:** about $0.00003 per task (Jev 1.13, $0.042 per Mtok input).


## Planning commands: `coverage` and `kinds`

Two advisory commands ask Jev about a feature's `tasks.md` before any code exists. They
run through `jev_run.py`, a stdlib launcher like `jev_gate.py` (`uv` resolves the SDK;
the caller needs only `python3`):

```
python3 .dk/scripts/typesafe/jev_run.py coverage --feature <f> [--json] [--with-sc]
python3 .dk/scripts/typesafe/jev_run.py kinds    --feature <f> [--json] [--refresh]
```

Neither ever fails its caller. `jev.mode: off`, a missing key (the note says how to set
one), no `uv`, a timeout (`DK_JEV_TIMEOUT_S`, default 150s) or a Jev error each print ONE
`jev: …` note (with `--json`: `{"skipped": <reason>, "note": …}`) and exit 0. The caller
then does what it did before Jev. Each run ends with a spend line: calls, input tokens, $.

**Which checkout.** The feature (tasks.md, spec.md and the answers saved next to them) is
read in the checkout the command runs in, so a git worktree's branch-only spec is found.
Settings and `.env.local` come from the main checkout, as for the gate. `--root <dir>`
makes one directory the root for all of it.

**Budget.** The state and every question are estimated at 3.0 chars per token (3.2 was
measured on these rows). A call is packed to at most 32k tokens of state plus its longest
question, and 60k in total. Questions that do not fit go to another call. A single
question that cannot fit is refused before any call. `--max-usd` (default 0.05) stops
the run before an estimated call would pass it.

### `coverage`: the /dk-analyze pre-pass

The state holds every task row, keyed by id. `[kind:]`, `[model:]`, `[needs:]`, `[P]` and
`[US]` markers are removed, and so are all FR/SC refs, so Jev cannot read the answer off
the row. It also holds the FR definitions from spec.md; `--with-sc` adds the SCs.

1. For each FR, a Choice over the row ids: "Which task row in `rows` does the work that
   requirement `requirements.FR-x` asks for?" FRs are batched to the budget.
2. For each FR's top 3 rows, a literal pair Noul: "Does task row `rows.T` do the work
   that requirement `requirements.FR-x` asks for?" The covered score is the highest of
   the three, taken in code.

| status | covered score (`COVERAGE_THRESHOLDS`) |
|---|---|
| `gap` | < 0.50 |
| `weak` | 0.50 to 0.70 |
| `covered` | ≥ 0.70 |

The FR refs the rows cite themselves are compared with Jev's answer. The output lists
FRs cited by no row. It also lists citations Jev does not match: a row that cites an FR
but is not one of Jev's candidates for it with a score of at least 0.50. This is often a
row that serves several FRs, so it is context, not a finding. The output is a markdown
table on stdout (JSON with `--json`), saved to `.dk/specs/<f>/coverage.jev.json`
(`--out` changes where). /dk-analyze uses it as the evidence for its coverage section
and verifies only the `weak` and `gap` FRs by reading.

### `kinds`: task kinds for allocation

Kinds are asked only for the open rows with no `[kind:]`, `[docs]` or `[intent:verify]`
marker. The state holds just those rows. Each row gets one Choice over dkd's implementer
kinds (`KIND_CRITERIA`; a test pins it to `dkd.tasks.IMPLEMENTER_KINDS`), in as few calls
as fit the budget. The output is `{task_id: {kind, confidence}}`, saved to
`.dk/specs/<f>/kinds.jev.json` with the tasks.md hash. It is reused, with no call, while
tasks.md is unchanged; `--refresh` asks again.

`dkd allocate` runs this through the launcher as a subprocess. dkd never imports the SDK.
It takes a Jev kind only at confidence ≥ 0.8 (`JEV_KIND_MIN_CONFIDENCE`) and only for
a row with no explicit kind. Otherwise it keeps its regex (`infer_kind`). The lane is
still the rule table, applied in code to the kind. `tasks.routing.json` records each
row's `kinds[T].source`: `marker`, `jev` or `regex`, plus Jev's confidence and the
replaced `regex_kind`. Any failure falls back to the regex, with one note
(`kinds_note`).

### Evidence (DK-OS-v3 002: 154 rows, 65 FRs, 46 author-written `[kind:]` labels)

Both designs were measured offline before shipping. The question wording above is the
wording that scored best.

- **Coverage.** A citing row was Jev's top-1 row for 92% of FRs and in its top 3 for
  98% (random top-1: 1.4%). In a hold-out, the one row citing each of 10 FRs was removed,
  so those FRs were truly uncovered. Scored by the max pair Noul, the uncovered FRs
  separated from the covered ones with AUROC 0.95. Below 0.5 it caught 6 of 10 gaps with
  1 false alarm in 55; below 0.7 it caught 9 of 10 with 7 false alarms. A single
  "does any row do FR-x?" Noul caught only 2 of 10, so it is not used.
- **Kinds.** Jev was 0.93 accurate on the 46 labels overall, and 0.95 to 0.97 at
  confidence ≥ 0.8, where it covered 85–93% of rows. dkd's regex scored 0.65, and
  the majority class 0.46. Jev choosing the lane directly scored 0.63–0.66, so the lane
  stays the rule table.
- **Shipped smoke run** (same feature, live): `coverage` made 4 calls, 196,690 tokens,
  $0.0083, in about 4s. It marked 59 FRs covered, 5 weak and 1 gap, and every FR is
  cited by some row. A citing row was top 1 for 59 of 65 FRs and in the top 3 for 64.
  `kinds` made 1 call for 53 rows, 18,961 tokens, $0.0008. 47 rows reached ≥ 0.8. Six
  CI and workflow rows moved from regex `code` to `setup`, which changes their lane.

**Cost.** Jev 1.13 charges $0.042 per Mtok of input, and output is free. `coverage`
costs about $0.008 for 150 rows and 65 FRs (3 Choice calls + 1 Noul call); `kinds`
about $0.001.

## Tests

```
uv run --no-project --with pytest pytest -q .dk/scripts/typesafe
uv run --quiet --script .dk/scripts/typesafe/dk_jev.py calibrate .dk/scripts/typesafe/cases
```

`test_dk_jev_live.py` runs the gate, `coverage` and `kinds` against the real API on tiny
built-in fixtures. It asserts the obvious outcomes: an unrelated unlisted file is named,
a stub is flagged, an FR no row covers is a `gap`, and five clear rows get their kind at
≥ 0.8. It is opt-in, costs about $0.0003 a run, and prints tokens and $ for each test:

```
DK_JEV_LIVE=1 uv run --no-project --with pytest --with 'typesafe-sdk>=0.7.1' \
    pytest -m live -s .dk/scripts/typesafe/test_dk_jev_live.py
```
