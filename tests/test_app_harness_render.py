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


# One row per registry refusal kind (FR-008, FR-032, amendment A003). Each row builds a
# registry and harnesses, and the test holds `register()` and `collisions()` to the same
# verdict: whatever registration refuses, collisions reports, naming both owners.


def _pack(slug, *ids):
    def setup(registry):
        registry.register(Owner("pack", slug), set(ids))
    return setup


def _core(*ids):
    def setup(_):
        fresh = Registry()
        fresh.register(CORE, {"dk-plan", *ids})
        return fresh
    return setup


REFUSALS = [
    # (label, harnesses {name: verbs}, registry setup, kind substring, other owner)
    ("id coincidence between harnesses", {"data": ["set-onboard"], "data-set": ["onboard"]},
     None, "is already owned by app:data", "app:data"),
    ("prefix overlap between harnesses", {"data": ["set-x"], "data-set": ["y"]},
     None, "lies in namespace 'data' of app:data", "app:data"),
    ("prefix overlap with a pack namespace", {"data": ["set-x"]},
     _pack("data-set", "data-set-run"), "overlaps 'data-set-run' of pack:data-set", "pack:data-set"),
    ("new namespace under a pack", {"data-set": ["y"]},
     _pack("data", "data-set"), "overlaps 'data-set' of pack:data", "pack:data"),
    ("pack slug as harness name", {"cap": ["onboard"]},
     _pack("cap", "cap-setup"), "namespace 'cap' of app:cap is already owned by pack:cap", "pack:cap"),
    ("ci-tools under pack ci", {"ci-tools": ["run"]},
     _pack("ci", "ci-tools"), "overlaps 'ci-tools' of pack:ci", "pack:ci"),
    ("id another owner holds", {"dataset": ["onboard"]},
     lambda r: r.register(Owner("plugin", "data"), {"data-x"}) or None, None, None),
    ("core verb as harness name", {"plan": ["x"]},
     None, "is a core verb (the bare alias of dk-plan), owned by core", "core"),
    ("id equal to a core bare alias", {"release": ["notes"]},
     _core("dk-release-notes"), "is a core bare alias (dk-release-notes), owned by core", "core"),
]


@pytest.mark.parametrize("label,layout,setup,kind,other", REFUSALS, ids=[r[0] for r in REFUSALS])
def test_collisions_reports_exactly_what_the_registry_refuses(tmp_path, label, layout, setup,
                                                                kind, other):
    from dkify.app_harness import validate_harness

    registry = Registry.core_and_packs(tmp_path)
    if setup is not None:
        registry = setup(registry) or registry
    harnesses = []
    for name, verbs in layout.items():
        hdir = make_harness(tmp_path, name, skills={v: "x" for v in verbs})
        # Core-verb names are refused by validation too; bypass it to reach the registry.
        harness, errors = validate_harness(hdir, core_verbs=frozenset())
        assert errors == [], errors
        harnesses.append(harness)
    plan = build_app_plan(tmp_path, harnesses, ["claude"])

    refused = register(registry.copy(), harnesses)
    found = collisions(plan, mf.Manifest(), registry, {}, harnesses=harnesses)
    assert set(refused) <= set(found)
    if kind is None:  # control row: a non-overlapping owner refuses nothing
        assert refused == [] and found == []
        return
    assert refused, label
    hit = [e for e in found if kind in e.message]
    assert hit, [e.message for e in found]
    assert all(other in e.message and "app:" in e.message for e in hit)


def test_build_keeps_refusals_instead_of_discarding_them(tmp_path):
    make_harness(tmp_path, "data", skills={"set-x": "x"})
    make_harness(tmp_path, "data-set", skills={"y": "y"})
    registry = Registry.build(tmp_path)
    assert registry.resolve("data-set-x").owner == Owner("app", "data")
    assert registry.resolve("data-set-y").owner is None
    assert {r.owner for r in registry.refusals} == {"app:data-set"}
    assert all(r.message.endswith("of app:data") and "app:data-set" in r.message
               for r in registry.refusals)
    harnesses, _ = discover(tmp_path)
    found = collisions([], mf.Manifest(), Registry.core_and_packs(tmp_path), {}, harnesses=harnesses)
    assert {r.message for r in registry.refusals} <= {e.message for e in found}


