"""target_add.py — the `ci-target` orchestrator (feature 011).

Tell the harness, in plain language, to add a target — a drug ("add Eliquis") or a whole company ("add Vertex") —
and it does everything end-to-end INSIDE the harness, with no hand-edit of any pipeline file:

  resolve+grain-detect (cowork) → verify live (SEC revenue + Orange-Book LOE, cited-or-GAP) → idempotent append
  → full deterministic re-rank (run.py all, network=none) → targeted enrichment of the new molecule(s) (cowork)
  → materialize a DRAFT snapshot → mandatory target gate + adversarial cowork pass → promote to live.

This is a THIN orchestrator: every mechanic already exists (discover.py, run.py, materialize.py, validate.py,
cowork.py); the judgment lives in the agent contracts + the gate. [CWORK]: every agentic step goes through
cowork.run (Max-plan claude -p) — NEVER a metered model API, NEVER the distributor. [CITED]: a molecule with no
substring-verified revenue is admitted GAP/unranked with a reason, never fabricated.

  python3 .ci/bin/target_add.py add "Eliquis"            # one drug, e2e to a new live snapshot
  python3 .ci/bin/target_add.py add "Vertex" --review     # all VRTX cliff drugs → a DRAFT to review
  python3 .ci/bin/target_add.py stage "Farxiga"           # queue for a batch build
  python3 .ci/bin/target_add.py build                     # build everything staged into one snapshot
  python3 .ci/bin/target_add.py promote <run_id>          # flip a draft live
  python3 .ci/bin/target_add.py list                      # added/staged + the current live snapshot

Run host-side with the live universe + Max-plan session:
  doppler run -p dk-data-applications -c dev -- env CI_LIVE_UNIVERSE=1 python3 .ci/bin/target_add.py add "Eliquis"
"""
from __future__ import annotations
import argparse
import json
import os
import subprocess
import sys

from . import ci_lib as L
from . import discover

STAGING = L.ROOT / "run" / "discovered" / "staging.json"


# ── plumbing ─────────────────────────────────────────────────────────────────
def _run_py(script: str, *args: str, rerank: bool = False) -> int:
    """Run a bin/ script in a fresh process. [CWORK]: strip the metered model-API auth vars so ANY inline
    `claude -p` in a sub-stage (e.g. the not-yet-migrated earnings/deck callers) also uses the Max-plan
    session, not a metered key the ambient `doppler run` injected (the cowork.py scrub, applied at the
    subprocess boundary for callers cowork doesn't own yet). For the re-rank we force CI_LIVE_UNIVERSE=1
    (read the real universe, not fixtures) and UNSET DATABASE_URL so run.py does NOT auto-materialize at its
    tail — the orchestrator materializes a DRAFT explicitly and promotes only after the gate passes."""
    env = dict(os.environ)
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL"):
        env.pop(var, None)
    if rerank:
        env["CI_LIVE_UNIVERSE"] = "1"
        env["CI_RERANK"] = "1"                        # seed replacement-authority from the pin (no whole-universe re-acquire)
        env.setdefault("CI_NET_TIMEOUT", "25")       # bound every stage fetch — a dead socket GAPs, never hangs
        env.pop("DATABASE_URL", None)
    # MODULE form (`python -m ci.<mod>`) so the child's relative imports + PackContext resolve — running
    # the package file as a bare script would break `from . import …`.
    mod = script[:-3] if script.endswith(".py") else script
    return subprocess.run([sys.executable, "-m", f"ci.{mod}", *args], env=env).returncode


def _cowork():
    """Import cowork lazily so `list`/`promote` work even where the Claude CLI isn't on PATH."""
    from . import cowork
    return cowork


def _emit(rec: dict) -> str:
    return f"{rec.get('ticker') or '∅'} {rec.get('molecule')} [{rec.get('admission')}]"


# ── steps ────────────────────────────────────────────────────────────────────
def resolve(text: str) -> dict | None:
    """Step 1 — freeform → grain + identity via the company-resolver cowork agent, then VALIDATE the returned
    ticker against SEC's real filer list (only a real filer's financials can be substring-verified; an
    unvalidated ticker becomes '' → the drug is admitted GAP/unranked downstream). Drug-preferred tie-break is
    the agent's job; this only validates + GAP-guards. Returns the resolution, or None if cowork produced nothing."""
    cw = _cowork()
    res = cw.run("company-resolver", {"input_text": text}, schema="company-resolver.schema.json")
    if not res:
        return None
    tk = (res.get("ticker") or "").upper()
    index = discover._sec_tickers()                              # {TICKER: title}; {} when offline (can't validate)
    if tk and index and tk not in index:
        res["ticker"] = ""                                       # not a real filer → unlisted (honest GAP)
        res["status"] = "gap"
        res["reason"] = (res.get("reason") or "") + f" (ticker {tk} not in SEC filer list — unlisted)"
    res["ticker"] = (res.get("ticker") or "").upper()
    return res


