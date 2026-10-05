"""ci — CLI entrypoint for the dkify Customer-Intelligence pack runtime.

  ci setup            # prerequisites: apply DB schema, check `claude` CLI, print provisioning guidance
  ci run [all|<id>|--resume|rerank]   # the gated, resumable DAG orchestrator
  ci selftest [--quick]               # anti-hallucination assertions over the fixtures (no net/secrets/DB)
  ci materialize [--draft|--promote <run_id>|--live]   # project the snapshot into Postgres
  ci acquire [discover|edgar|portfolio|orangebook] <TICKER>   # live data fetch (needs CI_LIVE_ACQUIRE + keys)
  ci enrich [<step>] [--force]        # agentic enrichment DAG (classify→epi/drugrev/…→buyers/successor→kol)
  ci discover [--all|<ticker>]        # assemble the live universe (SEC EDGAR + Orange Book; CI_LIVE_ACQUIRE)
  ci target add "<drug|company>" [--review --deck --hubspot] | stage | build | promote <run_id> | list
  ci deck [<target_id>... | --top N] [--pptx]  # generate + store client decks (HTML, optionally PPTX)
  ci gaps             # one-screen GAP / run-state brief (reads on-disk artifacts; DB-independent)
  ci verify <gate>    # run a single named gate (e.g. `ci verify market`)
  ci materialize [--draft|--promote <run_id>|--live]   # project the snapshot into Postgres
  ci export <ticker>  # cited structured JSON of a company's cliff drugs (client hand-off / audit)
  ci sync [--commit]  # push the World Model to HubSpot CRM (dry-run unless --commit + CI_HUBSPOT_ENABLE=1)
  ci dashboard ...    # Metabase boards (Cliff Map / Call List / Company Rollups) over the live snapshot
"""
from __future__ import annotations

import sys


def _cmd_setup(argv) -> int:
    import shutil
    from . import cowork, db, context

    print("ci setup — prerequisites")
    # 1. DB schema (idempotent; no-op if Postgres unreachable)
    rc = db.apply_schema()
    # 2. agentic runner: the claude cowork will start (CLAUDE_BIN, else PATH), at the version floor
    claude = shutil.which(cowork.CLAUDE)
    if claude:
        try:
            version = cowork.require_headless_version()
            print(f"  claude CLI: {claude} (Claude Code {version}; agentic stages use the Max-plan "
                  f"session, isolated from your personal Claude config)")
        except cowork.UnsupportedClaude as exc:
            print(f"  claude CLI: {claude} REFUSED: {exc}")
    elif context.env("ANTHROPIC_API_KEY"):
        print("  claude CLI: NOT on PATH — ANTHROPIC_API_KEY present (metered fallback; cowork prefers claude).")
    else:
        print("  claude CLI: NOT on PATH and no ANTHROPIC_API_KEY — agentic stages (acquire/deck) will GAP. "
              "Install `claude` or set ANTHROPIC_API_KEY for those; the deterministic DAG + selftest need neither.")
    # 3. provisioning guidance
    if not db.dsn():
        print("  Postgres: not resolved. Provision the shared DB:\n"
              "    dkify services up && dkify services provision\n"
              "  (or set CI_DB_* / DK_PG_*). The deterministic DAG runs fine without it (SQLite/file fallback).")
    else:
        print(f"  Postgres: resolved ({db.kind()}).")
    print("  next: `ci run all` then `ci serve`.")
    return rc


def _cmd_run(argv) -> int:
    from . import run
    return run.main(argv)


def _cmd_selftest(argv) -> int:
    from . import selftest
    # selftest reads sys.argv directly (--quick); keep argv visible to it.
    sys.argv = ["ci-selftest"] + argv
    return selftest.main()


def _cmd_materialize(argv) -> int:
    from . import materialize
    sys.argv = ["ci-materialize"] + argv
    return materialize.main()


def _cmd_acquire(argv) -> int:
    from . import acquire
    return acquire.main(argv)


def _cmd_enrich(argv) -> int:
    # The agentic enrichment orchestrator (classify → epi/drugrev/biologics/… → buyers/successor → kol),
    # each step resumable + pinned. Needs the `claude` CLI + network; no-ops cleanly without.
    from . import acquire_run
    return acquire_run.main(argv)


def _cmd_discover(argv) -> int:
    from . import discover
    sys.argv = ["ci-discover"] + argv
    return discover.main() or 0


