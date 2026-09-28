"""The pure marketplace formats (spec 016 S1): content hash, index, plugin manifest, lock.

No git and no network here; everything is bytes and parsed YAML. [NOLOG] [VERSN]
"""
from __future__ import annotations

import hashlib
import json
import pathlib

import pytest

from dkify.marketplace import index, lock, plugin
from dkify.marketplace.hashing import CONTENT_HASH, content_hash


# ---------- content hash (T002, data-model §10, FR-021) ----------

def test_content_hash_is_the_documented_byte_layout():
    files = [("b.md", b"two"), ("a/x.yaml", b"one\n")]
    expected = hashlib.sha256()
    for rel, data in sorted(files):
        expected.update(rel.encode() + b"\x00" + len(data).to_bytes(8, "big") + data)
    assert content_hash(files) == "sha256:" + expected.hexdigest()
    assert CONTENT_HASH.match(content_hash(files))


def test_content_hash_ignores_input_order():
    assert content_hash([("a", b"1"), ("b", b"2")]) == content_hash([("b", b"2"), ("a", b"1")])


def test_two_trees_that_share_a_naive_serialisation_do_not_collide():
    """D034: without the length field `a`=X, `b`=Y and `a`=X+"b\\0Y" hash the same."""
    two_files = [("a", b"X"), ("b", b"Y")]
    one_file = [("a", b"Xb\x00Y")]
    naive = [b"".join(r.encode() + b"\x00" + d for r, d in sorted(t)) for t in (two_files, one_file)]
    assert naive[0] == naive[1]  # the ambiguity the length field removes
    assert content_hash(two_files) != content_hash(one_file)


def test_content_hash_changes_with_a_rename_or_an_edit():
    base = content_hash([("a.md", b"x")])
    assert content_hash([("b.md", b"x")]) != base
    assert content_hash([("a.md", b"y")]) != base


def test_content_hash_refuses_a_repeated_path():
    with pytest.raises(ValueError, match="duplicate path"):
        content_hash([("a", b"1"), ("a", b"2")])


def test_content_hash_of_nothing_is_the_empty_digest():
    assert content_hash([]) == "sha256:" + hashlib.sha256().hexdigest()


# ---------- marketplace index (T003, dk.marketplace.v1, FR-001..FR-003, FR-006) ----------

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "marketplaces"


def _entry(**kw) -> dict:
    base = {"name": "hubspot", "kind": "plugin", "path": "plugins/hubspot", "version": "1.0.0",
            "requires": {"dkify": ">=3.2,<4"}, "description": "HubSpot CRM"}
    base.update(kw)
    return base


def _index(*entries, **kw) -> dict:
    base = {"schema": "dk.marketplace.v1", "name": "dkify-marketplace-private",
            "visibility": "private", "entries": list(entries)}
    base.update(kw)
    return base


def _messages(doc) -> list[str]:
    return [f"{p.key}: {p.message}" for p in index.check_document(doc)]


@pytest.mark.parametrize("name, visibility", [
    ("live-private.yaml", "private"),
    ("live-public.yaml", "public"),
])
def test_the_live_index_shape_validates_unchanged(name, visibility):
    """FR-001: the shape the two live indexes have today (hand-written mirrors, not copies)."""
    text = (FIXTURES / name).read_text()
    assert text.startswith("# hand-written to mirror the live index shape as of 2026-09-28; not a copy")
    parsed = index.loads(text, name)
    assert parsed.visibility == visibility
    assert parsed.entries == () and parsed.description is None and parsed.scope is None


def test_a_full_index_parses_into_entries():
    parsed = index.parse(_index(_entry(), _entry(name="google", path="plugins/google",
                                                 kind="harness", version="0.2.0-rc.1")))
    assert [e.name for e in parsed.entries] == ["hubspot", "google"]
    assert parsed.entry("hubspot").tag == "hubspot--v1.0.0"
    assert parsed.entry("google").kind == "harness"
    assert parsed.entry("missing") is None


