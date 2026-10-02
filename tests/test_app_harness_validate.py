"""harness.yaml validation: FR-001-008, FR-021, US-5 edge cases, US-6.

Every invalid case asserts the WHOLE error list, so a validator that stops at the first
error fails here. [NOHRN]
"""
from __future__ import annotations

import pytest

from dkify.app_harness import AppHarness, HarnessCli, HarnessError, requires_error, validate_harness
from dkify.app_harness.validate import CI_SKIP_LINE, CI_SKIP_TOKENS, core_verbs
from tests.app_harness_fixtures import DELETE, make_harness

CORE = core_verbs()


def check(hdir, verbs=CORE):
    return validate_harness(hdir, core_verbs=verbs)


def wheres(errors: list[HarnessError]) -> list[str]:
    return [e.where for e in errors]


# ---------- a valid harness ----------


def test_a_valid_harness_parses(tmp_path):
    hdir = make_harness(tmp_path, "dataset",
                        skills={"onboard": {"body": "Go.\n", "description": "  Onboard a dataset.  "},
                                "catalog-lint": "Lint.\n"},
                        cli=["dk-data"], rules="Be careful.\n",
                        extra={"gates": ["make test"], "requires": {"dkify": ">=3.0.0rc1", "plugins": ["x"]}})
    harness, errors = check(hdir)
    assert errors == []
    assert isinstance(harness, AppHarness)
    assert (harness.name, harness.version, harness.requires_dkify) == ("dataset", "0.1.0", ">=3.0.0rc1")
    assert harness.requires_plugins == ("x",)
    assert harness.cli == HarnessCli(("dk-data",), "dk.app-harness-cli.v1")
    assert harness.rules == "RULES.md" and harness.gates == ("make test",)
    assert harness.manifest_path == "harness/dataset/harness.yaml"
    assert harness.owner == "app:dataset"
    onboard, lint = harness.skills
    assert (onboard.verb, onboard.command_id, onboard.description) == \
        ("onboard", "dataset-onboard", "Onboard a dataset.")
    assert onboard.source_rel == "harness/dataset/skills/onboard/SKILL.md"
    assert lint.command_id == "dataset-catalog-lint"


def test_a_harness_without_cli_is_skills_only(tmp_path):
    harness, errors = check(make_harness(tmp_path, "dataset"))
    assert errors == [] and harness.cli is None and harness.rules is None


def test_reserved_lane_and_worktree_setup_are_accepted_and_ignored(tmp_path):
    hdir = make_harness(tmp_path, "dataset", skills={"onboard": {"entry": {"lane": "fast"}}},
                        extra={"worktree_setup": ["make venv"], "$schema": "./x.json"})
    harness, errors = check(hdir)
    assert errors == [] and harness is not None


# ---------- FR-001: the schema ----------


def test_unknown_keys_at_every_level_are_all_reported(tmp_path):
    hdir = make_harness(tmp_path, "dataset", skills={"onboard": {"entry": {"model": "x"}}},
                        cli={"command": ["x"], "contract": "dk.app-harness-cli.v1", "timeout": 3},
                        extra={"lanes": 1, "requires": {"dkify": ">=3", "python": ">=3.11"}})
    harness, errors = check(hdir)
    assert harness is None
    assert sorted(wheres(errors)) == ["cli.timeout", "lanes", "requires.python", "skills[0].model"]
    assert {e.message for e in errors} == {"unknown key"}


def test_missing_required_fields_are_all_reported(tmp_path):
    hdir = make_harness(tmp_path, "dataset",
                        extra={"version": DELETE, "requires": {}, "skills": [{"verb": "onboard"}]})
    _, errors = check(hdir)
    assert sorted(wheres(errors)) == ["requires.dkify", "skills[0].source", "version"]


def test_bad_types_are_all_reported(tmp_path):
    hdir = make_harness(tmp_path, "dataset", cli={"command": [], "contract": "v0"},
                        extra={"version": "1.0", "gates": "make", "skills": [],
                               "requires": {"dkify": 3, "plugins": "x"}})
    _, errors = check(hdir)
    assert sorted(wheres(errors)) == ["cli.command", "cli.contract", "gates", "requires.dkify",
                                      "requires.plugins", "skills", "version"]


