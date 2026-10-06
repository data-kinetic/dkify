"""Formats: the requires matcher, name grammar, validators, namespaces, lock, content hash."""

from __future__ import annotations

import hashlib
import json

import pytest

from _entries import env, harness_files, plugin_files, write_tree  # noqa: F401
from dkify import gitsrc, lock, validate


# ----------------------------------------------------------------------------- requires.dkify

@pytest.mark.parametrize("rng,version,ok", [
    (">=3.1.0rc1,<4", "3.5.0", True),
    (">=3.1.0rc1,<4", "3.1.0rc1", True),
    (">=3.1", "3.1.0rc1", False),          # rc1 sorts before 3.1, and the range names no pre-release
    (">=3.0,<4", "3.1.0rc1", False),       # names no pre-release
    (">=3.0,<4", "3.5.0", True),
    (">=3.5,<4", "4.0.0", False),
    ("<4", "4.0.0rc1", False),             # <4 never admits a pre-release of 4
    ("<4.0.0rc2", "4.0.0rc1", True),
    ("~=3.5", "3.9.1", True),
    ("~=3.5", "4.0", False),
    ("~=3.5.0", "3.6.0", False),
    ("==3.*", "3.5.0", True),
    ("!=3.5.0", "3.5.0", False),
    ("==3.5", "3.5.0", True),
    (">3.5.0", "3.5.0.post1", False),
    (">=3.5.0.dev1", "3.5.0a1", True),
    ("===3.5.0", "3.5.0", True),
])
def test_requires_matcher_table(rng, version, ok):
    assert validate.admits(rng, version) is ok


@pytest.mark.parametrize("bad", ["", "3.5", ">=", ">=3.x", "~=3", "=>3.5", ">=3.5;<4", None])
def test_invalid_ranges_are_refused(bad):
    assert validate.specifier_problem(bad)


def test_requires_problem_names_range_and_version():
    assert validate.requires_problem(">=9", "3.5.0") == "requires dkify >=9, but this is dkify 3.5.0"
    assert validate.requires_problem(">=3.1.0rc1,<4") is None  # this dkify is 3.5.0


# ----------------------------------------------------------------------------- names and ids

@pytest.mark.parametrize("name,ok", [
    ("dataset", True), ("data-set", True), ("a1-b2", True),
    ("Data", False), ("data-", False), ("data--set", False), ("1data", False), ("data.set", False),
    ("data\n", False), ("dk", False), ("dk-foo", True),  # dk-* is policy (reserved_reason, #554), not shape
])
def test_name_grammar(name, ok):
    assert (validate.name_problem(name) is None) is ok


def test_namespaces_must_be_disjoint_on_dash_prefixes():
    core = frozenset({"dk-specify", "lessons-learned"})
    assert validate.namespace_problems({"app:data": ("data", {"data-x"}), "plugin:dataset": ("dataset", {"dataset-y"})}, core) == []
    probs = validate.namespace_problems({"app:ci": ("ci", {"ci-x"}), "plugin:ci-tools": ("ci-tools", {"ci-tools-y"})}, core)
    assert probs and "app:ci" in probs[0] and "plugin:ci-tools" in probs[0]
    # the motivating collision: data + set-onboard vs data-set + onboard
    assert validate.namespace_problems({"app:data": ("data", {"data-set-onboard"}),
                                        "app:data-set": ("data-set", {"data-set-onboard"})}, core)
    assert validate.namespace_problems({"plugin:foo": ("foo", {"foo-bar-baz"}), "plugin:foo-bar": ("foo-bar", {"foo-bar-baz"})}, core)
    assert validate.namespace_problems({"app:lessons": ("lessons", {"lessons-learned"})}, core)


# ----------------------------------------------------------------------------- harness.yaml

def _harness(tmp_path, files, name="dataset"):
    root = tmp_path / "harness" / name
    write_tree(root, files)
    return validate.load_harness(root, core=frozenset({"dk-specify", "dk-plan"}))


def test_valid_harness_loads(tmp_path):
    entry, problems = _harness(tmp_path, harness_files("dataset", verbs=("onboard", "lint")))
    assert problems == []
    assert entry.command_ids == {"dataset-onboard", "dataset-lint"}


def test_harness_refusals_are_all_reported(tmp_path):
    files = harness_files("dataset")
    files["harness.yaml"] = files["harness.yaml"].replace("version: 1.0.0", "version: 1.0.0+build\nsurprise: 1")
    entry, problems = _harness(tmp_path, files)
    text = "\n".join(map(str, problems))
    assert entry is None and "unknown key" in text and "version" in text


