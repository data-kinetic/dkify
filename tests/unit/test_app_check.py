"""`dkify app check` against dkav3's conformance corpus (#792, C8): every valid/ case passes, every invalid/ case is
refused with exactly its .expect rule and pointer. The corpus and schema are dkav3's, copied from dk-alchemy-v3
`platform/` (007, pre-release) and re-vendored at the published platform-v1.0.0."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import app, cli, paths

CORPUS = Path(__file__).resolve().parents[1] / "fixtures" / "dkav3-conformance"
SCHEMA = json.loads((paths.PACKAGE_SHARE / "contracts" / app.SCHEMA_FILE).read_text())
RELEASES = app.release_index(Path("."), str(CORPUS / "releases.json"))


def test_the_vendored_schema_is_the_pinned_one():
    assert hashlib.sha256((paths.PACKAGE_SHARE / "contracts" / app.SCHEMA_FILE).read_bytes()).hexdigest() == app.SCHEMA_SHA256


@pytest.mark.parametrize("case", sorted((CORPUS / "valid").glob("*.toml")), ids=lambda p: p.stem)
def test_every_valid_case_passes(case):
    assert app.check(case.read_bytes(), SCHEMA, RELEASES) == []


@pytest.mark.parametrize("case", sorted((CORPUS / "invalid").glob("*.toml")), ids=lambda p: p.stem)
def test_every_invalid_case_is_refused_with_its_rule_and_pointer(case):
    expect = json.loads(case.with_suffix(".expect").read_text())
    found = app.check(case.read_bytes(), SCHEMA, RELEASES)
    assert found and {rule for rule, _, _ in found} == {expect["rule"]}, found
    assert expect["pointer"] in [pointer for _, pointer, _ in found], found


def test_the_corpus_is_whole():
    tomls, expects = {p.stem for p in (CORPUS / "invalid").glob("*.toml")}, {p.stem for p in (CORPUS / "invalid").glob("*.expect")}
    assert tomls == expects and {s.split("__")[0] for s in tomls} == {
        "toml-parse", "schema-major", "schema", "overlay-per-environment", "unique-images", "port-range",
        "secret-names-only", "pin-published"}


def test_a_secret_value_is_never_echoed():
    found = app.check((CORPUS / "invalid" / "secret-names-only__value.toml").read_bytes(), SCHEMA, RELEASES)
    assert found and not any("planted-not-a-secret" in m for _, _, m in found)


def test_the_cli_reads_committed_platform_assets_and_checks_the_pin_only(project, capsys):
    """The pin updater commits .dk/platform/ (dkav3 is private): app CI checks offline against it."""
    (project / ".dk" / "app.toml").write_text((CORPUS / "valid" / "minimal.toml").read_text())
    assert cli.main(["app", "check"]) == 0 and "pin-published not checked" in capsys.readouterr().out
    pinned = project / ".dk" / "platform"
    pinned.mkdir()
    assets = json.loads((CORPUS / "releases.json").read_text())["releases"][0]["assets"]
    for name, text in assets.items():
        (pinned / name).write_text(text)
    (pinned / "RELEASE").write_text("platform-v1.0.0\n")
    assert cli.main(["app", "check", "--only", "pin"]) == 0
    (project / ".dk" / "app.toml").write_text((CORPUS / "invalid" / "pin-published__sha256-mismatch.toml").read_text())
    assert cli.main(["--json", "app", "check", "--only", "pin"]) == 1
    assert '"rule": "pin-published"' in capsys.readouterr().out