def test_description_is_optional_at_the_top_level():
    assert index.parse(_index(description="Data Kinetic plugins")).description == "Data Kinetic plugins"
    assert index.parse(_index()).description is None


@pytest.mark.parametrize("key", ["visibility", "scope"])
def test_an_entry_level_visibility_or_scope_is_refused_citing_fr_002(key):
    msgs = _messages(_index(_entry(**{key: "public"})))
    assert msgs == [f"entries[0].{key}: {key} belongs to the source, not the entry (FR-002)"]


def test_scope_is_only_allowed_on_a_private_source():
    assert _messages(_index(scope="customer:acme")) == []
    assert _messages(_index(visibility="public", scope="customer:acme")) == [
        "scope: is allowed only on a private source (FR-003)"]
    assert _messages(_index(scope="acme")) == ["scope: must be customer:<slug>"]


@pytest.mark.parametrize("name", ["dk", "dk-hubspot"])
def test_dk_and_dk_prefixed_entry_names_are_reserved(name):
    assert _messages(_index(_entry(name=name))) == ["entries[0].name: is reserved for core (dk, dk-*)"]


@pytest.mark.parametrize("name", ["HubSpot", "hub_spot", "-x", "x-", "a--b", "1x", ""])
def test_an_entry_name_must_be_a_slug(name):
    assert _messages(_index(_entry(name=name)))[0].startswith("entries[0].name: must be a lowercase slug")


@pytest.mark.parametrize("kind", ["pack", "app", None])
def test_kind_is_plugin_or_harness(kind):
    assert _messages(_index(_entry(kind=kind))) == ["entries[0].kind: must be one of harness, plugin"]


@pytest.mark.parametrize("version", ["1.0", "v1.0.0", "1.0.0+build", "01.0.0", 1])
def test_version_is_strict_semver(version):
    assert _messages(_index(_entry(version=version))) == [
        "entries[0].version: must be semver MAJOR.MINOR.PATCH[-pre]"]


@pytest.mark.parametrize("path", ["/abs", "../up", "plugins/../x", "", ".", "a\\b"])
def test_an_entry_path_stays_inside_the_repo(path):
    assert len(_messages(_index(_entry(path=path)))) == 1


@pytest.mark.parametrize("requires, message", [
    ({"dkify": "not a range"}, "entries[0].requires.dkify: is not a valid version range (PEP 440 specifier set)"),
    ({}, "entries[0].requires.dkify: is required"),
    ({"dkify": ">=3.2", "plugins": []}, "entries[0].requires.<key #1>: is not a known key"),
    ("any", "entries[0].requires: must be a mapping with dkify"),
])
def test_requires_is_exactly_a_dkify_range(requires, message):
    assert _messages(_index(_entry(requires=requires))) == [message]


def test_every_problem_is_reported_not_just_the_first():
    msgs = _messages({"schema": "dk.marketplace.v0", "name": "X", "visibility": "internal",
                      "extra": 1, "entries": [_entry(name="dk", visibility="public"), _entry(name="hub"),
                                  _entry(name="hub")]})
    assert "<key #3>: is not a known key" in msgs
    assert "schema: must be dk.marketplace.v1" in msgs
    assert "name: must be a lowercase slug" in msgs
    assert "visibility: must be one of private, public" in msgs
    assert "entries[0].visibility: visibility belongs to the source, not the entry (FR-002)" in msgs
    assert "entries[2].name: duplicate entry name hub" in msgs


def test_missing_required_keys_are_named():
    assert _messages({}) == [f"{k}: is required" for k in ("entries", "name", "schema", "visibility")]
    assert _messages(_index(_entry())) == []
    assert sorted(_messages(_index({"name": "x"}))) == [
        f"entries[0].{k}: is required" for k in ("description", "kind", "path", "requires", "version")]


def test_parse_raises_with_every_problem_and_invalid_yaml_is_a_problem_not_a_traceback():
    with pytest.raises(index.InvalidDocument) as err:
        index.parse(_index(_entry(name="dk"), visibility="nope"))
    assert len(err.value.problems) == 2
    with pytest.raises(index.InvalidDocument, match="is not valid YAML"):
        index.loads("entries: [unclosed", "marketplace.yaml")
    with pytest.raises(index.InvalidDocument, match="must be a mapping"):
        index.loads("- a list", "marketplace.yaml")


