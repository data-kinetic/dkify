"""`dkify ground status` (#710, FR-028) and `dkify model init|render|show` (#711, FR-029), mechanical first steps.

Grounding notes, `.dk/ground/<area>.md`: a fact is a bullet whose sources end it in a bracket (other lines are prose),
  - <fact> [src: path/a.py, path/b/ @ <sha>]     repo-relative paths (a `::symbol` suffix is ignored), checked at <sha>
  - <fact> [probe: tests/fixtures/x.json @ <sha>]  an external fact, proved by that fixture
It is stale when `git diff <sha> HEAD -- <paths>` names a file, unverifiable when the sha is missing or unknown.

Product model, `.dk/model/<area>/<name>.md`, id `<area>/<name>`: free text plus `**Cites**: path, path` (the code
behind the node) and `**Tests**: path::name, ...` (each must be a file that holds `name`). `.dk/model/INDEX.md` is generated between dk:generated markers.
A spec cites a node as `[model: <area>/<name>]` (the slash is required: `[model:mid]` is a lane). check's model leg (findings) fails on a stale or hand-edited index and
a node whose cited code changed since the merge-base with the default branch (or in the working tree) while it did not;
it warns when a spec on another local or remote-tracking `NNN-*` branch cites a node this feature (the active one, or any whose spec the change touches) cites (offline: no fetch). `model show` names the spec that last changed each node.
"""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

from dkify import emit, paths

FACT = re.compile(r"^\s*[-*]\s+(.*?)\s*\[(src|probe):\s*([^\]@]*?)\s*(?:@\s*([^\]\s]*)\s*)?\]\s*$")
START, END = "<!-- dk:generated:start -->", "<!-- dk:generated:end -->"
CITE = re.compile(r"\[model:\s*([\w.-]+/[\w./-]+)\]")  # a node id has a slash: `[model:mid]` is a task lane
EXAMPLE = "# Example node\n\nWhat it does, for whom, and its invariants: replace it with a real node.\n\n**Cites**: \n**Tests**: \n"
README = "# Product model\n\nOne node per user-visible behaviour: `.dk/model/<area>/<name>.md`, id `<area>/<name>`. " \
         "Free text says what it does, for whom, and its invariants; `**Cites**: path, dir/` names the code behind " \
         "it and `**Tests**: path::name` the tests that hold it. Specs cite nodes as `[model: <area>/<name>]`. " \
         "`dkify model render` rewrites INDEX.md; `dkify check` fails when cited code changes without its node.\n"


def facts(project: Path, area: str | None = None) -> list[dict]:
    out = []
    for note in sorted((project / ".dk" / "ground").glob(f"{area or '*'}.md")):
        rec: dict = {"area": note.stem, "facts": 0, "stale": [], "unverifiable": []}
        for n, line in enumerate(note.read_text(errors="replace").splitlines(), 1):
            if not (m := FACT.match(line)):
                continue
            srcs = [s.split("::")[0].strip() for s in m.group(3).split(",") if s.split("::")[0].strip()]
            sha, row = m.group(4) or "", {"line": n, "fact": m.group(1), "kind": m.group(2), "paths": srcs, "sha": m.group(4)}
            diff = paths.git(project, "diff", "--name-only", sha, "HEAD", "--", *srcs) \
                if re.fullmatch(r"[0-9a-fA-F]{4,40}", sha) and srcs else None
            rec["facts"] += 1
            if diff is None or diff.strip():
                rec["unverifiable" if diff is None else "stale"].append(row)
        out.append(rec)
    return out


def cmd_ground(args: argparse.Namespace) -> int:
    project = paths.require_project()
    if not (project / ".dk" / "ground").is_dir():
        emit.result({"areas": []}, "no .dk/ground/: nothing to check")
        return 3
    if args.area and not (project / ".dk" / "ground" / f"{args.area}.md").is_file():
        emit.event("error", f"no .dk/ground/{args.area}.md", log=False)
        return 2
    areas = facts(project, args.area)
    lines = [f"{kind.upper():<12} {r['area']}.md:{f['line']}  {f['fact']}  ({', '.join(f['paths'])} @ {f['sha']})"
             for r in areas for kind in ("stale", "unverifiable") for f in r[kind]]
    stale = sum(len(r["stale"]) for r in areas)
    emit.result({"areas": areas}, "\n".join([*lines, f"dkify ground status: {sum(r['facts'] for r in areas)} fact(s) in "
                f"{len(areas)} area(s), {stale} stale, {sum(len(r['unverifiable']) for r in areas)} unverifiable"]))
    return 1 if stale else 0


def _field(text: str, key: str) -> list[str]:
    m = re.search(rf"^\*\*{key}\*\*:[ \t]*(.*)$", text, re.M)
    return [v.strip() for v in (m.group(1) if m else "").split(",") if v.strip()]


def nodes(project: Path, area: str | None = None) -> dict[str, dict]:
    return {f"{f.parent.name}/{f.stem}": {"path": f.relative_to(project).as_posix(), "cites": _field(t, "Cites"),
                                          "tests": _field(t, "Tests")}
            for f in sorted((project / ".dk" / "model").glob(f"{area or '*'}/*.md")) for t in [f.read_text(errors="replace")]}


def index(project: Path, old: str) -> str:
    rows = "".join(f"| `{i}` | {', '.join(f'`{c}`' for c in n['cites'])} | {', '.join(f'`{t}`' for t in n['tests'])} |\n"
                   for i, n in nodes(project).items())
    block = f"{START}\n| node | cites | tests |\n|---|---|---|\n{rows}{END}"
    if START in old and END in old.split(START, 1)[1]:
        return old.split(START, 1)[0] + block + old.split(START, 1)[1].split(END, 1)[1]
    return f"# Product model index\n\nGenerated by `dkify model render`: edit the nodes, not this table.\n\n{block}\n"


