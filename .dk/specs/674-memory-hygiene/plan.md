# Implementation plan: a memory-hygiene tag a project can add — memory and context files tell the truth

**Feature**: `674-memory-hygiene`   **Spec**: `spec.md`   **Date**: 2026-10-16

## Summary

dkify's tags system gains three general check kinds — `max_lines` (a per-file line budget), `unique` (a pattern
whose matches must not repeat within a file) and `paths_exist` (a pattern whose captured repository paths must
exist) — plus a per-rule `scope` that narrows the tag's, and `dkify tag check --root DIR` to run a project's tags
over a fixture tree. dkify ships a `MEMHY` definition as packaged data (`share/data/tags.toml`): five rules for
budgets, resolved blockers (an existing `grep`), repeated headings and dangling paths. `dkify tag add MEMHY` copies
it into the project's `.dk/config.toml`, and `dkify tag list` names it until then. The guidance says where a
resolved blocker goes (verbatim to `memory/archive/blockers-resolved.md`). dkify archives its own two resolved
blockers and a test holds its tree to the shipped tag. The key choice is placement: the tags system costs about
+61 core lines against 101 free, where a dedicated `dkify memory check` measured +94 before its edge cases (R2).

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (`tomllib`, `re`); dkify runs on 3.14 |
| Primary dependencies | none new; PyYAML is not touched |
| Storage | N/A — reads Markdown files; the shipped definition is a packaged TOML file |
| Testing | `uv run pytest` — unit `tests/unit/test_tags.py`, black-box `tests/acceptance/test_memory_hygiene.py` (new) and `tests/acceptance/test_hooks.py`; committed fixtures `tests/fixtures/memory-hygiene/{violation,control}/` |
| Target platform | the `dkify` CLI and its tag-gate hook (Claude, Codex, OMP all call `dkify hook tag-gate`) |
| Performance goals | tag gate p95 within `HOOK_P95_MS = 80` × slack with `MEMHY` active (SC-003); `--version` path untouched |
| Constraints | `CORE_LINES = 13500` with 101 free (FR-018, no raise); budgets as tests; capability ledger; skill bodies ≤ 9 KiB; module top-levels import only stdlib and dkify; every flag has `--help`; `--json` everywhere |

No `NEEDS RESEARCH` remains; R1–R9 in `research.md`.

## Principles check

- **Plan before code** — this plan; tasks.md declares every file.
- **Verify before done** — every code task ships its tests; T012 measures SC-003..SC-006, including the core line
  budget, before the PR.
- **Small, reviewable changes** — twelve tasks, one commit each; one PR.
- **Say what you could not do** — stale-blocker and git-dated freshness are named out of scope (spec A-6); the
  dedicated-command alternative and its ruling cost are recorded (Decisions 1).
- **Leave the tree clean** — writes stay where they are today (`tag add` edits `.dk/config.toml` through
  `config.set_value`); the archive move is verbatim and proven by a line-multiset check.
- **Repo rules** (AGENTS.md): new behaviour gets the test that proves it; `[tags]` explanation in
  `config.defaults.toml` is `dkify config explain tags`; shared data is read from the packaged layer only (D005);
  no YAML import; exit codes unchanged (0 / 1 / 2 / 3).
- **Budgets are gates** — the core delta is measured after T001, T002 and T003; ceiling **+95** (6 lines kept free).
  If a clean implementation would pass it, trim inside `tags.py` (Risks), and if it still does not fit, record a
  blocker naming the exact cost for Philipp's ruling. Never edit `CORE_LINES`.
- No principle tags are active in this repo (`check.require_tags = false`); none are added.

## Project structure

