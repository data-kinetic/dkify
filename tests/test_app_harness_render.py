"""App render planning: discover, register, build_app_plan, collisions, overrides.

FR-008, FR-010-013, FR-015, FR-016. Nothing here is wired into init or upgrade yet
(spec 015 stage 1); these are the pure building blocks those steps will call. [NOHRN]
"""
from __future__ import annotations

import hashlib
import json

import pytest
import yaml

from dkify.app_harness import (
    build_app_plan,
    collisions,
    discover,
    override_warnings,
    register,
    vanished_owners,
)
from dkify.app_harness.validate import core_verbs
from dkify.command_registry import CORE, Owner, Registry
from dkify.scaffold import manifest as mf
from tests.app_harness_fixtures import make_harness

AGENTS = ("claude", "codex", "goose")
PILOT = {v: f"Do the {v} step.\n" for v in ("onboard", "status", "doctor", "retire")}


def plan_for(root, agents=AGENTS):
    harnesses, errors = discover(root)
    assert errors == []
    return harnesses, build_app_plan(root, harnesses, agents)


# ---------- discover / vanished_owners / register ----------


def test_discover_finds_only_direct_children_with_harness_yaml(tmp_path):
    assert discover(tmp_path) == ([], [])
    make_harness(tmp_path, "dataset")
    make_harness(tmp_path, "beta")
    (tmp_path / "harness/notes").mkdir()
    make_harness(tmp_path / "harness/dataset", "nested")  # harness/dataset/harness/nested
    (tmp_path / "harness/README.md").write_text("x")
    harnesses, errors = discover(tmp_path)
    assert errors == [] and [h.name for h in harnesses] == ["beta", "dataset"]


def test_discover_collects_every_invalid_harness_error(tmp_path):
    make_harness(tmp_path, "dataset")
    make_harness(tmp_path, "plan")
    make_harness(tmp_path, "broken", skills={"x": {"description": None}}, extra={"lanes": 1})
    harnesses, errors = discover(tmp_path)
    assert [h.name for h in harnesses] == ["dataset"]
    assert sorted((e.harness, e.where) for e in errors) == [
        ("broken", "lanes"), ("broken", "skills[0].source"), ("plan", "name")]


def test_vanished_owners_are_app_owners_whose_harness_yaml_is_gone(tmp_path):
    make_harness(tmp_path, "dataset")
    entry = lambda owner: mf.Entry(sha256="0" * 64, cls="generated", source="x", owner=owner)  # noqa: E731
    m = mf.Manifest(entries={"a": entry("app:dataset"), "b": entry("app:gone"),
                             "c": entry("pack:cap"), "d": entry("core")})
    assert vanished_owners(m, tmp_path) == {"app:gone"}


def test_register_and_build_register_valid_harnesses_only(tmp_path):
    make_harness(tmp_path, "dataset", skills=PILOT)
    make_harness(tmp_path, "broken", extra={"lanes": 1})
    registry = Registry.build(tmp_path)
    app = Owner("app", "dataset")
    assert registry.ids(app) == {f"dataset-{v}" for v in PILOT}
    assert registry.resolve("dataset-onboard").owner == app
    assert registry.resolve("broken-onboard").owner is None
    assert registry.resolve("dk-plan").owner == CORE


def test_register_refuses_an_id_coincidence_and_reports_it(tmp_path):
    make_harness(tmp_path, "data", skills={"set-onboard": "x"})
    make_harness(tmp_path, "data-set", skills={"onboard": "y"})
    harnesses, _ = discover(tmp_path)
    registry = Registry.core_and_packs(tmp_path)
    refused = register(registry, harnesses)
    assert [(e.harness, "app:data" in e.message) for e in refused] == [("data-set", True)]
    assert registry.resolve("data-set-onboard").owner == Owner("app", "data")


# ---------- build_app_plan ----------