def test_to_dict_round_trips_through_parse():
    doc = _index(_entry(), scope="customer:acme", description="d")
    assert index.parse(doc).to_dict() == doc
    assert index.parse(index.parse(doc).to_dict()) == index.parse(doc)


# ---------- plugin manifest (T004, dk.plugin.v1, FR-005..FR-007) ----------

#: A credential-shaped string the ledger's redact() scrubs. Built at runtime so the
#: literal never sits in the tree as a whole token. [NOLOG]
SENTINEL = "ghp_" + "Z" * 36


def _plugin(**kw) -> dict:
    base = {
        "schema": "dk.plugin.v1", "name": "hubspot", "version": "1.0.0",
        "description": "HubSpot CRM through the HubSpot Agent CLI",
        "requires": {"dkify": ">=3.2,<4", "env": ["HUBSPOT_SERVICE_KEY"], "mcp_servers": []},
        "commands": [{"verb": "setup", "description": "Install and authenticate.",
                      "body": "commands/setup.md"}],
        "config": ["config/hubspot.example.yaml"],
        "runtime": {"path": "runtime", "entry": "dk-hubspot"},
    }
    base.update(kw)
    return base


def _plugin_messages(doc) -> list[str]:
    return [f"{p.key}: {p.message}" for p in plugin.check_document(doc)]


def test_the_contract_example_parses():
    parsed = plugin.parse(_plugin())
    assert parsed.requires == plugin.PluginRequires(">=3.2,<4", ("HUBSPOT_SERVICE_KEY",), ())
    assert parsed.command_ids == ("hubspot-setup",)
    assert parsed.runtime == plugin.Runtime("runtime", "dk-hubspot")
    assert plugin.Plugin.seeded_name(parsed.config[0]) == "hubspot.yaml"


def test_command_ids_are_dashed_never_dotted():
    parsed = plugin.parse(_plugin(commands=[
        {"verb": "setup", "description": "a", "body": "commands/setup.md"},
        {"verb": "sync-contacts", "description": "b", "body": "commands/sync.md"}]))
    assert parsed.command_ids == ("hubspot-setup", "hubspot-sync-contacts")


def test_optional_sections_may_be_absent():
    doc = _plugin(requires={"dkify": ">=3.2"})
    del doc["config"], doc["runtime"]
    parsed = plugin.parse(doc)
    assert parsed.requires.env == () and parsed.config == () and parsed.runtime is None


def test_the_pack_top_level_dkify_key_is_named_as_moved():
    doc = _plugin(dkify=">=1.0")
    assert _plugin_messages(doc) == ["dkify: moved to requires.dkify in dk.plugin.v1"]


@pytest.mark.parametrize("env", [["hubspot_key"], ["HUBSPOT_KEY=abc"], ["1KEY"]])
def test_requires_env_holds_names_and_never_echoes_a_value(env):
    msgs = _plugin_messages(_plugin(requires={"dkify": ">=3.2", "env": env}))
    assert msgs == ["requires.env[0]: must be a NAME like HUBSPOT_SERVICE_KEY, never a value (FR-007)"]
    assert env[0] not in " ".join(msgs)


