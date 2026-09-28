"""Read-only, identity-bound OpenRouter snapshot projection. [NOLOG]

One JSON publication contains metadata and the entire catalogue, so readers can
never combine prices from one refresh with models or freshness from another.
No dkify import and no network: standalone dkd uses this same projection.
"""

import json
import math
from datetime import UTC, datetime
from pathlib import Path

from .layered import MARKER


def cache_path(home=None):
    return (Path(home) if home is not None else Path.home()) / ".dk/cache/openrouter/snapshot.json"


def validate_catalogue(payload):
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("invalid catalogue")
    result = {}
    for row in rows:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("id"), str)
            or not row["id"]
            or row["id"] in result
        ):
            raise ValueError("invalid model identity")
        pricing = row.get("pricing")
        if not isinstance(pricing, dict):
            raise ValueError("invalid pricing")
        for key in ("prompt", "completion"):
            value = pricing.get(key)
            if isinstance(value, bool) or not isinstance(value, (str, int, float)):
                raise ValueError("invalid price")
            rate = float(value) * 1_000_000
            if not math.isfinite(rate) or rate < 0:
                raise ValueError("invalid price")
        context = row.get("context_length")
        if isinstance(context, bool) or not isinstance(context, int) or context <= 0:
            raise ValueError("invalid context length")
        result[row["id"]] = row
    return result


def read_snapshot(home=None):
    try:
        snapshot = json.loads(cache_path(home).read_text())
        if snapshot.get("schema") != "dk.openrouter.v1":
            return None
        timestamp = datetime.fromisoformat(snapshot["fetched_at"])
        if timestamp.tzinfo is None or timestamp > datetime.now(UTC):
            return None
        if snapshot.get("etag") is not None and not isinstance(snapshot["etag"], str):
            return None
        validate_catalogue(snapshot["catalogue"])
        return snapshot
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def projection(name, models, providers=None, home=None, *, distributor_models=None):
    """Only enrich exact non-cache identities. Never project an id or provider."""
    snapshot = read_snapshot(home)
    if snapshot is None:
        return {}
    catalogue = validate_catalogue(snapshot["catalogue"])
    if name == "prices":
        from .lanes import merge_rosters

        roster, _ = merge_rosters(models.get("models"), distributor_models)
        rows = dict(models.get("models", {}))
        for alias, body in roster.items():
            rows[alias] = {**rows.get(alias, {}), "dkd": body}
        models = {"models": rows}
    providers = providers or {}
    rows = {}
    for alias, body in models.get("models", {}).items():
        if not isinstance(body, dict):
            continue
        # Lane prices are dkd estimates; Goose is used only for a Goose-only row.
        dkd = body.get("dkd")
        backend = dkd if isinstance(dkd, dict) else body.get("goose")
        if not isinstance(backend, dict):
            continue
        provider = backend.get("provider")
        provider_config = providers.get(provider) or {}
        if provider != "openrouter" and "openrouter.ai" not in str(
            provider_config.get("base_url", "")
        ):
            continue
        identity = backend.get("id") if isinstance(dkd, dict) else backend.get("model")
        entry = catalogue.get(identity)
        if entry is None:
            continue
        if name == "prices":
            rows[alias] = {
                "prompt_per_mtok": float(entry["pricing"]["prompt"]) * 1_000_000,
                "completion_per_mtok": float(entry["pricing"]["completion"]) * 1_000_000,
                "last_verified": snapshot["fetched_at"][:10],
            }
        elif name == "models" and isinstance(dkd, dict):
            rows[alias] = {"dkd": {"ctx": entry["context_length"]}}
    return {"_dk": MARKER, **({"models": rows} if name == "models" else rows)}
