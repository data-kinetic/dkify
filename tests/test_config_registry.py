"""The registry itself, the machine tier, and the one-directional version gate.

Three things are pinned here that no other test can pin:

  * the **untyped debt** is an explicit list, so it shrinks deliberately
    (Phase 2) and cannot quietly grow;
  * the **machine tier** stays two additions to Phase 1 — a `scope` field and a
    migration rule — rather than growing into a second registry, which the 009
    sequencing plan names as the risk of this addition;
  * the **version gate** degrades in one direction, which is the defect
    `namespace.py` carried: its comment said a *higher* version refuses, its
    code said `version != VERSION`, and a v1 file therefore failed closed
    against a v2 dkify with no migration path in existence.
"""

import pytest
import yaml

from dkify.config import REGISTRY, SECRET_RELS, entries, entry_for, is_registered
from dkify.config.registry import ConfigFile
from dkify.config.versioning import Migration, VersionError, declared_version, gate


# ---------- the declaration ----------

def test_every_entry_names_an_owner_module():
    """FR-001, and the side FR-011's orphan check will compare against."""
    assert all(e.owner for e in REGISTRY)


def test_no_two_entries_claim_the_same_path():
    rels = [e.rel for e in REGISTRY]
    assert len(rels) == len(set(rels))


def test_the_files_the_research_counted_are_all_declared():
    """R1 counted sixteen `.dk` config files read from code. All are here.

    A registry that covers most of them is the state this feature exists to end:
    the one left out is where the next silent break happens.
    """
    for rel in (
        ".dk/config.yaml", ".dk/gates.yaml", ".dk/models.yaml", ".dk/tags.yaml",
        ".dk/routing.yaml", ".dk/prices.yaml", ".dk/secrets.yaml",
        ".dk/distributor.yaml", ".dk/plane-bindings.yaml",
        ".dk/pipelines/auto.yaml", ".dk/integrations/plane/map.yaml",
        ".dk/debug-e2e-config.json", ".dk/debug-sweep-config.json",
        ".dk/manifest.json",
    ):
        assert is_registered(rel), rel


def test_an_unregistered_path_raises_rather_than_returning_none():
    from dkify.config import UnknownConfigFile

    with pytest.raises(UnknownConfigFile):
        entry_for(".dk/invented.yaml")


# ---------- the debt, made visible ----------

#: Registered but not yet typed. Phase 2 (T020-T027) types each as it migrates
#: the loader that owns it, because "what did a missing key mean before?" is a
#: per-loader question and belongs with the loader. Shrink this list; never
#: extend it without a task that removes the entry again.
UNTYPED = {
    ".dk/routing.yaml",
    ".dk/distributor.yaml",
    ".dk/plane-bindings.yaml",
    ".dk/integrations/plane/map.yaml",
    ".dk/debug-e2e-config.json",
    ".dk/debug-sweep-config.json",
    ".dk/manifest.json",
    ".dk/runs",
    ".dk/telemetry/sent.jsonl",
    ".dk/sessions.jsonl",
    ".dk/credentials.json",
}


def test_the_untyped_entries_are_exactly_the_declared_debt():
    assert {e.rel for e in entries(typed=False)} == UNTYPED


def test_the_files_this_feature_exists_for_are_typed():
    """`auto.yaml` is the 2026-09-19 break; `config.yaml` is `read_config`'s."""
    assert {e.rel for e in entries(typed=True)} >= {
        ".dk/config.yaml", ".dk/pipelines/auto.yaml", ".dk/namespace.yaml",
    }


# ---------- the machine tier, and its guard ----------

def test_the_three_machine_global_files_are_declared_as_a_scope():
    """The 009 sequencing plan's central addition.

    Three of the four live instances of this disease are machine-global, and
    those are strictly worse than the project files: a bad value is not
    contained to one repo, it is wrong for every project on the box at once.
    """
    assert {e.rel for e in entries(scope="machine")} == {
        ".dk/namespace.yaml", ".dk/sessions.jsonl", ".dk/credentials.json",
    }


def test_the_machine_tier_has_not_grown_its_own_registry():
    """The guard the sequencing plan wrote down, enforced rather than trusted.

    "If it starts growing a second registry file or its own CLI, it has become a
    separate feature and should be split rather than absorbed." One registry,
    one `ConfigFile` type, one scope field — that is the whole addition.
    """
    assert all(isinstance(e, ConfigFile) for e in REGISTRY)
    assert {e.scope for e in REGISTRY} == {"project", "machine"}


def test_each_machine_file_keeps_the_env_override_it_already_had():
    """`DK_NAMESPACE`, `DK_SESSIONS_LEDGER` and `DK_CREDENTIALS` predate this.

    Registering a file must not quietly take away the knob its module shipped —
    tests and machines that keep these somewhere specific depend on them.
    """
    assert entry_for(".dk/namespace.yaml").path_env == "DK_NAMESPACE"
    assert entry_for(".dk/sessions.jsonl").path_env == "DK_SESSIONS_LEDGER"
    assert entry_for(".dk/credentials.json").path_env == "DK_CREDENTIALS"


