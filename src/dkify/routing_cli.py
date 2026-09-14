"""Read-only route previews and comparisons of observed benchmark results. [NOLOG]"""
import json
from pathlib import Path

import typer

from dkify.routing import RoutingError

routing_app = typer.Typer(help="Preview routing and compare verified benchmark outcomes.")


@routing_app.command("preview")
def preview(command: str, agent: str = typer.Option(..., "--agent"),
            arguments: str = typer.Option("", "--arguments"),
            model: str | None = typer.Option(None, "--model")):
    from dkify.runtime.invoke import build
    try:
        _, _, run = build(agent, command, project_root=Path.cwd(), arguments=arguments, model=model)
    except (RoutingError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps(run.result.get("routing") or {"mode": "off", "agent": agent, "model": model}, indent=2))


def compare_results(cells: list[dict], baseline: str, candidate: str, *, min_cases: int = 1,
                    max_latency_ratio: float = 1.1) -> dict:
    """Promote only exercised parity with measured cost improvement and bounded latency."""
    import hashlib
    import math
    from dkify.routing import _number
    if any(not isinstance(name, str) or not name for name in (baseline, candidate)) or not isinstance(cells, list) or not cells or baseline == candidate:
        raise RoutingError("comparison requires observations for two different models")
    if _number(min_cases, "min_cases", integer=True) is None or min_cases < 1:
        raise RoutingError("min_cases must be positive")
    if _number(max_latency_ratio, "max_latency_ratio") is None or max_latency_ratio < 1:
        raise RoutingError("max_latency_ratio must be at least one")
    rows = {}
    for row in cells:
        if not isinstance(row, dict):
            raise RoutingError("benchmark observations must be objects")
        key = (row.get("model_alias"), row.get("case_id"))
        if key[0] not in {baseline, candidate}:
            continue
        if not isinstance(key[1], str) or not key[1] or key in rows or row.get("outcome") not in {"pass", "partial", "fail", "error", "unrunnable"}:
            raise RoutingError("benchmark observations must have unique model/case keys and valid outcomes")
        for field in ("cost_usd", "latency_s", "retries"):
            _number(row.get(field), field, integer=field == "retries")
        rows[key] = row
    cases = sorted({k[1] for k in rows})
    missing = [case for case in cases if any((model, case) not in rows for model in (baseline, candidate))]
    regressions = [case for case in cases if rows.get((baseline, case), {}).get("outcome") == "pass"
                   and rows.get((candidate, case), {}).get("outcome") != "pass"]
    unexercised = [case for case in cases if any(rows.get((model, case), {}).get("outcome") in {None, "unrunnable", "error"}
                                               for model in (baseline, candidate))]
    metrics = {}
    for model in (baseline, candidate):
        observed = [v for (alias, _), v in rows.items() if alias == model]
        metrics[model] = {"cases": len(observed), "passes": sum(v["outcome"] == "pass" for v in observed)}
        for field in ("cost_usd", "latency_s", "retries"):
            values = [v.get(field) for v in observed]
            total = sum(values) if values and all(v is not None for v in values) else None
            if total is not None and not math.isfinite(total):
                raise RoutingError("benchmark aggregate is not finite")
            metrics[model][field] = total
    base, other = metrics[baseline], metrics[candidate]
    unknown = any(m[f] is None for m in (base, other) for f in ("cost_usd", "latency_s", "retries"))
    parity = bool(cases) and not (missing or regressions or unexercised) and all(m["passes"] == len(cases) for m in (base, other))
    improvement = not unknown and other["cost_usd"] < base["cost_usd"] and other["latency_s"] <= base["latency_s"] * max_latency_ratio and other["retries"] <= base["retries"]
    digest = hashlib.sha256(json.dumps([rows[k] for k in sorted(rows)], sort_keys=True, allow_nan=False).encode()).hexdigest()
    return {"schema": "dk.routing-comparison.v1", "baseline": baseline, "candidate": candidate,
            "eligible": parity and len(cases) >= min_cases and improvement, "quality_parity": parity,
            "cost_improved": improvement, "unknown_metrics": unknown, "evidence_digest": digest,
            "newly_failing": regressions, "missing": missing, "not_exercised": unexercised, "metrics": metrics}


@routing_app.command("compare")
def compare(matrix: Path, baseline: str = typer.Option(..., "--baseline"),
            candidate: str = typer.Option(..., "--candidate")):
    """Compare a dkd bench matrix; eligibility never activates routing automatically."""
    try:
        report = compare_results(json.loads(matrix.read_text()), baseline, candidate)
    except (ValueError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps(report, indent=2))
    if not report["eligible"]:
        raise typer.Exit(1)
