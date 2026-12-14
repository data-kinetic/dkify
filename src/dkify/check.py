"""`dkify check`: the CI entry. One table of legs, each PASS, FAIL or SKIP. Fails closed.

  config   parses; unknown keys are warnings
  sync     `sync --check`; with commit_renders = false only on committed renders (#760: .codex/hooks.json always is);
           beside a dkify 3.x install nothing is compared and the row points at UPGRADING.md
  tags     every active tag over the whole tree at severity error; "no runnable checks"
           is a FAIL once any tag is active, and so is no active tag, unless
           check.require_tags = false (then a SKIP): a CI run that enforced nothing never passes
  graph    `graph check` for every feature, when the graph module is installed
  harness  `harness verify`, when the harness module is installed
  guardrails  feature 022 (FR-005, FR-006): a workflow under .github/workflows that retries a job, marks a required job
           continue-on-error, filters a gate workflow by path, or merges on a check that may not be the branch head fails
           naming file and line (a `# ladder: <id>` on the line is an exception when .dk/ci/ladder.json has the id); a
           quarantine marker in a test (`quarantine #<issue> until <date>`) past its date fails naming test and issue
  model    SKIP without .dk/model/; else ground.findings (#711): a stale INDEX.md or a node whose cited code
           changed without it or a **Tests** entry that is not there fails, another branch's spec citing a node this one cites is a warning

Any leg that raises is a FAIL. Exit 0 only when no leg failed. The config leg also fails when a key holds a
value it cannot take (config.CHOICES, config.types): whatever reads that key stops, so CI must not pass.
"""

from __future__ import annotations

import argparse
import importlib
import os
import re
import traceback
from pathlib import Path

from dkify import emit, paths


def _leg(name: str, status: str, detail: str = "", **data: object) -> dict:
    return {"leg": name, "status": status, "detail": detail, **data}


def leg_config(project: Path, state: dict) -> dict:
    from dkify import config

    try:
        state["cfg"] = config.load(project)[0]
    except config.ConfigError as exc:
        return _leg("config", "FAIL", str(exc))
    unknown = config.unknown_keys(project)
    for key in unknown:
        emit.warn(f"unknown config key {key}")
    if wrong := config.wrong_values(project):  # a misspelt mode is none of them: whatever reads it stops
        return _leg("config", "FAIL", "; ".join(wrong), unknown=unknown, wrong=wrong)
    return _leg("config", "PASS", f"{len(unknown)} unknown key(s) (warning)" if unknown else "", unknown=unknown)


def leg_sync(project: Path, state: dict) -> dict:
    from dkify import scaffold

    # beside a real 3.x install (never an app's own manifest.json, #733) `sync` writes nothing: the row points at the migration
    live_3x = "a dkify 3.x install is still here (.dk/manifest.json): migrate it first, see UPGRADING.md " \
              "(`python3 scripts/archive/adopt_3x.py` in a dkify checkout)" if paths.live_3x(project) else ""
    if paths.git(project, "rev-parse", "--is-inside-work-tree") is None:
        return _leg("sync", "SKIP", "not a git checkout: nothing committed to compare" + (live_3x and f"; {live_3x}"))
    tx = scaffold.Transaction(project, dry_run=True)
    code = 1 if live_3x else scaffold.sync(project, check=True, quiet=True, tx=tx, listed=False)
    changed = [rel for _, rel in tx.changes if rel != scaffold.SYNC_RECORD]
    drift = [] if live_3x else scaffold.source_drift(project)
    if not state["cfg"].get("commit_renders") and not live_3x:  # renders a CI checkout lacks are no drift
        changed = (paths.git(project, "ls-files", "--", *changed) or "").split() if changed else []
        code = int(bool(changed))
    if drift:
        code = 1
    detail = ""
    if code:
        parts = []
        if live_3x:
            parts.append(live_3x)
        if drift:
            parts.append("sources drifted: " + "; ".join(drift))
        if changed:
            parts.append("renders drifted: run `dkify sync`: " + ", ".join(changed))
        detail = "; ".join(parts) or "sync failed"
    return _leg("sync", "PASS" if code == 0 else "FAIL", detail)


