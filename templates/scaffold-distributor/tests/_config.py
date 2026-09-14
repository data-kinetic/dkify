"""Locate the seed config in both source and generated-project layouts. [TESTE]"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TEMPLATE = ROOT / "templates" / "scaffold" / "distributor.yaml"
CONFIG_PATH = TEMPLATE if TEMPLATE.is_file() else ROOT / ".dk" / "distributor.yaml"