def test_collisions_trial_registers_on_a_copy(tmp_path):
    make_harness(tmp_path, "dataset")
    harnesses, _ = discover(tmp_path)
    registry = Registry.core_and_packs(tmp_path)
    collisions([], mf.Manifest(), registry, {}, harnesses=harnesses)
    assert registry.resolve("dataset-onboard").owner is None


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


# ---------- T010: `dkify init` renders and records harnesses ----------

INIT_FLAGS = ("--no-git", "--no-interactive", "--no-github-ci", "--no-runtime")


def _init(root, monkeypatch, agents=AGENTS, *extra):
    from typer.testing import CliRunner

    from dkify.cli import app

    monkeypatch.chdir(root)
    return CliRunner().invoke(app, ["init", "demo", "--ai", ",".join(agents), *INIT_FLAGS, *extra])


def test_init_renders_twelve_files_and_records_twelve_rows(tmp_path, monkeypatch):
    make_harness(tmp_path, "dataset", skills=PILOT)
    result = _init(tmp_path, monkeypatch)
    assert result.exit_code == 0, result.output
    rows = {rel: e for rel, e in mf.load(tmp_path).entries.items() if e.owner == "app:dataset"}
    assert len(rows) == 12
    for verb in PILOT:
        cid = f"dataset-{verb}"
        for rel in (f".claude/skills/{cid}/SKILL.md", f".codex/skills/{cid}/SKILL.md",
                    f".goose/recipes/{cid}.yaml"):
            assert (tmp_path / rel).is_file() and rel in rows
            assert rows[rel].source == f"harness/dataset/skills/{verb}/SKILL.md"
            assert rows[rel].source_sha256


def test_init_warns_about_an_override_for_an_app_command(tmp_path, monkeypatch):
    make_harness(tmp_path, "dataset", skills=PILOT)
    override = tmp_path / ".dk/overrides/commands/dataset-onboard.md"
    override.parent.mkdir(parents=True)
    override.write_text("OVERRIDDEN\n")
    # The override is the only thing in the existing .dk/, so init needs --force.
    result = _init(tmp_path, monkeypatch, ("claude",), "--force")
    assert result.exit_code == 0, result.output
    assert ".dk/overrides/commands/dataset-onboard.md" in result.output
    assert "OVERRIDDEN" not in (tmp_path / ".claude/skills/dataset-onboard/SKILL.md").read_text()


def test_init_refuses_an_unmet_requires_before_any_write(tmp_path, monkeypatch):
    import dkify

    make_harness(tmp_path, "dataset", skills=PILOT, extra={"requires": {"dkify": ">=3.1,<4"}})
    monkeypatch.setattr(dkify, "__version__", "3.0.2")
    before = mf.tree_hash(tmp_path)
    result = _init(tmp_path, monkeypatch)
    assert result.exit_code == 1, result.output
    flat = " ".join(result.output.split())
    assert "dataset" in flat and ">=3.1,<4" in flat and "3.0.2" in flat
    assert mf.tree_hash(tmp_path) == before
    assert not (tmp_path / ".dk").exists()


def test_init_refuses_a_refused_harness_before_any_write(tmp_path, monkeypatch):
    make_harness(tmp_path, "data", skills={"set-onboard": "x\n"})
    make_harness(tmp_path, "data-set", skills={"onboard": "y\n"})
    result = _init(tmp_path, monkeypatch, ("claude",))
    assert result.exit_code == 1, result.output
    assert "in either order" in " ".join(result.output.split())
    assert not (tmp_path / ".dk").exists() and not (tmp_path / ".claude").exists()


def test_init_refuses_a_harness_overlapping_a_selected_pack(tmp_path, monkeypatch):
    make_harness(tmp_path, "ci-tools", skills={"lint": "Lint.\n"})
    result = _init(tmp_path, monkeypatch, ("claude",), "--packs", "ci")
    assert result.exit_code == 1, result.output
    flat = " ".join(result.output.split())
    assert "pack:ci" in flat and "app:ci-tools" in flat and "in either order" in flat
    assert not (tmp_path / ".dk").exists()


# ---------- T011: black-box US-1 through `dkify upgrade` ----------


def _upgrade(*argv):
    from typer.testing import CliRunner

    from dkify.cli import app

    return CliRunner().invoke(app, ["upgrade", *argv])