def leg_tags(project: Path, state: dict) -> dict:
    from dkify import config, tags

    loaded, problems = tags.load(state["cfg"], strict=False)
    if problems:
        return _leg("tags", "FAIL", "; ".join(problems))
    active = [t for t in loaded if t["active"] and t["severity"] == "error"]
    if not active and config.get(state["cfg"], "check.require_tags") is False:
        return _leg("tags", "SKIP", "no active error-severity tags (check.require_tags = false)")
    if not active:
        return _leg("tags", "FAIL", "no active error-severity tag, so no tag ran: add or activate one (`dkify tag "
                    "list`), or set check.require_tags = false if this project has none on purpose")
    results = tags.run(project, state["cfg"], severity="error")
    code = tags.exit_code(results)
    violations = [v for r in results for v in r["violations"]]
    state["violations"] = violations
    if code == 3:
        return _leg("tags", "FAIL", "active tags but no runnable checks (manual-only is not enforcement)")
    counts = {s: sum(r["status"] == s for r in results) for s in ("PASS", "FAIL", "SKIP")}
    detail = f"{counts['PASS']} pass, {counts['FAIL']} fail, {counts['SKIP']} skip"
    return _leg("tags", "FAIL" if code else "PASS", detail, violations=violations)


def _optional(module: str) -> object | None:
    try:
        return importlib.import_module(f"dkify.{module}")
    except ModuleNotFoundError as exc:
        if exc.name == f"dkify.{module}":
            return None
        raise  # the module exists but is broken: fail closed


def _failed(outcome: object) -> bool:
    """A module's answer: an exit code, a bool ok, or a list of findings with severities."""
    if isinstance(outcome, bool):
        return not outcome
    if isinstance(outcome, int):
        return outcome != 0
    if isinstance(outcome, dict):
        if "ok" in outcome:
            return not outcome["ok"]
        outcome = outcome.get("findings", [])
    if isinstance(outcome, (list, tuple)):
        return any(str((f.get("severity") if isinstance(f, dict) else getattr(f, "severity", "")) or "").lower()
                   in ("error", "critical", "high") for f in outcome)
    return outcome is not None


def leg_graph(project: Path, state: dict) -> dict:
    from dkify import features

    graph = _optional("graph")
    if graph is None:
        return _leg("graph", "SKIP", "graph module not installed")
    fn = getattr(graph, "check", None)
    if not callable(fn):
        return _leg("graph", "FAIL", "dkify.graph has no check(project, feature)")
    names = features.all_features(project)
    if not names:
        return _leg("graph", "SKIP", "no features")
    bad = [name for name in names
           if (features.specs_dir(project) / name / "tasks.md").is_file() and _failed(fn(project, name))]
    return _leg("graph", "FAIL" if bad else "PASS", f"failed: {', '.join(bad)}" if bad else f"{len(names)} feature(s)")


def leg_harness(project: Path, state: dict) -> dict:
    harness = _optional("harness")
    if harness is None:
        return _leg("harness", "SKIP", "harness module not installed")
    fn = getattr(harness, "verify", None)
    if not callable(fn):
        return _leg("harness", "FAIL", "dkify.harness has no verify(project)")
    out = fn(project)
    # verify() nests its verdicts as lowercase check statuses (#721, #722): fail on any, as `dkify harness verify` does
    bad = []
    if isinstance(out, (list, tuple)):
        for r in out:
            if not isinstance(r, dict):
                continue
            for c in r.get("checks", []):
                if str(c.get("status")).lower() == "fail":
                    msg = str(c.get("message") or c.get("detail") or "").strip()
                    bad.append(f"{r.get('harness')}: {c.get('id')}" + (f" ({msg})" if msg else ""))
    return _leg("harness", "FAIL" if bad or _failed(out) else "PASS", f"failed: {'; '.join(bad)}" if bad else "")


