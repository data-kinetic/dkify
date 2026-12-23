"""#363: the shipped schemas accept the two 3.22 shapes the executor runs.

A consumer — an editor, the ops map, a marketplace reader — validates against `schemas/*.json`, not
against dkify's Python. So a schema that refuses a file 3.22 executes is a published contract that
is wrong, and it stays wrong silently because nothing in the release gate read the two together.

Both directions are asserted here: a real Draft 2020-12 validator accepts the shapes, and the
schema's own key sets and patterns are the executor's constants, so the next divergence fails a test
instead of a consumer. [FROZN]
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dkify import stepkind, workflow
from jsonschema import Draft202012Validator

SCHEMAS = Path(__file__).resolve().parents[2] / "schemas"
WORKFLOW = "dk.app-workflow.v1"
PLUGIN = "dk.plugin.v1"


def schema(name: str) -> dict:
    doc = json.loads((SCHEMAS / f"{name}.json").read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(doc)
    return doc


def problems(name: str, doc: dict) -> list[str]:
    return [f"{list(error.path)}: {error.message}"
            for error in Draft202012Validator(schema(name)).iter_errors(doc)]


def step(**overrides: object) -> dict:
    base = {"id": "s", "agent": "fast", "kind": "qbo.reconcile", "task": "t", "inputs": [],
            "gate": "true", "on_failure": "stop"}
    return {**base, **overrides}


def without(row: dict, key: str) -> dict:
    return {name: value for name, value in row.items() if name != key}


def plugin(steps: list[dict]) -> dict:
    return {"schema": "dk.plugin.v1", "name": "qbo", "version": "0.1.0", "description": "QBO",
            "requires": {"dkify": ">=3.22,<4"}, "steps": steps}


def kind_row(**overrides: object) -> dict:
    base = {"kind": "reconcile", "description": "Reconcile one account for one period.",
            "inputs": "schemas/reconcile.input.json",
            "outputs": "schemas/reconcile.output.json"}
    return {**base, **overrides}


def test_a_kind_step_validates_and_a_plain_step_still_does():
    assert problems(WORKFLOW, {"name": "x", "version": "1.0.0", "steps": [step()]}) == []
    plain = {"name": "x", "version": "1.0.0", "steps": [without(step(), "kind")]}
    assert problems(WORKFLOW, plain) == []


def test_the_published_kind_is_the_executor_kind(tmp_path):
    """`<plugin>.<kind>`, both slugs: the schema publishes the pattern the loader enforces."""
    published = schema(WORKFLOW)["properties"]["steps"]["items"]["properties"]["kind"]["pattern"]
    assert published == workflow._KIND.pattern + r"(?!\n)"
    bare = {"name": "x", "version": "1.0.0", "steps": [step(kind="reconcile")]}
    assert problems(WORKFLOW, bare)
    (tmp_path / "workflow.yaml").write_text(json.dumps(bare), encoding="utf-8")
    with pytest.raises(workflow.WorkflowError, match="invalid kind"):
        workflow.load(tmp_path)
    (tmp_path / "workflow.yaml").write_text(
        json.dumps({"name": "x", "version": "1.0.0", "steps": [step()]}), encoding="utf-8")
    assert [item.kind for item in workflow.load(tmp_path).steps] == ["qbo.reconcile"]


def test_the_step_properties_are_the_executors_step_keys():
    published = schema(WORKFLOW)["properties"]["steps"]["items"]["properties"]
    assert set(published) == set(workflow._STEP_KEYS)


def test_a_plugin_steps_manifest_validates():
    assert problems(PLUGIN, plugin([kind_row()])) == []
    assert problems(PLUGIN, plugin([kind_row(entry="dk-plugin-qbo-reconcile")])) == []


def test_a_plugin_step_is_tightened_and_required():
    item = schema(PLUGIN)["properties"]["steps"]["items"]
    assert set(item["required"]) == {"kind", "description", "inputs", "outputs"}
    assert set(item["properties"]) == set(stepkind.STEP_KEYS)
    assert problems(PLUGIN, plugin([kind_row(role="connector")]))
    assert problems(PLUGIN, plugin([without(kind_row(), "outputs")]))
    assert problems(PLUGIN, plugin([kind_row(kind="Reconcile")]))
    assert problems(PLUGIN, plugin([kind_row(inputs="/etc/passwd")]))
    assert problems(PLUGIN, plugin([kind_row(outputs="../out.json")]))


def test_loading_the_manifest_and_the_schema_agree(tmp_path):
    """The same plugin passes the loader and the published schema, or the release ships a lie."""
    inner = {"type": "object", "additionalProperties": False}
    plugin_dir = tmp_path / "plugins" / "qbo"
    (plugin_dir / "schemas").mkdir(parents=True)
    for name in ("reconcile.input.json", "reconcile.output.json"):
        (plugin_dir / "schemas" / name).write_text(json.dumps(inner), encoding="utf-8")
    manifest = plugin([kind_row(entry="dk-plugin-qbo-reconcile")])
    (plugin_dir / "plugin.yaml").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    kinds, failure = stepkind.load_kinds(plugin_dir, "qbo")
    assert failure == [] and list(kinds) == ["qbo.reconcile"]
    assert problems(PLUGIN, manifest) == []

    # The manifest the schema accepts is the one the loader reads: a bare kind is refused by both.
    manifest["steps"][0]["kind"] = "QBO-Reconcile"
    (plugin_dir / "plugin.yaml").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    kinds, failure = stepkind.load_kinds(plugin_dir, "qbo")
    assert kinds == {} and any("no valid kind" in problem for problem in failure)
    assert problems(PLUGIN, manifest)
