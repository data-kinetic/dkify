"""The command registry: ownership by lookup, never by shape (spec 015 FR-009, FR-031, FR-032).

One test per FR-031 resolution row, the open owner kinds (spec 016's extension point),
and every FR-032 refusal. [NOLOG]
"""
from __future__ import annotations

import pytest
import yaml

from dkify.command_names import command_id, normalize_command
from dkify.command_registry import CORE, Owner, Registry, RegistryConflict, pack_command_ids
from dkify.scaffold.init import _find_templates_dir

APP = Owner("app", "dataset")


@pytest.fixture
def registry(tmp_path) -> Registry:
    r = Registry.core_and_packs(tmp_path)
    r.register(APP, {"dataset-onboard", "dataset-catalog-lint"})
    return r


@pytest.mark.parametrize("value", ["dk-plan", "dk.plan", "plan", "/dk-plan", " dk-plan "])
def test_core_spellings_resolve_to_core(registry, value):
    res = registry.resolve(value)
    assert (res.id, res.owner, res.via) == ("dk-plan", CORE, "core")
    assert command_id(value, registry) == "dk-plan"


def test_registered_app_id_is_returned_verbatim(registry):
    res = registry.resolve("dataset-onboard")
    assert (res.id, res.owner, res.via) == ("dataset-onboard", APP, "exact")
    assert str(res.owner) == "app:dataset"


def test_registered_app_id_never_reaches_normalize_command(registry, monkeypatch):
    def refuse(value):
        raise AssertionError(f"normalize_command saw {value!r}")

    monkeypatch.setattr("dkify.command_registry.normalize_command", refuse)
    assert command_id("dataset-onboard", registry) == "dataset-onboard"


def test_pack_legacy_dotted_id_resolves_through_its_alias(tmp_path):
    r = Registry()
    r.register(CORE, {"dk-plan"})
    ids, aliases = pack_command_ids("cap", {"commands": [{"name": "cap.setup"}]})
    r.register(Owner("pack", "cap"), ids, aliases)
    alias = r.resolve("cap.setup")
    assert (alias.id, str(alias.owner), alias.via) == ("cap-setup", "pack:cap", "alias")
    exact = r.resolve("cap-setup")
    assert (exact.id, exact.via) == ("cap-setup", "exact")
    assert r.aliases_of("cap-setup") == {"cap.setup"}


def test_an_unregistered_dashed_id_is_unknown(tmp_path):
    r = Registry.core_and_packs(tmp_path)
    res = r.resolve("dataset-onboard")
    assert (res.id, res.owner, res.via) == ("dataset-onboard", None, "unknown")
    # Writers refuse it; readers keep it verbatim.
    with pytest.raises(ValueError, match="Unknown command"):
        command_id("dataset-onboard", r)
    assert command_id("dataset-onboard", r, strict=False) == "dataset-onboard"
    # The shape-based rewrite this replaces would have invented a core ID.
    assert normalize_command("dataset-onboard") == "dk-dataset-onboard"


def test_an_unknown_core_spelling_is_unknown_and_kept_verbatim(tmp_path):
    r = Registry.core_and_packs(tmp_path)
    assert r.resolve("dk-no-such").via == "unknown"
    assert command_id("dk.no.such", r, strict=False) == "dk.no.such"


def test_a_new_owner_kind_needs_no_code_change():
    """Spec 016 registers `plugin:<name>` owners; resolution is unchanged."""
    r = Registry()
    r.register(CORE, {"dk-plan"})
    plugin = Owner("plugin", "x")
    r.register(plugin, {"x-y"})
    res = r.resolve("x-y")
    assert (res.id, res.owner, res.via) == ("x-y", plugin, "exact")
    assert str(plugin) == "plugin:x"


def test_register_refuses_a_second_owner_of_a_namespace():
    r = Registry()
    r.register(Owner("app", "data"), {"data-onboard"})
    with pytest.raises(RegistryConflict, match=r"namespace 'data'.*pack:data.*app:data"):
        r.register(Owner("pack", "data"), {"data-sync"})


def test_register_refuses_a_second_owner_of_an_id():
    """`data` + `set-onboard` against `data-set` + `onboard` (FR-008)."""
    r = Registry()
    r.register(Owner("app", "data"), {"data-set-onboard"})
    with pytest.raises(RegistryConflict) as exc:
        r.register(Owner("app", "data-set"), {"data-set-onboard"})
    assert "app:data-set" in str(exc.value) and "app:data" in str(exc.value)
    assert r.resolve("data-set-onboard").owner == Owner("app", "data")


