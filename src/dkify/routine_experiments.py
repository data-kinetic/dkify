"""dk-routine-experiments (dk#724): turn named evidence into proposed experiments, by one PR.

The agent does the thinking: the `/dk-routine-experiments` skill reads the evidence (a revert, a red gate, a routine
finding, a drifting eval) and writes its proposals to `.dk/runs/evals/proposals.json` (or `proposals.json` under
`--from DIR`). This routine verifies them and writes the ones that pass as `state = "proposed"` experiment files
under `.dk/evals/experiments/`, all in one PR, the next free id each. It refuses a proposal

- with no named `evidence` (an issue, a PR, a run or a finding: words alone are not evidence);
- that fails `evals.check_experiment`, or names a suite that does not exist;
- that repeats a failed or shelved experiment (same subject and variant) without a `change` saying what is different;
- that duplicates a proposed or running experiment (same subject and variant);
- past the cap: `[routines.budget] experiments` (USD per day) bounds the sum of the `budget_usd` of everything
  proposed today: experiments already on the branch with `proposed = <today>` count first, then this run's.

Each refusal is recorded as a `pr.open` action with outcome `refused` and its reason, so the digest shows it.
`--from DIR` also reads `issues.json` and `heads.json` and records an opened PR in `opened.json`. [NSHLL] [NOLOG]
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

from dkify import emit, evals, routine, routine_evals, routine_file

NAME = "experiments"
BRANCH = "routine/experiments-"
EVIDENCE = re.compile(r"(#\d+|https?://\S+|\b[0-9a-f]{7,40}\b|\.dk/\S+|run[ :-]\S+|finding[ :-]\S+)", re.I)
FIELDS = ("proposed", "hypothesis", "evidence", "subject", "variant", "suite", "metric", "margin", "budget_usd",
          "deadline")


def proposals(project: Path, source_dir: Path | None) -> list[dict]:
    path = (source_dir / "proposals.json") if source_dir else evals.results_path(project).parent / "proposals.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise routine.RoutineError(f"{path.name} is not JSON ({exc.msg})", 2) from None
    return [p for p in data if isinstance(p, dict)] if isinstance(data, list) else []


def _key(exp: dict) -> tuple[str, str]:
    s = exp.get("subject") or {}
    return f"{s.get('kind')}:{s.get('name')}", str(exp.get("variant"))


def slug(text: str) -> str:
    words = re.findall(r"[a-z0-9]+", text.lower())[:6]
    return "-".join(words) or "experiment"


def next_id(existing: list[dict]) -> int:
    ids = [int(m.group(1)) for e in existing if (m := re.match(r"^(\d+)", Path(e["path"]).stem))]
    return max(ids, default=0) + 1


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    return json.dumps(str(value))


def render(exp: dict) -> str:
    s = exp["subject"]
    lines = [f'id = "{exp["id"]}"']
    lines += [f"{k} = {_toml_value(exp[k])}" for k in FIELDS if k != "subject"]
    lines.append(f'subject = {{ kind = {json.dumps(s["kind"])}, name = {json.dumps(s["name"])} }}')
    if exp.get("change"):
        lines.append(f"change = {_toml_value(exp['change'])}")
    lines.append('state = "proposed"')
    return "\n".join(lines) + "\n"


def proposed_today(existing: list[dict], today: str) -> float:
    """What experiments already proposed on `today` (their `proposed` date) took from the day's cap."""
    total = 0.0
    for e in existing:
        if str(e.get("proposed", ""))[:10] == today:
            try:
                total += float(e.get("budget_usd") or 0)
            except (TypeError, ValueError):
                continue
    return total


def screen(project: Path, items: list[dict], cap: float,
           today: str | None = None) -> tuple[list[dict], list[tuple[dict, str]]]:
    """(accepted proposals with their new id and path, [(refused proposal, why)])."""
    today = today or time.strftime("%Y-%m-%d", time.gmtime())
    existing = evals.experiments(project)
    suites = set(evals.suites(project))
    by_key: dict[tuple[str, str], list[dict]] = {}
    for e in existing:
        by_key.setdefault(_key(e), []).append(e)
    accepted, refused, spent, n = [], [], proposed_today(existing, today), next_id(existing)
    for p in items:
        exp = {k: p.get(k) for k in (*FIELDS, "change")}
        exp["proposed"] = today
        exp["id"], exp["state"] = f"{n:03d}", "proposed"
        if not EVIDENCE.search(str(exp.get("evidence") or "")):
            refused.append((p, "no-named-evidence"))
            continue
        problems = evals.check_experiment(exp)
        if problems:
            refused.append((p, "check: " + "; ".join(problems)))
            continue
        if exp["suite"] not in suites:
            refused.append((p, f"no-suite {exp['suite']}"))
            continue
        before = by_key.get(_key(exp), [])
        if any(e.get("state") in ("proposed", "running") for e in before):
            refused.append((p, "duplicate-of-open-experiment"))
            continue
        if any(e.get("state") in ("failed", "shelved") for e in before) and not str(exp.get("change") or "").strip():
            refused.append((p, "repeats-a-failed-experiment-without-a-change"))
            continue
        cost = float(exp.get("budget_usd") or 0)
        if spent + cost > cap:
            refused.append((p, "budget-cap"))
            continue
        spent += cost
        exp["path"] = f".dk/evals/experiments/{exp['id']}-{slug(str(exp['hypothesis']))}.toml"
        accepted.append(exp)
        by_key.setdefault(_key(exp), []).append(exp)
        n += 1
    return accepted, refused


def run_experiments(project: Path, repo: str, source_dir: Path | None = None, dry_run: bool = False) -> routine.Run:
    gh = routine_evals.GitHub(project, repo, source_dir)

    def work(run: routine.Run) -> None:
        items = proposals(project, source_dir)
        run.sources.append({"name": "proposals", "status": "ok", "detail": f"{len(items)} proposed"})
        accepted, refused = screen(project, items, routine_evals.cap(project, "experiments"))
        for p, why in refused:
            routine.append_action(run, "pr.open", slug(str(p.get("hypothesis") or "")), "experiment-proposed",
                                  "refused", why)
        if not accepted:
            return

        def edit(tree: Path) -> list[str]:
            for exp in accepted:
                path = tree / exp["path"]
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                tmp.write_text(render(exp), encoding="utf-8")
                tmp.replace(path)
            return [exp["path"] for exp in accepted]

        listing = "\n".join(f"- `{Path(e['path']).stem}`: {e['hypothesis']} (evidence: {e['evidence']}; "
                            f"${e['budget_usd']}, by {e['deadline']})" for e in accepted)
        routine_evals.open_pr(project, run, gh, BRANCH, "experiment-proposed", edit,
                              f"evals: propose {len(accepted)} experiment(s)",
                              "`dk-routine-experiments` proposes, each from named evidence:\n\n" + listing +
                              "\n\nMerging this sets them `proposed`; a person moves one to `running`.")

    return routine_file.run_routine(project, NAME, repo, work, dry_run)


def cmd(project: Path, args: argparse.Namespace) -> int:
    source_dir = Path(args.source_dir).resolve() if args.source_dir else None
    run = run_experiments(project, args.repo or routine._repo(project), source_dir, args.dry_run)
    emit.result(run.record(), routine._human(run))
    refusals_only = all(a["outcome"] == "refused" and a["kind"] == "pr.open" and a["cause"] == "experiment-proposed"
                        for a in run.actions if a["outcome"] in ("failed", "refused"))
    return 0 if refusals_only and not any(a["outcome"] == "failed" for a in run.actions) else 1
