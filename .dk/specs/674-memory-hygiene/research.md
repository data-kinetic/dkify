# Research: 674-memory-hygiene

Every entry: Decision, Rationale, Alternatives considered. Measurements were taken on 2026-10-16 against
dkify `origin/main` @ `f6212585` (v3.8.1) and dk-os `origin/main` @ `cfbc988c`, on read-only copies
(`git archive` into a scratch directory). Nothing in either repository was changed to take them.

## R1 — What exactly is required (sources)

- **dkify #512** (merged 2026-10-05, `958b42fb`, DKOSPLAT-64): shipped `memory-merge` and `context-truth`;
  its body says "`memory-hygiene` stays `planned`, because the lessons cap is not part of DKOSPLAT-64", and lists
  it under "Not done". The ledger row still reads `status = "planned"`, `tests = []`, notes "the lessons cap and
  memory hygiene (dkify.md baseline)" (`capabilities.toml`).
- **The baseline it points at** (`release/3.0:_research/unify/dkify.md`, Stage 8 "Memory hygiene and freshness",
  BL-REPO-05/06/10/14/21, BL-CI-G-16): a `dkify memory check` for lessons format and size (< 200 lines), decision
  ids, root plans and work orders, plus a git-dated `dkify memory freshness`. `plan-lazarus.md` §8 files "memory
  hygiene" among the 29 essential baseline items, in core; §10 puts "lessons cap" in L12.
