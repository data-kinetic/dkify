"""`.dk/manifest.json` — the record that lets upgrade tell dkify's work from the user's.

The manifest is committed, so two properties matter as much as correctness: it must degrade
without raising (a tool that dies over its own bookkeeping is worse than one that shrugs and
refuses to overwrite anything), and it must serialise stably (an unstable file makes every
upgrade look like it touched everything).
"""

import json

import pytest

from dkify.scaffold import manifest as mf


def _entry(**kw) -> mf.Entry:
    base = dict(sha256="a" * 64, cls="generated", source="templates/commands/dk-plan.md")
    base.update(kw)
    return mf.Entry(**base)


# ---------- degradation ----------


def test_a_missing_manifest_loads_as_absent_rather_than_raising(tmp_path):
    m = mf.load(tmp_path)
    assert m.state == "absent"
    assert m.entries == {}


def test_a_truncated_manifest_loads_as_corrupt_and_says_so(tmp_path):
    p = mf.manifest_path(tmp_path)
    p.parent.mkdir(parents=True)
    p.write_text('{"schema": 1, "entries": {"a": ')
    m = mf.load(tmp_path)
    assert m.state == "corrupt"
    assert m.entries == {}


def test_a_non_object_manifest_is_corrupt_not_a_crash(tmp_path):
    p = mf.manifest_path(tmp_path)
    p.parent.mkdir(parents=True)
    p.write_text("[1, 2, 3]")
    assert mf.load(tmp_path).state == "corrupt"


def test_a_future_schema_refuses_rather_than_guessing(tmp_path):
    """Interpreting a newer schema would mean rewriting it down and discarding what it held."""
    p = mf.manifest_path(tmp_path)
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"schema": mf.SCHEMA_VERSION + 1, "entries": {"x": {}}}))
    m = mf.load(tmp_path)
    assert m.state == "future"
    assert m.entries == {}


def test_a_future_manifest_is_not_overwritten(tmp_path):
    p = mf.manifest_path(tmp_path)
    p.parent.mkdir(parents=True)
    original = json.dumps({"schema": mf.SCHEMA_VERSION + 5, "entries": {}})
    p.write_text(original)
    mf.load(tmp_path)
    assert p.read_text() == original


# ---------- round trip + stability ----------


def test_tombstones_survive_a_round_trip(tmp_path):
    m = mf.Manifest(
        schema=1, dkify_version="2.0.0",
        tombstones=[".dk/plane-bindings.yaml", ".dk/tags.yaml"],
    )
    mf.save(tmp_path, m, dkify_version="2.0.0")
    loaded = mf.load(tmp_path)
    assert loaded.tombstones == [".dk/plane-bindings.yaml", ".dk/tags.yaml"]
    assert loaded.state == "ok"


def test_an_old_manifest_without_tombstones_loads_with_none(tmp_path):
    # A manifest written before tombstones existed must load cleanly (default []).
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "manifest.json").write_text(
        '{"schema": 1, "dkify_version": "2.0.0", "entries": {}}'
    )
    loaded = mf.load(tmp_path)
    assert loaded.tombstones == []


def test_tombstone_and_untombstone_are_idempotent(tmp_path):
    m = mf.Manifest(schema=1, dkify_version="2.0.0")
    assert mf.tombstone(m, ".dk/plane-bindings.yaml") is True
    assert mf.tombstone(m, ".dk/plane-bindings.yaml") is False  # already there
    assert mf.untombstone(m, ".dk/plane-bindings.yaml") is True
    assert mf.untombstone(m, ".dk/plane-bindings.yaml") is False  # already gone
    assert m.tombstones == []


def test_round_trip_preserves_every_field(tmp_path):
    m = mf.Manifest(dkify_version="9.9.9", state="ok")
    mf.record(m, ".claude/skills/dk-plan/SKILL.md", _entry(
        source_sha256="b" * 64, owner="pack:cf", agent="claude", version="9.9.9",
    ))
    mf.save(tmp_path, m, dkify_version="9.9.9")

    back = mf.load(tmp_path)
    assert back.state == "ok"
    e = back.entries[".claude/skills/dk-plan/SKILL.md"]
    assert e.sha256 == "a" * 64
    assert e.source_sha256 == "b" * 64
    assert e.owner == "pack:cf"
    assert e.agent == "claude"
    assert e.cls == "generated"