def test_the_pilot_plans_twelve_renders_with_provenance(tmp_path):
    make_harness(tmp_path, "dataset", skills=PILOT)
    _, plan = plan_for(tmp_path)
    assert len(plan) == 12
    assert {a.owner for a in plan} == {"app:dataset"} and {a.kind for a in plan} == {"generated"}
    rels = [a.rel for a in plan]
    assert rels == [f".claude/skills/dataset-{v}/SKILL.md" if a == "claude" else
                    f".codex/skills/dataset-{v}/SKILL.md" if a == "codex" else
                    f".goose/recipes/dataset-{v}.yaml"
                    for v in sorted(PILOT) for a in AGENTS]
    for art in plan:
        verb = art.rel.split("dataset-")[1].split("/")[0].split(".")[0]
        src = tmp_path / f"harness/dataset/skills/{verb}/SKILL.md"
        assert art.source == f"harness/dataset/skills/{verb}/SKILL.md"
        assert art.source_sha256 == hashlib.sha256(src.read_bytes()).hexdigest()
    assert not any("." in a.rel.split("/")[2].removesuffix(".yaml") for a in plan)


def test_the_plan_is_sorted_and_deterministic(tmp_path):
    make_harness(tmp_path / "a", "zeta", skills={"b": "1", "a": "2"})
    make_harness(tmp_path / "a", "alpha", skills={"z": "3"})
    make_harness(tmp_path / "b", "zeta", skills={"a": "2", "b": "1"})
    make_harness(tmp_path / "b", "alpha", skills={"z": "3"})
    _, first = plan_for(tmp_path / "a")
    _, second = plan_for(tmp_path / "b")
    assert [a.rel for a in first] == [a.rel for a in second]
    assert [a.rel for a in first][:3] == [".claude/skills/alpha-z/SKILL.md",
                                          ".codex/skills/alpha-z/SKILL.md",
                                          ".goose/recipes/alpha-z.yaml"]
    assert [a.render() for a in first] == [a.render() for a in second]
    assert [a.render() for a in first] == [a.render() for a in plan_for(tmp_path / "a")[1]]


def test_frontmatter_keys_are_dropped_and_siblings_never_read(tmp_path):
    make_harness(tmp_path, "dataset", skills={"onboard": {
        "body": "Onboard the dataset.\n",
        "description": "Onboard a dataset.",
        "frontmatter": {"allowed-tools": ["Bash"], "model": "opus", "name": "other"},
        "siblings": {"helper.py": "SIBLING-SECRET = 1\n", "example.md": "SIBLING-EXAMPLE\n"}}})
    _, plan = plan_for(tmp_path)
    for art in plan:
        text = art.render().decode()
        assert "SIBLING" not in text and "allowed-tools" not in text and "opus" not in text
        assert "Onboard the dataset." in text
    claude = next(a for a in plan if a.agent == "claude").render().decode()
    front = yaml.safe_load(claude.split("---")[1])
    assert front == {"name": "dataset-onboard", "description": "Onboard a dataset."}
    codex = next(a for a in plan if a.agent == "codex").render().decode()
    assert yaml.safe_load(codex.split("---")[1]) == front


def test_a_single_agent_project_plans_only_its_own_renders(tmp_path):
    make_harness(tmp_path, "dataset", skills=PILOT)
    harnesses, _ = discover(tmp_path)
    plan = build_app_plan(tmp_path, harnesses, ["codex"])
    assert len(plan) == 4 and {a.agent for a in plan} == {"codex"}


def test_a_harness_without_cli_plans_normally_and_runs_nothing(tmp_path, monkeypatch):
    import subprocess

    def refuse(*args, **kwargs):
        raise AssertionError("planning must never start a process")

    monkeypatch.setattr(subprocess, "run", refuse)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    make_harness(tmp_path, "dataset")
    make_harness(tmp_path, "tools", cli=["definitely-not-a-binary"])
    harnesses, plan = plan_for(tmp_path)
    assert [h.cli is None for h in harnesses] == [True, False]
    assert len(plan) == 6 and all(a.render() for a in plan)


