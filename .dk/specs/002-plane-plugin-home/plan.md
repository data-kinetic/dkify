# Implementation plan: dkify names dk-harnesses as the plane plugin's home

**Feature**: `002-plane-plugin-home`   **Spec**: `spec.md`   **Date**: 2026-10-10

## Summary

Five living pointers and two records of feature 001 say the plane plugin lives in
dkify-marketplace-private. Each is rewritten to name `data-kinetic/dk-harnesses` (`plugins/plane`)
with the plugin's facts as released at `plane--v0.1.0`, and one test holds them there. The leak
rule keeps the old name, because the repository stays private, and learns the new one. No command,
flag, schema or output changes, and core gains no line.

## Technical context

| | |
|---|---|
| Language / version | Python 3.14 (`.python-version`), stdlib only |
| Primary dependencies | none added |
| Storage | N/A |
| Testing | pytest; unit tests in `tests/unit/` |
| Target platform | the dkify CLI |
| Performance goals | N/A: no code path changes speed |
| Constraints | `CORE_LINES` is not raised (D004): `marketplace.py` keeps its line count. Decisions are never rewritten. No version bump. |

No unknowns: every fact below was read on `origin/main` (`d7a6205b`) and in dk-harnesses on
2026-10-10.

## Principles check

- **Plan before code**: this plan, and three tasks.
- **Verify before done**: each task carries a test that fails on `origin/main` and passes with it.
- **Small, reviewable changes**: one task, one commit; one stage, one PR.
- **Say what you could not do**: the mentions left in place are listed under "What stays", each
  with its reason.
- **Leave the tree clean**: no file is moved or deleted.

## Project structure

```
tests/fixtures/stage-status/plane-plugin/README.md   where the documents were captured, and where the plugin keeps them now
capabilities.toml                                    notes of [stage-evidence] and [plane-stage-view]; the new tests in two rows
tests/unit/test_stage_contract.py                    the docstring and one comment name the plugin's home and module
tests/unit/test_plane_plugin_home.py                 new: the living pointers, the blocker and the decision
tests/unit/test_marketplace_leak.py                  new case: MK013 for each DK private marketplace
src/dkify/marketplace.py                             KNOWN_PRIVATE_SOURCES gains data-kinetic/dk-harnesses (same line)
.dk/specs/001-dkv3-port/contracts/cli.md             "Stage evidence": the plugin's home
.dk/specs/001-dkv3-port/memory/blockers.md           T006-B001 resolved
.dk/specs/001-dkv3-port/memory/context.md            where the Plane client lives
.dk/memory/decisions.md                              D006, superseding what D005 says about the plugin's home
```

## Design

### Components

- **The living pointers** — text only. Each names the repository, the path and, where it states
  one, the fact as released:
  - the captured documents: `plugins/plane/runtime/tests/stage/fixtures/stage-status/verified/`;
  - the module that builds the stage view: `dk_plugin_plane/stage/view.py`
    (dkify-marketplace-private had `dkplane/local/stageview.py`);
  - a link-only push with an unlinked stage exits 3 there (dk-harnesses D025; dkplane exited 7).
- **`tests/unit/test_plane_plugin_home.py`** — reads each living pointer and asserts it names
  `data-kinetic/dk-harnesses` and does not contain `dkify-marketplace-private`. A file under
  `.dk/specs/` that no longer exists is not a failure: a feature's records may be archived. It
  also asks `report.blockers` for T006-B001 (not active) and reads the decision log (D005's text
  unchanged, a later decision names dk-harnesses).
- **The leak rule** — `KNOWN_PRIVATE_SOURCES` in `src/dkify/marketplace.py` becomes
  `("data-kinetic/dk-harnesses", "data-kinetic/dkify-marketplace-private")`, on its one line.
  `validate_dir` already lowers and matches each name in a public entry's text.

### Data model

N/A — no data.

### Interfaces

No interface changes. `dkify marketplace validate` reports MK013 for one more name; its output
shape is the same.

### Error handling

N/A — no new failure mode. A public entry naming dk-harnesses now fails validation, which is the
point.

## What stays, and why

| Mention | Why it stays |
|---|---|
| `src/dkify/marketplace.py` `KNOWN_PRIVATE_SOURCES` | Load-bearing: MK013 refuses the name in a public entry. The repository stays private whether or not it is archived. |
| `tests/unit/test_marketplace_leak.py` (`PRIVATE`, the `leaky` entry) | Test data for the leak rule: an example of a private source, not a pointer to the plugin. |
| `.dk/memory/decisions.md` D005 | A decision is never rewritten. D006 supersedes what it says about the plugin's home. |
| `.dk/specs/001-dkv3-port/memory/blockers.md` "Needs" line of T006-B001 | The blocker's history. Its status line now says resolved, and where. |
| `_research/native/plugins-harness.md`, `briefs/00-dkv3-port-to-3.5.md`, `briefs/nk-auto-decisions.json` | Dated inputs feature 001 was built from. They describe the plan as it was on 2026-09-28. |
| `tests/fixtures/stage-status/plane-plugin/README.md`, one mention | Provenance: where the documents were first captured (#3, `e551dbd`), beside where they live now. The test allows exactly this file to name both. |

## Testing strategy

| Requirement | Test | Gate |
|---|---|---|
| FR-001, FR-002, FR-003, SC-001 | `tests/unit/test_plane_plugin_home.py::test_living_pointers_name_dk_harnesses` (parametrized by file), `::test_the_ledger_states_the_plugins_exit_code` | pytest |
| FR-004 | `::test_the_no_home_blocker_is_resolved` (through `report.blockers`) | pytest |
| FR-005 | `::test_a_later_decision_supersedes_d005` | pytest |
| FR-006, SC-003 | `tests/unit/test_marketplace_leak.py::test_a_public_entry_cannot_name_a_dk_private_marketplace` (both names), with a public name as the control | pytest |
| FR-007 | review of the diff: no file under `_research/` or `briefs/` changes | PR |
| SC-002 | the full suite (`uv run pytest`), `tests/test_capabilities.py` and `tests/unit/test_stage_contract.py` among it | pytest, CI `test` |

Each new test is run against `origin/main` first and must fail there.

## Rollout

None. Nothing is installed, migrated or released; the next dkify version carries the leak rule's
new name.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| D006 | The plane plugin's home is `data-kinetic/dk-harnesses` `plugins/plane`; dkify's living pointers name it, and the leak rule knows both private marketplaces | The plugin was ported there on 2026-10-07 (PR #14, `plane--v0.1.0`) and the marketplace pull requests are being closed as replaced | Removing the old name from the leak rule (it stays private); rewriting D005 (decisions are superseded) |

## Risks

- **The README keeps one mention of the old repository** as provenance. The test allows it only
  there and only beside the new home.
- **A public marketplace that names dk-harnesses** starts failing validation. The public index
  (`data-kinetic/dkify-plugins`) is empty, so nothing fails today.
- **The local pytest gate has a 180 s limit** and this host is busy: a timeout is retried, a
  failure is not.