def test_the_json_is_byte_stable_across_runs(tmp_path):
    """No timestamp, sorted keys. A committed file whose diff is noise is a file people ignore."""
    m = mf.Manifest(state="ok")
    for rel in ("z.md", "a.md", "m.md"):
        mf.record(m, rel, _entry())
    mf.save(tmp_path, m, dkify_version="1.0.0")
    first = mf.manifest_path(tmp_path).read_text()

    m2 = mf.load(tmp_path)
    mf.save(tmp_path, m2, dkify_version="1.0.0")
    assert mf.manifest_path(tmp_path).read_text() == first


def test_entries_serialise_in_sorted_order(tmp_path):
    m = mf.Manifest(state="ok")
    for rel in ("z.md", "a.md", "m.md"):
        mf.record(m, rel, _entry())
    mf.save(tmp_path, m, dkify_version="1.0.0")
    keys = list(json.loads(mf.manifest_path(tmp_path).read_text())["entries"])
    assert keys == sorted(keys)


def test_save_is_a_no_op_when_nothing_changed(tmp_path):
    m = mf.Manifest(state="ok")
    mf.record(m, "a.md", _entry())
    assert mf.save(tmp_path, m, dkify_version="1.0.0") is True
    assert mf.save(tmp_path, m, dkify_version="1.0.0") is False


def test_volatile_entries_carry_no_hash(tmp_path):
    """A path-dependent file must never be hash-compared — it differs per machine by design."""
    m = mf.Manifest(state="ok")
    mf.record(m, ".goose/slash-commands.yaml", mf.Entry(
        sha256=None, cls="generated", source="integrations.goose", volatile=True,
    ))
    mf.save(tmp_path, m, dkify_version="1.0.0")
    e = mf.load(tmp_path).entries[".goose/slash-commands.yaml"]
    assert e.volatile is True
    assert e.sha256 is None


# ---------- hashing ----------


def test_a_tree_hash_changes_when_one_file_changes(tmp_path):
    root = tmp_path / "t"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "a.py").write_text("one")
    before = mf.tree_hash(root)
    (root / "pkg" / "a.py").write_text("two")
    assert mf.tree_hash(root) != before


def test_a_tree_hash_changes_when_a_file_is_renamed(tmp_path):
    """Content-only hashing would call these identical, and a rename must propagate."""
    root = tmp_path / "t"
    root.mkdir()
    (root / "a.py").write_text("same bytes")
    before = mf.tree_hash(root)
    (root / "a.py").rename(root / "b.py")
    assert mf.tree_hash(root) != before


def test_a_tree_hash_ignores_bytecode_and_caches(tmp_path):
    root = tmp_path / "t"
    (root / "pkg").mkdir(parents=True)
    (root / "pkg" / "a.py").write_text("one")
    before = mf.tree_hash(root)

    (root / "pkg" / "__pycache__").mkdir()
    (root / "pkg" / "__pycache__" / "a.cpython-311.pyc").write_bytes(b"\x00\x01")
    (root / ".pytest_cache").mkdir()
    (root / ".pytest_cache" / "CACHEDIR.TAG").write_text("x")
    (root / "pkg.egg-info").mkdir()
    (root / "pkg.egg-info" / "PKG-INFO").write_text("x")

    assert mf.tree_hash(root) == before


def test_a_tree_hash_of_a_missing_directory_is_none(tmp_path):
    assert mf.tree_hash(tmp_path / "nope") is None


def test_sha256_file_of_a_missing_file_is_none(tmp_path):
    assert mf.sha256_file(tmp_path / "nope") is None


def test_contribution_hash_ignores_key_order(tmp_path):
    """A reformat by an editor must not read as a change to dkify's contribution."""
    assert mf.contribution_hash({"a": 1, "b": 2}) == mf.contribution_hash({"b": 2, "a": 1})


def test_contribution_hash_notices_a_real_change(tmp_path):
    assert mf.contribution_hash({"a": 1}) != mf.contribution_hash({"a": 2})


# ---------- queries ----------


def test_is_unmodified_is_false_without_a_record(tmp_path):
    """The conservative answer. Treating an unknown file as ours is the one fatal mistake."""
    (tmp_path / "f.md").write_text("hello")
    assert mf.is_unmodified(mf.Manifest(), tmp_path, "f.md") is False


def test_is_unmodified_tracks_the_recorded_bytes(tmp_path):
    (tmp_path / "f.md").write_text("hello")
    m = mf.Manifest(state="ok")
    mf.record(m, "f.md", _entry(sha256=mf.sha256_file(tmp_path / "f.md")))
    assert mf.is_unmodified(m, tmp_path, "f.md") is True

    (tmp_path / "f.md").write_text("hello, and a line the user added")
    assert mf.is_unmodified(m, tmp_path, "f.md") is False