```
src/dkify/
├── tags.py                              ~ kinds max_lines|unique|paths_exist; per-rule scope; SKIP when a new-kind rule
│                                          has no file; tag check --root; catalog(); tag add <shipped id>; tag list "available"
└── share/
    ├── data/tags.toml                   + the shipped MEMHY definition (packaged copy only)
    ├── config.defaults.toml             ~ the [tags] comment (dkify config explain tags): new kinds, rule scope, catalog
    └── commands/
        ├── dk-implement.md              ~ Blockers: a resolved entry moves verbatim to memory/archive/blockers-resolved.md
        ├── dk-swarm.md                  ~ resolve (archive) blockers in the lead after a wave merges, never in a lane
        ├── dk-constitution.md           ~ the seven check kinds, rule scope, shipped tags in `dkify tag list`
        └── lessons-learned.md           ~ the 200-line cap is what MEMHY enforces when the project has it
tests/
├── unit/test_tags.py                    ~ kinds, rule scope, validation, SKIP, fences, dk:allow, path predicate, ignore,
│                                          catalog validates, config explain names every kind
├── acceptance/test_tags_jev_check_cli.py ~ tag check --root: exit 1/0/3, exclusive with --changed, missing DIR
├── acceptance/test_memory_hygiene.py    + tag add/list MEMHY, --root over violation/control (SC-001), dkify check fails on
│                                          the violation files, dkify's own tree and a fresh init pass (SC-002)
├── acceptance/test_hooks.py             ~ tag gate blocks a resolved blocker at edit time; tag-gate p95 with MEMHY (timing)
└── fixtures/memory-hygiene/
    ├── violation/                       + one planted defect per MEMHY rule (layout mirrors a project)
    │   ├── .dk/specs/001-planted/memory/context.md      151 lines (budget 150)
    │   ├── .dk/specs/001-planted/memory/blockers.md     resolved entries: section Status, bullet (Resolved), Superseded
    │   ├── .dk/memory/lessons.md                        201 lines (budget 200)
    │   ├── NOTES.md                                     `## Patterns` twice
    │   ├── AGENTS.md                                    `docs/gone.md`, missing
    │   └── docs/README.md                               makes `docs` a real top-level segment
    └── control/                         + compliant twins and every exclusion (boundaries, fences, placeholders, allow, ignore)
        ├── .dk/specs/001-planted/memory/{context,blockers}.md, memory/archive/blockers-resolved.md
        ├── .dk/memory/{lessons,decisions}.md
        ├── NOTES.md, AGENTS.md, docs/README.md
        └── .gitignore                                   docs/generated/ (an ignored path is not dangling)