def _render_paths(cid, agents=AGENTS):
    paths = {"claude": f".claude/skills/{cid}/SKILL.md", "codex": f".codex/skills/{cid}/SKILL.md",
             "goose": f".goose/recipes/{cid}.yaml"}
    return [paths[a] for a in agents]


def _tree(root):
    return mf.tree_hash(root, ignore=mf.TREE_IGNORE + (".git",))


def _frontmatter(text):
    assert text.startswith("---\n")
    return yaml.safe_load(text.split("---\n", 2)[1])


def test_us1_one_upgrade_renders_twelve_and_a_second_changes_nothing(scaffold_factory):
    root = scaffold_factory(agents=AGENTS)
    make_harness(root, "dataset", skills=PILOT)
    harness_before = mf.tree_hash(root / "harness")
    result = _upgrade()
    assert result.exit_code == 0, result.output

    rows = {rel: e for rel, e in mf.load(root).entries.items() if e.owner == "app:dataset"}
    expected = {p for v in PILOT for p in _render_paths(f"dataset-{v}")}
    assert set(rows) == expected and len(rows) == 12
    for rel, entry in rows.items():
        verb = rel.split("dataset-", 1)[1].split("/")[0].removesuffix(".yaml")
        assert entry.source == f"harness/dataset/skills/{verb}/SKILL.md"
        assert entry.source_sha256 == hashlib.sha256(
            (root / entry.source).read_bytes()).hexdigest()
        assert entry.sha256 == mf.sha256_file(root / rel)
    # No dotted command ID in any render path or frontmatter `name` (A001).
    assert not [rel for rel in rows if "dataset." in rel]
    for verb in PILOT:
        cid = f"dataset-{verb}"
        for rel in _render_paths(cid, ("claude", "codex")):
            front = _frontmatter((root / rel).read_text())
            assert front == {"name": cid, "description": f"The {verb} command."}
        assert "dataset." not in (root / f".goose/recipes/{cid}.yaml").read_text()
    assert mf.tree_hash(root / "harness") == harness_before

    after_first = _tree(root)
    again = _upgrade()
    assert again.exit_code == 0, again.output
    assert _tree(root) == after_first
    check = _upgrade("--check")
    assert check.exit_code == 0, check.output
    assert _tree(root) == after_first


def test_us1_a_single_agent_project_gets_only_its_own_renders(scaffold_factory):
    root = scaffold_factory(agents=("codex",))
    make_harness(root, "dataset", skills=PILOT)
    assert _upgrade().exit_code == 0
    rows = sorted(rel for rel, e in mf.load(root).entries.items() if e.owner == "app:dataset")
    assert rows == sorted(p for v in PILOT for p in _render_paths(f"dataset-{v}", ("codex",)))
    assert not (root / ".claude/skills/dataset-onboard").exists()
    assert not (root / ".goose/recipes/dataset-onboard.yaml").exists()


def test_us1_render_bytes_are_identical_across_two_fresh_projects(scaffold_factory):
    renders = []
    for _ in range(2):
        root = scaffold_factory(agents=AGENTS)
        make_harness(root, "dataset", skills=PILOT)
        assert _upgrade().exit_code == 0
        renders.append({p: (root / p).read_bytes()
                        for v in PILOT for p in _render_paths(f"dataset-{v}")})
    assert renders[0] == renders[1]


def test_us1_init_then_check_is_clean(tmp_path, monkeypatch):
    make_harness(tmp_path, "dataset", skills=PILOT)
    assert _init(tmp_path, monkeypatch).exit_code == 0
    check = _upgrade("--check")
    assert check.exit_code == 0, check.output


# ---------- review: init never overwrites a file it does not own ----------

HAND_MADE = ".claude/skills/dataset-onboard/SKILL.md"


def test_init_keeps_and_reports_a_hand_made_file_at_a_render_path(tmp_path, monkeypatch):
    make_harness(tmp_path, "dataset", skills=PILOT)
    mine = tmp_path / HAND_MADE
    mine.parent.mkdir(parents=True)
    mine.write_text("MY HAND MADE SKILL\n")
    result = _init(tmp_path, monkeypatch, ("claude",))
    # Untracked (clarification Q2): kept and reported; init itself succeeds.
    assert result.exit_code == 0, result.output
    assert mine.read_text() == "MY HAND MADE SKILL\n"
    flat = " ".join(result.output.split())
    assert HAND_MADE in flat and "kept" in flat
    # An untracked file is one `--force` does replace, after a backup.
    assert "`dkify upgrade --force` replaces it after a backup" in flat
    assert HAND_MADE not in mf.load(tmp_path).entries
    assert not (tmp_path / ".dk/.upgrade-backup").exists()
    # ...and counted as drift, so CI sees it.
    check = _upgrade("--check")
    assert check.exit_code == 1, check.output
    assert HAND_MADE in check.output