def leg_model(project: Path, state: dict) -> dict:
    from dkify import ground

    if not (project / ".dk" / "model").is_dir():
        return _leg("model", "SKIP", "no .dk/model/")
    fails, warns = ground.findings(project)
    for w in warns:
        emit.warn(w)
    return _leg("model", "FAIL" if fails else "PASS", "; ".join(fails or warns), failures=fails, warnings=warns)


_TESTS = ("test_*.py", "*_test.py", "*.test.ts", "*.test.js", "*_test.go")
_SKIP = {".git", ".dk", ".venv", "node_modules", "__pycache__"}


# ----------------------------------------------------------------------------- guardrails (feature 022; research R4)

REQUIRED_JOBS = ("replay",)   # the job the ruleset requires on every PR and queue entry; `check.required_jobs` overrides
RETRY_ACTIONS = re.compile(r"^\s*-?\s*uses:\s*[^\s#]*\b(retry|wretry)[^\s#]*", re.I)
RETRY_KEY = re.compile(r"^\s+(retry|retries|attempts|max_attempts|max-attempts):\s*\S")
CONTINUE = re.compile(r"^(\s+)continue-on-error:\s*true\b")
PATHS = re.compile(r"(?:^|[\s{,])paths(-ignore)?:")
TOP = re.compile(r"^(?:\"([A-Za-z_][\w-]*)\"|'([A-Za-z_][\w-]*)'|([A-Za-z_][\w-]*)):")
BLOCK_SCALAR = re.compile(r":\s*[|>][-+]?\s*$")
STALE_MERGE = re.compile(r"\bgh\s+pr\s+merge\b|/pulls/[^/\s]+/merge\b")
HEAD_SAFE = re.compile(r"--auto\b|--match-head-commit\b")
LADDER_EXCEPTION = re.compile(r"#\s*ladder:\s*([\w-]+)")
QUARANTINE = re.compile(r"quarantine #(\d+) until (\d{4}-\d{2}-\d{2})")
TEST_NAME = re.compile(r"def (test\w*)\s*\(|\b(?:it|test|describe)(?:\.skip|\.only)?\(\s*['\"`]([^'\"`]+)")
TEST_FILES = _TESTS + ("*.test.mjs", "*.test.cjs", "*.test.tsx", "*.spec.ts", "*.spec.js", "*.spec.mjs")
FIXTURE_DIRS = {"fixtures", "fixture", "__snapshots__", "vendor"}


def _ladder_ids(project: Path) -> set[str]:
    import json

    path = project / ".dk" / "ci" / "ladder.json"
    if not path.is_file():
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return set()
    return {str(c.get("id")) for c in data.get("changes", []) if isinstance(c, dict) and c.get("id")}


