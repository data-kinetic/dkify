"""Locate the seed config in both source and generated-project layouts. [TESTE]"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TEMPLATE = ROOT / "templates" / "scaffold" / "distributor.yaml"
CONFIG_PATH = TEMPLATE if TEMPLATE.is_file() else ROOT / ".dk" / "distributor.yaml"
PRICES_TEMPLATE = ROOT / "templates" / "scaffold" / "prices.yaml"
PRICES_PATH = PRICES_TEMPLATE if PRICES_TEMPLATE.is_file() else ROOT / ".dk" / "prices.yaml"

#: A frozen multi-provider, multi-family registry for tests of routing MECHANICS (markers,
#: rules, [FAMLY] pairs, leaderboard demotion). It is dkify 2.5.1's shipped config, kept
#: here so those tests stop depending on whichever roster the scaffold ships today. Tests
#: about the shipped DEFAULTS load CONFIG_PATH instead.
FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "registry.yaml"