def test_zero_skill_harness_is_invalid(tmp_path):
    files = {"harness.yaml": 'name: dataset\nversion: 0.1.0\nrequires: {dkify: ">=3.5"}\nskills: []\n'}
    entry, problems = _harness(tmp_path, files)
    assert entry is None and any("no skills" in p.message for p in problems)


@pytest.mark.parametrize("name,why", [("dk-tools", "reserved"), ("plan", "core verb"), ("hubspot", "plugin")])
def test_reserved_harness_names(tmp_path, name, why):
    entry, problems = _harness(tmp_path, harness_files(name), name=name)
    assert entry is None and any(why in p.message for p in problems)


def test_long_command_id_refused(tmp_path):
    verb = "a" * 60
    entry, problems = _harness(tmp_path, harness_files("dataset", verbs=(verb,)))
    assert entry is None and any("exceeds 64" in p.message for p in problems)


def test_generated_marker_in_description_refused(tmp_path):
    files = harness_files("dataset")
    files["skills/run/SKILL.md"] = "---\ndescription: 'nice <!-- dk:generated:end -->'\n---\nbody\n"
    entry, problems = _harness(tmp_path, files)
    assert entry is None and any("dk:generated" in p.message for p in problems)


def test_skill_source_must_stay_inside(tmp_path):
    files = harness_files("dataset")
    files["harness.yaml"] = files["harness.yaml"].replace("skills/run/SKILL.md", "../outside.md")
    entry, problems = _harness(tmp_path, files)
    assert entry is None and any("'..'" in p.message for p in problems)


# ----------------------------------------------------------------------------- plugin.yaml

def _plugin(tmp_path, files, name="demo"):
    root = tmp_path / "plugins" / name
    write_tree(root, files)
    return validate.load_plugin(root, core=frozenset({"dk-specify"}))


def test_valid_plugin_uses_the_skills_layout(tmp_path):
    entry, problems = _plugin(tmp_path, plugin_files("demo", verbs=("setup", "sync")))
    assert problems == []
    assert entry.command_ids == {"demo-setup", "demo-sync"} and entry.requires_env == ("DEMO_KEY",)


def test_plugin_commands_body_is_refused_by_name(tmp_path):
    files = plugin_files("demo")
    files["plugin.yaml"] += "commands:\n  - {verb: setup, description: x, body: commands/setup.md}\n"
    entry, problems = _plugin(tmp_path, files)
    assert entry is None and any("replaced by skills/<verb>/SKILL.md" in p.message for p in problems)


def test_plugin_secret_scan_names_the_key_never_the_value(tmp_path):
    token = "ghp_" + "A" * 36
    files = plugin_files("demo")
    files["config/demo.example.yaml"] = f"api_token: {token}\n"
    files["plugin.yaml"] = files["plugin.yaml"].replace("description: demo integration", f"description: use {token}")
    entry, problems = _plugin(tmp_path, files)
    text = "\n".join(map(str, problems))
    assert entry is None and "api_token" in text and "description" in text and token not in text


def test_plugin_env_must_be_names(tmp_path):
    files = plugin_files("demo")
    files["plugin.yaml"] = files["plugin.yaml"].replace("env: [DEMO_KEY]", "env: [demo_key=1]")
    assert _plugin(tmp_path, files)[0] is None


def test_plugin_without_skills_is_invalid(tmp_path):
    files = {k: v for k, v in plugin_files("demo").items() if not k.startswith("skills/")}
    entry, problems = _plugin(tmp_path, files)
    assert entry is None and any("skills/<verb>/SKILL.md" in p.message for p in problems)


# ----------------------------------------------------------------------------- marketplace.yaml

def test_index_entry_visibility_and_public_scope_refused():
    doc = {"schema": "dk.marketplace.v1", "name": "m", "visibility": "public", "scope": "customer:acme",
           "entries": [{"name": "x", "kind": "plugin", "path": "plugins/x", "version": "1.0.0",
                        "requires": {"dkify": ">=3.5"}, "description": "x", "visibility": "public"}]}
    wheres = {p.where for p in validate.check_index(doc)}
    assert "scope" in wheres and "entries[0].visibility" in wheres


def test_index_unknown_key_shown_by_position_not_value():
    secret = "ghp_" + "B" * 36
    doc = {"schema": "dk.marketplace.v1", "name": "m", "visibility": "private", "entries": [], secret: 1}
    text = "\n".join(map(str, validate.check_index(doc)))
    assert "<key #4>" in text and secret not in text


