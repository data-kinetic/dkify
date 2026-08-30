"""ci_lib — shared foundation for the .ci customer-intelligence harness.

Forked in spirit from .rwd/bin/rwd_lib.py. Pure stdlib + pyyaml.
Anti-hallucination contract lives here: reproducible metrics, schema validation,
the dual citation grammar, and the 5-dimension confidence model.

[SECRT] never hard-code secrets · [NOLOG] never write secrets to logs/state.
"""
from __future__ import annotations
import datetime
import hashlib
import json
import os
import pathlib
import re

from . import context as _ctx

try:
    import yaml
except Exception:  # pragma: no cover
    yaml = None


# ── path router (the refactor seam) ──────────────────────────────────────────
# The legacy harness used two literal anchors throughout the modules:
#   ROOT     = .ci/        →  working state (run/), bundled schemas/agents/fixtures/data,
#                             and the `bin/` dir the selftest greps.
#   PROJECT  = repo root   →  joined with config.paths.* (data_out/analysis_out/input_root).
# In the pack model those map onto the PackContext. `ROOT`/`PROJECT` are REAL `Path`
# subclasses (so `p.relative_to(PROJECT)`, `str()`, globbing all work natively) that only
# override `/` to redirect a known first segment to the right place (package dir vs
# pack-root vs run dir). Every `L.ROOT / "run"` / `L.PROJECT / cfg[...]` expression in the
# ~70 business modules keeps working untouched; `PROJECT / ".ci" / "data"` redirects too.
_PathBase = type(pathlib.Path())  # PosixPath / WindowsPath (Path itself isn't directly subclassable pre-3.12)


class _RoutingPath(_PathBase):
    """A Path that redirects specific first segments via `_routes` (set per-instance)."""

    _routes: dict = {}

    def __truediv__(self, seg):
        s = str(seg)
        route = self._routes.get(s)
        if route is not None:
            return route()
        return _PathBase.__truediv__(self, s)

    def __rtruediv__(self, seg):
        return _PathBase.__rtruediv__(self, seg)


def _root_path() -> "_RoutingPath":
    pkg = _ctx.pkg_dir()
    p = _RoutingPath(_ctx.pack_root())
    p._routes = {
        "run": _ctx.run_dir,
        "schemas": lambda: pkg / "schemas",
        "agents": lambda: pkg / "agents",
        "fixtures": lambda: pkg / "fixtures",
        "data": lambda: pkg / "data",
        "bin": lambda: pkg,                       # selftest greps ROOT/"bin"/*.py
        "reference": _ctx.reference_dir,
        "config.yaml": lambda: _ctx.pack_root() / "config.yaml",
        "capabilities.yaml": lambda: _ctx.pack_root() / "capabilities.yaml",
    }
    return p


def _project_path() -> "_RoutingPath":
    # `PROJECT / ".ci"` redirects to the ROOT routing path (so `.ci/data`, `.ci/run`,
    # `.ci/agents`, `.ci/schemas`, `.ci/reference` resolve to package/run dirs). Everything
    # else (`PROJECT / cfg["paths"]["analysis_out"]`, `PROJECT / "data/run/..."`) resolves
    # under the pack root — which is what config.paths.* are relative to.
    p = _RoutingPath(_ctx.pack_root())
    p._routes = {".ci": _root_path}
    return p


# PEP 562 module-level lazy attributes: `L.ROOT` / `L.PROJECT` resolve a routing Path on
# each access, so importing ci_lib never forces a PackContext lookup (the package must
# `import ci` cleanly even with no `.dk-ci/` present), yet every access yields a real Path.
def __getattr__(name):
    if name == "ROOT":
        return _root_path()
    if name == "PROJECT":
        return _project_path()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# ── config ──────────────────────────────────────────────────────────────────
def load_config(path: str | None = None) -> dict:
    if path:
        if yaml is None:  # pragma: no cover
            raise RuntimeError("pyyaml required to read config.yaml")
        return yaml.safe_load(pathlib.Path(path).read_text())
    return _ctx.config()


# ── hashing / provenance ─────────────────────────────────────────────────────
def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def content_key(url: str, params: dict | None = None) -> str:
    """Deterministic cache key → makes a [WCIT] web fact reproducible on re-run."""
    raw = url + "|" + json.dumps(params or {}, sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


# ── IO ────────────────────────────────────────────────────────────────────────
def read_json(path):
    return json.loads(pathlib.Path(path).read_text())


def write_json(path, obj) -> None:
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")


def read_jsonl(path) -> list:
    p = pathlib.Path(path)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()]


