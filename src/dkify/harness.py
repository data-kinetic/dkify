"""`dkify harness new|verify|add|update|eject|list`.

A harness is line-of-work tooling: skills (`skills/<verb>/SKILL.md`), optional RULES.md
and an optional CLI speaking `dk.app-harness-cli.v1`. Repo-local ones live in
`harness/<name>/`, or in `harnesses/<name>/` when the project already uses the marketplace
layout (owner `app:<name>`); marketplace ones are pinned in the lock (owner
`harness:<name>`) and forked only by `eject`.

`harness new` and `harness eject` are the only commands that write under that base;
sync, render and verify never do. [NOHRN]

Verify, per harness (every failing check is reported), OFFLINE:
  a schema    harness.yaml, skills, names, command IDs, namespace overlaps
  b requires  requires.dkify (explicit pre-release rule), requires.plugins in the lock
  c renders   disk == recorded hash == a fresh render of the current source
  d cli       every CLI command a skill names is in `<cli> --describe --json`
  e ci-skip   no render carries a CI-skip token
Exit 0 all pass or n/a, 1 any fail, 2 usage (no project, unknown NAME, no agent,
unreadable lock). The only process verify starts is `--describe`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

from dkify import emit, paths

REPORT_SCHEMA = "dk.harness-verify.v1"
DESCRIBE_TIMEOUT = 60
CHECKS = (("a", "schema"), ("b", "requires"), ("c", "renders"), ("d", "cli"), ("e", "ci-skip"))
_WORD = re.compile(r"^[a-z][a-z0-9-]*$")
_QUOTES = "`\"'"


class UsageError(Exception):
    pass


def _check(cid: str, failures: list[str] | None = None, *, na: str = "") -> dict:
    label = dict(CHECKS)[cid]
    if na:
        return {"id": cid, "label": label, "status": "n/a", "failures": [], "note": na}
    return {"id": cid, "label": label, "status": "fail" if failures else "pass", "failures": failures or [], "note": ""}




def _yaml_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def skeleton(name: str, verbs: list[str], cli: list[str] | None) -> dict[str, str]:
    lines = [
        "# dk.app-harness.v1: `dkify harness verify` checks this file, its skills and their renders.",
        "$schema: https://schemas.datakinetic.com/dkify/dk.app-harness.v1.json",
        f"name: {name}",
        "version: 0.1.0",
        "requires:",
        '  dkify: ">=3.5.0,<4"',
    ]
    if cli:
        lines += ["cli:", f"  command: [{', '.join(_yaml_str(a) for a in cli)}]", "  contract: dk.app-harness-cli.v1"]
    lines.append("skills:")
    for verb in verbs:
        lines += [f"  - verb: {verb}", f"    source: skills/{verb}/SKILL.md"]
    lines.append("rules: RULES.md")
    files = {"harness.yaml": "\n".join(lines) + "\n"}
    files["RULES.md"] = (
        f"# {name}: rules\n\nWhat an agent must always (and never) do when working with {name}. "
        "Linked from AGENTS.md; keep it short and specific.\n"
    )
    for verb in verbs:
        run = f"\nRun `{' '.join(cli)} {verb}` and report what it printed.\n" if cli else ""
        files[f"skills/{verb}/SKILL.md"] = (
            "---\n"
            f"description: {_yaml_str(f'{name} {verb}: say when an agent should use this skill.')}\n"
            "---\n\n"
            f"# {name}-{verb}\n\nWhat this skill does, step by step.\n{run}\n"
            "## User Input\n\n$ARGUMENTS\n"
        )
    return files


def cmd_new(args: argparse.Namespace, project: Path) -> int:
    from dkify import validate

    name = args.name
    core = validate.core_names(project)
    if why := validate.reserved_reason(name, core, harness=True):
        return _error(f"harness name {why}" if not validate.NAME.match(name) else f"{name!r} {why}", 2)
    base = paths.harness_base(project)
    target = base / name
    if target.exists():
        return _error(f"{base.name}/{name}/ already exists; nothing written", 1)
    verbs = list(dict.fromkeys(args.verb or ["run"]))
    cli = shlex.split(args.cli) if args.cli else None
    files = skeleton(name, verbs, cli)
    with tempfile.TemporaryDirectory(prefix="dkify-harness-") as tmp:
        staged = Path(tmp) / name
        for rel, text in files.items():
            (staged / rel).parent.mkdir(parents=True, exist_ok=True)
            (staged / rel).write_text(text)
        _, problems = validate.load_harness(staged, core=core)  # the skeleton must pass its own validator
        if problems:
            for p in problems:
                emit.event("error", f"  {p}", log=False)
            return _error(f"harness {name}: the skeleton does not validate; nothing written", 1)
        target.parent.mkdir(parents=True, exist_ok=True)
        landing = target.parent / f".{name}.dkify-tmp"
        shutil.rmtree(landing, ignore_errors=True)
        shutil.copytree(staged, landing)
        os.replace(landing, target)
    for rel in files:
        emit.event("harness.new", f"  create  {base.name}/{name}/{rel}", path=f"{base.name}/{name}/{rel}")
    stub = {"contract": "dk.app-harness-cli.v1", "commands": [{"name": v, "description": ""} for v in verbs]}
    human = (f"harness {name} created. Next: edit the SKILL.md files, then `dkify sync` to render "
             f"/{name}-{verbs[0]} for every agent, and `dkify harness verify {name}`.")
    if cli:
        human += ("\nYour CLI must answer `" + " ".join(cli) + " --describe --json` with:\n" + json.dumps(stub, indent=2))
    emit.result({"schema": "dk.harness-new.v1", "name": name, "files": [f"{base.name}/{name}/{r}" for r in files],
                 "describe_stub": stub if cli else None}, human)
    return 0




def named_commands(body: str, invocation: tuple[str, ...]) -> list[list[str]]:
    """The word run after every occurrence of `invocation` in `body`. Tokens split on
    whitespace with quotes/backticks stripped; an empty run (`… --help`) names nothing."""
    raw = body.split()
    tokens = [t.strip(_QUOTES) for t in raw]
    n, runs = len(invocation), []
    for i in range(len(tokens) - n + 1):
        if tuple(tokens[i:i + n]) != invocation or raw[i + n - 1][-1:] in _QUOTES:
            continue
        run = []
        for j, tok in enumerate(tokens[i + n:], i + n):
            if not _WORD.match(tok):
                break
            run.append(tok)
            if raw[j][-1:] in _QUOTES:  # the closing backtick ends the command (#786)
                break
        if run:
            runs.append(run)
    return runs


def longest_match(run: list[str], described: list[list[str]]) -> list[str] | None:
    best = None
    for words in described:
        if run[:len(words)] == words and (best is None or len(words) > len(best)):
            best = words
    return best


def clip(text: str) -> str:
    """Redact, THEN cut (20 lines, 2,000 chars): a token straddling the cut never prints in part."""
    from dkify.validate import redact

    return "\n".join(redact(text).splitlines()[:20])[:2000]


def _clean_env() -> dict[str, str]:
    """The caller's environment minus dkify's own venv."""
    env = dict(os.environ)
    own = Path(sys.prefix).resolve()
    if env.get("VIRTUAL_ENV") and Path(env["VIRTUAL_ENV"]).resolve() == own:
        env.pop("VIRTUAL_ENV")
    if "PATH" in env:
        env["PATH"] = os.pathsep.join(p for p in env["PATH"].split(os.pathsep)
                                      if not p or Path(p).resolve() != own / "bin")
    return env


def describe(project: Path, command: tuple[str, ...], *, declarations: dict | None = None) -> tuple[list[list[str]] | None, str]:
    from dkify import proc

    argv = [*command, "--describe", "--json"]
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:  # its whole group, on a timeout or a signal to dkify (DKOSPLAT-102, -99)
            code, _, _, late = proc.run(argv, cwd=project, env=_clean_env(), timeout=DESCRIBE_TIMEOUT, stdout=out,
                                        stderr=err)
        except OSError as exc:
            return None, f"could not start {command[0]!r}: {exc.strerror or exc}"
        if late:
            return None, f"--describe --json timed out after {DESCRIBE_TIMEOUT}s and was killed"
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(), err.read()

    def failed(why: str) -> tuple[None, str]:
        head = clip(stderr.decode("utf-8", "replace"))
        return None, f"{why} (exit {code})" + (f"; stderr: {head}" if head else "")

    if code != 0:
        return failed("--describe --json failed")
    try:
        doc = json.loads(stdout.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return failed("--describe --json printed output that is not JSON")
    problems = contract_problems(doc)
    if problems:
        return failed("--describe --json does not match dk.app-harness-cli.v1: " + "; ".join(problems))
    if declarations is not None:
        declarations.update({c["name"]: c["execution"] for c in _commands(doc) if "execution" in c})
    return [c["name"].split(" ") for c in _commands(doc)], ""


def _commands(doc: dict) -> list:
    """Adapt dk-core's prefixed verb IDs without hiding malformed entries."""
    if "commands" in doc:
        return doc["commands"]
    prefix = f"{doc['name']}-" if isinstance(doc.get("name"), str) else ""
    return [{**v, "name": v["id"].removeprefix(prefix)} if isinstance(v, dict) and isinstance(v.get("id"), str)
            else {} for v in doc["verbs"]]