- **dk-os 010-dkos-claims-enforced** (the consumer): US-15 "an over-budget memory file, a resolved blocker left in
  a blockers file, or a duplicate top-level heading in NOTES [fails] at edit time and on the PR"; FR-035 "A
  memory-hygiene tag MUST run the upstream hygiene rule at edit time and on the PR, with planted and control
  fixtures. Budget values MUST be set only in project config"; FR-005 / A-1 / A-9: no dk-os checker; A-3: the
  150/200 budgets are proposals, DKOSPLAT-64 owns the defaults; SC-014: fixtures fail (planted) and pass
  (control). Tasks T035 (upgrade, budgets), T036 (fixtures), T037 (tag + CI sibling step; "the real tree
  passes"), T038 (render, observed red, edit-time). Contract `schema-principle-tags.md` sketches `MEMHY` as
  `kind: command`, scope `.dk/specs/*/memory/*.md` and `NOTES.md`.
- **The hold** (dk-os `memory/blockers.md` X-2 and STAGE-B004, re-checked 2026-10-09; recorded by dk-os #124,
  merged 2026-10-13): unblocks "when a dkify release that dk-os pins ships that row as a tag-runnable command, or
  a doctor check, with typed budget keys, and says where a resolved blocker goes". It also names the conflict:
  dkify's `/dk-implement` says "Never delete a blocker; mark it `Resolved` with the evidence".
- **Plane** (read only): DKOSPLAT-64 "dkify S7–S8 Context files + memory hygiene" (comment 2026-10-13: re-dated to
  2026-10-23, "Philipp to ship the rule"); DKOSPLAT-65 "DK-OS 4 Context and memory hygiene" (comment 2026-10-09:
  "about one dkify session"). The roadmap epic B5 (`dk-os:apps/api/config/roadmap/dkv3.roadmap.yaml`) is "Memory
  and context files tell the truth".
- **dk-alchemy 080** (#2581, closed 2026-10-09 under D-31): `.github/scripts/check-memory-refs.py` — every
  backticked repository path in non-history `.dk/memory/*.md` and `AGENTS.md` must be tracked (or a tracked
  directory); placeholders (`*`, `<`, `NNN`) skipped; `decisions.md`/`lessons.md` excluded as append-only history;
  a `--selftest` plants a dangling path and four positive controls.

**Decision**: the rule catches (1) memory files over line budgets (feature context 150; feature blockers and
project lessons 200 — the lessons cap), (2) resolved entries left in a live blockers file, (3) a repeated
top-level heading, (4) dangling repository paths in project memory and context files; it runs at edit time and on
the PR as a tag a project declares; it is proven by planted and control fixtures; and dkify's guidance says where
a resolved blocker goes. **Rationale**: (1)–(3) are dk-os US-15 verbatim; (4) is the roadmap's "no dangling
references" with a proven predicate; the lessons cap is the ledger row's own wording. **Alternatives**: the full
3.x Stage 8 (lessons field format, decision-id counters, root plans, work orders, git-dated freshness) — not asked
for by dk-os, and the 3.5 memory seeds no longer carry the formats those checks parsed (no `Next ID` marker, no
five-field lesson template), so they would check shapes nothing writes.

## R2 — Where the rule lives under the core line budget

Measured: core is **13,399** non-blank lines of `CORE_LINES = 13500` (101 free). The rule for exceeding it is an
owner ruling, recorded in `tests/acceptance/test_budgets.py`'s comment (five raises 2026-10-05..13) — or, when
refused, logic moves out of core (D004: hook templates and skill bodies; D005: `share/data/*.json`; D008:
repository scripts). Open PR #702 (Nick) adds about 450 core lines and needs its own ruling.

| Option | Core lines | Measured how | Verdict |
|---|---|---|---|
| A. Dedicated `dkify memory check [PATH…]` (command module, budgets under `[memory]`, reuses `tasks.py` for a stale-blocker check) | **+94** at its most compressed (total 13,494), before the edge cases found while running it (Superseded status, strict `Affects` parsing, a per-line exemption, a check selector) | prototype run on both trees | does not fit; needs a ruling of about +110 |
| B. Packaged POSIX `sh`/`awk` script under `share/scripts/` run by a tag `command` | 0 | design only | rejected: a Markdown entry parser in awk across BSD awk and mawk; cannot use `tasks.py`; one subprocess per edit; reads as dodging the budget, which D004 allowed only where git itself runs shell |
| C. A plugin in data-kinetic/dk-harnesses | 0 | design only | rejected: plugins are integrations (plane, hubspot, jev); `plan-lazarus.md` §8 puts memory hygiene in core; another repository and release; a uv start per edit |
| **D. The tags system**: three general check kinds (`max_lines`, `unique`, `paths_exist`), a per-rule `scope`, `tag check --root`, and a shipped `MEMHY` definition as packaged data copied by `tag add` | **+61** (total 13,460) | spike on a copy of `src/dkify`, run on both trees and on planted fixtures | **chosen** |

**Decision**: D. **Rationale**: it fits with about 40 lines to spare, and the tags system already supplies what a
dedicated command would rebuild — the edit hook, `dkify check`'s fail-closed leg, `--format github`
annotations, NDJSON, `dk:allow` and file:line violations. The kinds are general, so any tag can use them. The
rule's content (patterns, budgets, messages) is data, like D005's tables. **Alternatives**: A with a ruling — kept
as the documented alternative for Philipp (spec context, Open questions); B and C as above. **Cost of D**: no
stale-blocker check (an Active blocker whose affected tasks are all done needs task state, which a per-file rule
cannot see) — recorded as out of scope (spec A-6).

## R3 — Blocker entry shapes and status words

- dkify writes `## T004-B001 — title (date)` with `**Workaround**`, `**Status**: Active`, `**Affects**`
  (`taskrun.add_blocker`). `report.blockers()` (nudge rails) recognises only `(T\d+-)?B\d+` ids and treats
  resolved/closed/fixed/done as inactive.
- dk-os uses those plus `## X-2 — …`, `## O-1 — …`, `## STAGE-B004 — …` sections and 3.x one-line bullets
  `- B029 — T037-1 — … (Resolved)`, sometimes nested inside a section. Statuses seen: `Active`, `Active (re-checked
  …)`, `Resolved 2026-10-09 — …`, `Resolved — signed off …`, `Superseded 2026-10-02 by D035`.
- On dk-os `main`, spec 002's `blockers.md` was pruned to "0 Resolved" by `grep -c 'Status\*\*: Resolved'`
  (SC-012), yet still holds 77 resolved lines in bullet form: a check that knows only one shape misses most of it.

**Decision**: a line-level pattern, case-insensitive: a `**Status**:` line whose first word is Resolved, Closed,
Fixed, Done or Superseded, or a `- ` bullet ending in a parenthesis that starts with one of those words; scoped to
`**/blockers.md`. **Rationale**: one existing `grep` rule does it, names the exact line, and covers every shape
above without parsing entries. **Alternatives**: an entry parser that names the id (needs core lines; gives the
same line to open); reusing `report.blockers()` (misses `X-2`-style ids and bullets).

## R4 — The dangling-path predicate

Started from dk-alchemy's T008 predicate, generalised (no fixed list of top-level directories), then tuned on both
trees until every hit was real:

- a candidate is a backticked token with no whitespace that contains `/` and whose first segment exists at the
  root (so `origin/main`, `data-kinetic/dkify` are prose);
- dropped first: a trailing `::node`, `:line[-line]`, `#anchor`, `.` or `,`;
- skipped: placeholders and globs (`< > * ? { } $ |`, `…`, `NNN`), URLs, `~`/absolute/`..` paths, `repo:path`
  references, and a token ending in `/` (dkify's own principles seed says "a note in `.dk/plans/`", a place, not a
  claim it exists);
- a missing path that git ignores is not dangling (one `git check-ignore` call, only when something is missing);
- lines in fenced code and lines with `dk:allow <ID> <reason>` are skipped.

Results: dkify tree **0** hits. dk-os project memory and `AGENTS.md`: **25**, all real (`.dk/tags.yaml` and
`.dk/manifest.json` gone since the 3.5 adoption; 20 in `issue-label-system.md`, copied from dk-alchemy). Adding
feature memory would add **52**, mostly narrative of their time ("`.dk/tags.yaml` is what the pinned 2.0.1 job
still reads").

**Decision**: the predicate above over project memory except `decisions.md`/`lessons.md`, plus `AGENTS.md` and
`NOTES.md`. **Rationale**: real hits only, on both trees. **Alternatives**: tracked-files-only (dk-alchemy) — on
disk plus ignore is the same in CI and kinder to a local checkout; including feature memory — noise.

## R5 — Proving the catch on fixtures; green is never "nothing looked at"

`dkify tag check` has no way to run a project's tags over another tree. dk-os needs exactly that for its `ci.yml`
sibling step (violation ≠ 0, control = 0), and dkify needs it for SC-001.

**Decision**: `dkify tag check --root DIR` runs the project's tags over DIR's files (scope paths relative to DIR;
excludes `--changed`). Fixture trees mirror a project's layout. The new kinds report SKIP when no in-scope file
exists, also on a whole-tree run. **Rationale**: one flag, no new config, the same exit codes; a rule that looked at
nothing cannot pass. **Alternatives**: fixture mini-projects with their own `.dk/config.toml` (duplicates the tag
definition, which then drifts); a dedicated command with PATH arguments (R2-A). Changing `grep`'s existing vacuous
PASS to SKIP was not taken: it changes every project's results and is outside this brief.

## R6 — Where a resolved blocker goes

dk-os 010 T030 already moved spec 002's resolved entries verbatim to `memory/archive/blockers-resolved.md` with
one pointer line, and proved no line was lost with a line-multiset diff (SC-013). dkify's own
`001-dkv3-port/memory/blockers.md` holds two resolved entries (T001-B001, T006-B001). The swarm memory merge
(`swarm._append_merge`, #462) merges only append-only edits of `.dk/specs/*/memory/*.md`; moving an entry out of
`blockers.md` is not append-only, exactly as marking it Resolved in place is not today, so a lane that does either
while another lane appends a blocker conflicts and aborts as it does now.

**Decision**: a resolved entry moves verbatim to `memory/archive/blockers-resolved.md` with one pointer line left
in `blockers.md`; the archive is outside the tag's scope; resolving happens in the lead session after a wave
merges, never inside a swarm lane. **Rationale**: dk-os's convention, already proven; no change to swarm merging.
**Alternatives**: delete resolved entries (loses history; dk-os SC-013 forbids loss); keep them under a
`## Resolved` section in the same file (the file keeps growing, which is what the budget is for).

## R7 — Edit-time cost

The tag gate calls `tags.check(..., per_edit=True)` on the edited files. The new kinds run in the dkify process:
read the edited file, count lines, compare matches, `stat` candidate paths; one `git check-ignore` only when a path
is missing. **Decision**: no subprocess on the clean path; a timing test holds the tag gate to the hooks' p95
budget (80 ms × slack) with `MEMHY` active. **Alternatives**: a `command` rule (one child dkify per edit, 100+ ms).

## R8 — Shipping the definition

**Decision**: `src/dkify/share/data/tags.toml` (packaged copy only, like D005's data), read with `tomllib`;
`dkify tag add MEMHY` copies it (explicit `--title/--severity/--fix/--include/--exclude` replace those fields);
`dkify tag list` names shipped tags not yet added. **Rationale**: the rule's defaults are DKOSPLAT-64's to own (dk-os
A-3) and must be versioned and tested in dkify; TOML literal strings keep the regexes readable. It also makes the
rendered AGENTS block's "`dkify tag list` shows what can be added" true. **Alternatives**: a TOML block in the
README (untested, drifts); JSON via `paths.data` (regexes double-escaped).

## R9 — dk-os baseline for the hand-off (SC-005)

The spike's `MEMHY` over dk-os `main` @ `cfbc988c`: `max_lines` — six feature `context.md` files (010 232, 011 345,
012-pr-image-build 160, 012-run-records 217, 013-bot-pr-body 179, 013-kitman 191), `lessons.md` 322 and 010's
`blockers.md` 348; resolved lines — 145 in seven features (002: 77, 011: 36, 010: 12, 012-run-records: 12, 004: 3,
012-pr-image-build: 3, 013-bot-pr-body: 2); one repeated `## Patterns` in `.dk/memory/stack.md` (54, 68 — merged
once on 2026-09-28 and back); 25 dangling paths. 179 violations in all. dk-os's T037 ("the real tree passes")
starts from this list, not from the four `context.md` files and one `blockers.md` STAGE-B004 named.