def test_is_unmodified_handles_a_deleted_file(tmp_path):
    (tmp_path / "f.md").write_text("hello")
    m = mf.Manifest(state="ok")
    mf.record(m, "f.md", _entry(sha256=mf.sha256_file(tmp_path / "f.md")))
    (tmp_path / "f.md").unlink()
    assert mf.is_unmodified(m, tmp_path, "f.md") is False


def test_forget_owner_drops_only_that_owners_rows():
    m = mf.Manifest(state="ok")
    mf.record(m, "core.md", _entry(owner="core"))
    mf.record(m, "cf-a.md", _entry(owner="pack:cf"))
    mf.record(m, "cf-b.md", _entry(owner="pack:cf"))
    mf.record(m, "gtm.md", _entry(owner="pack:gtm"))

    dropped = mf.forget_owner(m, "pack:cf")
    assert sorted(dropped) == ["cf-a.md", "cf-b.md"]
    assert sorted(m.entries) == ["core.md", "gtm.md"]


@pytest.mark.parametrize("cls", ["generated", "seeded", "merge"])
def test_every_class_survives_a_round_trip(tmp_path, cls):
    m = mf.Manifest(state="ok")
    mf.record(m, "f.md", _entry(cls=cls))
    mf.save(tmp_path, m, dkify_version="1.0.0")
    assert mf.load(tmp_path).entries["f.md"].cls == cls


# ---------- what init and pack add must agree about ----------


def test_init_writes_a_manifest(tmp_path, monkeypatch):
    """A project should be born with one, so there is something to commit from day one.

    `upgrade` can rebuild it (everything is byte-identical to the templates, so it records and
    stays quiet), but relying on that means a fresh clone has no shared record of what dkify
    wrote until someone happens to upgrade.
    """
    import subprocess

    from typer.testing import CliRunner

    from dkify.cli import app

    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(app, ["init", "demo", "--ai", "claude", "--profile", "full", "--no-git"])
    assert result.exit_code == 0, result.output

    m = mf.load(tmp_path)
    assert m.state == "ok"
    assert ".claude/skills/dk-plan/SKILL.md" in m.entries
    assert mf.is_unmodified(m, tmp_path, ".claude/skills/dk-plan/SKILL.md")


def test_init_with_a_pack_keeps_the_packs_manifest_rows(tmp_path, monkeypatch):
    """THE REGRESSION THIS PINS.

    `scaffold_pack` records its own rows, and it runs BEFORE the core recording step. Writing a
    fresh Manifest there silently dropped every pack row, so `dkify pack refresh` had no history
    for any pack file and could never refresh one — it reported "kept: 1 (yours)" and did
    nothing, which looks like correct conservative behaviour rather than a bug.
    """
    import subprocess

    from typer.testing import CliRunner

    from dkify.cli import app

    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(
        app, ["init", "demo", "--ai", "claude", "--profile", "full", "--no-git", "--packs", "cf"]
    )
    assert result.exit_code == 0, result.output

    entries = mf.load(tmp_path).entries
    pack_rows = [rel for rel, e in entries.items() if e.owner == "pack:cf"]
    assert pack_rows, "the pack's rows were dropped by the core recording step"
    assert any(r.endswith("processes/close.md") for r in pack_rows)
    core_rows = [rel for rel, e in entries.items() if e.owner == "core"]
    assert core_rows, "the core rows are missing"


def test_no_manifest_source_is_an_absolute_path(tmp_path, monkeypatch):
    """The manifest is committed, so a `source` naming the generator's install location would
    leak that path and churn the file on every other machine — the same class of defect
    `rehome` exists to repair, introduced by the bookkeeping meant to prevent it."""
    import subprocess

    from typer.testing import CliRunner

    from dkify.cli import app

    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    CliRunner().invoke(app, ["init", "demo", "--ai", "claude,goose", "--no-git", "--packs", "cf"])

    absolute = [
        (rel, e.source) for rel, e in mf.load(tmp_path).entries.items() if e.source.startswith("/")
    ]
    assert not absolute, f"manifest rows carrying an absolute source: {absolute}"


# ---------- the rendered-from `sources` record (spec 016 T006, R10, D037) ----------