@pytest.mark.parametrize("patch, message", [
    ({"commands": []}, "commands: must be a non-empty list"),
    ({"commands": [{"verb": "Setup", "description": "a", "body": "c.md"}]},
     "commands[0].verb: must be a lowercase slug"),
    ({"commands": [{"verb": "a", "description": "a", "body": "c.md"},
                   {"verb": "a", "description": "b", "body": "d.md"}]},
     "commands[1].verb: duplicate verb a"),
    ({"commands": [{"verb": "a", "description": "a", "body": "../c.md"}]},
     "commands[0].body: must not contain '..'"),
    ({"commands": [{"verb": "a", "description": "a", "body": "c.txt"}]},
     "commands[0].body: must be a .md file inside the entry"),
    ({"commands": [{"verb": "a", "body": "c.md"}]}, "commands[0].description: is required"),
    ({"config": ["config/hubspot.yaml"]}, "config[0]: must name a *.example.yaml file"),
    ({"config": ["a/x.example.yaml", "b/x.example.yaml"]}, "config[1]: seeds x.yaml twice"),
    ({"runtime": {"path": "/abs", "entry": "dk-hubspot"}}, "runtime.path: must be relative, not absolute"),
    ({"runtime": {"path": "runtime"}}, "runtime.entry: is required"),
    ({"runtime": {"path": "runtime", "entry": "dk hubspot"}}, "runtime.entry: must be a console-script name"),
    ({"requires": {"dkify": ">=3.2", "mcp_servers": ["Bad Name"]}},
     "requires.mcp_servers[0]: must be a server name: letters, digits, '_', '.', '-'"),
    ({"requires": {"dkify": ">=3.2", "services": []}}, "requires.<key #1>: is not a known key; did you mean mcp_servers?"),
    ({"requires": {"env": []}}, "requires.dkify: is required"),
    ({"name": "dk-crm"}, "name: is reserved for core (dk, dk-*)"),
    ({"version": "1.0"}, "version: must be semver MAJOR.MINOR.PATCH[-pre]"),
    ({"schema": "dk.pack.v1"}, "schema: must be dk.plugin.v1"),
    ({"files": {}}, "<key #8>: is not a known key"),
])
def test_each_shape_rule_is_named(patch, message):
    assert _plugin_messages(_plugin(**patch)) == [message]


def test_a_plugin_parse_reports_every_problem():
    with pytest.raises(index.InvalidDocument) as err:
        plugin.parse(_plugin(name="dk", version="x", commands=[]))
    assert {p.key for p in err.value.problems} == {"name", "version", "commands"}
    with pytest.raises(index.InvalidDocument, match="is not valid YAML"):
        plugin.loads("commands: [", "plugin.yaml")


def test_plugin_to_dict_round_trips_through_parse():
    doc = _plugin()
    doc["requires"] = {"dkify": ">=3.2,<4", "env": ["HUBSPOT_SERVICE_KEY"]}  # empty lists are omitted
    assert plugin.parse(doc).to_dict() == doc
    minimal = _plugin(requires={"dkify": ">=3.2"})
    del minimal["config"], minimal["runtime"]
    assert plugin.parse(minimal).to_dict() == minimal


def test_a_secret_value_in_the_manifest_names_file_and_key_never_the_value():
    """[NOLOG] FR-007: the redact() patterns decide; the finding carries no content."""
    doc = _plugin(description=f"token {SENTINEL}")
    findings = plugin.secret_findings(doc, "plugins/hubspot/plugin.yaml")
    assert [(f.file, f.key) for f in findings] == [("plugins/hubspot/plugin.yaml", "description")]
    assert SENTINEL not in str(findings[0]) and SENTINEL not in repr(findings)
    assert plugin.secret_findings(_plugin(), "plugin.yaml") == []


def test_a_secret_nested_in_a_config_example_is_found_by_key_path():
    text = f"hubspot:\n  portal: 123\n  auth:\n    - token: {SENTINEL}\n"
    findings = plugin.scan_config_example(text, "config/hubspot.example.yaml")
    assert [f.key for f in findings] == ["hubspot.auth[0].token"]
    assert SENTINEL not in " ".join(map(str, findings))


def test_a_config_example_without_secrets_is_clean_and_bad_yaml_is_named():
    assert plugin.scan_config_example("portal_id: 123\ntoken: ${HUBSPOT_SERVICE_KEY}\n", "x.example.yaml") == []
    assert [p.message for p in plugin.scan_config_example("a: [", "x.example.yaml")] == ["is not valid YAML"]


# ---------- lock (T005, dk.lock.v1, FR-021) ----------

