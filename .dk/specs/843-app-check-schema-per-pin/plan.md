# Implementation plan: `app check` chooses the schema the app's pin names

**Feature**: `843-app-check-schema-per-pin`   **Spec**: `spec.md`   **Date**: 2026-10-27

## Summary

`app.py` chooses the schema once, by the app's `[platform].tag`, instead of one packaged file. A small table maps each packaged tag to its file and sha256; a new `schema_source()` applies the order committed, release asset, packaged, nothing; `cmd_check` reads the tag, calls it, and exits 2 with a message when nothing answers. The v1.1.0 schema ships beside the v1.0.0 one. Estimate **+22 core lines** (the triage said +8 to +15; the pin-published fallback of FR-004 and the asset check account for the rest).

## The budget question

`src/dkify` is 18,542 non-blank lines against `CORE_LINES = 20000` (`tests/acceptance/test_budgets.py`, not edited). +22 leaves about 1,436.

## Technical context

| | |
|---|---|
| Language | Python ≥ 3.12 stdlib; `tomllib` and `hashlib` only |
| Testing | `tests/unit/test_app_check.py` (corpus style, `project` fixture from `_entries`, `cli.main`), `tests/unit/test_licensing.py` |
| Constraints | stdlib only; `--json` works (`emit.result`); exit 2 for a precondition; the committed-schema path and the corpus tests do not change |

## Principles check

- **2 Verify before done**: the planted tests are red on main through assertions. **5 Consumer contracts**: exit codes and the `app.finding` shape stay; exit 2 on an unknown tag replaces a false exit 1 and is documented in the CHANGELOG. **3 Portable core**: no dependency, no key.

## Project structure

```
src/dkify/app.py                                         PACKAGED table, schema_source(), cmd_check
src/dkify/share/contracts/platform-v1.1.0/dkav3.app.v1.schema.json   new, bytes of the v1.1.0 asset (sha 2c9be4e5…)
REUSE.toml, tests/unit/test_licensing.py                 the grant names the new file
tests/unit/test_app_check.py                             planted tests
CHANGELOG.md, capabilities.toml
```

The wheel takes `packages = ["src/dkify"]` (pyproject `[tool.hatch.build.targets.wheel]`), so every file under `src/dkify/share/` ships; nothing lists share files for packaging. The only tests that name the contracts file are `test_app_check.py` (hash of the v1.0.0 file against `SCHEMA_SHA256`) and `test_licensing.py` (exact grant paths and the v1.0.0 hash); none pins the directory listing.

## Design

```python
PACKAGED = {  # tag -> (path under share/contracts, sha256 of the release's schema asset)
    "platform-v1.0.0": (SCHEMA_FILE, SCHEMA_SHA256),
    "platform-v1.1.0": (f"platform-v1.1.0/{SCHEMA_FILE}", "2c9be4e5957da3e8951ee0f5d18c513618334f911f83126a6cd50ff85b38862b"),
}

def schema_source(project, tag, releases) -> tuple[bytes, str] | None:
    """(bytes, where) of the schema for `tag`: committed .dk/platform/, else the release index's asset when it hashes to
    its SHA256SUMS entry, else the packaged one; None when none answers. A packaged file that is not its hash raises
    ValueError (the check #792 has today)."""
```

- Committed: `project/.dk/platform/dkav3.app.v1.schema.json` if it is a file, as today (`where` = its path).
- Release asset: `releases[tag]` holds `SHA256SUMS` and the asset text; used only when `sha256(asset)` appears as `<hex>  dkav3.app.v1.schema.json` in that `SHA256SUMS`.
- Packaged: `PACKAGED[tag]`, read from `paths.PACKAGE_SHARE / "contracts"`; hash-checked. No tag (missing or not a string): the newest key of `PACKAGED` (a tag-less document fails its own `platform` rule from the stages).
- `cmd_check`: parse the target with `tomllib` just for `platform.tag` (a parse failure leaves the tag None; the stages report it), call `schema_source`. On `None`: when `releases` is not None and lacks the tag, emit the single `("pin-published", "/platform/tag", "<tag> is not a published release")` finding and return 1 (FR-004). Otherwise `emit.event("error", ...)` with the message "<tag> is not a schema this dkify packages and no verified .dk/platform/ or --releases asset supplies it: commit .dk/platform/ with `dkify app pin`, or upgrade dkify" and return 2.
- The `ValueError` from a corrupt packaged file becomes the existing "vendored … is not sha256" exit 2.
- `COVERED`, `check()`, `release_index()`, `cmd_pin` and `cmd_compat_plan` are untouched. The emitted result's `schema` field names the source used.

