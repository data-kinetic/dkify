"""`dk.pack.v1` — the pack manifest schema.

Before this, `pack.yaml` had no schema and `available_packs()` read it with
`.get()`-and-fallback throughout. A manifest that said `require:` instead of `requires:`
installed perfectly cleanly and silently dropped every service, environment variable and
MCP server it declared. Nothing failed; the first symptom was an unset variable hours
later with nothing connecting it back to the typo.
"""

import shutil
import subprocess

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.packs import available_packs, installed_manifest_errors
from dkify.packs.validate import (
    SCHEMA,
    PackManifestError,
    assert_valid,
    validate_manifest,
)
from dkify.scaffold.init import _find_templates_dir

runner = CliRunner()

VALID = {
    "schema": SCHEMA,
    "name": "demo",
    "version": "1.0.0",
    "dkify": ">=1.0",
    "slug": "demo",
    "summary": "A demo pack.",
    "commands": [{"name": "demo-setup", "description": "Set it up."}],
    "requires": {"services": ["postgres"], "env": ["DEMO_KEY"], "mcp": ["hubspot"]},
    "runtime": {"package": "demo"},
}


def _errs(**overrides):
    data = {**VALID, **overrides}
    for k, v in list(overrides.items()):
        if v is None:
            data.pop(k, None)
    return validate_manifest(data, dirname="demo")


def test_a_valid_manifest_has_no_errors():
    assert validate_manifest(VALID, dirname="demo") == []


# ---------- THE DEFECT ----------

def test_the_requires_typo_is_caught_and_the_fix_is_named():
    """`require:` instead of `requires:` used to install cleanly and drop everything."""
    data = {k: v for k, v in VALID.items() if k != "requires"}
    data["require"] = {"services": ["postgres"], "env": ["DEMO_KEY"]}
    errors = validate_manifest(data, dirname="demo")

    assert errors, "the typo that motivated this schema was accepted"
    msg = str(errors[0])
    assert "require" in msg
    assert "did you mean 'requires'?" in msg, f"the fix is not named: {msg}"


def test_a_typo_inside_requires_is_caught_too():
    errors = _errs(requires={"service": ["postgres"]})
    assert any("requires.service" in str(e) and "services" in str(e) for e in errors), errors


def test_an_unknown_key_with_no_near_match_lists_the_valid_ones():
    data = {**VALID, "zzzz": 1}
    msg = str(validate_manifest(data, dirname="demo")[0])
    assert "valid keys:" in msg


# ---------- identity ----------

@pytest.mark.parametrize("field", ["schema", "slug", "name", "version", "summary", "dkify"])
def test_every_required_field_is_required(field):
    assert any(e.field == field and "required" in e.message for e in _errs(**{field: None}))


def test_a_manifest_naming_itself_something_else_is_refused():
    """The directory is how everything finds the pack. A manifest that disagrees installs
    under one name and is looked up under another."""
    assert any("does not match its directory" in str(e) for e in _errs(slug="other"))


def test_a_command_must_be_namespaced_to_its_pack():
    """Namespacing is what lets pack and core commands share one directory."""
    errors = _errs(commands=[{"name": "setup", "description": "d"}])
    assert any("not namespaced" in str(e) for e in errors), errors


def test_a_dotted_command_name_is_refused_with_the_dashed_form():
    """Spec 015 FR-033: command IDs are dashed; a dotted name gets the rename as its fix."""
    errors = _errs(commands=[{"name": "demo.setup", "description": "d"}])
    assert [(e.field, e.message, e.hint) for e in errors] == [
        ("commands[0].name", "'demo.setup' is dotted", "rename to demo-setup")]
    assert "rename to demo-setup" in str(errors[0])


@pytest.mark.parametrize("name", ["demo-", "demo-a.b", "demo--x", "demo-Setup", "demo-x-",
                                  "demo-a_b"])
def test_a_command_name_outside_the_id_grammar_is_refused(name):
    """FR-033: `<slug>-<cmd>` in lowercase hyphen-separated words, nothing else."""
    errors = _errs(commands=[{"name": name, "description": "d"}])
    assert [(e.field, e.message) for e in errors] == [
        ("commands[0].name", f"{name!r} is not a command ID")]


@pytest.mark.parametrize("name", ["demo-setup", "demo-a-b2", "demo-2fa"])
def test_a_command_name_in_the_id_grammar_is_accepted(name):
    assert _errs(commands=[{"name": name, "description": "d"}]) == []


def test_a_dashed_command_name_of_another_pack_is_not_namespaced():
    errors = _errs(commands=[{"name": "other-setup", "description": "d"}])
    assert [e.hint for e in errors] == ["must start with 'demo-'"]


def test_a_bad_version_is_refused():
    assert any(e.field == "version" for e in _errs(version="one"))


def test_a_bad_compat_range_is_refused():
    assert any(e.field == "dkify" for e in _errs(dkify="whenever"))


@pytest.mark.parametrize("rng", [">=1.0", ">=1.0,<2.0", "*", "==1.0.0"])
def test_real_ranges_are_accepted(rng):
    assert not [e for e in _errs(dkify=rng) if e.field == "dkify"]


def test_a_wrong_schema_version_is_refused():
    assert any(e.field == "schema" for e in _errs(schema="dk.pack.v2"))


def test_every_problem_is_reported_not_just_the_first():
    """A manifest with three typos should be fixable in one pass, not three."""
    data = {**VALID, "requre": {}, "runtime": {"packge": "demo"}}
    data["version"] = "nope"
    errors = validate_manifest(data, dirname="demo")
    fields = {e.field for e in errors}
    assert {"requre", "runtime.packge", "version"} <= fields, fields


