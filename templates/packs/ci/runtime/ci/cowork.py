"""cowork.py — the single hardened headless-Claude runner for every `.ci` agentic enrichment (D017).

The house pattern (`.bl`/`.rd`): the JUDGMENT lives in a markdown AGENT CONTRACT under `.ci/agents/`,
not in a Python f-string. This module is the thin mechanic that runs one: it loads
`.ci/agents/<agent>.md` (Mission · Read first · Do · Output), inlines the `.ci/reference/*.md` rubrics
the contract lists, appends the caller's `context`, runs `claude -p`, extracts + validates JSON, retries
with a nudge, and is GAP-safe (returns None, never raises).

MIGRATION STATUS (be honest — do not claim what isn't wired): callers routed through `cowork.run`
today = drugrev.py, epi.py, reimburse.py, loesettle.py, classify.py (classify_agentic), buyer.py
(buyers_agentic), successor.py (from_filing), transcripts.py (claude_extract) — these read their
`.ci/agents/<name>.md` contract at runtime and validate against `.ci/schemas/<extract>.json`. Still on
their own inline `subprocess.run([CLAUDE, "-p"], …)` blocks (NOT yet reading their contract at runtime) =
agentic_deck, jpdrugrev, discover, report_analyze. Finishing that migration — so every agent contract is
the single source of judgment — is tracked work; until a caller is migrated, editing its contract does
NOT change runtime behaviour.

  from . import cowork
  cowork.run("epi-researcher", {"brand": "Keytruda", "molecule": "pembrolizumab",
             "drug_class": "PD-1", "ta": "Oncology"}, schema="epi.schema.json")

One place owns the SEC/EDGAR concurrency policy: fan out with `run_many(...)`, never per-caller bursts.
"""
from __future__ import annotations
import concurrent.futures as _cf
import json
import os
import re
import subprocess
import threading

from . import ci_lib as L
from . import context as _ctx

CLAUDE = os.environ.get("CLAUDE_BIN", "claude")
# agents + schemas ship bundled in the package; rubrics live in the pack `templates/` dir
# (with a vendored fallback in the package for the docs WS1 did not copy there).
_AGENTS = _ctx.pkg_dir() / "agents"
_SCHEMAS = _ctx.pkg_dir() / "schemas"


def _reference_doc(rel: str) -> "pathlib.Path | None":
    """Resolve a `reference/<rel>` doc: pack templates dir first, then the vendored
    package fallback. Returns the first existing path, else None."""
    import pathlib
    for base in (_ctx.reference_dir(), _ctx.pkg_dir() / "reference"):
        p = base / rel
        if p.exists():
            return p
    return None

# Central external-fetch concurrency cap — SEC/EDGAR rate-limits bursts (the parallel revenue-fill
# regression). Every fan-out goes through this semaphore so no caller can open its own flood.
_FETCH_CAP = int(os.environ.get("CI_COWORK_CONCURRENCY", "2"))
_SEM = threading.Semaphore(_FETCH_CAP)

# [CWORK] — cowork is Max-plan ONLY. The ambient env (e.g. `doppler run`, which carries the harness's
# SEC/HubSpot secrets) can also inject a metered model-API auth var; the `claude` CLI then PREFERS that key
# over the operator's claude.ai (Max) login and bills/fails ("API Error 400: usage limits"). So we hand
# `claude -p` an env with those vars STRIPPED — the runner always uses the Max-plan session, never a metered
# key, regardless of what the ambient env carries. (Listed as bare strings + popped by variable so the
# selftest [CWORK] grep guard never mistakes scrubbing for usage.)
_METERED_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL")


def _claude_env() -> dict:
    env = dict(os.environ)
    for var in _METERED_ENV:
        env.pop(var, None)
    return env

_READ_FIRST = re.compile(r"^\s*-\s*`?\.ci/reference/([\w./-]+\.md)`?", re.M)