def _strip_comment(line: str) -> str:
    """The line without a trailing `# …`; a `#` inside single or double quotes is kept (each quote tracked on its own)."""
    single = double = False
    for i, ch in enumerate(line):
        if ch == "'" and not double:
            single = not single
        elif ch == '"' and not single:
            double = not double
        elif ch == "#" and not single and not double and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
    return line


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def workflow_findings(rel: str, text: str, ladder: set[str], required: tuple[str, ...] = REQUIRED_JOBS) -> tuple[list[dict], list[dict]]:
    """The four plants in one workflow, line-parsed (R4): findings and the ladder exceptions that waived a line. The job
    indent is read from the first line under `jobs:`; `on` may be quoted; a flow-style `paths:` counts; text inside a
    block scalar (`run: |`) is shell, read only for the merge rule; a `\\`-continued line is joined for that rule."""
    lines = text.splitlines()
    findings, exceptions = [], []

    def flag(rule: str, number: int, raw: str, why: str) -> None:
        m = LADDER_EXCEPTION.search(raw)
        if m:
            if m.group(1) in ladder:
                exceptions.append({"file": rel, "line": number, "ladder": m.group(1)})
                return
            why += f" — `# ladder: {m.group(1)}` names no ladder entry in .dk/ci/ladder.json"
        findings.append({"rule": rule, "file": rel, "line": number, "text": raw.strip(), "detail": why})

    # pass 1: sections, the job indent, which lines are block-scalar text, and whether a required job is in the file
    section, job_indent, scalar_indent = None, None, None
    jobs_named: list[tuple[int, str]] = []
    kinds: dict[int, tuple[str | None, bool]] = {}
    for number, raw in enumerate(lines, 1):
        line = _strip_comment(raw).rstrip()
        if not line.strip():
            kinds[number] = (section, scalar_indent is not None)
            continue
        if scalar_indent is not None and _indent(line) <= scalar_indent:
            scalar_indent = None
        in_scalar = scalar_indent is not None
        if not in_scalar and (m := TOP.match(line)) is not None:
            section, job_indent = (m.group(1) or m.group(2) or m.group(3)), None
        elif not in_scalar and section == "jobs" and job_indent is None and _indent(line) > 0:
            job_indent = _indent(line)
        if not in_scalar and section == "jobs" and job_indent is not None and _indent(line) == job_indent and re.match(r"^\s*[A-Za-z_][\w-]*:\s*$", line):
            jobs_named.append((number, line.strip()[:-1]))
        kinds[number] = (section, in_scalar)
        if not in_scalar and BLOCK_SCALAR.search(line):
            scalar_indent = _indent(line)
    carries_gate = any(name in required for _, name in jobs_named)
    job_at = {number: name for number, name in jobs_named}

    # pass 2: the rules
    job, retry_step, joined, joined_from = None, -100, "", 0
    for number, raw in enumerate(lines, 1):
        section, in_scalar = kinds.get(number, (None, False))
        line = _strip_comment(raw).rstrip()
        if number in job_at:
            job = job_at[number]
        if not line.strip():
            continue
        if joined:  # a continued command: judge the whole once it ends
            joined += " " + line.strip()
        if line.rstrip().endswith("\\"):
            if not joined:
                joined, joined_from = line.strip(), number
            continue
        command, at = (joined, joined_from) if joined else (line, number)
        joined = ""
        if section == "on" and PATHS.search(line) and carries_gate:
            flag("paths", number, raw, "a paths filter on a workflow that carries a gate: a docs-only change would skip the proof; the `changes` job decides, per job")
        if section == "jobs":
            if not in_scalar and RETRY_ACTIONS.match(line):
                retry_step = number
                flag("retry", number, raw, "a retried job: a result that needed a second run is a flake to quarantine, never a green")
            elif not in_scalar and RETRY_KEY.match(line) and number - retry_step > 8:  # the action's own `with:` keys are the same finding
                flag("retry", number, raw, "a retried job: a result that needed a second run is a flake to quarantine, never a green")
            if not in_scalar and CONTINUE.match(line) is not None and job in required:
                flag("continue-on-error", number, raw, f"continue-on-error on the required job `{job}`: a red gate would report green")
            if STALE_MERGE.search(command) and not HEAD_SAFE.search(command):
                flag("stale-head", at, lines[at - 1], "a merge on a check that may not be the branch head; hand the decision to the queue (`gh pr merge --auto`) or pin it (`--match-head-commit`)")
    return findings, exceptions


def quarantine_findings(project: Path, today: str) -> tuple[list[dict], int]:
    """Expired quarantine markers in test files (pytest `skip(reason=…)`, vitest `it.skip`, node:test `{ skip: … }`):
    findings and the count of markers read. Fixture folders are inputs, not tests."""
    import fnmatch

    findings, seen = [], 0
    for root, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if d not in _SKIP and d not in FIXTURE_DIRS]
        for name in files:
            if not any(fnmatch.fnmatch(name, g) for g in TEST_FILES):
                continue
            path = Path(root) / name
            try:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for number, line in enumerate(lines, 1):
                m = QUARANTINE.search(line)
                if m is None:
                    continue
                seen += 1
                test = None
                for probe in lines[number - 1:number + 3] + lines[max(0, number - 3):number - 1]:
                    t = TEST_NAME.search(probe)
                    if t:
                        test = re.split(r"\s*\(?\s*quarantine #", t.group(1) or t.group(2))[0].strip() or None
                        break
                if m.group(2) < today:
                    findings.append({"rule": "quarantine", "file": str(path.relative_to(project)), "line": number, "issue": int(m.group(1)),
                                     "until": m.group(2), "test": test or "?", "text": line.strip(),
                                     "detail": f"quarantine of {test or 'a test'} for #{m.group(1)} expired on {m.group(2)}: fix it, or move the date with the issue"})
    return findings, seen