def _execution_valid(value: object) -> bool:
    """Names reference external schemas and evidence. Never evaluate supplied paths or grant permissions."""
    def label(v):
        return isinstance(v, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9:._/-]{0,127}", v)

    labels = ("input_schema", "output_schema", "evidence")
    limits = ("timeout_s", "max_workers")
    required = {*labels, *limits, "permissions", "effect", "recovery"}
    if not isinstance(value, dict) or set(value) != required:
        return False
    permissions = value["permissions"]
    return (all(label(value[k]) for k in labels)
            and all(type(value[k]) is int and value[k] > 0 for k in limits)
            and value["effect"] in ("read", "workspace", "external")
            and value["recovery"] in ("never", "idempotent", "readback")
            and isinstance(permissions, list) and all(label(item) for item in permissions)
            and len(permissions) == len(set(permissions)))


def contract_problems(doc: object) -> list[str]:
    from dkify.validate import CLI_COMMAND_NAME, CLI_CONTRACT

    if not isinstance(doc, dict):
        return ["the document must be an object"]
    has = "commands" if "commands" in doc else "verbs" if "verbs" in doc else None
    problems = [f"{k!r} is required" for k in ("contract",) if k not in doc] + ([] if has else ["'commands' or 'verbs' is required"])
    if "contract" in doc and doc["contract"] != CLI_CONTRACT:
        problems.append(f"contract is {clip(repr(doc['contract']))}, not {CLI_CONTRACT!r}")
    if has and not isinstance(doc[has], list):
        problems.append(f"{has} must be a list")
    elif has:
        names = set()
        for i, c in enumerate(_commands(doc)):
            if not (isinstance(c, dict) and isinstance(c.get("name"), str) and CLI_COMMAND_NAME.match(c["name"])):
                problems.append(f"commands[{i}].name must be space-separated lowercase words")
            elif "description" in c and not isinstance(c["description"], str):
                problems.append(f"commands[{i}].description must be a string")
            elif c["name"] in names:
                problems.append(f"commands[{i}].name is ambiguous")
            elif "execution" in c and not _execution_valid(c["execution"]):
                problems.append(f"commands[{i}].execution requires schemas, effect, permissions, limits, recovery and evidence")
            else:
                names.add(c["name"])
    return problems


