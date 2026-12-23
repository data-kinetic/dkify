"""`dkify path --packaged`: a file prints and exits 0; a missing path or a directory is "no layer provides" and exits 1."""

from __future__ import annotations

import pytest

from dkify import cli


def test_packaged_file_prints_its_path(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["path", "--packaged", "templates/spec.md"]) == 0
    assert capsys.readouterr().out.strip().endswith("templates/spec.md")


@pytest.mark.parametrize("rel", ["templates/no-such-file.md", "templates"])
def test_a_missing_path_or_a_directory_is_not_provided(rel: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["path", "--packaged", rel]) == 1
    seen = capsys.readouterr()
    assert f"no layer provides {rel}" in seen.out + seen.err