.dk/specs/001-dkv3-port/memory/
├── blockers.md                          ~ T001-B001 and T006-B001 leave; one pointer line
└── archive/blockers-resolved.md         + the two entries, verbatim
capabilities.toml                        ~ [memory-hygiene] green, with its tests
README.md                                ~ one sentence: `dkify tag add MEMHY`
.dk/memory/decisions.md                  ~ D015 (placement), D016 (where a resolved blocker goes) — written in planning
.dk/specs/674-memory-hygiene/evidence/verification.md   + SC-003..SC-006 numbers, dk-os baseline, core delta
```

## Design

### Components

- **Check kinds (`tags.py`)** — `run_rule` gains one branch for the three line kinds, sharing a guarded reader with
  `grep` (size cap, binary skip). Validation: `max_lines` a positive `int` (not `bool`); `unique`/`paths_exist`
  compile; any rule may carry `scope = { include, exclude }` (same shape as the tag's). Depends on `paths.git` for
  the one `check-ignore` call. Contract: `contracts/tag-kinds.md`.
- **Rule scope** — `in_scope(rule, rel)` applied after the tag's scope, for every kind.
- **Fixture runs** — `cmd_check` resolves `--root` (must be a directory, else exit 2) and passes it as `root` to
  `run()`; `--root` and `--changed` are mutually exclusive. Contract: `contracts/cli.md`.
- **Catalog** — `tags.catalog()` reads `paths.PACKAGE_SHARE/data/tags.toml` with `config.read_toml`; `cmd_add` copies
  a shipped id when no check flag is given; `cmd_list` prints and returns `available`. Contract:
  `contracts/memhy-tag.md`.
- **Guidance** — skill bodies only (no core lines).

### Data model

N/A — no persistent data. The rule shapes are in `contracts/tag-kinds.md`; the shipped definition in
`contracts/memhy-tag.md`.

### Interfaces

- CLI: `dkify tag check --root DIR`, `dkify tag add <shipped id> [--title|--severity|--fix|--include|--exclude]`,
  `dkify tag list` (available rows; `available` in `--json`) — `contracts/cli.md`.
- Config: three check kinds and a per-rule `scope` in `[tags.<ID>].enforce` — `contracts/tag-kinds.md`.
- Shipped data: `share/data/tags.toml` `[tags.MEMHY]` — `contracts/memhy-tag.md`.
- Cross-repository: what dk-os T035–T038 do with it — `contracts/dk-os-handoff.md`.

### Error handling

| Case (spec edge case) | Handling |
|---|---|
| `max_lines` not a positive int, bad pattern, bad rule `scope` | tag refused at load (`TagError`); `tag list` exit 1, `check` FAIL, hook "BLOCKED by dkify tag-gate" as for any refused tag |
| New-kind rule with no in-scope file | `SKIP` "no in-scope files" (whole tree too); all-SKIP run exits 3 |
| File too big, unreadable, binary | skipped, as `grep` does |
| Fenced code, `dk:allow <ID> <reason>` line | not read by `unique`/`paths_exist` |
| Placeholder, glob, URL, `repo:path`, `dir/`, prose with `/` | not a path (predicate in `contracts/tag-kinds.md`) |
| Missing path that git ignores | not dangling; git missing or failing → nothing is treated as ignored (fail closed: reported dangling) |
| `--root` not a directory | exit 2 with the path named |
| `tag add` of an id already configured | exit 2, unchanged (today's behaviour) |
| `tag add` unknown id without a check flag | exit 2: "a tag needs a check: pass --grep, --command or --file-exists" (today's message) |
| Older dkify reads a config with the new kinds | refuses the tag (fails closed) — documented in the hand-off |

## Testing strategy

| Test | Level | Proves |
|---|---|---|
| `test_tags.py`: `max_lines` over/at budget; `unique` repeat names both lines; `paths_exist` missing vs present; each exclusion of the predicate; ignored path; fences; `dk:allow`; rule `scope` narrows; new-kind SKIP with no file; validation refusals (`max_lines = "150"`, `0`, `true`; bad regex; bad rule scope) | unit | FR-002..FR-006, FR-009..FR-011 |
| `test_tags.py`: the shipped `tags.toml` loads and every tag validates; `config explain tags` names all seven kinds and rule `scope` | unit | FR-001, FR-017 |
| `test_tags_jev_check_cli.py`: `tag check --root` over temporary trees — exit 1 with violations named relative to DIR, 0, 3; `--root` with `--changed` exits 2; a missing DIR exits 2 | black box | FR-008 |
| `test_memory_hygiene.py`: `tag list` shows `MEMHY` available then configured; `tag add MEMHY` copies the definition (and `--severity warn` replaces one field); a second add exits 2; `max_lines = "150"` makes `tag list` exit 1 and `dkify check` fail | black box | FR-001, FR-010, FR-012, FR-016, US6 |
| `test_memory_hygiene.py`: `tag check --tag MEMHY --root …/violation` exits 1 and names every planted file:line, one per rule; `--root …/control` exits 0 with every rule PASS or SKIP and at least one PASS | black box | SC-001, FR-008, US2 |
| `test_memory_hygiene.py`: `dkify check` in a project holding the violation files fails its tags leg | black box | FR-007 |
| `test_memory_hygiene.py`: the shipped tag over a copy of dkify's tracked files, and over a fresh `dkify init` project with `MEMHY`, reports nothing | black box | SC-002, FR-014, US5 |
| `test_hooks.py`: with `MEMHY` added, an edit that leaves a resolved blocker is blocked (exit 2, named); an edit to `src/x.py` passes untouched | black box | FR-007, US1 scenario 6 |
| `test_hooks.py` (`@pytest.mark.timing`): tag-gate p95 with `MEMHY` < 80 ms × slack | timing | SC-003 |
| `test_budgets.py::test_core_line_budget` (unchanged) | budget | SC-004, FR-018 |
| `tests/test_capabilities.py` (unchanged) over the green `memory-hygiene` row; `test_skill_lint.py` over the edited bodies | ledger, lint | FR-015, FR-013 |

The task gate is this repo's `pytest` extra gate (`uv run pytest -n auto -m "not timing" -x`); on this shared
machine run it as `uv run pytest -n 2 -m "not timing"`, and the timing tests alone, serially (`-m timing`).

## Rollout

- One PR to `main` (reviewer Nick, per DKOSPLAT-64/65). The PR body states the core delta (measured) and links
  research R2. No version bump: releases are the owner's step (`scripts/bump_version.py`, only when asked).
- No migration: projects without `MEMHY` see only `tag list`'s "available" line.
- **Hand-off (out of scope here)**: after a dkify release carries this, dk-os runs T035–T038 as adapted in
  `contracts/dk-os-handoff.md` (pin, `dkify tag add MEMHY`, mirrored fixtures, `--root` sibling step, and the
  real-tree work R9 lists). Plane DKOSPLAT-64 moves only when a person moves it.
- Reversal: revert the PR; a project that added `MEMHY` deletes its `[tags.MEMHY]` table.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 | The rule is a tag: three general check kinds, per-rule scope and `--root` in core; `MEMHY` as packaged data (D015) | +61 core lines measured against 101 free; the tags system already brings the edit hook, `dkify check`, annotations, JSON and `dk:allow` | `dkify memory check` command (+94 at its most compressed; needs a ~+110 ruling); `sh`/`awk` script; a dk-harnesses plugin (R2) |
| 2 | A resolved blocker moves verbatim to `memory/archive/blockers-resolved.md`, one pointer line left, in the lead session (D016) | dk-os's proven convention; `/dk-implement`'s "never delete, mark Resolved" contradicts the rule | delete; a `## Resolved` section in the same file (R6) |
| 3 | Resolved = a `**Status**:` first word or a bullet's trailing parenthesis in Resolved/Closed/Fixed/Done/Superseded, as one `grep` rule | covers both shapes dk-os uses, names the line, zero core lines | an entry parser; `report.blockers()` (R3) |
| 4 | Dangling paths: generalised dk-alchemy predicate over project memory (not history, not feature memory), `AGENTS.md`, `NOTES.md`; ignored paths exempt | 0 false hits on dkify, 25 real on dk-os | tracked-only; feature memory included (+52 narrative hits) (R4) |
| 5 | New kinds SKIP when they find no file, also on a whole-tree run; `grep` keeps its vacuous PASS | green never means "looked at nothing" for the new rules; changing `grep` is outside this brief | SKIP for every kind (behaviour change for every project) (R5) |
| 6 | Budgets live in the project's `[tags.MEMHY]` rules (`max_lines`), typed at load; defaults 150/200/200 | the tag is the project's config; dk-os A-3 leaves defaults to dkify | a `[memory]` table (needs core code to join it to the tag) (spec A-2, A-3) |
| 7 | `tag add` copies a shipped id; explicit title/severity/fix/scope flags replace those fields | one command, today's hand-described path unchanged, `--severity warn` for gradual adoption | verbatim only; a separate `tag add --from` flag |