def cli_check(project: Path, command: tuple[str, ...] | None, skills: list[tuple[str, str]]) -> dict:
    if command is None:
        return _check("d", na="no cli block")
    declarations = {}
    described, why = describe(project, command, declarations=declarations)
    if described is None:
        return _check("d", [why])
    failures = [f"skill {verb}: {' '.join(run)!r} is not in --describe"
                for verb, body in skills for run in named_commands(body, command)
                if longest_match(run, described) is None]
    result = _check("d", failures)
    if declarations:
        result["declared_execution"] = declarations
    return result




def ci_skip_tokens(text: str) -> list[str]:
    from dkify.validate import CI_SKIP_LINE, CI_SKIP_TOKENS

    lowered = text.lower()
    return [t for t in CI_SKIP_TOKENS if t in lowered] + [m.group(0).strip() for m in CI_SKIP_LINE.finditer(text)]


def render_failures(project: Path, owner: str, expected: dict[str, tuple[str, str]], record: dict[str, dict]) -> list[str]:
    """disk == recorded hash == fresh render, for every expected render and every row of owner."""
    from dkify.render import owner_of

    failures = []
    for rel, (content, _label) in sorted(expected.items()):
        path = project / rel
        fresh = hashlib.sha256(content.encode()).hexdigest()
        row = record.get(rel)
        if not path.is_file():
            failures.append(f"missing: {rel}")
            continue
        disk = hashlib.sha256(path.read_bytes()).hexdigest()
        if row is None:
            failures.append(f"untracked: {rel} exists with no record" if disk != fresh
                            else f"not recorded: {rel}; run `dkify sync`")
        elif disk != row.get("sha256"):
            failures.append(f"locally modified: {rel}")
        elif disk != fresh:
            failures.append(f"stale: {rel} differs from a fresh render of its source; run `dkify sync`")
        elif owner_of(row.get("source", "")) != owner:
            failures.append(f"not recorded: {rel} is recorded under {owner_of(row.get('source', ''))}")
    for rel, row in sorted(record.items()):
        if owner_of(row.get("source", "")) != owner or rel in expected:
            continue
        path = project / rel
        if not path.exists():
            failures.append(f"would drop row: {rel} is recorded but gone")
        elif hashlib.sha256(path.read_bytes()).hexdigest() == row.get("sha256"):
            failures.append(f"would prune: {rel} is no longer rendered")
        else:
            failures.append(f"kept orphan: {rel} is edited and no longer rendered")
    return failures


