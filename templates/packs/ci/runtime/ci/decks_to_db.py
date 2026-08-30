"""decks_to_db.py — generate the OUTWARD-FACING client deck (via the single agentic generator), gate it,
and persist it: a standalone HTML file under `.dk-ci/outputs/decks/` (openable / shareable) and the live
Postgres snapshot (`ci.artifact` as `deck_<id>`, so Metabase / downstream can reference it).

Generation runs on the harness (where the cowork `claude -p` lives). No serving layer: the deck is a file
+ a DB artifact — the agent (`/ci.deck`) drives it, humans open the HTML or view the boards in Metabase.

  ci deck bmy_apixaban     # one
  ci deck --top 10         # the top N
"""
from __future__ import annotations
import json
import sys

from . import ci_lib as L
from . import context

from . import materialize as M # reuse its project-DB DSN resolver


def store(target_id, regenerate=True):
    from . import agentic_deck
    from . import validate # the deck gate (008)
    ao = context.resolve(L.load_config()["paths"]["analysis_out"])
    html_path = ao / "decks" / f"AGENTIC_{target_id}.html"

    def _gen():
        return agentic_deck.generate(target_id)            # the single deck-generation path

    if regenerate or not html_path.exists():
        if not _gen():
            print(f"  {target_id}: generation produced no deck — skipped.")
            return False
    # GATE → regenerate ONCE on fail → re-GATE (mirrors run.py's stage protocol). Only a clean deck is
    # stored; a deck that still leaks a KILL_LIST token after a re-render is REFUSED, never shipped.
    ok, html, fails = validate.gate_deck_once(html_path.read_text, _gen)
    if not ok:
        print(f"  {target_id}: deck still fails the gate after one re-render — refusing to store.")
        for x in fails:
            print("     -", x)
        return False
    # 1. Stable, shareable HTML file under the pack's outputs/ (committed in a private repo; opened directly).
    out = context.pack_root() / "outputs" / "decks" / f"{target_id}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    # 2. The live Postgres snapshot, so the boards / downstream can reference the deck (SQLite/file fallback
    #    is fine — the HTML file above is the canonical deliverable either way).
    dsn = M._dsn()
    if not dsn:
        print(f"  {target_id}: client deck → {out} (no live DB — stored as a file only).")
        return True
    import psycopg
    with psycopg.connect(dsn) as conn, conn.cursor() as c:
        c.execute("select id from ci.snapshot where is_live order by created_at desc, id desc limit 1")
        row = c.fetchone()
        if not row:
            print(f"  {target_id}: client deck → {out} (no live snapshot — run `ci materialize` to store in the DB).")
            return True
        c.execute("insert into ci.artifact (snapshot_id, name, body) values (%s,%s,%s) "
                  "on conflict (snapshot_id, name) do update set body = excluded.body",
                  (row[0], f"deck_{target_id}", json.dumps({"html": html, "target_id": target_id})))
        conn.commit()
    print(f"  {target_id}: client deck → {out} + live snapshot (ci.artifact deck_{target_id}).")
    return True


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--top" in args:
        n = int(args[args.index("--top") + 1]) if len(args) > args.index("--top") + 1 else 10
        T = json.loads((L.PROJECT / L.load_config()["paths"]["analysis_out"] / "targets.json").read_text())
        ids = [t["target_id"] for t in T[:n]]
    else:
        ids = [a for a in args if not a.startswith("--")]
    ok = sum(store(tid) for tid in ids)
    print(f"decks_to_db: {ok}/{len(ids)} client decks generated + stored in the live snapshot.")