# ----------------------------------------------------------------------------- content hash

def test_content_hash_vector():
    manual = hashlib.sha256(b"a\x00" + (1).to_bytes(8, "big") + b"X" + b"b\x00" + (1).to_bytes(8, "big") + b"Y")
    assert gitsrc.content_hash([("b", b"Y"), ("a", b"X")]) == "sha256:" + manual.hexdigest()
    assert gitsrc.content_hash([("a", b"X"), ("b", b"Y")]) == \
        "sha256:66dc306af513ab614ea863a3442f2f6b4a6fb4c8ec5c8f68236174de28adae0a"
    # the length prefix is what keeps these apart
    assert gitsrc.content_hash([("a", b"Xb\x00Y")]) != gitsrc.content_hash([("a", b"X"), ("b", b"Y")])


@pytest.mark.parametrize("bad", ["", "/a", "a/../b", "a//b", "./a", "a\\b", "a\x00"])
def test_content_hash_refuses_non_canonical_paths(bad):
    with pytest.raises(ValueError):
        gitsrc.content_hash([(bad, b"")])


def test_content_hash_refuses_duplicates():
    with pytest.raises(ValueError):
        gitsrc.content_hash([("a", b""), ("a", b"x")])


# ----------------------------------------------------------------------------- lock

ROW = lock.row("plugin", "data-kinetic/dkify-plugins", "demo", "1.0.0", "a" * 40, "sha256:" + "b" * 64)


def test_lock_round_trip_is_sorted_and_deterministic(tmp_path):
    (tmp_path / ".dk").mkdir()
    entries = {"zeta": {**ROW, "ref": "zeta--v1.0.0"}, "demo": ROW}
    lock.write(tmp_path, entries)
    text = (tmp_path / lock.LOCK_REL).read_text()
    assert text == json.dumps({"schema": "dk.lock.v1", "entries": entries}, indent=2, sort_keys=True) + "\n"
    assert lock.load(tmp_path) == entries
    assert "time" not in text
    lock.write(tmp_path, {**entries, "h": {**ROW, "kind": "harness", "ref": "h--v1.0.0"}})
    assert lock.load(tmp_path)["h"]["kind"] == "harness"  # kind widened to harness


def test_empty_lock_deletes_the_file(tmp_path):
    (tmp_path / ".dk").mkdir()
    lock.write(tmp_path, {"demo": ROW})
    lock.write(tmp_path, {})
    assert not (tmp_path / lock.LOCK_REL).exists()


def test_lock_writer_refuses_future_or_invalid(tmp_path):
    (tmp_path / ".dk").mkdir()
    path = tmp_path / lock.LOCK_REL
    path.write_text(json.dumps({"schema": "dk.lock.v2", "entries": {}}))
    with pytest.raises(lock.LockError, match="newer"):
        lock.load(tmp_path)
    with pytest.raises(lock.LockError):
        lock.write(tmp_path, {"demo": ROW})
    assert "v2" in path.read_text()  # never rewritten
    with pytest.raises(lock.LockError):
        lock.serialize({"demo": {**ROW, "ref": "other--v1.0.0"}})
    with pytest.raises(lock.LockError):
        lock.serialize({"dk": ROW})


def test_published_schemas_carry_the_v3_deviations():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "schemas"
    lock_schema = json.loads((root / "dk.lock.v1.json").read_text())
    assert lock_schema["properties"]["entries"]["additionalProperties"]["properties"]["kind"]["enum"] == ["harness", "plugin"]
    plugin_schema = json.loads((root / "dk.plugin.v1.json").read_text())
    assert "skills/<verb>/SKILL.md" in plugin_schema["description"] and "commands" not in plugin_schema["required"]
    for name in ("dk.app-harness", "dk.app-harness-cli", "dk.marketplace", "dk.plugin", "dk.lock"):
        assert json.loads((root / f"{name}.v1.json").read_text())["$id"].endswith(f"{name}.v1.json")


def test_a_protected_agent_directory_gets_a_hint():
    """#520: init/sync name the protected directory and the fix instead of a bare Errno 1."""
    from dkify import scaffold

    hint = scaffold._permission_hint(PermissionError(1, "Operation not permitted", "/repo/.agents"))
    assert ".agents is not writable" in hint and "own terminal" in hint
    assert scaffold._permission_hint(ValueError("x")) == ""
