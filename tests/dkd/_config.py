"""Locate the seed config in both source and generated-project layouts. [TESTE]"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "templates" / "scaffold" / "distributor.yaml"
CONFIG_PATH = TEMPLATE if TEMPLATE.is_file() else ROOT / ".dk" / "distributor.yaml"
PRICES_TEMPLATE = ROOT / "templates" / "scaffold" / "prices.yaml"
PRICES_PATH = PRICES_TEMPLATE if PRICES_TEMPLATE.is_file() else ROOT / ".dk" / "prices.yaml"

#: True inside the dkify checkout itself (this worktree, or `templates/scaffold-distributor`
#: vendored back into it) — `templates/scaffold/distributor.yaml` exists right here. False
#: inside a GENERATED project's vendored `.dk/distributor/tests/`, where dkify's own template
#: tree is absent and `CONFIG_PATH` fell back to the project's own `.dk/distributor.yaml`.
#: Tests that assert a property of dkify's *shipped default* roster (not a mechanic every
#: registry must obey) should skip rather than fail when this is False — a project's config
#: is its own to retune. See `test_default_routes_are_cost_first.py`.
IS_SOURCE_LAYOUT = TEMPLATE.is_file()

#: A frozen multi-provider, multi-family registry for tests of routing MECHANICS (markers,
#: rules, [FAMLY] pairs, leaderboard demotion). It is dkify 2.5.1's shipped config, kept
#: here so those tests stop depending on whichever roster the scaffold ships today. Tests
#: about the shipped DEFAULTS load CONFIG_PATH instead.
FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "registry.yaml"