def leg_guardrails(project: Path, state: dict) -> dict:
    """FR-005, FR-006 (D-20261104-guardrails-are-a-check-leg): the workflow plants and expired quarantines, as findings
    that name file and line. PASS when nothing is found; the counts say what was read."""
    import datetime

    ladder = _ladder_ids(project)
    configured = ((state.get("cfg") or {}).get("check") or {}).get("required_jobs")
    required = tuple(str(j) for j in configured) if isinstance(configured, list) and configured else REQUIRED_JOBS
    findings, exceptions = [], []
    workflows = sorted((project / ".github" / "workflows").glob("*.y*ml")) if (project / ".github" / "workflows").is_dir() else []
    for path in workflows:
        found, waived = workflow_findings(str(path.relative_to(project)), path.read_text(encoding="utf-8", errors="replace"), ladder, required)
        findings += found
        exceptions += waived
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    expired, seen = quarantine_findings(project, today)
    findings += expired
    detail = "; ".join(f"{f['file']}:{f['line']} {f['rule']}" + (f" #{f['issue']} {f['test']}" if f["rule"] == "quarantine" else "") for f in findings)
    return _leg("guardrails", "FAIL" if findings else "PASS", detail, findings=findings, exceptions=exceptions,
                scanned={"workflows": len(workflows), "quarantines": seen}, required_jobs=list(required))


LEGS = (("config", leg_config), ("sync", leg_sync), ("tags", leg_tags), ("graph", leg_graph), ("harness", leg_harness),
        ("guardrails", leg_guardrails), ("model", leg_model))


def run(project: Path) -> list[dict]:
    state: dict = {"cfg": {}, "violations": []}
    legs = []
    for name, fn in LEGS:
        if name != "config" and legs and legs[0]["status"] == "FAIL":
            legs.append(_leg(name, "FAIL", "config does not load"))
            continue
        try:
            legs.append(fn(project, state))
        except Exception as exc:  # fail closed
            legs.append(_leg(name, "FAIL", f"{type(exc).__name__}: {exc}",
                             trace=traceback.format_exc(limit=5)))
    return legs


_REQ = re.compile(r"\*\*((?:FR|SC)-\d+)\*\*")
# #747: a citation may name the feature it belongs to — `005 FR-015` — which is what lets two features share an id.
_CITE = re.compile(r"\b(?:(?P<feat>\d{3})\s+)?(?P<kind>FR|SC)-(?P<start>\d+)"
                   r"(?:\s*(?:\u2013|-|\.\.)\s*(?P<kind2>FR|SC)-(?P<end>\d+))?")