def write_jsonl(path, rows) -> None:
    """Truncate-then-write (idempotent re-run for the scaffold; the production
    harness shards append-only per agent — see pipeline.md)."""
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w") as f:
        for r in rows:
            f.write(json.dumps(r, sort_keys=True) + "\n")


# ── 5-dimension confidence (re-anchored for sales intelligence) ──────────────
CONF_DIMS = ["source_tier", "recency", "corroboration", "specificity", "derivation_strength"]


def confidence(dims: dict) -> dict:
    """headline = sum(5 dims) × 4  → /100 with a band. The invariant a gate checks."""
    for d in CONF_DIMS:
        if d not in dims:
            raise ValueError(f"missing confidence dim {d}")
        if not (1 <= dims[d] <= 5):
            raise ValueError(f"confidence dim {d}={dims[d]} out of range 1..5")
    headline = sum(dims[d] for d in CONF_DIMS) * 4
    band = "High" if headline >= 76 else "Moderate" if headline >= 56 else "Low"
    return {"dims": dims, "headline": headline, "band": band}


# ── data-lineage layer (006 — [CITED]) ───────────────────────────────────────
# Every number displayed on a drug page MUST resolve to one of these records, carrying EITHER a
# source citation (raw fact) OR a reproducible-metric id in `evidence` (derived value). The
# `check_lineage` gate fails on a number with neither, or a modelled value labelled CONFIRMED.
PROV_LABELS = {"CONFIRMED", "CONSENSUS", "ATTRIBUTED", "ESTIMATED", "UNVERIFIED", "GAP"}


def lineage_record(source_id: str, evidence: str, label: str, retrieved_at: str = "v1",
                   confidence: dict | None = None) -> dict:
    """One field's provenance. `evidence` is a [cit:…]/[m:…] reference or a substring-verified quote."""
    if label not in PROV_LABELS:
        raise ValueError(f"bad provenance label {label!r}")
    return {"source_id": source_id, "retrieved_at": retrieved_at,
            "evidence": evidence, "label": label, "confidence": confidence}


def as_of(cfg: dict) -> str:
    """Reference month (YYYY-MM) the cliff countdown is measured FROM. It ADVANCES each run (defaults to the
    run date) so 'months to LOE' tracks the real calendar instead of a constant frozen at build time — a drug
    that was 5 months out last quarter reads 2 months out this quarter. The value is pinned per snapshot (it
    is stamped into the snapshot run_id + the freshness manifest), so a snapshot stays reproducible: set
    CI_AS_OF (or project.as_of) to a past snapshot's as_of to re-derive it exactly.
    Order: CI_AS_OF env → config project.as_of (explicit pin) → wall-clock today."""
    return (os.environ.get("CI_AS_OF") or (cfg.get("project") or {}).get("as_of")
            or datetime.date.today().isoformat())[:7]


def months_to_date(months: int, ref: str) -> str:
    """ref 'YYYY-MM-..' + N months → 'YYYY-MM' (pure arithmetic, no clock)."""
    y, m = int(ref[:4]), int(ref[5:7])
    total = (y * 12 + (m - 1)) + int(months)
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def months_between(ym_target: str, ym_ref: str) -> int:
    """Whole months from ym_ref to ym_target (both 'YYYY-MM..'); negative if target is in the past. The
    inverse of months_to_date — used to recompute loe_months from an ABSOLUTE loe_date against as_of."""
    yt, mt = int(ym_target[:4]), int(ym_target[5:7])
    yr, mr = int(ym_ref[:4]), int(ym_ref[5:7])
    return (yt * 12 + (mt - 1)) - (yr * 12 + (mr - 1))


# ── minimal JSON-Schema validator (subset: type/required/properties/
#    additionalProperties/enum/items) — dependency-free ───────────────────────
_PY = {
    "object": dict, "array": list, "string": str,
    "number": (int, float), "integer": int, "boolean": bool, "null": type(None),
}