PACK_DATA = (Owner("pack", "data"), {"data-set"})
APP_DATA_SET = (Owner("app", "data-set"), {"data-set-onboard"})
APP_DATA = (Owner("app", "data"), {"data-set-onboard"})


@pytest.mark.parametrize("first,second", [
    (PACK_DATA, APP_DATA_SET), (APP_DATA_SET, PACK_DATA),
    (APP_DATA, APP_DATA_SET), (APP_DATA_SET, APP_DATA),
    ((Owner("app", "data"), {"data-set-x"}), (Owner("app", "data-set"), {"data-set-y"})),
    ((Owner("app", "data-set"), {"data-set-y"}), (Owner("app", "data"), {"data-set-x"})),
], ids=["pack-then-app", "app-then-pack", "data-then-data-set", "data-set-then-data",
        "disjoint-ids-forward", "disjoint-ids-reverse"])
def test_overlapping_namespaces_are_refused_in_either_order(first, second):
    r = Registry()
    r.register(*first)
    with pytest.raises(RegistryConflict) as exc:
        r.register(*second)
    assert str(first[0]) in str(exc.value) and str(second[0]) in str(exc.value)
    assert second[0] not in r.owners()


def test_a_namespace_sharing_only_a_string_prefix_is_not_an_overlap():
    r = Registry()
    r.register(Owner("app", "data"), {"data-onboard"})
    r.register(Owner("app", "dataset"), {"dataset-onboard"})
    assert r.resolve("dataset-onboard").owner == Owner("app", "dataset")


@pytest.mark.parametrize("name", ["dk", "dk-foo", "plan", "specify"])
def test_register_refuses_core_namespaces_and_core_verbs(registry, name):
    with pytest.raises(RegistryConflict, match="core"):
        registry.register(Owner("app", name), {f"{name}-x"})


def test_register_refuses_an_id_equal_to_a_core_bare_alias():
    """No registered ID may equal a core bare alias, so `plan` keeps meaning `dk-plan`."""
    r = Registry()
    r.register(CORE, {"dk-release-notes"})
    with pytest.raises(RegistryConflict, match="release-notes.*core"):
        r.register(Owner("app", "release"), {"release-notes"})


def test_core_refuses_a_verb_another_owner_already_holds():
    r = Registry()
    r.register(Owner("app", "release"), {"release-notes"})
    with pytest.raises(RegistryConflict, match="app:release"):
        r.register(CORE, {"dk-release-notes"})


def test_register_refuses_an_id_outside_the_owner_namespace():
    r = Registry()
    with pytest.raises(RegistryConflict, match="outside"):
        r.register(Owner("app", "dataset"), {"other-onboard"})


def test_a_refused_registration_records_nothing():
    r = Registry()
    r.register(Owner("app", "data"), {"data-a"})
    with pytest.raises(RegistryConflict):
        r.register(Owner("app", "other"), {"other-ok", "data-a"})
    assert r.resolve("other-ok").via == "unknown"
    assert Owner("app", "other") not in r.owners()


def test_core_and_packs_registers_the_catalog_and_installed_packs(tmp_path):
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk/config.yaml").write_text(yaml.safe_dump({"name": "demo", "packs": ["cap"]}))
    r = Registry.core_and_packs(tmp_path)
    catalog = {p.stem for p in (_find_templates_dir() / "commands").glob("dk-*.md")}
    assert r.ids(CORE) == frozenset(catalog)
    shipped = yaml.safe_load((_find_templates_dir() / "packs/cap/pack.yaml").read_text())
    names = [c["name"] if isinstance(c, dict) else c for c in shipped["commands"]]
    cap = Owner("pack", "cap")
    assert r.ids(cap) == {n.replace(".", "-") for n in names}
    for name in names:
        res = r.resolve(name)
        assert res.owner == cap and "." not in res.id


def _install(root, slug, commands):
    """An installed pack the wheel does not ship: `.dk/packs/<slug>/pack.yaml`."""
    config = root / ".dk/config.yaml"
    cfg = yaml.safe_load(config.read_text()) if config.exists() else {"name": "demo"}
    cfg["packs"] = [*(cfg.get("packs") or []), slug]
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(yaml.safe_dump(cfg))
    pack = root / ".dk/packs" / slug / "pack.yaml"
    pack.parent.mkdir(parents=True)
    pack.write_text(yaml.safe_dump({"slug": slug, "commands": [{"name": c} for c in commands]}))