def _lock_entry(name="hubspot", **kw) -> lock.LockEntry:
    base = dict(kind="plugin", source="data-kinetic/dkify-marketplace-private",
                ref=f"{name}--v1.0.0", version="1.0.0", sha="0123456789abcdef" * 2 + "01234567",
                content_hash="sha256:" + "ab" * 32)
    base.update(kw)
    return lock.LockEntry(**base)


def test_the_lock_is_written_sorted_with_no_timestamp_and_rewrites_as_a_no_op(tmp_path):
    pins = lock.Lock({"hubspot": _lock_entry(), "echo": _lock_entry("echo", source="/srv/public")})
    assert lock.save(tmp_path, pins) is True
    text = lock.lock_path(tmp_path).read_text()
    assert text == lock.serialize(pins) and text.endswith("}\n")
    assert text.index('"echo"') < text.index('"hubspot"')
    assert list(json.loads(text)) == ["entries", "schema"]
    assert "time" not in text and "date" not in text
    assert lock.save(tmp_path, lock.load(tmp_path)) is False
    assert lock.load(tmp_path) == pins


def test_insertion_order_does_not_change_the_bytes():
    a = lock.Lock({"a": _lock_entry("a"), "b": _lock_entry("b")})
    b = lock.Lock({"b": _lock_entry("b"), "a": _lock_entry("a")})
    assert lock.serialize(a) == lock.serialize(b)


def test_no_plugins_means_no_lock_file(tmp_path):
    assert lock.load(tmp_path) == lock.Lock()
    assert lock.save(tmp_path, lock.Lock()) is False
    assert not lock.lock_path(tmp_path).exists()
    lock.save(tmp_path, lock.Lock({"echo": _lock_entry("echo")}))
    assert lock.save(tmp_path, lock.Lock()) is True
    assert not lock.lock_path(tmp_path).exists()


def test_a_sha256_repo_commit_id_is_accepted():
    doc = lock.Lock({"echo": _lock_entry("echo", sha="a" * 64)}).to_dict()
    assert lock.parse(doc).entries["echo"].sha == "a" * 64


@pytest.mark.parametrize("patch, message", [
    ({"kind": "harness"}, "entries.echo.kind: must be plugin"),
    ({"ref": "echo--v2.0.0"}, "entries.echo.ref: must be <name>--v<version>"),
    ({"version": "1.0"}, "entries.echo.version: must be semver MAJOR.MINOR.PATCH[-pre]"),
    ({"sha": "ABC"}, "entries.echo.sha: must be a full lowercase commit ID"),
    ({"sha": "a" * 41}, "entries.echo.sha: must be a full lowercase commit ID"),
    ({"content_hash": "md5:00"}, "entries.echo.content_hash: must be sha256:<64 hex>"),
    ({"source": ""}, "entries.echo.source: must be a source location"),
    ({"pinned_at": "2026-09-28"}, "entries.echo.<key #6>: is not a known key"),
])
def test_each_lock_row_rule_is_named(patch, message):
    doc = lock.Lock({"echo": _lock_entry("echo")}).to_dict()
    doc["entries"]["echo"].update(patch)
    assert [f"{p.key}: {p.message}" for p in lock.check_document(doc)] == [message]


def test_a_lock_with_the_wrong_schema_or_shape_is_refused():
    assert [p.key for p in lock.check_document({"schema": "dk.lock.v0", "entries": {}})] == ["schema"]
    assert [p.key for p in lock.check_document({"schema": "dk.lock.v1", "entries": []})] == ["entries"]
    assert [p.key for p in lock.check_document({"entries": {"dk": {}}})][:2] == ["schema", "entries.<entry #0>"]


def test_an_unreadable_lock_raises_rather_than_reading_as_empty(tmp_path):
    path = lock.lock_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text("{not json")
    with pytest.raises(index.InvalidDocument, match="is not valid JSON"):
        lock.load(tmp_path)
    path.write_text(json.dumps({"schema": "dk.lock.v1", "entries": {"echo": {"kind": "plugin"}}}))
    with pytest.raises(index.InvalidDocument, match="entries.echo.sha: is required"):
        lock.load(tmp_path)