def findings(project: Path) -> tuple[list[str], list[str]]:
    from dkify import features, tags

    ipath, fails, warns = project / ".dk" / "model" / "INDEX.md", [], []
    old = ipath.read_text() if ipath.is_file() else ""
    if old != index(project, old):
        fails.append(".dk/model/INDEX.md is stale or hand-edited: run `dkify model render`")
    changed = set(tags.changed_files(project))
    for nid, n in nodes(project).items():
        hit = sorted(c for c in changed if any(c == p.rstrip("/") or c.startswith(p.rstrip("/") + "/") for p in n["cites"]))
        if hit and n["path"] not in changed:
            fails.append(f"{nid}: its cited code changed ({', '.join(hit)}) but {n['path']} did not")
        fails += [f"{nid}: **Tests** names {t}, which is not there" for t in n["tests"]
                  if not (f := project / t.split("::")[0]).is_file() or t.partition("::")[2] not in f.read_text(errors="replace")]
    # the active feature, and every feature whose spec this change touches (CI checks out a detached merge ref)
    mine = {features.active(project)} | {c.split("/")[2] for c in changed if re.match(r"\.dk/specs/[^/]+/", c)}
    ids = {i: f for f in sorted(filter(None, mine)) if (s := project / ".dk" / "specs" / f / "spec.md").is_file()
           for i in CITE.findall(s.read_text(errors="replace"))}
    refs = (paths.git(project, "for-each-ref", "--format=%(refname:short)\t%(symref)", "refs/heads", "refs/remotes") or "") if ids else ""
    for ref, sym in (line.split("\t") for line in refs.splitlines()):
        if sym or not re.fullmatch(r"\d{3}-[\w.-]+", feat := ref.rsplit("/", 1)[-1]) or feat in mine:
            continue
        theirs = set(CITE.findall(paths.git(project, "show", f"{ref}:.dk/specs/{feat}/spec.md") or ""))
        warns += [f"[model: {i}] is cited by {ids[i]} on {paths.current_branch(project) or 'HEAD'} and by {feat} on {ref}"
                  for i in sorted(ids.keys() & theirs)]
    return fails, warns


def cmd_model(args: argparse.Namespace) -> int:
    from dkify import stage

    project = paths.require_project()
    model = project / ".dk" / "model"
    if args.action == "init":
        if model.exists():
            emit.event("error", ".dk/model/ already exists: nothing initialised", log=False)
            return 2
        tmp = project / ".dk" / f".model.{os.getpid()}.tmp"
        (tmp / "example").mkdir(parents=True)
        (tmp / "README.md").write_text(README)
        (tmp / "example" / "node.md").write_text(EXAMPLE)
        os.replace(tmp, model)
        stage.write_atomic(model / "INDEX.md", index(project, ""))
        emit.event("model_init", "created .dk/model/ (README.md, example/node.md, INDEX.md)", path=str(model))
        return 0
    if not model.is_dir():
        emit.event("error", "no .dk/model/: run `dkify model init`", log=False)
        return 2
    if args.action == "render":
        old = (model / "INDEX.md").read_text() if (model / "INDEX.md").is_file() else ""
        new = index(project, old)
        if not args.check and new != old:
            stage.write_atomic(model / "INDEX.md", new)
            emit.event("model_render", "rewrote .dk/model/INDEX.md", path=str(model / "INDEX.md"))
        emit.result({"stale": new != old, "check": args.check}, "INDEX.md " + ("is stale or hand-edited" if new != old else "is current"))
        return 1 if args.check and new != old else 0
    rows = [{"id": i, **n, "last": log[0].strip() or "uncommitted",  # the last commit's files name the spec that made it
             "spec": next((m[1] for p in log[1:] if (m := re.match(r"\.dk/specs/(\d{3}-[^/]+)/", p))), None)}
            for i, n in nodes(project, args.area).items()
            for log in [(paths.git(project, "log", "-1", "--format=%h %s", "--name-only", "--full-diff", "--", n["path"]) or "\n").split("\n")]]
    emit.result({"nodes": rows}, "\n".join([*(f"{r['id']}  [{r['last']}]  spec: {r['spec'] or 'not recorded'}  cites: {', '.join(r['cites']) or '-'}  tests: "
                                              f"{', '.join(r['tests']) or '-'}" for r in rows), f"{len(rows)} node(s)"]))
    return 0


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("ground", help="grounding notes (.dk/ground/<area>.md): facts tied to the commit they were checked at")
    gs = p.add_subparsers(dest="action", required=True)
    s = gs.add_parser("status", help="list stale and unverifiable facts; exit 1 if any is stale, 3 with no .dk/ground/")
    s.add_argument("area", nargs="?", help="one area (.dk/ground/<area>.md); default every area")
    p.set_defaults(fn=cmd_ground)
    p = sub.add_parser("model", help="product model (.dk/model/<area>/<name>.md): nodes citing the code behind them")
    ms = p.add_subparsers(dest="action", required=True)
    p.set_defaults(fn=cmd_model)
    ms.add_parser("init", help="create .dk/model/ with a README, an example node and INDEX.md")
    r = ms.add_parser("render", help="regenerate .dk/model/INDEX.md from the nodes")
    r.add_argument("--check", action="store_true", help="write nothing; exit 1 if INDEX.md is stale or hand-edited")
    s = ms.add_parser("show", help="each node with the commit that last changed it")
    s.add_argument("area", nargs="?", help="one area (.dk/model/<area>/); default every area")
