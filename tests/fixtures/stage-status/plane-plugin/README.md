# What the plane plugin captured

Copied from data-kinetic/dkify-marketplace-private#3, `plugins/plane/runtime/tests/fixtures/stage-status/verified/`:
`dkify --json stage status --feature 001-three [--stage N]` on `../three-stage/`, captured at dkify
`f105190` with the repo's HEAD written back as `@SHA@`. The plugin's `local/stageview.py` builds its
stage view from exactly these documents; `tests/unit/test_stage_contract.py` holds core to them.