def test_a_core_verb_pack_is_a_refusal_not_a_raise(tmp_path):
    """The graph probe: ledger readers build a registry and must never raise."""
    _install(tmp_path, "graph", ["graph.run"])
    for build in (Registry.core_and_packs, Registry.build):
        r = build(tmp_path)
        assert [(x.owner, "core verb" in x.message) for x in r.refusals] == [("pack:graph", True)]
        assert Owner("pack", "graph") not in r.owners()
        assert r.resolve("graph-run").owner is None
        assert command_id("graph.run", r, strict=False) == "graph.run"
        assert r.resolve("dk-graph").owner == CORE


def test_overlapping_installed_packs_are_a_refusal_not_a_raise(tmp_path):
    _install(tmp_path, "zeta", ["zeta.run"])
    _install(tmp_path, "zeta-x", ["zeta-x.run"])
    r = Registry.build(tmp_path)
    assert Owner("pack", "zeta") in r.owners()
    assert Owner("pack", "zeta-x") not in r.owners()
    assert {x.owner for x in r.refusals} == {"pack:zeta-x"}
    assert all("pack:zeta" in x.message for x in r.refusals)
    assert r.resolve("zeta-x-run").owner is None


def test_pack_command_ids_accepts_both_spellings():
    ids, aliases = pack_command_ids("cap", {"commands": ["cap.setup", {"name": "cap-run"}, "other.x"]})
    assert ids == {"cap-setup", "cap-run"}
    assert aliases == {"cap.setup": "cap-setup", "cap.run": "cap-run"}



# ---------- the named refusal that keeps app runs local (FR-029, A002) ----------

def test_app_runs_are_local_only_under_one_named_refusal(registry):
    from dkify.command_registry import (APP_COMMAND_LOCAL_ONLY, APP_COMMAND_LOCAL_ONLY_MESSAGE,
                                        local_only)

    assert APP_COMMAND_LOCAL_ONLY == "app-command-local-only"
    assert APP_COMMAND_LOCAL_ONLY_MESSAGE == (
        "app commands run locally; the DK-OS handoff is deferred until after spec 016")
    refusal = local_only("dataset-onboard", registry)
    assert (refusal.name, refusal.message) == (APP_COMMAND_LOCAL_ONLY, APP_COMMAND_LOCAL_ONLY_MESSAGE)
    assert str(refusal) == f"{APP_COMMAND_LOCAL_ONLY}: {APP_COMMAND_LOCAL_ONLY_MESSAGE}"
    for value in ("dk-plan", "dk.plan", "plan", "nope-x", ""):
        assert local_only(value, registry) is None, value


def test_a_new_local_only_owner_kind_slots_in_without_new_call_sites(registry, monkeypatch):
    """Spec 016 adds `plugin` beside `app`: one table entry, no change at the refusal sites."""
    from dkify import command_registry
    from dkify.command_registry import LocalOnly, local_only

    registry.register(Owner("plugin", "slack"), {"slack-post"})
    assert local_only("slack-post", registry) is None
    monkeypatch.setitem(command_registry.LOCAL_ONLY, "plugin",
                        LocalOnly("plugin-command-local-only", "plugin commands run locally"))
    assert local_only("slack-post", registry).name == "plugin-command-local-only"


def test_the_wire_fails_closed(registry):
    """Review of #493: only core, pack and unowned `dk` spellings may be sent."""
    from dkify.command_registry import (APP_COMMAND_LOCAL_ONLY, UNOWNED_COMMAND_LOCAL_ONLY, Registry,
                                        wire_refusal)

    def name(command, reg=registry, owner=None):
        refusal = wire_refusal(command, reg, owner)
        return refusal.name if refusal else None

    for sent in ("dk-plan", "dk.plan", "plan", "dk.review", "dk-refinement-adopt"):
        assert name(sent) is None, sent
    assert name("dataset-onboard") == APP_COMMAND_LOCAL_ONLY
    for unowned in ("nope-x", "review", "", None, 3):
        assert name(unowned) == UNOWNED_COMMAND_LOCAL_ONLY, unowned
    # The stamp wins over whatever the registry says now.
    assert name("dk-plan", owner="app:dataset") == APP_COMMAND_LOCAL_ONLY
    assert name("dataset-onboard", Registry(), owner="app:dataset") == APP_COMMAND_LOCAL_ONLY
    # An empty registry (a failed build) sends nothing outside the dk namespace.
    assert name("dataset-onboard", Registry()) == UNOWNED_COMMAND_LOCAL_ONLY
    assert name("dk-plan", Registry()) is None