def test_a_non_mapping_or_unparsable_file_is_invalid(tmp_path):
    hdir = make_harness(tmp_path, "dataset")
    (hdir / "harness.yaml").write_text("- just\n- a list\n")
    assert check(hdir) == (None, [HarnessError("dataset", "harness.yaml", "must be a mapping")])
    (hdir / "harness.yaml").write_text("name: [unclosed\n")
    harness, errors = check(hdir)
    assert harness is None and wheres(errors) == ["harness.yaml"] and "unreadable" in errors[0].message


# ---------- FR-003: the name equals the directory ----------


def test_the_name_must_equal_the_directory_name(tmp_path):
    hdir = make_harness(tmp_path, "dataset", extra={"name": "datasets"})
    _, errors = check(hdir)
    assert wheres(errors) == ["name"] and "directory name 'dataset'" in errors[0].message


# ---------- FR-004: paths resolve inside the harness ----------


def test_every_path_escape_is_reported(tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text("---\ndescription: Outside.\n---\nbody\n")
    hdir = make_harness(
        tmp_path, "dataset",
        skills={"abs": {"source": str(outside), "write": False},
                "up": {"source": "../outside.md", "write": False},
                "link": {"symlink_to": outside},
                "gone": {"source": "skills/gone/NOPE.md", "write": False}},
        extra={"rules": "../RULES.md"})
    _, errors = check(hdir)
    assert sorted(wheres(errors)) == ["rules", "skills[0].source", "skills[1].source",
                                      "skills[2].source", "skills[3].source"]
    messages = " | ".join(e.message for e in errors)
    assert "must be a relative path" in messages
    assert "must not contain '..'" in messages
    assert "escapes harness/dataset via symlink" in messages
    assert "does not name an existing file" in messages


def test_a_symlink_inside_the_harness_is_allowed(tmp_path):
    hdir = make_harness(tmp_path, "dataset")
    real = hdir / "skills/onboard/SKILL.md"
    (hdir / "alias.md").symlink_to(real)
    make_harness(tmp_path, "dataset", skills={"onboard": {"source": "alias.md", "write": False}})
    harness, errors = check(hdir)
    assert errors == [] and harness.skills[0].source_rel == "harness/dataset/alias.md"


def test_a_missing_rules_file_is_invalid(tmp_path):
    hdir = make_harness(tmp_path, "dataset", extra={"rules": "RULES.md"})
    _, errors = check(hdir)
    assert wheres(errors) == ["rules"]


# ---------- FR-005: a non-empty description ----------


@pytest.mark.parametrize("skill", [
    {"description": None},
    {"description": "   "},
    {"description": None, "frontmatter": {"description": ["a list"]}},
])
def test_a_skill_without_a_description_is_invalid(tmp_path, skill):
    hdir = make_harness(tmp_path, "dataset", skills={"onboard": skill, "status": {"description": None}})
    _, errors = check(hdir)
    assert wheres(errors) == ["skills[0].source", "skills[1].source"]
    assert all("description" in e.message for e in errors)


def test_extra_frontmatter_keys_do_not_invalidate(tmp_path):
    hdir = make_harness(tmp_path, "dataset",
                        skills={"onboard": {"frontmatter": {"name": "x", "allowed-tools": ["Bash"]}}})
    assert check(hdir)[1] == []


# ---------- FR-006: grammar, uniqueness, length ----------


@pytest.mark.parametrize("verb", ["Onboard", "on.board", "1onboard", "onboard-", "on--board", "on_board"])
def test_a_verb_outside_the_grammar_is_invalid(tmp_path, verb):
    hdir = make_harness(tmp_path, "dataset", skills={verb: "x", "Status": "y"})
    _, errors = check(hdir)
    assert wheres(errors) == ["skills[0].verb", "skills[1].verb"]


@pytest.mark.parametrize("name", ["Data", "da.ta", "1data", "data-", "da--ta"])
def test_a_name_outside_the_grammar_is_invalid(tmp_path, name):
    hdir = make_harness(tmp_path, name)
    _, errors = check(hdir)
    assert sorted(wheres(errors)) == ["harness.yaml", "name"]


def test_a_repeated_verb_is_invalid(tmp_path):
    hdir = make_harness(tmp_path, "dataset", extra={"skills": [
        {"verb": "onboard", "source": "skills/onboard/SKILL.md"},
        {"verb": "onboard", "source": "skills/onboard/SKILL.md"},
        {"verb": "onboard", "source": "skills/onboard/SKILL.md"},
    ]})
    _, errors = check(hdir)
    assert wheres(errors) == ["skills[1].verb", "skills[2].verb"]


def test_a_command_id_over_64_characters_is_invalid(tmp_path):
    name = "d" * 30
    ok, long_ = "v" * 33, "v" * 34  # 30 + 1 + 33 = 64; 30 + 1 + 34 = 65
    hdir = make_harness(tmp_path, name, skills={ok: "x", long_: "y"})
    _, errors = check(hdir)
    assert wheres(errors) == ["skills[1].verb"] and "exceeds 64" in errors[0].message


# ---------- FR-007: reserved names ----------


@pytest.mark.parametrize("name", ["dk", "dk-foo", "plan", "specify", "plane", "hubspot", "google",
                                  "slack", "plaid"])
def test_a_reserved_name_is_invalid(tmp_path, name):
    _, errors = check(make_harness(tmp_path, name))
    assert wheres(errors) == ["name"]
    assert name in errors[0].message


def test_every_core_verb_is_reserved(tmp_path):
    assert {"plan", "specify", "tasks", "implement"} <= CORE
    assert all(not v.startswith("dk-") for v in CORE)


# ---------- FR-008: a command ID equal to a core bare alias ----------


def test_a_command_id_equal_to_a_core_bare_alias_is_invalid(tmp_path):
    """harness `release` + verb `notes` against a core `dk-release-notes`."""
    hdir = make_harness(tmp_path, "release", skills={"notes": "x"})
    assert check(hdir)[1] == []
    _, errors = check(hdir, verbs=CORE | {"release-notes"})
    assert wheres(errors) == ["skills[0].verb"] and "core verb" in errors[0].message


# ---------- collect-all across rules ----------


def test_errors_from_every_rule_are_collected_together(tmp_path):
    hdir = make_harness(
        tmp_path, "plane",
        skills={"Bad": "x", "onboard": {"description": None}, "gone": {"write": False}},
        cli={"command": ["x"], "contract": "nope"},
        extra={"name": "planes", "version": "one", "requires": {"dkify": "not a range"}, "extra": 1})
    harness, errors = check(hdir)
    assert harness is None
    assert sorted(wheres(errors)) == sorted([
        "extra", "name", "version", "cli.contract", "skills[0].verb",
        "name", "requires.dkify", "skills[1].source", "skills[2].source",
    ])


# ---------- FR-021 / US-6: requires.dkify ----------


@pytest.mark.parametrize("version,spec,ok", [
    ("3.1.0rc1", ">=3.1", False),
    ("3.1.0rc1", ">=3.1.0rc1", True),
    ("3.1.0", ">=3.1,<4", True),
    ("3.0.2", ">=3.1,<4", False),
    ("4.0.0", ">=3.1,<4", False),
])
def test_requires_dkify_uses_standard_specifier_semantics(version, spec, ok):
    error = requires_error("dataset", spec, version)
    if ok:
        assert error is None
    else:
        assert error.where == "requires.dkify"
        assert spec in error.message and version in error.message


RANGES = (">=3.1", ">=3.0,<4", ">=3.1.0rc1,<4", "==3.1.0rc1", ">=3.1,<4")
#: (range, version) -> admitted. A pre-release is admitted only by a range that names one.
ADMITS = {
    (">=3.1", "3.1.0rc1"): False, (">=3.1", "3.1.0"): True, (">=3.1", "3.0.0rc4"): False,
    (">=3.0,<4", "3.1.0rc1"): False, (">=3.0,<4", "3.1.0"): True,
    (">=3.0,<4", "3.0.0rc4"): False,
    (">=3.1.0rc1,<4", "3.1.0rc1"): True, (">=3.1.0rc1,<4", "3.1.0"): True,
    (">=3.1.0rc1,<4", "3.0.0rc4"): False,
    ("==3.1.0rc1", "3.1.0rc1"): True, ("==3.1.0rc1", "3.1.0"): False,
    ("==3.1.0rc1", "3.0.0rc4"): False,
    (">=3.1,<4", "3.1.0rc1"): False, (">=3.1,<4", "3.1.0"): True,
    (">=3.1,<4", "3.0.0rc4"): False,
}


@pytest.mark.parametrize("spec", RANGES)
@pytest.mark.parametrize("version", ("3.1.0rc1", "3.1.0", "3.0.0rc4"))
def test_a_prerelease_satisfies_only_a_range_that_names_one(spec, version):
    """Deterministic whatever `packaging` is installed: under packaging 26 the default
    would admit `3.1.0rc1` into `>=3.0,<4`, and under 25 it would not."""
    assert (requires_error("dataset", spec, version) is None) is ADMITS[(spec, version)]


@pytest.mark.parametrize("spec", ["===foo", "==3.*", ">=3.0,==3.*"])
def test_an_unparsable_specifier_version_names_no_prerelease(spec):
    from packaging.specifiers import SpecifierSet

    from dkify.app_harness.validate import names_prerelease

    assert names_prerelease(SpecifierSet(spec)) is False
    requires_error("dataset", spec, "3.1.0rc1")  # never raises


def test_requires_dkify_defaults_to_the_running_version(monkeypatch):
    monkeypatch.setattr("dkify.__version__", "3.0.2")
    assert requires_error("dataset", ">=3.1,<4") is not None
    assert requires_error("dataset", ">=3.0,<4") is None


def test_an_unparsable_range_makes_the_harness_invalid(tmp_path):
    hdir = make_harness(tmp_path, "dataset", extra={"requires": {"dkify": "three or later"}})
    _, errors = check(hdir)
    assert wheres(errors) == ["requires.dkify"]


# ---------- CI-skip constants (FR-025) ----------


def test_ci_skip_constants_are_defined_once():
    assert CI_SKIP_TOKENS == ("[skip ci]", "[ci skip]", "[no ci]", "[skip actions]",
                              "[actions skip]", "***NO_CI***")
    assert CI_SKIP_LINE.search("x\n  Skip-Checks: TRUE \ny")
    assert not CI_SKIP_LINE.search("skip-checks: true please")


def test_the_package_imports_no_scaffold_writer():
    import subprocess
    import sys

    code = ("import sys, dkify.app_harness; "
            "bad = [m for m in sys.modules if m.startswith(('dkify.scaffold.refresh', "
            "'dkify.scaffold.upgrade', 'dkify.scaffold.init_steps', 'dkify.scaffold.artifacts'))]; "
            "print(bad); sys.exit(1 if bad else 0)")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


# ---------- T006: the exported schema and the hand validator agree ----------

_SKILL = {"verb": "onboard", "source": "skills/onboard/SKILL.md"}
_BASE = {"name": "dataset", "version": "0.1.0", "requires": {"dkify": ">=3.1"}, "skills": [_SKILL]}


def _doc(**changes):
    doc = {**_BASE, **changes}
    return {k: v for k, v in doc.items() if v is not DELETE}


#: The shape of every valid and invalid harness.yaml the tests above build. Rules a JSON
#: Schema cannot state (reserved names, the directory match, paths, descriptions, unique
#: verbs, ID length) are shape-valid here, and both validators must say so.
SHAPE_CASES = [
    ("minimal", _doc(), True),
    ("full", _doc(**{"$schema": "./s.json", "cli": {"command": ["dk-data"], "contract": "dk.app-harness-cli.v1"},
                     "rules": "RULES.md", "gates": ["make test"], "worktree_setup": ["make venv"],
                     "requires": {"dkify": ">=3.0.0rc1", "plugins": ["x"]},
                     "skills": [{**_SKILL, "lane": {"any": "thing"}}]}), True),
    ("reserved name", _doc(name="plan"), True),
    ("repeated verb", _doc(skills=[_SKILL, _SKILL]), True),
    ("escaping source", _doc(skills=[{"verb": "x", "source": "../x.md"}]), True),
    ("unparsable range", _doc(requires={"dkify": "three"}), True),
    ("not a mapping", ["a", "list"], False),
    ("unknown top key", _doc(lanes=1), False),
    ("unknown requires key", _doc(requires={"dkify": ">=3", "python": "3"}), False),
    ("unknown cli key", _doc(cli={"command": ["x"], "contract": "dk.app-harness-cli.v1", "t": 1}), False),
    ("unknown skill key", _doc(skills=[{**_SKILL, "model": "x"}]), False),
    ("missing name", _doc(name=DELETE), False),
    ("missing version", _doc(version=DELETE), False),
    ("missing requires", _doc(requires=DELETE), False),
    ("missing skills", _doc(skills=DELETE), False),
    ("missing requires.dkify", _doc(requires={}), False),
    ("missing skill source", _doc(skills=[{"verb": "onboard"}]), False),
    ("missing cli contract", _doc(cli={"command": ["x"]}), False),
    ("empty skills", _doc(skills=[]), False),
    ("skill not a mapping", _doc(skills=["onboard"]), False),
    ("upper-case name", _doc(name="Data"), False),
    ("dotted name", _doc(name="da.ta"), False),
    ("trailing hyphen", _doc(name="data-"), False),
    ("double hyphen", _doc(name="da--ta"), False),
    ("leading digit verb", _doc(skills=[{**_SKILL, "verb": "1x"}]), False),
    ("two-part version", _doc(version="1.0"), False),
    ("v-prefixed version", _doc(version="v1.0.0"), False),
    ("numeric range", _doc(requires={"dkify": 3}), False),
    ("plugins not a list", _doc(requires={"dkify": ">=3", "plugins": "x"}), False),
    ("wrong contract", _doc(cli={"command": ["x"], "contract": "v0"}), False),
    ("empty argv", _doc(cli={"command": [], "contract": "dk.app-harness-cli.v1"}), False),
    ("empty argv word", _doc(cli={"command": [""], "contract": "dk.app-harness-cli.v1"}), False),
    ("gates not a list", _doc(gates="make"), False),
    ("empty rules", _doc(rules=""), False),
    ("empty source", _doc(skills=[{**_SKILL, "source": ""}]), False),
    # `$` in the schema must not match before a final newline (re.search semantics).
    ("version with trailing newline", _doc(version="0.1.0\n"), False),
    ("verb with trailing newline", _doc(skills=[{**_SKILL, "verb": "onboard\n"}]), False),
    ("name with trailing newline", _doc(name="dataset\n"), False),
]


@pytest.fixture(scope="module")
def harness_schema():
    import json
    from pathlib import Path

    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads((Path(__file__).resolve().parents[1] / "schemas/dk.app-harness.v1.json").read_text())
    return jsonschema.Draft202012Validator(schema)


@pytest.mark.parametrize("label,doc,valid", SHAPE_CASES, ids=[c[0] for c in SHAPE_CASES])
def test_the_exported_schema_and_the_validator_agree(harness_schema, label, doc, valid):
    from dkify.app_harness import check_document

    hand = check_document(doc, "dataset")
    schema = list(harness_schema.iter_errors(doc))
    assert (hand == []) is valid, hand
    assert (schema == []) is valid, [e.message for e in schema]


def test_every_directory_fixture_above_agrees_too(tmp_path, harness_schema):
    """The harness.yaml files make_harness writes, not just the table."""
    import yaml

    from dkify.app_harness import check_document

    hdir = make_harness(tmp_path, "dataset", skills={"onboard": {"entry": {"lane": "fast"}}},
                        cli=["dk-data"], rules="r\n", extra={"worktree_setup": ["x"]})
    doc = yaml.safe_load((hdir / "harness.yaml").read_text())
    assert check_document(doc, "dataset") == [] and not list(harness_schema.iter_errors(doc))
    bad = make_harness(tmp_path, "bad", extra={"lanes": 1, "version": "1"})
    doc = yaml.safe_load((bad / "harness.yaml").read_text())
    assert check_document(doc, "bad") and list(harness_schema.iter_errors(doc))