# ---------- review fixes: [NOLOG] labels, canonical paths, grammar, atomic lock ----------

def test_an_unknown_key_names_its_position_and_a_near_miss_never_itself():
    msgs = _messages({**_index(), "descripton": "x"})
    assert msgs == ["<key #4>: is not a known key; did you mean description?"]


def test_a_secret_shaped_key_never_reaches_a_finding_at_top_level_or_nested():
    """[NOLOG] The key path of a finding, and of every finding beneath it, uses the key's
    position when the key is credential-shaped."""
    top = {**_plugin(), SENTINEL: "x"}
    nested = _plugin(runtime={"path": "runtime", "entry": "dk-hubspot"})
    nested_example = f"auth:\n  {SENTINEL}:\n    token: {SENTINEL}\n"
    outputs = [
        *map(str, plugin.check_document(top)),
        *map(str, plugin.secret_findings(top, "plugin.yaml")),
        *map(str, plugin.secret_findings({"auth": {SENTINEL: {"deep": SENTINEL}}}, "plugin.yaml")),
        *map(str, plugin.scan_config_example(nested_example, "x.example.yaml")),
        *map(str, index.check_document({**_index(), SENTINEL: 1})),
        *map(str, lock.check_document({"schema": "dk.lock.v1", "entries": {"echo": {SENTINEL: 1}}})),
        *map(str, plugin.check_document(nested)),
    ]
    assert outputs and all(SENTINEL not in line for line in outputs)
    keys = [f.key for f in plugin.secret_findings({"auth": {SENTINEL: {"deep": SENTINEL}}}, "p")]
    assert keys == ["auth.<key #0>", "auth.<key #0>.deep"]


def test_an_invalid_entry_name_holding_a_token_is_never_interpolated():
    doc = _index(_entry(name=SENTINEL), _entry(name=SENTINEL))
    msgs = [str(p) for p in index.check_document(doc)]
    assert msgs and all(SENTINEL not in m for m in msgs)
    assert not any("duplicate" in m for m in msgs)  # only a VALID name is compared
    locked = lock.check_document({"schema": "dk.lock.v1", "entries": {SENTINEL: {}}})
    assert locked[0].key == "entries.<entry #0>"
    assert all(SENTINEL not in str(p) for p in locked)


@pytest.mark.parametrize("relpath", [
    "a\x00b", "a\\b", "/abs", "", "a//b", "./a", "a/./b", "a/../b", "..", "a/",
])
def test_content_hash_refuses_a_non_canonical_path(relpath):
    with pytest.raises(ValueError, match="non-canonical path"):
        content_hash([(relpath, b"x")])


def test_the_nul_counterexample_is_refused_not_hashed():
    """A NUL in a path would let a path smuggle a record boundary: `a\0<len>X` could be
    spelled by a different split of names and bytes."""
    forged = "a\x00" + (1).to_bytes(8, "big").decode("latin-1") + "X"
    with pytest.raises(ValueError, match="contains NUL"):
        content_hash([(forged, b"")])


@pytest.mark.parametrize("version, ok", [
    ("1.0.0-a..b", False), ("1.0.0-.", False), ("1.0.0-", False), ("1.0.0-a.", False),
    ("1.0.0-rc.1", True), ("1.0.0-alpha-2.x", True),
])
def test_semver_prerelease_identifiers_are_dot_separated_and_non_empty(version, ok):
    assert bool(index.SEMVER.match(version)) is ok


@pytest.mark.parametrize("name, ok", [
    ("google_workspace", True), ("github.enterprise", True), ("hubspot", True),
    ("Bad Name", False), ("_x", False), ("", False),
])
def test_mcp_server_names_use_the_agent_key_grammar(name, ok):
    doc = _plugin(requires={"dkify": ">=3.2", "mcp_servers": [name]})
    assert (plugin.check_document(doc) == []) is ok


@pytest.mark.parametrize("path, ok", [
    ("config/x.example.yaml", True), ("x.example.yaml", True), ("..example.yaml", True),
    ("config/.example.yaml", False), (".example.yaml", False), ("x.example.yaml/", False),
    ("config/x.yaml", False),
])
def test_config_example_paths(path, ok):
    assert (plugin.check_document(_plugin(config=[path])) == []) is ok