def test_init_force_backs_up_a_hand_made_file_before_replacing_it(tmp_path, monkeypatch):
    make_harness(tmp_path, "dataset", skills=PILOT)
    mine = tmp_path / HAND_MADE
    mine.parent.mkdir(parents=True)
    mine.write_bytes(b"MY HAND MADE SKILL\n")
    result = _init(tmp_path, monkeypatch, ("claude",), "--force")
    assert result.exit_code == 0, result.output
    backups = list((tmp_path / ".dk/.upgrade-backup").glob(f"*/{HAND_MADE}"))
    assert len(backups) == 1 and backups[0].read_bytes() == b"MY HAND MADE SKILL\n"
    assert "Do the onboard step." in mine.read_text()
    assert mf.load(tmp_path).entries[HAND_MADE].owner == "app:dataset"


def test_init_force_keeps_an_edited_recorded_render(tmp_path, monkeypatch):
    make_harness(tmp_path, "dataset", skills=PILOT)
    assert _init(tmp_path, monkeypatch, ("claude",)).exit_code == 0
    render = tmp_path / HAND_MADE
    edited = render.read_bytes() + b"my edit\n"
    render.write_bytes(edited)
    result = _init(tmp_path, monkeypatch, ("claude",), "--force")
    assert result.exit_code == 0, result.output
    assert render.read_bytes() == edited
    flat = " ".join(result.output.split())
    assert HAND_MADE in flat and "edited by hand" in flat
    # `--force` keeps an edited recorded render, so it is never offered as the fix.
    assert "--force` replaces" not in flat


def test_init_force_backs_up_every_agent_into_one_folder(tmp_path, monkeypatch):
    make_harness(tmp_path, "dataset", skills=PILOT)
    mine = {".claude/skills/dataset-onboard/SKILL.md": b"CLAUDE MINE\n",
            ".codex/skills/dataset-status/SKILL.md": b"CODEX MINE\n"}
    for rel, data in mine.items():
        (tmp_path / rel).parent.mkdir(parents=True)
        (tmp_path / rel).write_bytes(data)
    result = _init(tmp_path, monkeypatch, ("claude", "codex"), "--force")
    assert result.exit_code == 0, result.output
    folders = sorted(p.name for p in (tmp_path / ".dk/.upgrade-backup").iterdir())
    assert len(folders) == 1, folders
    for rel, data in mine.items():
        assert (tmp_path / ".dk/.upgrade-backup" / folders[0] / rel).read_bytes() == data


# ---------- review: the interactive walk re-checks before any write ----------


def _walk_returns(monkeypatch, **changes):
    from dkify import configure_steps

    monkeypatch.setattr(configure_steps, "walk",
                        lambda w, steps: {**w.values, **changes})


def test_the_walk_changing_agents_re_checks_and_warns_once(tmp_path, monkeypatch):
    make_harness(tmp_path, "dataset", skills=PILOT)
    override = tmp_path / ".dk/overrides/commands/dataset-onboard.md"
    override.parent.mkdir(parents=True)
    override.write_text("OVERRIDDEN\n")
    _walk_returns(monkeypatch, ai=["claude", "codex"])
    result = _init(tmp_path, monkeypatch, ("claude",), "--force", "--interactive")
    assert result.exit_code == 0, result.output
    assert result.output.count(".dk/overrides/commands/dataset-onboard.md is ignored") == 1
    # The plan was rebuilt for the agents the walk chose.
    assert (tmp_path / ".codex/skills/dataset-onboard/SKILL.md").is_file()


def test_the_walk_adding_an_overlapping_pack_refuses_before_any_write(tmp_path, monkeypatch):
    make_harness(tmp_path, "ci-tools", skills={"lint": "Lint.\n"})
    _walk_returns(monkeypatch, packs=["ci"])
    result = _init(tmp_path, monkeypatch, ("claude",), "--interactive")
    assert result.exit_code == 1, result.output
    assert "pack:ci" in " ".join(result.output.split())
    assert not (tmp_path / ".dk").exists()