def test_assert_valid_raises_with_every_problem_in_the_message():
    with pytest.raises(PackManifestError) as exc:
        assert_valid({**VALID, "requre": {}}, dirname="demo", source="pack.yaml")
    assert "requires" in str(exc.value)


# ---------- the shipped packs ----------

def test_every_shipped_pack_validates():
    """This alone would have caught the bug class before release."""
    root = _find_templates_dir() / "packs"
    for child in sorted(p for p in root.iterdir() if p.is_dir()):
        data = yaml.safe_load((child / "pack.yaml").read_text())
        errors = validate_manifest(data, dirname=child.name, source=str(child / "pack.yaml"))
        assert not errors, f"{child.name}: " + "; ".join(str(e) for e in errors)


def test_no_shipped_pack_names_or_invokes_a_dotted_command():
    """Spec 015 FR-033: every command file is dashed, and no `/<slug>.<cmd>` invocation,
    nor any declared command's dotted ID in prose, is left in `templates/packs`.

    A dotted `<slug>.<name>` in pack Python is often a module (`python -m cf.sync`,
    `gtm.validate.canonical_tables()`), so Python is held to the invocation form only.
    """
    import re

    root = _find_templates_dir() / "packs"
    slugs = sorted(p.name for p in root.iterdir() if (p / "pack.yaml").is_file())
    dotted = set()
    for slug in slugs:
        data = yaml.safe_load((root / slug / "pack.yaml").read_text())
        names = [c["name"] for c in data.get("commands") or []]
        assert all(n.startswith(f"{slug}-") for n in names), slug
        dotted |= {f"{slug}.{n[len(slug) + 1:]}" for n in names}
        assert sorted(p.stem for p in (root / slug / "commands").glob("*.md")) == sorted(names)
    invoked = re.compile(rf"(?<![\w./:-])/(?:{'|'.join(slugs)})\.[a-z]")
    named = re.compile(rf"(?<![\w.-])(?:{'|'.join(map(re.escape, sorted(dotted)))})(?![\w-]|\.\w)")
    hits = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        try:
            text = path.read_text()
        except UnicodeDecodeError:
            continue
        for pattern in (invoked,) if path.suffix == ".py" else (invoked, named):
            hits += [f"{path.relative_to(root)}: {m.group(0)}" for m in pattern.finditer(text)]
    assert not hits, hits


def test_available_packs_refuses_a_broken_shipped_manifest(tmp_path):
    """A defect in the tree dkify ships is a release defect, so it raises rather than
    degrading — which is what `.get()`-with-fallback used to do."""
    templates = tmp_path / "templates"
    shutil.copytree(_find_templates_dir(), templates)
    broken = templates / "packs" / "gtm" / "pack.yaml"
    data = yaml.safe_load(broken.read_text())
    data["require"] = data.pop("requires")
    broken.write_text(yaml.dump(data))

    with pytest.raises(PackManifestError, match="requires"):
        available_packs(templates)


# ---------- installed manifests are reported, not fatal ----------

def test_an_installed_manifest_is_reported_rather_than_raised(tmp_path, monkeypatch):
    """It may have been written by a dkify that had no schema. Making a project unusable
    over a manifest it did not choose is the wrong trade — doctor says so instead.
    """
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    assert runner.invoke(
        app, ["init", "demo", "--ai", "claude", "--no-git", "--packs", "gtm"]
    ).exit_code == 0

    installed = tmp_path / ".dk" / "packs" / "gtm" / "pack.yaml"
    data = yaml.safe_load(installed.read_text())
    data["require"] = data.pop("requires")
    installed.write_text(yaml.dump(data))

    errors = installed_manifest_errors(tmp_path, "gtm")
    assert any("requires" in str(e) for e in errors)

    result = runner.invoke(app, ["doctor"])
    assert "DK018" in result.output, result.output
    assert "gtm" in result.output


def test_pack_new_scaffolds_a_manifest_that_passes_its_own_gate(tmp_path, monkeypatch):
    """A skeleton `pack add` would refuse is the worst possible first experience of a schema."""
    templates = tmp_path / "templates"
    shutil.copytree(_find_templates_dir(), templates)
    monkeypatch.setenv("DK_TEMPLATES_DIR", str(templates))
    import dkify.packs as packs_mod

    monkeypatch.setattr(packs_mod, "_find_templates_dir", lambda: templates)

    assert runner.invoke(app, ["pack", "new", "brandnew"]).exit_code == 0
    data = yaml.safe_load((templates / "packs" / "brandnew" / "pack.yaml").read_text())
    assert validate_manifest(data, dirname="brandnew") == []
    # and the whole tree still loads with it present
    assert "brandnew" in available_packs(templates)


# ---------- spec 015 FR-032: a pack slug is a command namespace ----------


@pytest.mark.parametrize("slug,reason", [
    ("dk", "reserved for core"),
    ("dk-extra", "reserved for core"),
    ("graph", "core verb"),
    ("plan", "core verb"),
])
def test_a_slug_that_shadows_core_is_refused(slug, reason):
    """The graph probe: `pack add`/`pack new` refuse it before anything is installed."""
    errors = validate_manifest({**VALID, "slug": slug, "name": slug,
                                "commands": [{"name": f"{slug}-run"}]}, dirname=slug)
    assert [e.field for e in errors if e.field == "slug"] == ["slug"]
    assert any(reason in e.message for e in errors)
    with pytest.raises(PackManifestError):
        assert_valid({**VALID, "slug": slug, "name": slug}, dirname=slug)


def test_every_shipped_slug_is_clear_of_core():
    for slug in available_packs():
        assert not [e for e in validate_manifest({**VALID, "slug": slug}, dirname=slug)
                    if e.field == "slug"], slug