@pytest.mark.parametrize("path", [".", "./", ""])
def test_an_entry_path_is_never_the_root(path):
    assert _messages(_index(_entry(path=path)))


def test_the_lock_is_written_through_a_temp_file_and_replace(tmp_path, monkeypatch):
    import os

    replaced = []
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: (replaced.append((a, b)), real(a, b))[1])
    lock.save(tmp_path, lock.Lock({"echo": _lock_entry("echo")}))
    (src, dst), = replaced
    assert pathlib.Path(dst) == lock.lock_path(tmp_path)
    assert pathlib.Path(src).parent == lock.lock_path(tmp_path).parent
    assert sorted(p.name for p in lock.lock_path(tmp_path).parent.iterdir()) == ["dkify.lock"]


def test_a_failed_lock_write_leaves_the_old_lock_and_no_temp_file(tmp_path, monkeypatch):
    import os

    lock.save(tmp_path, lock.Lock({"echo": _lock_entry("echo")}))
    before = lock.lock_path(tmp_path).read_bytes()

    def boom(*_a):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        lock.save(tmp_path, lock.Lock({"hubspot": _lock_entry()}))
    assert lock.lock_path(tmp_path).read_bytes() == before
    assert sorted(p.name for p in lock.lock_path(tmp_path).parent.iterdir()) == ["dkify.lock"]


def test_an_unreadable_lock_file_is_the_named_error(tmp_path):
    path = lock.lock_path(tmp_path)
    path.mkdir(parents=True)  # a directory where the file should be: read_text raises OSError
    with pytest.raises(index.InvalidDocument, match="cannot be read"):
        lock.load(tmp_path)


# ---------- second review: lowercase tokens that fit the slug grammar [NOLOG] ----------

#: A lowercase, slug-shaped credential: it passes `NAME`, so only the redact test catches it.
SLUG_TOKEN = "xoxb-" + "123456789012" + "-abcdefghijkl"


def test_a_slug_shaped_token_is_not_a_valid_name():
    assert index.NAME.match(SLUG_TOKEN)
    assert index.name_problem(SLUG_TOKEN) is not None


def test_a_slug_shaped_token_never_reaches_an_index_or_lock_message():
    msgs = [str(p) for p in index.check_document(_index(_entry(name=SLUG_TOKEN), _entry(name=SLUG_TOKEN)))]
    assert msgs and all(SLUG_TOKEN not in m for m in msgs)
    assert not any("duplicate" in m for m in msgs)
    row = {**lock.Lock({"echo": _lock_entry("echo")}).to_dict()["entries"]["echo"],
           "ref": f"{SLUG_TOKEN}--v1.0.0"}
    locked = lock.check_document({"schema": "dk.lock.v1", "entries": {SLUG_TOKEN: row}})
    assert locked and all(SLUG_TOKEN not in str(p) for p in locked)
    assert locked[0].key == "entries.<entry #0>"


def test_a_duplicate_path_error_names_no_path():
    with pytest.raises(ValueError) as err:
        content_hash([(SLUG_TOKEN, b"1"), (SLUG_TOKEN, b"2")])
    assert SLUG_TOKEN not in str(err.value) and "duplicate path" in str(err.value)


def test_unknown_key_positions_are_stable_whether_or_not_dkify_is_present():
    with_dkify = {"dkify": ">=1.0", **_plugin(), "files": {}}
    without = {**_plugin(), "files": {}}

    def labels(doc):
        return [p.key for p in plugin.check_document(doc) if p.key.startswith("<key")]

    assert labels(with_dkify) == ["<key #9>"] and labels(without) == ["<key #8>"]
    assert [p.key for p in plugin.check_document(with_dkify)].count("dkify") == 1


@pytest.mark.parametrize("path", ["./.", ".//", "././"])
def test_a_dotted_root_path_is_refused(path):
    assert _messages(_index(_entry(path=path)))