def test_secrets_are_marked_so_nothing_renders_them():
    """[NOLOG]. `config get`/`explain` must never print these, whatever the schema allows."""
    assert ".dk/credentials.json" in SECRET_RELS
    assert ".dk/secrets.yaml" in SECRET_RELS


# ---------- D-A is named, and deliberately not answered ----------

def test_the_append_only_record_types_are_marked_for_d_a():
    """Phase 1 declares the shape; Phase 5 decides the authority.

    D-A is "SQLite or JSONL for machine-global append-only records". It is not
    this phase's to decide, and the failure this marking prevents is deciding it
    by accident — which is what happens if Phase 5 arrives and nobody wrote down
    which record types were waiting on the answer.
    """
    marked = {e.rel: e.record for e in REGISTRY if e.record}
    assert marked == {
        ".dk/runs": "dk.run.v1",
        ".dk/telemetry/sent.jsonl": "dk.telemetry.sent.v1",
        ".dk/sessions.jsonl": "dk.session.v1",
    }


def test_the_authority_field_exists_because_a_decision_was_recorded():
    """This replaces the Phase 1 guard, which fired exactly as intended.

    That test asserted `ConfigFile` had NO `authority` field, so that adding one
    would fail the suite and force whoever added it to record D-A first. It failed
    when D026 was written, which is the whole reason it existed; retiring it is the
    deliberate act it was demanding, not a workaround for it.

    What replaces it is the pairing below: every record type must name an authority,
    so the question cannot go unanswered again for a NEW record type either.
    """
    assert hasattr(ConfigFile, "authority")
    assert any(e.authority for e in REGISTRY), "D026 is recorded; something must use it"


# ---------- the version gate ----------

def test_the_same_version_passes_through_untouched():
    raw = {"version": 1, "orgs": {}}
    assert gate(raw, current=1) is raw


def test_a_higher_version_refuses():
    """Correct, and terminal on purpose: a newer writer may have used a field
    this reader would silently drop, and the next write persists the loss."""
    with pytest.raises(VersionError) as caught:
        gate({"version": 2}, current=1, what="~/.dk/namespace.yaml")
    assert "understands 1" in str(caught.value)
    assert "~/.dk/namespace.yaml" in str(caught.value)


def test_a_lower_version_is_migrated_forward():
    """The half `namespace.py` got wrong. There is nothing to guess here."""
    def rename_projects_to_orgs(document: dict) -> dict:
        # Pure: builds a new document rather than mutating the one it was handed,
        # which is the contract `Migration.apply` declares.
        out = {k: v for k, v in document.items() if k != "projects"}
        out["orgs"] = document.get("projects", {})
        return out

    raw = {"version": 1, "projects": {"dk": {}}}
    bump = Migration(1, 2, rename_projects_to_orgs, "orgs was projects")
    out = gate(raw, current=2, migrations=(bump,))

    assert out == {"version": 2, "orgs": {"dk": {}}}
    # And the caller's document is untouched, so a failed load cannot leave a
    # half-migrated dict behind for the next reader.
    assert raw == {"version": 1, "projects": {"dk": {}}}


def test_migrations_chain_one_step_at_a_time():
    steps = (
        Migration(1, 2, lambda d: {**d, "seen": [*d.get("seen", []), 2]}),
        Migration(2, 3, lambda d: {**d, "seen": [*d.get("seen", []), 3]}),
    )
    assert gate({"version": 1}, current=3, migrations=steps)["seen"] == [2, 3]


def test_a_gap_in_the_chain_reports_itself_as_a_dkify_defect():
    """Silently skipping a step is worse than refusing: the document would be
    handed to a reader that believes it has been migrated."""
    only = (Migration(2, 3, lambda d: d),)
    with pytest.raises(VersionError) as caught:
        gate({"version": 1}, current=3, migrations=only)
    assert "no migration is declared from 1 to 2" in str(caught.value)
    assert "dkify defect" in str(caught.value)


def test_a_migration_must_be_a_single_step():
    with pytest.raises(ValueError):
        Migration(1, 3, lambda d: d)


def test_a_migrated_document_carries_the_new_version():
    """Otherwise a caller can write back a document still claiming its old one."""
    bump = Migration(1, 2, lambda d: d)
    assert gate({"version": 1}, current=2, migrations=(bump,))["version"] == 2


def test_an_absent_version_key_means_contemporary_not_ancient():
    """Defaulting to 0 would send every hand-written file through a migration
    chain it never needed."""
    assert declared_version({}, "version", 3) == 3


@pytest.mark.parametrize("value", ["1", 0, -2, True, None])
def test_a_non_positive_or_non_integer_version_is_refused(value):
    with pytest.raises(VersionError):
        declared_version({"version": value}, "version", 1)


# ---------- namespace.py, the first instance ----------

