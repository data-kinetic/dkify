# Contract: hand-off to dk-os 010 Stage 5 part B (T035–T038) — not built here

This feature delivers the upstream rule dk-os's X-2 / STAGE-B004 wait for. dk-os's own rows run afterwards, in
dk-os, once a dkify **release** carries this PR (versions are git tags; the bump is the owner's step). Nothing in
this feature edits dk-os, Plane or GitHub.

## What X-2's unblock condition gets

| X-2 asks (2026-10-09) | What ships |
|---|---|
| "a tag-runnable command, or a doctor check" | a tag: `dkify tag add MEMHY` writes it; `dkify tag check --tag MEMHY` runs it; the tag gate runs it per edit |
| "with typed budget keys" | `max_lines` in `[tags.MEMHY].enforce[0]` (context, 150) and `[1]` (blockers and lessons, 200), integers checked at load |
| "and says where a resolved blocker goes" | verbatim to the feature's `memory/archive/blockers-resolved.md`, one pointer line left (`/dk-implement`, `/dk-swarm`, the violation message, D016) |
| "proof … `dkify tag check` lists `MEMHY`" | `dkify tag list` shows `MEMHY` (available, then configured) |

## How each dk-os row adapts (their A-1 allows it)

- **T035** — pin the release (dk-os is a `config.toml` project, so every machine's router and CI pin must carry it;
  an older dkify refuses the tag and blocks hooks), then `dkify tag add MEMHY`. Budgets: the `max_lines` values in
  `[tags.MEMHY]` in `.dk/config.toml` (not `.dk/config.yaml`, which dk-os no longer has). `--severity warn` is
  available for a staged start.
- **T036** — fixtures mirror a project's layout so the shipped scope applies unchanged:
  `test/hygiene/fixtures/violation/.dk/specs/<any>/memory/blockers.md` (a Resolved entry) and
  `test/hygiene/fixtures/violation/NOTES.md` (a repeated `##` heading), and compliant twins under `control/`. The
  confirming commands:
  `dkify tag check --tag MEMHY --root test/hygiene/fixtures/violation` → exit 1 naming each entry's file:line;
  `… --root test/hygiene/fixtures/control` → exit 0.
- **T037** — the tag is not `kind: command` but the five shipped rules (no dk-os checker, FR-005 holds). The
  `ci.yml` sibling step runs the two commands above and asserts 1 and 0. "The real tree passes" starts from the
  baseline below, not only from the files STAGE-B004 names.
- **T038** — `dkify sync` (3.5+) renders the tag into the AGENTS block's tag table (`dkify tag render` /
  `dkify context refresh` were 3.x); edit-time enforcement is the generated tag-gate hook.

## dk-os `main` @ `cfbc988c` against the shipped `MEMHY` (measured read-only, research R9)

| Rule | Violations | Where |
|---|---|---|
| `max_lines` 150 | 6 | `context.md` of 010 (232), 011 (345), 012-pr-image-build (160), 012-run-records-and-pilot-lane (217), 013-bot-pr-body-exemption (179), 013-kitman-onsite-kit (191) |
| `max_lines` 200 | 2 | `.dk/memory/lessons.md` (322), 010 `blockers.md` (348) |
| resolved blocker | 145 lines | 002 (77 — bullets `(Resolved)` that SC-012's `Status\*\*: Resolved` count missed), 011 (36), 010 (12), 012-run-records (12), 004 (3), 012-pr-image-build (3), 013-bot-pr-body (2) |
| repeated heading | 1 | `.dk/memory/stack.md` `## Patterns` at 54 and 68 (merged on 2026-09-28, back since) |
| dangling path | 25 | 20 in `issue-label-system.md` (copied from dk-alchemy), `tags.md` → `.dk/tags.yaml`, `stack.md` → `.dk/manifest.json`, `principles.md` → `.dk/distributor.yaml`, `plane.md` → `.dk/plane`, `glossary.md` → `packages/carbon-core` |

`NOTES.md` is no longer tracked on dk-os `main` (removed in `fb9b46ee`), so FR-032's NOTES duplicate exists only in
the fixture.

## Plane

DKOSPLAT-64 and -65 are not written by this feature. When the PR merges, a person moves DKOSPLAT-64 (merged PR →
Verifying, per its own note) and re-checks X-2 in dk-os.