def verify(res: dict) -> list[dict]:
    """Step 2 — live verification → admission records. Drug grain → discover_one for the single molecule;
    company grain → discover_company for the filer's cliff set. Cited-or-GAP throughout (discover stamps
    admission)."""
    grain = res.get("grain")
    tk = res.get("ticker") or ""
    if grain == "company":
        return discover.discover_company(tk, company=None)
    mols = res.get("molecules") or []
    if not mols:
        return []
    m = mols[0]
    return [discover.discover_one(tk, m["molecule"], m.get("brand"), m.get("ob_name"),
                                  m.get("therapeutic_area"), m.get("hq_country", "USA"), cik=res.get("cik"))]


def adversarial(keys: list[tuple]) -> list[str]:
    """The adversarial cowork pass (best-effort, Max-plan): ask gap-auditor to find any fabricated/uncited fact
    on the newly added target(s). GAP-safe — a None reply (cowork unavailable) is skipped; only a structured
    'issues/fabrications/orphans' finding blocks. The HARD guarantee is the deterministic target gate; this is
    the adversarial read on top of it."""
    cw = _cowork()
    uni = {discover.entry_key(m): m for m in L.read_json(discover.UNIVERSE_PATH).get("molecules", [])}
    fails = []
    for k in keys:
        row = uni.get((str(k[0]).upper(), discover._norm_mol(k[1])))
        if not row:
            continue
        verdict = cw.run("gap-auditor", {"target": row})
        if isinstance(verdict, dict):
            issues = verdict.get("fabrications") or verdict.get("issues") or verdict.get("orphans") or []
            if issues:
                fails.append(f"{_emit(row)}: gap-auditor flagged {len(issues)} issue(s): {str(issues[0])[:80]}")
    return fails


def target_gate() -> tuple[bool, list]:
    """The MANDATORY deterministic pre-promotion check (no network/no model API)."""
    from . import validate
    return validate.run_gate("target", L.load_config())


def materialize_draft() -> str | None:
    """Materialize a DRAFT (is_live=false) snapshot of the freshly re-ranked universe; returns its run_id."""
    from . import materialize
    _rc, run_id = materialize._materialize(draft=True)
    return run_id


def promote(run_id: str) -> bool:
    from . import materialize
    dsn = materialize._dsn()
    if not dsn or not run_id:
        print("promote: no DSN or run_id — skipping (build the DB first).")
        return False
    ok = materialize.promote(dsn, run_id)
    live = materialize.count_live(dsn)
    print(f"promote: {run_id} → live ({'ok' if ok else 'NOT FOUND'}); live snapshots now = {live}.")
    return ok and live == 1


def _deck_and_crm(keys: list[tuple], deck: bool, hubspot: bool) -> None:
    """Step 7 (opt-in) — the existing gated paths for the new target(s). CRM stays dry-run unless explicitly
    enabled. Best-effort; never blocks the run."""
    if deck:
        from . import stages
        uni = {discover.entry_key(m): m for m in L.read_json(discover.UNIVERSE_PATH).get("molecules", [])}
        for k in keys:
            row = uni.get((str(k[0]).upper(), discover._norm_mol(k[1])))
            if row:
                _run_py("decks_to_db.py", stages._tid(row))
    if hubspot:
        _run_py("sync_hubspot.py")                               # dry-run unless CI_HUBSPOT_ENABLE=1 + token


def _build(keys: list[tuple], review: bool, deck: bool, hubspot: bool) -> int:
    """Steps 4-7 for the given admitted keys: enrich → re-rank → materialize draft → gate (+adversarial) →
    promote (unless --review). Shared by `add` and `build`."""
    deep_top = int((L.load_config().get("discovery", {}) or {}).get("deep_enrich_top", 40))
    n_enr = discover.enrich_targets(discover.UNIVERSE_PATH, keys, deep_top=deep_top)
    print(f"enriched {n_enr} new target(s) (cowork, deep_top={deep_top}).")
    rc = _run_py("run.py", "rerank", rerank=True)    # scoped: skip whole-universe re-acquire stages; seed pins
    if rc != 0:
        print("re-rank (run.py all) failed — a per-stage gate stopped the DAG. Fix the cause and re-run.")
        return rc
    run_id = materialize_draft()
    ok, fails = target_gate()
    fails += adversarial(keys)
    if not ok or fails:
        print(f"target gate FAILED — snapshot '{run_id}' stays a DRAFT (not promoted):")
        for x in fails:
            print("  -", x)
        return 1
    if review:
        print(f"--review: built DRAFT snapshot '{run_id}' (verified, not live). Promote with "
              f"`target_add.py promote {run_id}`.")
    else:
        promote(run_id)
    _deck_and_crm(keys, deck, hubspot)
    return 0