def test_an_older_namespace_registry_no_longer_fails_closed(tmp_path, monkeypatch):
    """The concrete regression. Before this, `version != VERSION` refused it.

    There is no v0 today, so the case is constructed by raising what this reader
    understands — which is exactly the situation a future `VERSION = 2` puts
    every existing file in.
    """
    from dkify import namespace

    path = tmp_path / "namespace.yaml"
    path.write_text(yaml.dump({
        "version": 1,
        "orgs": {"dk": {"projects": {"carbon": {"repos": [str(tmp_path / "carbon")]}}}},
    }))

    bump = namespace.Migration(1, 2, lambda d: d, "no shape change")
    monkeypatch.setattr(namespace, "VERSION", 2)
    monkeypatch.setattr(namespace, "MIGRATIONS", (bump,))

    registry = namespace.Registry.load(path)
    assert registry.exists
    assert registry.resolve(tmp_path / "carbon").project == "carbon"


def test_a_newer_namespace_registry_still_refuses(tmp_path):
    """The half that was always right stays right."""
    from dkify.namespace import Registry, RegistryError

    path = tmp_path / "namespace.yaml"
    path.write_text(yaml.dump({"version": 99, "orgs": {}}))

    with pytest.raises(RegistryError) as caught:
        Registry.load(path)
    assert "understands 1" in str(caught.value)


# ---------- D026: every record type names its authority ----------

def test_a_record_type_declares_where_its_record_actually_lives():
    """D-A was carried undecided from Phase 1 to Phase 5 on purpose. It is decided
    now (D026), and this is what stops the next record type being added without an
    answer — which is how the question went unwritten in the first place."""
    for entry in REGISTRY:
        if entry.record:
            assert entry.authority, f"{entry.rel} declares {entry.record} with no authority"
            assert entry.authority in ("sqlite", "jsonl"), entry.authority


def test_authority_is_only_claimed_by_something_that_has_records():
    """The inverse: an authority on an entry with no record type is a copy-paste."""
    for entry in REGISTRY:
        if entry.authority:
            assert entry.record, f"{entry.rel} claims an authority but declares no record"


def test_the_run_ledger_is_sqlite_and_the_hook_written_ledgers_are_not():
    """The substance of D026, not just its shape.

    Per record type, not globally — the framing that asked for one store is what the
    decision rejects. A future change that unifies these should have to edit a test
    that says why they differ.
    """
    by_rel = {e.rel: e for e in REGISTRY}
    assert by_rel[".dk/runs"].authority == "sqlite"
    assert by_rel[".dk/sessions.jsonl"].authority == "jsonl"
    assert by_rel[".dk/telemetry/sent.jsonl"].authority == "jsonl"


# ---------- marketplace sources (spec 016 T007, FR-008, D-016-02) ----------

def _config(tmp_path, body: str):
    from dkify.config.resolve import load

    (tmp_path / ".dk").mkdir(exist_ok=True)
    (tmp_path / ".dk" / "config.yaml").write_text("name: demo\n" + body)
    return load(".dk/config.yaml", tmp_path, env={}, _cache=False)


@pytest.mark.parametrize("body", ["", "marketplace: {}\n", "marketplace:\n  sources:\n"])
def test_an_absent_marketplace_source_list_is_none_meaning_the_private_default(tmp_path, body):
    """None, not []: the reader maps None to the private default, and [] means no sources."""
    assert _config(tmp_path, body).get("marketplace.sources") is None


def test_an_explicit_empty_source_list_is_kept_as_empty(tmp_path):
    assert _config(tmp_path, "marketplace: {sources: []}\n").get("marketplace.sources") == []


def test_marketplace_sources_are_kept_verbatim_and_in_order(tmp_path):
    doc = _config(tmp_path, "marketplace:\n  sources: [data-kinetic/dkify-plugins, ./local-mkt]\n")
    assert doc.get("marketplace.sources") == ["data-kinetic/dkify-plugins", "./local-mkt"]


@pytest.mark.parametrize("body, needle", [
    ("marketplace: {source: [a/b]}\n", "did you mean 'sources'"),
    ("marketplace: {sources: a/b}\n", "expected a list"),
])
def test_a_misshapen_marketplace_block_is_a_named_config_error(tmp_path, body, needle):
    from dkify.config.types import FieldError

    with pytest.raises(FieldError, match=needle):
        _config(tmp_path, body)


# ---------- claude.context_mode (spec 017 T023, FR-022) ----------

def test_context_mode_is_a_declared_boolean_beside_context_file(tmp_path):
    doc = _config(tmp_path, "claude: {context_file: AGENTS.md}\n")
    assert doc.get("claude.context_mode") is False
    assert _config(tmp_path, "claude: {context_mode: true}\n").get("claude.context_mode") is True


def test_context_mode_documents_its_scope():
    from dkify.config.registry import CONFIG_SCHEMA
    field = CONFIG_SCHEMA.fields["claude"].type.fields["context_mode"]
    assert "local headless runs only; forced off for dispatched executions" in field.doc


def test_a_non_boolean_context_mode_is_a_named_config_error(tmp_path):
    from dkify.config.types import FieldError

    with pytest.raises(FieldError, match="context_mode"):
        _config(tmp_path, "claude: {context_mode: maybe}\n")