def trace(project: Path, feature: str | None = None) -> dict:
    """FR-027: each `**FR-NNN**` / `**SC-NNN**` in spec.md, covered when a test file cites it (a range
    `FR-001-FR-004`, `FR-001\u2013FR-004` or `FR-001..FR-004` cites every id in it), or exempt by
    `[DOC: path]` (the path must exist) / `[MANUAL: evidence]` on its line or those before the next one."""
    import fnmatch

    from dkify import features

    fdir = features.resolve(project, feature)
    reqs: dict[str, str] = {}
    cur = None
    for line in (fdir / "spec.md").read_text(errors="replace").splitlines():
        for m in _REQ.finditer(line):
            cur = m.group(1)
            reqs.setdefault(cur, "")
        if cur:
            reqs[cur] += line + "\n"
    cited: set[str] = set()
    qualified: set[tuple[str, str]] = set()  # (feature, id): a citation that names its feature wins over a bare one
    for root, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if d not in _SKIP]
        for f in files:
            if any(fnmatch.fnmatch(f, g) for g in _TESTS) or "tests" in Path(root).relative_to(project).parts and f.endswith(".py"):
                text = (Path(root) / f).read_text(errors="replace")
                for m in _CITE.finditer(text):
                    a, b = int(m.group("start")), int(m.group("end") or m.group("start"))
                    width = len(m.group("start"))
                    ids = {f"{m.group('kind')}-{n:0{width}d}" for n in range(a, max(a, b) + 1)}
                    if m.group("feat"):
                        qualified.update((m.group("feat"), rid) for rid in ids)
                    else:
                        cited.update(ids)
    covered, exempt, uncovered = [], {}, []
    for rid, body in sorted(reqs.items()):
        doc, manual = re.search(r"\[DOC:\s*([^\]]*)\]", body), re.search(r"\[MANUAL:\s*([^\]]*)\]", body)
        here = fdir.name[:3]
        claimed = {f for f, rid_ in qualified if rid_ == rid and f != here}
        if (here, rid) in qualified or (rid in cited and not claimed):
            covered.append(rid)
        elif doc and doc.group(1).strip() and (project / doc.group(1).strip()).exists():
            exempt[rid] = "DOC: " + doc.group(1).strip()
        elif manual and manual.group(1).strip():
            exempt[rid] = "MANUAL: " + manual.group(1).strip()
        else:
            why = f"[DOC: {doc.group(1).strip()}] does not exist" if doc else "no test cites it"
            uncovered.append(rid)
            emit.say(f"UNCOVERED  {rid}  {why}")
    return {"ok": not uncovered, "feature": fdir.name, "requirements": len(reqs), "covered": covered,
            "exempt": exempt, "uncovered": uncovered}


def cmd_trace(project: Path, feature: str | None) -> int:
    from dkify import features

    try:
        out = trace(project, feature)
    except (features.FeatureError, OSError) as exc:
        emit.event("error", str(exc), log=False)
        return 2
    emit.result(out, f"dkify check --trace {out['feature']}: {out['requirements']} requirements, "
                     f"{len(out['covered'])} covered, {len(out['exempt'])} exempt, {len(out['uncovered'])} uncovered")
    return 0 if out["ok"] else 1


def cmd_check(args: argparse.Namespace) -> int:
    project = paths.find_project()
    if project is None:
        emit.event("error", paths.no_project(), log=False)
        return 2
    if args.trace:
        return cmd_trace(project, args.feature)
    legs = run(project)
    failed = [l for l in legs if l["status"] == "FAIL"]
    if args.format == "github":
        from dkify import tags

        violations = [v for l in legs for v in l.get("violations", [])]
        for line in tags.github_lines(violations):
            print(line, flush=True)
        for l in failed:
            if l["leg"] != "tags" or not violations:
                print(f"::error title=dkify check: {l['leg']}::{l['detail'] or 'failed'}".replace("\n", "%0A"), flush=True)
    for l in legs:
        emit.say(f"{l['status']:<4}  {l['leg']:<8} {l['detail']}")
    emit.result({"ok": not failed, "legs": [{k: v for k, v in l.items() if k != "trace"} for l in legs]},
                "dkify check: " + ("FAIL — " + ", ".join(l["leg"] for l in failed) if failed else "pass"))
    for l in failed:
        if "trace" in l:
            emit.warn(f"{l['leg']} raised:\n{l['trace']}")
    return 1 if failed else 0


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("check", help="CI entry: config, render drift, tags, graph, harness and model legs (fails closed)")
    p.add_argument("--format", choices=["text", "github"], default="text",
                   help="github also prints ::error workflow annotations")
    p.add_argument("--trace", action="store_true",
                   help="instead of the legs: each FR/SC in spec.md must be cited by a test or exempt; exit 1 if not")
    p.add_argument("--feature", help="with --trace: the feature (name, number or slug; default the active one)")
    p.set_defaults(fn=cmd_check)
