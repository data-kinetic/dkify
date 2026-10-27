# Red-first run — T002 (head 890116fc, main aac4d8c5 behaviour of `src/dkify/app.py`, 2026-10-27)

`src/dkify/app.py` is untouched; only `tests/unit/test_app_check.py` changed (six tests and two helpers, `_v1_1_app` and
`_release_index`, inserted before `test_the_corpus_is_whole`). Corpus v1.1.0 schema is the real file (sha `2c9be4e5…`);
the `--releases` tests build their own index (the corpus `releases.json` v1.1.0 assets are stubs).

## Run 1 — as committed, `uv run --frozen pytest -q -p no:cacheprovider tests/unit/test_app_check.py`

`.............................x.xxx.........` — 38 passed, 4 xfailed (the four marked tests), 0 failed, 0 xpassed.

## Run 2 — `--runxfail`, the marked tests show their failing assertion

| Test | Failing point on this head |
|---|---|
| `test_a_v1_1_0_app_is_accepted_without_committed_assets` | `assert code == 0`: `assert 1 == 0`, finding `schema /database/needs/0/role_identifiers: is not allowed here` (AssertionError) |
| `test_an_unpackaged_tag_exits_2_and_says_how_to_pin` | `assert code == 2`: `assert 1 == 2`, same false schema finding on `platform-v9.9.9` (AssertionError) |
| `test_a_releases_asset_is_the_schema_after_its_sha256sums_check` | `assert code == 0`: `assert 1 == 0`, the `--releases` asset is ignored, v1.0.0 schema used (AssertionError) |
| `test_an_asset_that_misses_its_sha256sums_is_not_used` | `assert code == 2`: `assert 1 == 2`, same false finding (AssertionError) |

Result: exactly these four FAILED, each by `AssertionError` (no other exception type); the two controls
(`test_the_same_bytes_pinned_to_v1_0_0_are_still_refused`, `test_a_committed_schema_still_wins`) PASS under `--runxfail`
and in Run 1. Each marked test carries `xfail(strict=True, raises=AssertionError, reason="red until T003: …")`.

## Notes

- Index-supplied but tag-absent keeps `pin-published` (exit 1): not tested here; the existing corpus case
  `pin-published__unknown-tag` covers it and must stay green after T003.
- `test_the_packaged_schemas_are_their_pinned_ones` is not here: it cannot reach an assertion on this head and is written in T003.