def skip_failures(project: Path, owner: str, expected: dict, record: dict) -> list[str]:
    from dkify.render import owner_of

    rels = set(expected) | {rel for rel, row in record.items() if owner_of(row.get("source", "")) == owner}
    failures = []
    for rel in sorted(rels):
        texts = [expected[rel][0]] if rel in expected else []
        path = project / rel
        if path.is_file() and not path.is_symlink():
            texts.append(path.read_bytes().decode("utf-8", "replace"))
        failures += [f"{rel} contains {tok!r}" for tok in dict.fromkeys(t for x in texts for t in ci_skip_tokens(x))]
    return failures




def verify(project: Path, name: str | None = None) -> list[dict]:
    from dkify import config, gitsrc, lock, render, validate

    cfg, _ = config.load(project)
    config.refuse(cfg, "commit_renders")
    agents = [a for a in cfg.get("agents", []) if a in render.AGENTS]
    try:
        locked = lock.load(project)
    except lock.LockError as exc:
        raise UsageError(str(exc)) from None
    try:
        sync = json.loads((project / ".dk" / ".sync.json").read_text())
    except OSError:
        sync = None
    except ValueError:
        raise UsageError(".dk/.sync.json is unreadable; run `dkify sync`") from None
    record = (sync or {}).get("files", {})
    owners_rec = (sync or {}).get("owners", {})
    base = paths.harness_base(project)
    declared = sorted(p.name for p in base.iterdir() if p.is_dir() and (p / validate.HARNESS_FILE).is_file()) \
        if base.is_dir() else []
    installed = sorted(n for n, r in locked.items() if r["kind"] == "harness")
    recorded_apps = {render.owner_of(r.get("source", "")) for r in record.values()} | set(owners_rec)
    vanished = sorted(o[4:] for o in recorded_apps if o.startswith("app:") and o[4:] not in declared)
    known = set(declared) | set(installed) | set(vanished)
    if name is not None and name not in known:
        raise UsageError(f"{name!r} is not a harness (no {base.name}/{name}/harness.yaml, no locked harness, "
                         "and no removed app: owner)")
    if not known:
        return []
    if not agents:
        raise UsageError("config `agents` names no supported agent (claude, codex, agy, omp), so there are no renders "
                         "to verify; set one with `dkify config set agents '[\"claude\"]'`")
    renders_na = None
    if sync is None:
        renders_na = ("renders are not committed and this checkout was never synced; `dkify sync` renders them"
                      if not cfg.get("commit_renders") else None)
    core = validate.core_names(project)
    dirs = render.skill_dirs_for(agents)
    plugins = {n: r["version"] for n, r in locked.items() if r["kind"] == "plugin"}

    loaded: dict[str, tuple[object, list]] = {}
    spaces: dict[str, tuple[str, set]] = {}
    for h in declared:
        loaded[f"app:{h}"] = validate.load_harness(base / h, core=core)
    for n, row in locked.items():
        owner = f"{row['kind']}:{n}"
        try:
            cache = gitsrc.hydrate(project, n, row)
        except gitsrc.SourceError as exc:
            loaded[owner] = (None, [str(exc)])
            continue
        loaded[owner] = validate.load_entry(row["kind"], cache, core=core, name=n, file_prefix=owner)
    for owner, (entry, _) in loaded.items():
        if entry is not None:
            spaces[owner] = (owner.split(":", 1)[1], entry.command_ids)
    overlaps = validate.namespace_problems(spaces, core)

    reports = []
    for h in declared + installed:
        if name is not None and h != name:
            continue
        owner = f"app:{h}" if h in declared else f"harness:{h}"
        entry, problems = loaded.get(owner, (None, []))
        errors = [str(p) for p in problems] + [p for p in overlaps if re.search(rf"\b{re.escape(owner)}\b", p)]
        schema = _check("a", errors)
        if entry is not None:
            fails = [validate.requires_problem(entry.requires_dkify)] + validate.plugin_requirement_problems(entry, plugins)
            requires = _check("b", [f for f in fails if f])
        else:
            requires = _check("b", na="the harness did not load (see a)")
        if owner.startswith("harness:") and lock.state(h, locked[h], owners_rec) != "ok":
            renders = _check("c", [f"re-render required: the lock pins {locked[h]['sha'][:12]}, the renders are "
                                   "from something else; run `dkify sync` (or `dkify harness update " + h + "`)"])
        elif renders_na:
            renders = _check("c", na=renders_na)
        elif entry is None:
            renders = _check("c", na="the harness failed (a)" if owner.startswith("app:")
                             else "not in this machine's cache; `dkify harness update " + h + "` fetches it")
        else:
            renders = _check("c", render_failures(project, owner, render.entry_files(owner, entry, dirs, agents=agents, cfg=cfg), record))
        if entry is None:
            cli = _check("d", na="the harness did not load (see a)")
        elif owner.startswith("harness:"):
            cli = _check("d", na="marketplace harness: its CLI is verified in its marketplace")
        else:
            cli = cli_check(project, entry.cli, [(s.verb, s.body) for s in sorted(entry.skills, key=lambda s: s.verb)])
        expected = render.entry_files(owner, entry, dirs, agents=agents, cfg=cfg) if entry is not None else {}
        skip = _check("e", skip_failures(project, owner, expected, record))
        reports.append({"harness": h, "owner": owner, "vanished": False,
                        "checks": [schema, requires, renders, cli, skip]})
    for h in vanished:
        if name is not None and h != name:
            continue
        gone = "the harness is removed (harness.yaml is gone)"
        reports.append({"harness": h, "owner": f"app:{h}", "vanished": True, "checks": [
            _check("a", na=gone), _check("b", na=gone),
            _check("c", render_failures(project, f"app:{h}", {}, record)),
            _check("d", na=gone), _check("e", na=gone)]})
    return reports


