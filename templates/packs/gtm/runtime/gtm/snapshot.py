"""Read the latest CRM (e.g. HubSpot) snapshot.

The /gtm.crm command pulls the pipeline read-only (via the CRM's MCP/CLI) and
writes a snapshot JSON to data/, shaped:

    {
      "as_of": "YYYY-MM-DD",
      "portal": "<name>",
      "deals": [ {"id","name","stage","amount","close_date","pipeline","company","is_closed_won"} ],
      "companies": [ {"id","name","domain"} ],
      "summary": {"open_pipeline_usd":..,"weighted_pipeline_usd":..,"won_ttm_usd":..,"deal_count":..}
    }

The runtime computes from this snapshot (the MCP isn't callable from Python). If no snapshot exists,
the model falls back to config scenarios alone and flags that pipeline is unsourced.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from ._ctx import data_dir


def latest_path() -> Path | None:
    snaps = sorted(data_dir().glob("hubspot-*.json"))
    return snaps[-1] if snaps else None


def load() -> dict[str, Any] | None:
    p = latest_path()
    if not p:
        return None
    with open(p) as fh:
        return json.load(fh)


def deals_df() -> pd.DataFrame:
    snap = load()
    if not snap or not snap.get("deals"):
        return pd.DataFrame(columns=["id", "name", "stage", "amount", "close_date",
                                     "pipeline", "company", "is_closed_won"])
    return pd.DataFrame(snap["deals"])


def have_snapshot() -> bool:
    return latest_path() is not None