def test_a_goose_render_carries_the_body_byte_exact(tmp_path):
    body = ("Load {{ table }} from $ARGUMENTS.\n{% raw %}{{ kept }}{% endraw %}\n"
            "{% if x %}literal{% endif %}\n")
    make_harness(tmp_path, "dataset", skills={"onboard": {"body": body}})
    _, plan = plan_for(tmp_path, agents=("goose",))
    rendered = plan[0].render().decode()
    for live in ("{{ table }}", "{% raw", "{{ kept }}", "{% if x"):
        assert live not in rendered
    recipe = yaml.safe_load(rendered)
    from dkify.agents.goose import GooseIntegration

    g = GooseIntegration()
    ref = yaml.safe_load(g.render_command("c", "d", "A$ARGUMENTSB"))["instructions"]
    report = yaml.safe_load(g.render_command("c", "d", "A"))["instructions"][1:]
    parameter = ref[1:ref.index("B" + report)]
    assert recipe["instructions"] == body.rstrip().replace("$ARGUMENTS", parameter) + report
    assert recipe["title"] == "dataset-onboard"


@pytest.mark.parametrize("body", [
    "---\nStep: one\n---\nDo it.\n",       # a mapping: once silently deleted
    "---\nHello, a rule\n---\nDo it.\n",   # a scalar: once raised CatalogError
])
def test_the_frontmatter_is_stripped_exactly_once(tmp_path, body):
    """A body that itself opens with a `---` block reaches every agent intact."""
    from dkify.agents.goose import GooseIntegration

    make_harness(tmp_path, "dataset", skills={"onboard": {"body": body}})
    _, plan = plan_for(tmp_path)
    renders = {a.agent: a.render().decode() for a in plan}
    for agent in ("claude", "codex"):
        head, _, rest = renders[agent].partition("---\n\n")
        assert yaml.safe_load(head.removeprefix("---\n")) == {
            "name": "dataset-onboard", "description": "The onboard command."}
        assert rest == body.strip() + "\n"
    g = GooseIntegration()
    report = yaml.safe_load(g.render_command("c", "d", "A"))["instructions"][1:]
    assert yaml.safe_load(renders["goose"])["instructions"] == body.rstrip() + report


# ---------- collisions ----------


def _entry(owner):
    return mf.Entry(sha256="0" * 64, cls="generated", source="x", owner=owner, agent="claude")


RENDER = ".claude/skills/dataset-onboard/SKILL.md"


@pytest.mark.parametrize("owner", ["core", "pack:cap", "app:other"])
def test_a_render_path_recorded_by_another_owner_collides(tmp_path, owner):
    make_harness(tmp_path, "dataset")
    _, plan = plan_for(tmp_path)
    m = mf.Manifest(entries={RENDER: _entry(owner)})
    found = collisions(plan, m, Registry.core_and_packs(tmp_path), {})
    assert [(e.harness, e.where) for e in found] == [("dataset", "collision")]
    assert "app:dataset" in found[0].message and owner in found[0].message


def test_a_render_path_planned_by_core_or_a_pack_collides(tmp_path):
    make_harness(tmp_path, "dataset")
    _, plan = plan_for(tmp_path)
    found = collisions(plan, mf.Manifest(), Registry.core_and_packs(tmp_path),
                       {RENDER: "core", ".goose/recipes/dataset-onboard.yaml": "pack:cap"})
    assert len(found) == 2
    assert all("app:dataset" in e.message for e in found)
    assert {"core" in e.message or "pack:cap" in e.message for e in found} == {True}


def test_its_own_rows_and_an_unowned_file_are_not_collisions(tmp_path):
    make_harness(tmp_path, "dataset")
    _, plan = plan_for(tmp_path)
    (tmp_path / RENDER).parent.mkdir(parents=True)
    (tmp_path / RENDER).write_text("hand-made, no owner\n")
    m = mf.Manifest(entries={".codex/skills/dataset-onboard/SKILL.md": _entry("app:dataset")})
    assert collisions(plan, m, Registry.core_and_packs(tmp_path), {}) == []