def cmd_verify(args: argparse.Namespace, project: Path) -> int:
    try:
        reports = verify(project, args.name)
    except UsageError as exc:
        return _error(str(exc), 2)
    lines = []
    for rep in reports:
        bad = [c for c in rep["checks"] if c["status"] == "fail"]
        lines.append(f"{rep['harness']} ({rep['owner']}{', removed' if rep['vanished'] else ''}): "
                     + ("ok" if not bad else "FAIL"))
        for c in rep["checks"]:
            lines.append(f"  {c['id']} {c['label']:<9} {c['status']}" + (f"  ({c['note']})" if c["note"] else ""))
            lines += [f"      - {f}" for f in c["failures"]]
    ok = all(c["status"] != "fail" for r in reports for c in r["checks"])
    emit.result({"schema": REPORT_SCHEMA, "ok": ok, "harnesses": reports},
                "\n".join(lines) if reports else "no harnesses to verify")
    return 0 if ok else 1




def cmd_list(project: Path) -> int:
    from dkify import install, lock, validate

    rows = []
    base = paths.harness_base(project)
    core = validate.core_names(project)
    if base.is_dir():
        for child in sorted(base.iterdir()):
            if (child / validate.HARNESS_FILE).is_file():
                entry, problems = validate.load_harness(child, core=core)
                rows.append({"name": child.name, "owner": f"app:{child.name}",
                             "version": entry.version if entry else None,
                             "state": "ok" if entry else f"invalid ({len(problems)} problem(s))",
                             "source": f"{base.name}/{child.name}/"})
    try:
        for r in install.list_rows(project, "harness"):
            rows.append({"name": r["name"], "owner": f"harness:{r['name']}", "version": r["version"],
                         "state": r["state"], "source": r["source"], "sha": r["sha"]})
    except lock.LockError as exc:
        return _error(str(exc), 1)
    human = "\n".join(f"{r['name']:<20} {r['owner']:<24} {r['version'] or '-':<10} {r['state']:<20} {r['source']}"
                      for r in rows) or "no harnesses"
    emit.result({"schema": "dk.harness-list.v1", "harnesses": rows}, human)
    return 0




