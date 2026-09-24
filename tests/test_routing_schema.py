"""`dk.routing.v1` is exported as a JSON Schema (#367), for DK-OS to validate the routing
policy it serves an enrolled checkout (FR-055, work order W1/W4).

The schema is written from `dkify.routing.project_decision`'s own rules; these tests
hold the two to each other: a policy the loader accepts validates, and the loader's
refusals are schema violations too.
"""

import json
from pathlib import Path

import jsonschema
import pytest
import yaml

from dkify.routing import RoutingError, project_decision
from dkify.schemas import build_all

SCHEMA = build_all()["dk.routing.v1"]
EXPORTED = Path(__file__).resolve().parents[1] / "schemas" / "dk.routing.v1.json"


def _valid(doc) -> bool:
    return not list(jsonschema.Draft202012Validator(SCHEMA).iter_errors(doc))


def _policy(**extra):
    base = {"schema": "dk.routing.v1", "mode": "active", "default_alias": "base",
            "candidates": [dict(alias=a, agent="codex", context_window=100000, mean_cost_usd=c,
                                review_cost_usd=.01, pass_rate=.99, samples=30)
                           for a, c in (("base", .2), ("small", .02))]}
    base.update(extra)
    return base


def _project(tmp_path, policy):
    dk = tmp_path / ".dk"
    (dk / "commands").mkdir(parents=True)
    (dk / "commands/dk-implement.md").write_text("Implement carefully")
    (dk / "models.yaml").write_text(yaml.safe_dump({"models": {
        "base": {"tier": "mid", "codex": "model-base"}, "small": {"tier": "mid", "codex": "model-small"}}}))
    (dk / "routing.yaml").write_text(yaml.safe_dump(policy))
    return tmp_path


def test_the_schema_is_exported_and_committed():
    assert EXPORTED.is_file()
    assert json.loads(EXPORTED.read_text()) == SCHEMA
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


@pytest.mark.parametrize("policy", [
    _policy(),
    _policy(mode="shadow", pass_rate_floor=0.95, min_samples=5, output_tokens=8192,
            history={"days": 30}, defaults={"codex": "base"}),
    {"schema": "dk.routing.v1", "default_alias": "base",
     "candidates": [{"agent": "codex", "alias": "base"}]},
])
def test_a_policy_the_loader_accepts_is_schema_valid(tmp_path, monkeypatch, policy):
    monkeypatch.setattr("shutil.which", lambda _: "/bin/true")
    project_decision(_project(tmp_path, policy), "dk-implement", "Implement carefully", "",
                     "codex", None)  # accepted: no RoutingError
    assert _valid(policy)


@pytest.mark.parametrize("bad", [
    {k: v for k, v in _policy().items() if k != "schema"},     # schema missing
    _policy(schema="dk.routing.v2"),                            # wrong version
    _policy(mode="aggressive"),                                 # unknown mode
    _policy(pass_rate_floor=0),                                 # floor must be > 0
    _policy(min_samples=0),                                     # samples must be >= 1
    _policy(output_tokens=0),                                   # must be positive
    _policy(history={"days": 400}),                             # 1..365
    _policy(candidates=[{"agent": "codex", "alias": "base", "pass_rate": 1.5}]),
    _policy(candidates=[{"agent": "codex", "alias": "base", "reasoning": "high"}]),
    _policy(candidates=[{"agent": "codex", "alias": "base", "samples": -1}]),
    _policy(promotion={"baseline": "base"}),                    # matrix required
])
def test_what_the_loader_refuses_the_schema_refuses(tmp_path, monkeypatch, bad):
    monkeypatch.setattr("shutil.which", lambda _: "/bin/true")
    assert not _valid(bad)
    with pytest.raises(RoutingError):
        project_decision(_project(tmp_path, bad), "dk-implement", "Implement carefully", "",
                         "codex", None)


def test_a_latency_ratio_below_one_is_refused():
    """compare_results refuses max_latency_ratio < 1; the schema must too (#375 review)."""
    assert not _valid(_policy(promotion={"matrix": ".dk/m.json", "max_latency_ratio": 0.5}))
    assert _valid(_policy(promotion={"matrix": ".dk/m.json", "max_latency_ratio": 1.1}))


def test_the_published_example_validates():
    """docs/user-guide/fidelity-routing.md writes null observations so unknown is never
    stored as zero; the schema must accept what the docs tell people to write."""
    import re
    doc = (Path(__file__).resolve().parents[1] / "docs/user-guide/fidelity-routing.md").read_text()
    blocks = re.findall(r"```yaml\n(.*?)```", doc, re.S)
    example = next(yaml.safe_load(b) for b in blocks if "schema: dk.routing.v1" in b)
    assert example["candidates"][0]["context_window"] is None
    assert _valid(example)


def test_an_unknown_key_is_a_schema_error_even_though_the_loader_ignores_it():
    """Strict on purpose: in a served policy an unknown key is a typo, not a feature."""
    assert not _valid(_policy(pass_rate_flor=0.9))