def _cmd_target(argv) -> int:
    from . import target_add
    sys.argv = ["ci-target"] + argv
    return target_add.main()


def _cmd_export(argv) -> int:
    if not argv:
        print("usage: ci export <ticker>")
        return 2
    import subprocess
    return subprocess.run([sys.executable, "-m", "ci.export_company", *argv]).returncode


def _cmd_sync(argv) -> int:
    from . import sync_hubspot
    return sync_hubspot.main(argv)


def _render_pptx(tid) -> bool:
    import json
    from . import agentic_deck, render_agentic_pptx, context
    from . import ci_lib as L
    ao = context.resolve(L.load_config()["paths"]["analysis_out"])
    spec = ao / "decks" / f"AGENTIC_{tid}.json"
    if not spec.exists():
        print(f"  {tid}: no deck spec ({spec.name}) — generate the HTML deck first.")
        return False
    dossier = agentic_deck.build_dossier(tid) or {}
    tgt = dossier.get("target") or {}
    out = context.pack_root() / "outputs" / "decks" / f"{tid}.pptx"
    out.parent.mkdir(parents=True, exist_ok=True)
    render_agentic_pptx.render_pptx(json.loads(spec.read_text()), dossier, str(out),
                                    tgt.get("brand"), tgt.get("company"))
    print(f"  {tid}: PPTX → {out}")
    return True


def _cmd_deck(argv) -> int:
    from . import decks_to_db, context
    from . import ci_lib as L
    pptx = "--pptx" in argv
    if "--top" in argv:
        i = argv.index("--top")
        n = int(argv[i + 1]) if len(argv) > i + 1 else 10
        import json
        ao = context.resolve(L.load_config()["paths"]["analysis_out"])
        T = json.loads((ao / "targets.json").read_text())
        ids = [t["target_id"] for t in T[:n]]
    else:
        ids = [a for a in argv if not a.startswith("--")]
    if not ids:
        print("usage: ci deck <target_id>... | --top N  [--pptx]")
        return 2
    ok = sum(decks_to_db.store(tid) for tid in ids)
    if pptx:
        for tid in ids:
            _render_pptx(tid)
    print(f"ci deck: {ok}/{len(ids)} client decks generated + stored"
          + (" (+ PPTX)" if pptx else "") + ".")
    return 0 if ok == len(ids) else 1


def _cmd_gaps(argv) -> int:
    from . import status_brief
    return status_brief.main()


def _cmd_verify(argv) -> int:
    from . import validate
    if not argv:
        print("usage: ci verify <gate>   (e.g. ci verify market | ranking | lineage | target)")
        print("       available gates:", ", ".join(sorted(validate.GATES)))
        return 2
    return validate.main(["--gate", argv[0]])


def _cmd_dashboard(argv) -> int:
    # metabase.py is owned by a later workstream — import lazily/guarded so this CLI still loads.
    try:
        from . import metabase  # type: ignore
    except Exception as e:
        print(f"ci dashboard: metabase runtime not available yet ({type(e).__name__}). "
              "This subcommand is provided by a later workstream.")
        return 1
    fn = getattr(metabase, "main", None)
    if fn is None:
        print("ci dashboard: metabase module present but exposes no main().")
        return 1
    try:
        return fn(argv)
    except TypeError:
        sys.argv = ["ci-dashboard"] + list(argv)
        return fn()


_COMMANDS = {
    "setup": _cmd_setup,
    "run": _cmd_run,
    "selftest": _cmd_selftest,
    "materialize": _cmd_materialize,
    "acquire": _cmd_acquire,
    "enrich": _cmd_enrich,
    "discover": _cmd_discover,
    "target": _cmd_target,
    "deck": _cmd_deck,
    "export": _cmd_export,
    "sync": _cmd_sync,
    "gaps": _cmd_gaps,
    "verify": _cmd_verify,
    "dashboard": _cmd_dashboard,
}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        print("commands:", ", ".join(_COMMANDS))
        return 0
    cmd, rest = argv[0], argv[1:]
    fn = _COMMANDS.get(cmd)
    if fn is None:
        print(f"ci: unknown command {cmd!r}. Commands: {', '.join(_COMMANDS)}")
        return 2
    return fn(rest)


if __name__ == "__main__":
    sys.exit(main())