### Tests (planted, `tests/unit/test_app_check.py`)

All through `cli.main` in the `project` fixture; `capsys` for the message.

| Test | Main | After |
|---|---|---|
| `test_a_v1_1_0_app_is_accepted_without_committed_assets`: `valid/dk-os-v1.1.toml`, no `.dk/platform/` | exit 1, `("schema","/database/needs/0/role_identifiers")` (red) | exit 0 |
| `test_the_same_bytes_pinned_to_v1_0_0_are_still_refused` (control, unmarked) | passes | passes |
| `test_an_unpackaged_tag_exits_2_and_says_how_to_pin`: tag `platform-v9.9.9` | exit 1 (red) | exit 2, message names the tag, `dkify app pin`, `upgrade dkify` |
| `test_a_releases_asset_is_the_schema_after_its_sha256sums_check`: an index for `platform-v9.9.9` built from the real v1.1.0 file with a matching `SHA256SUMS` and the toml's pin shas rewritten to match | exit 1 (red) | exit 0 |
| `test_an_asset_that_misses_its_sha256sums_is_not_used`: same index, asset altered | exit 1 on a role_identifiers finding (red against the exit-2 assertion) | exit 2 |
| `test_a_committed_schema_still_wins` (control, unmarked): `_pin_platform` v1.0.0 assets, the v1.1 toml | refused | refused |
| `test_the_packaged_schemas_are_their_pinned_ones`: each `PACKAGED` entry's bytes hash to its table value and v1.1.0's equals the corpus asset | AttributeError, not an assertion, so unmarked and added with the code row | passes |

The marked tests carry `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T003: ...")`; each fails on main through an assertion on the exit code. `test_the_packaged_schemas_are_their_pinned_ones` is written in T003 with the code, because on main it cannot reach an assertion.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| 1 | D-20261027-app-check-schema-by-tag: `app check` picks the schema by the pinned tag: committed, verified release asset, packaged, else exit 2 | a v1.1.0 app was falsely refused against the v1.0.0 schema (#871); the lead ruled exit 2 over a false finding | newest-packaged fallback with a warning (false findings both ways); require `.dk/platform/` always (breaks the offline first check) |
| 2 | D-20261027-packaged-schemas-by-tag: v1.0.0 keeps its path; v1.1.0 ships at `contracts/platform-v1.1.0/`; a `PACKAGED` table holds each sha256 | REUSE grant, licensing test and fixtures name the v1.0.0 path; the real v1.1.0 asset hash is `2c9be4e5…` | moving v1.0.0 under a tag directory (churns three owners for nothing) |
| 3 | D-20261027-unlisted-tag-is-pin-finding: an unpackaged tag absent from a supplied index is the `pin-published` finding (exit 1), not exit 2 | that is today's answer and the rule's purpose; exit 2 is for "cannot choose a schema" | exit 2 for both (regresses `pin-published__unknown-tag`) |

## Risks

- The corpus `releases.json` v1.1.0 assets are stubs; no test may take its schema from there (spec, clarifications). A real v1.1.0 `SHA256SUMS` would list `2c9be4e5…` for the schema; the tests build their own index.
- `test_app_check.py` is also edited on the parked 859 branch; the later merge is expected and the two edits are in different test functions.
- dkav3 v1.2.0 and later need a dkify release to be packaged; until then `app pin` (or `--releases`) is the way, and the message says so.