def _load_agent(agent: str) -> tuple[str, list[str]]:
    """Return (contract_body, [reference rubric paths]) for an agent. Raises if the contract is absent —
    a missing agent contract is a developer error, not a runtime GAP."""
    p = _AGENTS / f"{agent}.md"
    if not p.exists():
        raise FileNotFoundError(f"cowork: no agent contract at {p} (every agent needs a .ci/agents/<name>.md)")
    body = p.read_text()
    rubrics = _READ_FIRST.findall(body)
    return body, rubrics


def _compose_prompt(agent_body: str, rubrics: list[str], context: dict, nudge: str = "") -> str:
    refs = []
    for r in rubrics:
        rp = _reference_doc(r)
        if rp is not None:
            refs.append(f"\n--- reference/{r} ---\n{rp.read_text()}")
    ref_block = "".join(refs)
    return (f"{agent_body}\n{ref_block}\n\n"
            f"=== INPUT (the data for this run) ===\n{json.dumps(context, ensure_ascii=False)[:60000]}\n\n"
            f"Output ONLY the JSON object specified in the contract's Output section — no prose, no code "
            f"fence. Emit GAP (omit the field / return {{}}) rather than any uncited or invented value.{nudge}")


def _extract_json(text: str):
    """First valid JSON object/array from a model reply (fence-strip, greedy then non-greedy). None on miss."""
    if not text:
        return None
    t = re.sub(r"```(?:json)?", "", text)
    for pat in (r"\{.*\}", r"\[.*\]", r"\{.*?\}"):
        m = re.search(pat, t, re.S)
        if not m:
            continue
        try:
            return json.loads(m.group(0))
        except Exception:
            continue
    return None


def _validate(obj, schema: str | None) -> bool:
    """Validate against `.ci/schemas/<schema>` if given AND jsonschema is available; else a structural
    check (obj is a non-None dict/list). A validation library being absent must never block a run."""
    if obj is None:
        return False
    if not schema:
        return True
    sp = _SCHEMAS / schema
    if not sp.exists():
        return True
    try:
        import jsonschema  # optional dep
        jsonschema.validate(obj, json.loads(sp.read_text()))
        return True
    except ImportError:
        return isinstance(obj, (dict, list))
    except Exception:
        return False


def run(agent: str, context: dict, schema: str | None = None,
        timeout: int = 120, retries: int = 2) -> dict | list | None:
    """Run one cowork agent. Returns the validated JSON result, or None (GAP) after exhausting retries.
    NEVER raises on a model/parse/validation failure — only on a missing agent contract (dev error)."""
    body, rubrics = _load_agent(agent)
    nudge = ""
    for attempt in range(retries + 1):
        prompt = _compose_prompt(body, rubrics, context, nudge)
        try:
            with _SEM:                                   # central SEC/EDGAR + cowork concurrency cap
                r = subprocess.run([CLAUDE, "-p"], input=prompt, capture_output=True,
                                   text=True, cwd="/tmp", timeout=timeout, env=_claude_env())
            obj = _extract_json(r.stdout or "")
            if _validate(obj, schema):
                return obj
        except subprocess.TimeoutExpired:
            pass
        except Exception:
            pass
        nudge = ("\n\nIMPORTANT: your previous reply was empty, unparseable, or did not match the Output "
                 "schema. Reply with ONLY one valid JSON object matching the contract — no prose, no fence.")
    return None


def run_many(agent: str, contexts: list[dict], schema: str | None = None,
             timeout: int = 120, retries: int = 2, max_workers: int | None = None) -> list:
    """Concurrent run() over contexts. Concurrency is bounded by the central _SEM regardless of
    max_workers, so this is SEC-safe by construction. Order matches `contexts`; failures are None."""
    workers = max_workers or _FETCH_CAP
    out: list = [None] * len(contexts)
    with _cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(run, agent, c, schema, timeout, retries): i for i, c in enumerate(contexts)}
        for f in _cf.as_completed(futs):
            out[futs[f]] = f.result()
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print("usage: cowork.py <agent> '<context-json>' [schema]")
        raise SystemExit(2)
    res = run(sys.argv[1], json.loads(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else None)
    print(json.dumps(res, indent=1) if res is not None else "GAP (None)")