def _rendered_from(**kw) -> mf.RenderedFrom:
    base = dict(ref="echo--v1.0.0", sha="0" * 40, content_hash="sha256:" + "1" * 64,
                source="data-kinetic/dkify-plugins", visibility="public")
    base.update(kw)
    return mf.RenderedFrom(**base)


#: What the schema-1 writer on `main` produced for this manifest, byte for byte. Written
#: out literally so a change to `_serialize` cannot move both sides of the comparison.
_SCHEMA_1_BYTES = """{
  "dkify_version": "3.1.0",
  "entries": {
    ".claude/commands/dk-plan.md": {
      "agent": "claude",
      "class": "generated",
      "owner": "core",
      "sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "source": "templates/commands/dk-plan.md"
    }
  },
  "migrations": [
    "m1"
  ],
  "schema": 1,
  "tombstones": [
    ".dk/memory/lessons.md"
  ]
}
"""


def test_a_manifest_without_plugins_is_byte_identical_to_the_schema_1_writer(tmp_path):
    m = mf.Manifest(entries={".claude/commands/dk-plan.md": _entry(agent="claude")},
                    tombstones=[".dk/memory/lessons.md"], migrations=["m1"])
    mf.save(tmp_path, m, dkify_version="3.1.0")
    assert mf.manifest_path(tmp_path).read_text() == _SCHEMA_1_BYTES
    loaded = mf.load(tmp_path)
    assert loaded.state == "ok" and loaded.schema == 1 and loaded.sources == {}
    assert mf.save(tmp_path, loaded, dkify_version="3.1.0") is False


def test_this_repos_committed_manifest_round_trips_unchanged():
    """The dogfood manifest was written by the schema-1 writer; reading and re-serialising
    it must reproduce every byte, or every existing project would churn on upgrade."""
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1]
    committed = mf.manifest_path(root).read_text()
    m = mf.load(root)
    assert m.state == "ok" and not m.sources
    assert mf._serialize(m, "") == committed


def test_sources_write_schema_2_and_round_trip(tmp_path):
    row = _rendered_from(visibility="private", scope="customer:acme",
                         requires_env=["HUBSPOT_SERVICE_KEY"], requires_mcp_servers=["hubspot"])
    m = mf.Manifest(entries={"a": _entry(owner="plugin:echo")}, sources={"plugin:echo": row})
    mf.save(tmp_path, m)
    raw = json.loads(mf.manifest_path(tmp_path).read_text())
    assert raw["schema"] == 2 == mf.SCHEMA_VERSION
    assert raw["sources"]["plugin:echo"] == {
        "ref": "echo--v1.0.0", "sha": "0" * 40, "content_hash": "sha256:" + "1" * 64,
        "source": "data-kinetic/dkify-plugins", "visibility": "private",
        "scope": "customer:acme", "requires_env": ["HUBSPOT_SERVICE_KEY"],
        "requires_mcp_servers": ["hubspot"],
    }
    loaded = mf.load(tmp_path)
    assert loaded.state == "ok" and loaded.schema == 2
    assert loaded.sources == {"plugin:echo": row}
    assert mf.save(tmp_path, loaded) is False


def test_dropping_the_last_source_writes_schema_1_again(tmp_path):
    m = mf.Manifest(sources={"plugin:echo": _rendered_from()})
    mf.save(tmp_path, m)
    m.sources.clear()
    mf.save(tmp_path, m)
    raw = json.loads(mf.manifest_path(tmp_path).read_text())
    assert raw["schema"] == 1 and "sources" not in raw


def test_a_newer_schema_than_2_is_still_refused(tmp_path):
    p = mf.manifest_path(tmp_path)
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"schema": 3, "entries": {}, "sources": {}}))
    assert mf.load(tmp_path).state == "future"


@pytest.mark.parametrize("sources", [
    [],
    {"plugin:echo": "not a row"},
    {"plugin:echo": {"ref": "echo--v1.0.0"}},
    {"plugin:echo": {"ref": "r", "sha": "s", "content_hash": "c", "source": "x",
                     "visibility": "secret"}},
    {"plugin:echo": {"ref": "r", "sha": "s", "content_hash": "c", "source": "x",
                     "visibility": "public", "requires_env": "HUBSPOT_KEY"}},
])
def test_an_unreadable_sources_record_makes_the_manifest_corrupt(tmp_path, sources):
    """Fail closed: a dropped row would read as "no plugin here" to the leak rule."""
    p = mf.manifest_path(tmp_path)
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"schema": 2, "entries": {}, "sources": sources}))
    assert mf.load(tmp_path).state == "corrupt"
