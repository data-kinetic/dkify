"""Every test runs from an empty directory.

The CLI resolves `.dk/config.yaml`, the map and the specs root relative to where it runs,
as it does from a project root. Run from this repo's root (as CI does), a bare CLI call
would otherwise pick up dkify's own `.dk/config.yaml` -- whose `plane.stage_items` is
`link-only` -- and the result would depend on where pytest was started.
"""

import pytest


@pytest.fixture(autouse=True)
def _run_from_an_empty_project(tmp_path_factory, monkeypatch):
    monkeypatch.chdir(tmp_path_factory.mktemp("cwd"))