# ── verbs ────────────────────────────────────────────────────────────────────
def verb_add(text: str, review: bool, deck: bool, hubspot: bool) -> int:
    res = resolve(text)
    if not res:
        print(f"add: could not resolve {text!r} (company-resolver returned nothing — is the Claude CLI on PATH?).")
        return 1
    print(f"resolved: grain={res.get('grain')} ticker={res.get('ticker') or '∅'} "
          f"status={res.get('status')} — {res.get('match_basis') or res.get('reason') or ''}")
    records = verify(res)
    if not records:
        print(f"add: nothing to add for {text!r} "
              f"({'no cliff-window molecules for this company' if res.get('grain') == 'company' else 'could not verify the drug'}).")
        return 0
    added, updated = discover.add_targets(records)
    for r in records:
        print("  admit:", _emit(r))
    print(f"admitted {added} new + updated {updated} existing target(s).")
    return _build([discover.entry_key(r) for r in records], review, deck, hubspot)


def verb_stage(text: str) -> int:
    res = resolve(text)
    if not res:
        print(f"stage: could not resolve {text!r}.")
        return 1
    records = verify(res)
    if not records:
        print(f"stage: nothing to add for {text!r}.")
        return 0
    discover.add_targets(records)                                # admit into the universe now (idempotent)
    queue = L.read_json(STAGING) if os.path.exists(STAGING) else {"staged": []}
    have = {(s["ticker"], s["molecule"]) for s in queue["staged"]}
    for r in records:
        k = (r["ticker"], r["molecule"])
        if k not in have:                                       # idempotent: one entry per key
            queue["staged"].append({"ticker": r["ticker"], "molecule": r["molecule"], "brand": r.get("brand"),
                                    "admission": r["admission"], "verification": ("verified" if r["admission"] == "ranked" else "gap")})
            have.add(k)
    L.write_json(STAGING, queue)
    print(f"staged {len(records)} target(s); queue now holds {len(queue['staged'])}. Run `build` to materialize.")
    return 0


def verb_build(review: bool, deck: bool, hubspot: bool) -> int:
    queue = L.read_json(STAGING) if os.path.exists(STAGING) else {"staged": []}
    staged = queue.get("staged", [])
    if not staged:
        print("build: staging queue is empty — nothing to build.")
        return 0
    keys = [(s["ticker"], s["molecule"]) for s in staged]
    rc = _build(keys, review, deck, hubspot)
    if rc == 0 and not review:
        L.write_json(STAGING, {"staged": []})                   # clear the queue on a successful promoted build
    return rc


def verb_promote(run_id: str) -> int:
    return 0 if promote(run_id) else 1


def verb_list() -> int:
    mols = L.read_json(discover.UNIVERSE_PATH).get("molecules", []) if os.path.exists(discover.UNIVERSE_PATH) else []
    admitted = [m for m in mols if "admission" in m]
    print(f"added targets ({len(admitted)}):")
    for m in sorted(admitted, key=lambda r: (r.get("admission"), r.get("ticker") or "")):
        src = (m.get("filing") or {}).get("accession") or m.get("gap_reason") or ""
        print(f"  {_emit(m):34} {m.get('company','')[:26]:26} {str(src)[:46]}")
    queue = (L.read_json(STAGING) if os.path.exists(STAGING) else {"staged": []}).get("staged", [])
    if queue:
        print(f"staged (awaiting build): {len(queue)}")
        for s in queue:
            print(f"  {s['ticker']} {s['molecule']} [{s.get('verification')}]")
    try:
        from . import materialize
        dsn = materialize._dsn()
        print(f"live snapshot: {materialize.live_run_id(dsn) if dsn else '(no DSN)'}")
    except Exception:
        pass
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="target_add.py", description="ci-target — add a target end-to-end through the harness")
    sub = ap.add_subparsers(dest="verb", required=True)
    for v in ("add", "stage"):
        p = sub.add_parser(v)
        p.add_argument("text", help="freeform: a drug ('Eliquis') or a company ('Vertex' / 'VRTX')")
        if v == "add":
            p.add_argument("--review", action="store_true", help="leave a DRAFT for manual promote")
            p.add_argument("--deck", action="store_true", help="also generate the client deck (gated)")
            p.add_argument("--hubspot", action="store_true", help="also sync CRM (dry-run unless CI_HUBSPOT_ENABLE=1)")
    pb = sub.add_parser("build")
    pb.add_argument("--review", action="store_true")
    pb.add_argument("--deck", action="store_true")
    pb.add_argument("--hubspot", action="store_true")
    pp = sub.add_parser("promote")
    pp.add_argument("run_id")
    sub.add_parser("list")
    a = ap.parse_args()
    if a.verb == "add":
        return verb_add(a.text, a.review, a.deck, a.hubspot)
    if a.verb == "stage":
        return verb_stage(a.text)
    if a.verb == "build":
        return verb_build(a.review, a.deck, a.hubspot)
    if a.verb == "promote":
        return verb_promote(a.run_id)
    if a.verb == "list":
        return verb_list()
    return 2


if __name__ == "__main__":
    sys.exit(main())