def schema_validate(obj, schema, path="$") -> list[str]:
    errs: list[str] = []
    t = schema.get("type")
    if t:
        # `type` may be a single string or a UNION list (e.g. ["integer","null"]); accept if obj matches any
        # member. Unknown type strings are skipped (forward-compatible). bool is NOT a number/integer unless
        # the union explicitly allows boolean (JSON bool ≠ JSON number).
        types = t if isinstance(t, list) else [t]
        pyt = tuple(_PY[x] for x in types if x in _PY)
        if isinstance(obj, bool) and "boolean" not in types and ("number" in types or "integer" in types):
            errs.append(f"{path}: bool is not a {'/'.join(types)}")
        elif pyt and not isinstance(obj, pyt):
            errs.append(f"{path}: expected {t}, got {type(obj).__name__}")
    if "enum" in schema and obj not in schema["enum"]:
        errs.append(f"{path}: {obj!r} not in enum {schema['enum']}")
    if t == "object" and isinstance(obj, dict):
        props = schema.get("properties", {})
        for r in schema.get("required", []):
            if r not in obj:
                errs.append(f"{path}: missing required '{r}'")
        if schema.get("additionalProperties") is False:
            for k in obj:
                if k not in props:
                    errs.append(f"{path}: unexpected property '{k}'")
        for k, sub in props.items():
            if k in obj:
                errs += schema_validate(obj[k], sub, f"{path}.{k}")
    if t == "array" and isinstance(obj, list) and "items" in schema:
        for i, it in enumerate(obj):
            errs += schema_validate(it, schema["items"], f"{path}[{i}]")
    return errs


def load_schema(name: str) -> dict:
    return read_json(_ctx.pkg_dir() / "schemas" / f"{name}.schema.json")


# ── platform capability manifest (capabilities.yaml) ─────────────────────────
_CAPS: list = [None]


def load_capabilities() -> dict:
    """The platform manifest — services, modalities, geo. Cached; data, not code (Nick's
    'future expansions': drop a capability in the manifest, no code change)."""
    if _CAPS[0] is None:
        _CAPS[0] = _ctx.capabilities() or {}
    return _CAPS[0]


# declarative fit-rule evaluator over a target's `facts` dict. Single-key predicate, or a
# compound any:[...] / all:[...]. Unknown ops are conservatively False (fail-closed).
_PREDS = {
    "always": lambda v, f: bool(v),
    "has_successor": lambda v, f: bool(f.get("has_successor")) == bool(v),
    "generic_threat": lambda v, f: bool(f.get("generic_threat")) == bool(v),
    "rivals_gte": lambda v, f: f.get("rivals", 0) >= v,
    "generics_gte": lambda v, f: f.get("generics", 0) >= v,
    "loe_lte": lambda v, f: f.get("loe_months", 1e9) <= v,
    "loe_gte": lambda v, f: f.get("loe_months", -1) >= v,
    "revenue_gte": lambda v, f: (f.get("revenue_musd") or 0) >= v,
    "modality_eq": lambda v, f: f.get("modality", "small_molecule") == v,
    # company-archetype facts (004) — evidence-driven, over the FULL portfolio
    "rd_intensity_gte": lambda v, f: (f.get("rd_intensity") or 0) >= v,
    "ma_events_gte": lambda v, f: (f.get("ma_events") or 0) >= v,
    "cliff_exposure_gte": lambda v, f: (f.get("cliff_exposure") or 0) >= v,
    "ta_concentration_gte": lambda v, f: (f.get("ta_concentration") or 0) >= v,
    "portfolio_breadth_gte": lambda v, f: (f.get("portfolio_breadth") or 0) >= v,
    "portfolio_breadth_lte": lambda v, f: (f.get("portfolio_breadth") or 0) <= v,
    "distinct_tas_gte": lambda v, f: (f.get("distinct_tas") or 0) >= v,
    "pipeline_depth_gte": lambda v, f: (f.get("pipeline_depth") or 0) >= v,
}


def eval_fit(rule: dict, facts: dict) -> bool:
    if not rule:
        return True
    if "any" in rule:
        return any(eval_fit(r, facts) for r in rule["any"])
    if "all" in rule:
        return all(eval_fit(r, facts) for r in rule["all"])
    return all(_PREDS.get(k, lambda v, f: False)(v, facts) for k, v in rule.items())


# ── citation grammar ─────────────────────────────────────────────────────────
CIT_RE = re.compile(r"\[m:([a-z0-9_]+)\]")          # reproducible metric reference
WCIT_RE = re.compile(r"\[WCIT:([a-z0-9_:.\-]+)\]")  # web fact reference


def find_citations(text: str):
    return CIT_RE.findall(text), WCIT_RE.findall(text)


# ── run state ────────────────────────────────────────────────────────────────
def state_path():
    return _ctx.run_dir() / "state.json"


def load_state() -> dict:
    p = state_path()
    return read_json(p) if p.exists() else {"snapshot": "v1", "stages": {}}


def save_state(st: dict) -> None:
    write_json(state_path(), st)
