# What the plane plugin captured

The plane plugin lives in data-kinetic/dk-harnesses (`plugins/plane`, released as `plane--v0.1.0`).
These four documents are the ones it keeps under
`plugins/plane/runtime/tests/stage/fixtures/stage-status/verified/`, byte for byte:
`dkify --json stage status --feature 001-three [--stage N]` on `../three-stage/`, captured at dkify
`f105190` with the repo's HEAD written back as `@SHA@`. The plugin's `dk_plugin_plane/stage/view.py`
builds its stage view from exactly these documents; `tests/unit/test_stage_contract.py` holds core
to them.

They were first captured in data-kinetic/dkify-marketplace-private#3 (`e551dbd`), where the plugin
was written before it moved to dk-harnesses (PR #14, 2026-10-07).