def test_an_id_coincidence_between_harnesses_names_both(tmp_path):
    make_harness(tmp_path, "data", skills={"set-onboard": "x"})
    make_harness(tmp_path, "data-set", skills={"onboard": "y"})
    harnesses, plan = plan_for(tmp_path)
    found = collisions(plan, mf.Manifest(), Registry.core_and_packs(tmp_path), {},
                       harnesses=harnesses)
    messages = " | ".join(e.message for e in found)
    assert "'data-set-onboard' of app:data-set is already the ID of app:data" in messages
    assert "of app:data-set is already owned by app:data (planned)" in messages
    assert {e.harness for e in found} == {"data-set"}


def test_a_harness_named_after_an_installed_pack_collides(tmp_path):
    make_harness(tmp_path, "cap")
    harnesses, plan = plan_for(tmp_path)
    registry = Registry.core_and_packs(tmp_path)
    registry.register(Owner("pack", "cap"), {"cap-setup"}, {"cap.setup": "cap-setup"})
    found = collisions(plan, mf.Manifest(), registry, {}, harnesses=harnesses)
    assert [e.message for e in found] == ["name 'cap' of app:cap is the namespace of pack:cap"]


def test_a_harness_named_after_a_core_verb_collides(tmp_path):
    """Validation refuses it first; collisions names core as the other owner too."""
    from dkify.app_harness import validate_harness

    hdir = make_harness(tmp_path, "plan")
    harness, _ = validate_harness(hdir, core_verbs=core_verbs() - {"plan"})
    found = collisions([], mf.Manifest(), Registry.core_and_packs(tmp_path), {}, harnesses=[harness])
    assert [e.message for e in found] == [
        "name 'plan' of app:plan is a core verb, owned by core as the bare alias of dk-plan"]


def test_an_id_equal_to_a_core_bare_alias_collides(tmp_path):
    make_harness(tmp_path, "release", skills={"notes": "x"})
    harnesses, plan = plan_for(tmp_path)
    registry = Registry()
    registry.register(CORE, {"dk-plan", "dk-release-notes"})
    found = collisions(plan, mf.Manifest(), registry, {}, harnesses=harnesses)
    assert [e.message for e in found] == [
        "'release-notes' of app:release is a core bare alias, owned by core (dk-release-notes)"]


def test_an_id_another_owner_registered_collides(tmp_path):
    make_harness(tmp_path, "dataset")
    harnesses, plan = plan_for(tmp_path)
    registry = Registry.core_and_packs(tmp_path)
    registry.register(Owner("plugin", "dataset"), {"dataset-onboard"})
    found = collisions(plan, mf.Manifest(), registry, {}, harnesses=harnesses)
    assert {e.message for e in found} == {
        "name 'dataset' of app:dataset is the namespace of plugin:dataset",
        "'dataset-onboard' of app:dataset is already owned by plugin:dataset"}


def test_a_registry_that_already_holds_the_harness_reports_nothing(tmp_path):
    make_harness(tmp_path, "dataset", skills=PILOT)
    harnesses, plan = plan_for(tmp_path)
    assert collisions(plan, mf.Manifest(), Registry.build(tmp_path), {}, harnesses=harnesses) == []


# ---------- override warnings ----------


def test_override_files_for_app_commands_are_named(tmp_path):
    make_harness(tmp_path, "dataset", skills=PILOT)
    harnesses, _ = discover(tmp_path)
    assert override_warnings(tmp_path, harnesses) == []
    ov = tmp_path / ".dk/overrides/commands"
    ov.mkdir(parents=True)
    for name in ("dataset-onboard.md", "dataset-retire.md", "dk-plan.md", "dataset-nope.md"):
        (ov / name).write_text("x")
    assert override_warnings(tmp_path, harnesses) == [
        ".dk/overrides/commands/dataset-onboard.md", ".dk/overrides/commands/dataset-retire.md"]
    _, plan = plan_for(tmp_path)
    assert all(b"x" != a.render() for a in plan)
    assert json.dumps([a.source for a in plan]).count(".dk/overrides") == 0
