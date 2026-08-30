"""Bench matrix renderer — matrix.md + matrix.json."""

from __future__ import annotations

import json
import statistics
from dataclasses import asdict
from pathlib import Path

from dkd.bench.runner import BenchCellResult


def render_matrix_md(cells: list[BenchCellResult]) -> str:
    if not cells:
        return "# bench matrix\n\n_No cells._\n"

    case_ids = sorted({c.case_id for c in cells})
    models = sorted({c.model_alias for c in cells})
    by_key = {(c.model_alias, c.case_id): c for c in cells}

    lines: list[str] = [
        "# bench matrix",
        "",
        "| model | " + " | ".join(case_ids) + " | pass-rate | p50 (s) | p95 (s) | mean tokens |",
        "|---|" + "|".join(["---"] * (len(case_ids) + 4)) + "|",
    ]
    for m in models:
        row_cells: list[str] = [f"`{m}`"]
        passes = 0
        seen = 0
        latencies: list[float] = []
        token_totals: list[int] = []
        for cid in case_ids:
            cell = by_key.get((m, cid))
            if cell is None:
                row_cells.append("—")
                continue
            seen += 1
            if cell.outcome == "pass":
                passes += 1
            sigil = {
                "pass": "✓",
                "partial": "~",
                "fail": "✗",
                "error": "!",
                "unrunnable": "·",
            }[cell.outcome]
            row_cells.append(sigil)
            latencies.append(cell.latency_s)
            token_totals.append(cell.tokens.total)
        pass_rate = (passes / seen * 100) if seen else 0.0
        p50 = _pctile(latencies, 0.5)
        p95 = _pctile(latencies, 0.95)
        mean_tok = int(statistics.mean(token_totals)) if token_totals else 0
        row_cells.extend(
            [
                f"{pass_rate:.0f}%",
                f"{p50:.1f}",
                f"{p95:.1f}",
                f"{mean_tok}",
            ]
        )
        lines.append("| " + " | ".join(row_cells) + " |")
    lines.append("")
    lines.append("Legend: ✓ pass · ~ partial · ✗ fail · ! error · · unrunnable")
    return "\n".join(lines) + "\n"


def render_matrix_json(cells: list[BenchCellResult]) -> str:
    return json.dumps(
        [
            {
                **{k: v for k, v in asdict(c).items() if k != "tokens"},
                "tokens": asdict(c.tokens),
            }
            for c in cells
        ],
        indent=2,
    )


def write_matrix(out_dir: Path, cells: list[BenchCellResult]) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / "matrix.md"
    json_path = out_dir / "matrix.json"
    md_path.write_text(render_matrix_md(cells), encoding="utf-8")
    json_path.write_text(render_matrix_json(cells), encoding="utf-8")
    return md_path, json_path


def _pctile(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    k = (len(s) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)