def _error(message: str, code: int) -> int:
    emit.event("error", message, log=False)
    return code


def cmd_harness(args: argparse.Namespace) -> int:
    from dkify import install

    project = paths.find_project()
    if project is None:
        return _error(paths.no_project(), 2)
    action = args.harness_action
    if action == "new":
        return cmd_new(args, project)
    if action == "verify":
        return cmd_verify(args, project)
    if action == "list":
        return cmd_list(project)
    if action == "add":
        return install.add(project, "harness", args.name, source=args.source)
    if action == "update":
        return install.update(project, "harness", args.names, force=args.force)
    if action == "eject":
        return install.eject(project, args.name)
    return 2


def register(sub) -> None:
    p = sub.add_parser("harness", help="author, verify and install harnesses (repo-local or marketplace)")
    hs = p.add_subparsers(dest="harness_action", metavar="<action>", required=True)
    n = hs.add_parser("new", help="scaffold harness/<name>/ or harnesses/<name>/ (validated before it is written)")
    n.add_argument("name", help="the harness name; its commands are /<name>-<verb>")
    n.add_argument("--cli", help='the app CLI argv as one string, e.g. "uv run dataset"')
    n.add_argument("--verb", action="append", help="a skill verb (repeatable; default: run)")
    v = hs.add_parser("verify", help="schema, requires, renders, CLI --describe, CI-skip tokens (offline)")
    v.add_argument("name", nargs="?", help="one harness (default: all, plus removed app: owners)")
    a = hs.add_parser("add", help="install a marketplace harness (owner harness:<name>, pinned in the lock)")
    a.add_argument("name", help="<name> or <name>@<version>")
    a.add_argument("--source", help="choose the source when the name is in more than one")
    u = hs.add_parser("update", help="move marketplace harnesses to the index's current (or @<version>) release")
    u.add_argument("names", nargs="*", help="<name>[@<version>]; default: every installed harness")
    u.add_argument("--force", action="store_true", help="replace edited renders (backed up first)")
    e = hs.add_parser("eject", help="copy a marketplace harness into harness/<name>/ or harnesses/<name>/ (owner becomes app:)")
    e.add_argument("name")
    ls = hs.add_parser("list", help="repo-local and installed harnesses with their state")
    for sp in (n, v, a, u, e, ls):
        sp.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="emit NDJSON")
    p.set_defaults(fn=cmd_harness)