## Risks

- **Core budget overrun in the clean implementation** — the spike was terse. Measure after T001–T003 (ceiling +95).
  Trims available inside `tags.py` without behaviour change: share the guarded reader with `grep` (−4), fold the
  three kinds' validation into the pattern branch (−2), build `cmd_add`'s body in one expression (−2). Still over:
  record `T00n-B001` with the exact count for Philipp; never raise `CORE_LINES` in this PR.
- **Another PR lands core lines first** (e.g. #702, +~450, which needs its own ruling) — re-measure after rebasing;
  the PR body quotes the delta, and the headroom question goes to the owner then (D004 pattern).
- **False positives in other projects' trees** — the path predicate is tuned on two trees; `dk:allow MEMHY <reason>`
  and rule-level `scope.exclude` are the escape hatches, and the rule is opt-in per project.
- **Mixed dkify versions** — a machine on 3.7.2 refuses a config that uses the new kinds, which blocks its hooks.
  The hand-off says to add `MEMHY` only after every dkify that runs the project's hooks and CI carries the release.
- **A long enforce line in `.dk/config.toml`** — `config.format_value` writes nested inline tables on one line; it is
  valid TOML and the project may reflow it. Accepted.
- **Swarm lanes resolving blockers** — moving an entry out of `blockers.md` is not append-only and conflicts with a
  lane appending one, as marking it Resolved in place does today; the guidance moves resolution to the lead after
  the merge (R6).
