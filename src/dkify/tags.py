"""Principle tags: constraints with a check, read from `[tags.<ID>]` in .dk/config.toml.

    [tags.NOLOG]
    title = "No secrets, tokens, or credentials in logs"
    severity = "error"                       # error | warn | info
    active = true                            # default
    scope = { include = ["src/**/*.py"], exclude = ["**/tests/**"] }
    enforce = [
      { grep = '(?i)log.*token', must = "absent", message = "a token reaches a log call" },
      { command = "pytest -q tests/test_leak.py", must_exit = 0 },
      { file_exists = "docs/SECURITY.md", must = true },
      { manual = "no check written yet" },  # always SKIP, never PASS
    ]
    fix = "Redact before logging."           # optional, shown with each violation

A tag with no `enforce` is refused at load: if you cannot write a check for it, it is a
guideline and belongs in principles.md. `# dk:allow <ID> <reason>` on a line exempts that
line for that one tag; the reason is required.

`dkify tag check` exits 0 pass, 1 violation, 3 no runnable checks. The tag-gate hook calls
`check(per_edit=True)` directly and maps a violation to 2. Per edit (80 ms hook budget) a `command`
runs only for a tag with `scope.include`; an unscoped command is repo-wide, so it runs in `dkify
tag check` and `dkify check` (CI) instead (dk-harnesses: 15 of them made each edit take 4 s).
A scoped command still runs on the edit, and the edit waits for it. That time is the project's:
`command_seconds` holds it, and the hook takes it out of what it measures against its own budget.
"""

from __future__ import annotations

import argparse
import os
import re
from functools import lru_cache
from pathlib import Path

from dkify import emit, paths

SEVERITIES = ("error", "warn", "info")
_ORDER = {s: i for i, s in enumerate(SEVERITIES)}
TAG_ID = re.compile(r"^[A-Z][A-Z0-9_]{1,15}$")
COMMAND_TIMEOUT_S = 300
command_seconds = 0.0  # spent in tags' own `command` checks by this process: the project's time, not dkify's
NEVER_WALK = {".git", ".venv", "venv", "node_modules", "__pycache__", ".mypy_cache", ".pytest_cache",
              ".ruff_cache", "dist", "build"}
NEVER_WALK_PREFIX = (".dk/runs/", ".dk/telemetry/")
MAX_FILE_BYTES = 2 * 1024 * 1024
LINE_KINDS = ("max_lines", "unique", "paths_exist")  # read a file's lines; SKIP, never PASS, with no file to read
DEFAULT_FIX = "fix the code, or change the tag rule in .dk/config.toml — never switch the tag off to land work"


class TagError(Exception):
    pass


# ----------------------------------------------------------------------------- model

@lru_cache(maxsize=512)
def glob_re(pattern: str) -> re.Pattern:
    """Path glob where `**/` spans zero or more directories and `*` never crosses `/`
    (fnmatch gets both wrong, and a scope that silently matches nothing always passes)."""
    out, i = ["(?s:"], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + ")\\Z")


def in_scope(tag: dict, rel: str) -> bool:
    scope = tag.get("scope") or {}
    include, exclude = scope.get("include") or [], scope.get("exclude") or []
    if include and not any(glob_re(p).match(rel) for p in include):
        return False
    return not any(glob_re(p).match(rel) for p in exclude)


def _scope_ok(scope: object) -> bool:
    return isinstance(scope, dict) and all(isinstance(scope.get(k, []), list) for k in ("include", "exclude"))


def _kind(rule: dict) -> str | None:
    found = [k for k in ("grep", "command", "file_exists", "manual", *LINE_KINDS) if k in rule]
    return found[0] if len(found) == 1 else None


PNPM_SILENT = re.compile(r"\bpnpm\s+(?:-s|--silent)\s+([^\s-]\S*)")
# pnpm's commands and their aliases (pnpm.io/cli, and the npm commands pnpm passes through): `pnpm -s <one>` is fine.
PNPM_VERBS = frozenset("""
    add i install it install-test up update upgrade remove rm uninstall un link ln unlink import rebuild rb prune
    fetch dedupe patch patch-commit patch-remove approve-builds ignored-builds audit list ls outdated why licenses
    sbom run run-script r test t exec dlx x create start stop restart publish pack recursive multi m server store
    root bin setup init deploy doctor config c get set env cache self-update help version login logout whoami
    search view info owner dist-tag access team token profile unpublish deprecate star catalog""".split())


def package_scripts(root: Path) -> frozenset[str] | None:
    """The project's package.json script names, or None when there is no readable package.json."""
    import json

    try:
        scripts = json.loads((root / "package.json").read_text(encoding="utf-8")).get("scripts")
    except (OSError, ValueError, AttributeError):
        return None
    return frozenset(scripts) if isinstance(scripts, dict) else frozenset()


def pnpm_hint(command: object, scripts: frozenset[str] | None = None) -> str | None:
    """#386: `pnpm -s <word>` (no subcommand) hands -s to the binary under pnpm 12. A word that is a
    package.json script gets `run`; any other gets both forms (it may be a script elsewhere)."""
    for m in PNPM_SILENT.finditer(command if isinstance(command, str) else ""):
        if (word := m.group(1)) in PNPM_VERBS:
            continue
        if scripts is not None and word in scripts:
            return f"`pnpm -s {word}`: pnpm 12 forwards -s to the binary; {word} is a package.json script: use `pnpm -s run {word}`"
        return f"`pnpm -s {word}`: pnpm 12 forwards -s to the binary; use `pnpm -s exec {word}` or `pnpm -s run {word}`"
    return None


def hints(tag: dict, scripts: frozenset[str] | None = None) -> list[str]:
    return [f"[{tag['id']}] enforce[{n}] {h}" for n, r in enumerate(tag["enforce"])
            if (h := pnpm_hint(r.get("command"), scripts))]


def validate(tag_id: str, raw: object) -> tuple[dict | None, list[str]]:
    """(normalised tag, problems). A tag with any problem is refused."""
    problems: list[str] = []
    if not TAG_ID.match(tag_id):
        problems.append(f"[{tag_id}] id must be 2-16 chars of A-Z, 0-9, _ starting with a letter")
    if not isinstance(raw, dict):
        return None, problems + [f"[{tag_id}] must be a table"]
    severity = raw.get("severity", "error")
    if severity not in SEVERITIES:
        problems.append(f"[{tag_id}] severity must be one of {', '.join(SEVERITIES)}, not {severity!r}")
    enforce = raw.get("enforce")
    if not enforce:
        problems.append(f"[{tag_id}] has no enforce: a tag without a check is a guideline — write a grep, "
                        "command or file_exists check, or move it to .dk/memory/principles.md")
        enforce = []
    if not isinstance(enforce, list):
        problems.append(f"[{tag_id}] enforce must be a list of inline tables")
        enforce = []
    for n, rule in enumerate(enforce):
        where = f"[{tag_id}] enforce[{n}]"
        kind = _kind(rule) if isinstance(rule, dict) else None
        if kind is None:
            problems.append(f"{where} needs exactly one of grep, command, file_exists, manual, "
                            "max_lines, unique, paths_exist")
            continue
        if not _scope_ok(rule.get("scope", {})):
            problems.append(f"{where} scope is {{ include = [globs], exclude = [globs] }}")
        if kind == "grep" and rule.get("must", "absent") not in ("absent", "present"):
            problems.append(f"{where} must is absent or present")
        if kind in ("grep", *LINE_KINDS[1:]):
            try:
                re.compile(rule[kind])
            except (re.error, TypeError) as exc:
                problems.append(f"{where} bad pattern: {exc}")
        elif kind == "max_lines":
            if type(rule["max_lines"]) is not int or rule["max_lines"] < 1:
                problems.append(f"{where} max_lines must be a positive integer")
        elif kind == "command":
            if not isinstance(rule["command"], str) or not rule["command"].strip():
                problems.append(f"{where} command must be a non-empty string")
            if type(rule.get("must_exit", 0)) is not int:  # true is 1 to int(): it would want exit 1
                problems.append(f"{where} must_exit must be an integer")
            if type(rule.get("timeout_s", 0)) not in (int, float):
                problems.append(f"{where} timeout_s must be a number of seconds")
        elif kind == "file_exists":
            if not isinstance(rule.get("must", True), bool):
                problems.append(f"{where} must is true or false for file_exists")
    if not _scope_ok(raw.get("scope") or {}):
        problems.append(f"[{tag_id}] scope is {{ include = [globs], exclude = [globs] }}")
    if problems:
        return None, problems
    tag = dict(raw)
    tag.update(id=tag_id, severity=severity, active=bool(raw.get("active", True)), enforce=enforce)
    tag["hints"] = hints(tag)
    return tag, []


def load(cfg: dict, *, strict: bool = True) -> tuple[list[dict], list[str]]:
    """Every tag in the config and the problems found. strict raises on any problem."""
    tags, problems = [], []
    raw = cfg.get("tags") or {}
    if not isinstance(raw, dict):
        problems.append("[tags] must be a table of [tags.<ID>] tables")
        raw = {}
    for tag_id, body in raw.items():
        tag, found = validate(tag_id, body)
        problems += found
        if tag:
            tags.append(tag)
    if problems and strict:
        raise TagError("; ".join(problems))
    return tags, problems


# ----------------------------------------------------------------------------- files

def _walkable(rel: str) -> bool:
    return not rel.startswith(NEVER_WALK_PREFIX) and not any(p in NEVER_WALK for p in rel.split("/"))


def all_files(root: Path) -> list[str]:
    listed = paths.git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if listed is not None:
        return sorted(r for r in set(listed.split("\0")) if r and _walkable(r) and (root / r).is_file())
    found = []
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in NEVER_WALK]
        for name in names:
            rel = Path(base, name).relative_to(root).as_posix()
            if _walkable(rel):
                found.append(rel)
    return sorted(found)


def default_branch(root: Path) -> str | None:
    if (head := paths.git_file(root, "refs/remotes/origin/HEAD")) is not None:  # from disk (hook budget)
        packed = {line.split(" ")[-1] for line in (paths.git_file(root, "packed-refs") or "").splitlines()}
        return head.strip().removeprefix("ref: refs/remotes/") if head.startswith("ref: refs/remotes/") else next(
            (n for n in ("main", "master", "origin/main", "origin/master") for r in (f"refs/heads/{n}", f"refs/remotes/{n}")
             if r in packed or paths.git_file(root, r)), None)
    head = paths.git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if head and head.strip():
        return head.strip()
    for name in ("main", "master", "origin/main", "origin/master"):
        if paths.git(root, "rev-parse", "--verify", "--quiet", name) is not None:
            return name
    return None


def changed_files(root: Path) -> list[str]:
    """Changed vs the merge-base with the default branch, plus the working tree and untracked."""
    names: set[str] = set()
    branch = default_branch(root)
    base = (paths.git(root, "merge-base", "HEAD", branch) or "").strip() if branch else ""
    for args in ((["diff", "--name-only", "-z", "--relative", base] if base else None),
                 ["diff", "--name-only", "-z", "--relative", "HEAD"],
                 ["diff", "--name-only", "-z", "--relative", "--cached"],
                 ["ls-files", "-z", "--others", "--exclude-standard"]):
        if args:
            names.update(n for n in (paths.git(root, *args) or "").split("\0") if n)
    return sorted(n for n in names if _walkable(n) and (root / n).is_file())


def _relative(root: Path, files: list[str]) -> list[str]:
    out = []
    for raw in files:
        path = Path(raw)
        if path.is_absolute():
            try:
                rel = path.resolve().relative_to(root.resolve()).as_posix()
            except ValueError:
                continue  # outside the project
        else:
            rel = path.as_posix().removeprefix("./")
        if _walkable(rel) and (root / rel).is_file():
            out.append(rel)
    return sorted(set(out))


# ----------------------------------------------------------------------------- running

def _result(tag: dict, n: int, kind: str, status: str, detail: str = "", violations: list | None = None) -> dict:
    return {"tag": tag["id"], "index": n, "kind": kind, "status": status, "severity": tag["severity"],
            "detail": detail, "violations": violations or []}


def _violation(tag: dict, path: str, line: int | None, message: str) -> dict:
    return {"tag": tag["id"], "path": path, "line": line, "message": message, "severity": tag["severity"],
            "fix": tag.get("fix") or tag.get("guidance") or DEFAULT_FIX}


def _read(root: Path, rel: str) -> list[str] | None:
    """A file's lines, or None when it is too big, unreadable or binary (skipped, as grep skips it)."""
    try:
        if (root / rel).stat().st_size > MAX_FILE_BYTES:
            return None
        text = (root / rel).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    return None if "\0" in text[:1024] else text.splitlines()


def _dangling(root: Path, token: str) -> str | None:
    """The repository path a backticked token claims if it is one and nothing is there, else None."""
    token = re.sub(r"(::.*|:\d+(?:-\d+)?|#.*)$", "", token).rstrip(".,")
    if "/" not in token or re.search(r"[<>*?{}$|…:]|NNN", token) or token.startswith(("~", "/", "..")) or token.endswith("/"):
        return None  # a glob, a placeholder, a URL, another repository's path, a directory to put things in
    return token if (root / token.split("/")[0]).exists() and not (root / token).exists() else None


def _line_rule(root: Path, tag: dict, n: int, rule: dict, kind: str, scoped: list[str]) -> dict:
    """max_lines (a file over its budget), unique (a repeated token) and paths_exist (a missing path)."""
    if not scoped:
        return _result(tag, n, kind, "SKIP", "no in-scope files")
    allow = re.compile(rf"dk:allow\s+{re.escape(tag['id'])}\s+\S")
    pattern = re.compile(rule[kind]) if kind != "max_lines" else None
    found: list[tuple[str, int | None, str]] = []
    for rel in scoped:
        if (lines := _read(root, rel)) is None:
            continue
        if pattern is None:
            if len(lines) > rule[kind]:
                found.append((rel, None, f"{len(lines)} lines, over max_lines = {rule[kind]}"))
            continue
        first: dict[str, int] = {}
        fenced = False
        for number, line in enumerate(lines, 1):
            if line.strip().startswith(("```", "~~~")):
                fenced = not fenced
                continue
            if fenced or allow.search(line):
                continue
            for m in pattern.finditer(line):
                if not (token := m.group(1 if m.re.groups else 0)):
                    continue
                if kind == "paths_exist":
                    if token := _dangling(root, token):
                        found.append((rel, number, token))
                elif token in first:
                    found.append((rel, number, f"`{token}` repeats line {first[token]}"))
                else:
                    first[token] = number
    if kind == "paths_exist" and found:  # git-ignored paths (generated output) are not dangling
        ignored = (paths.git(root, "check-ignore", "--", *{t for _, _, t in found}, ok=(0, 1)) or "").splitlines()
        found = [(p, l, f"`{t}` does not exist") for p, l, t in found if t not in ignored]
    if not found:
        return _result(tag, n, kind, "PASS")
    suffix = f": {rule['message']}" if rule.get("message") else ""
    return _result(tag, n, kind, "FAIL", f"{len(found)} violation(s)", [_violation(tag, p, l, m + suffix) for p, l, m in found])


def run_rule(root: Path, tag: dict, n: int, rule: dict, scoped: list[str], narrowed: bool,
             per_edit: bool = False) -> dict:
    kind = _kind(rule)
    scoped = [f for f in scoped if in_scope(rule, f)]  # a rule's own scope narrows the tag's
    if kind in LINE_KINDS:
        return _line_rule(root, tag, n, rule, kind, scoped)
    if kind == "manual":
        return _result(tag, n, kind, "SKIP", f"manual: {rule['manual']}")
    if kind == "command" and per_edit and not (tag.get("scope") or {}).get("include"):
        return _result(tag, n, kind, "SKIP", "repo-wide command: runs in `dkify tag check` and CI, not per edit")
    if kind == "grep" and per_edit and rule.get("must", "absent") == "present":
        return _result(tag, n, kind, "SKIP", "repo-wide presence rule: runs in `dkify tag check` and CI, not per edit")
    if kind in ("grep", "command") and narrowed and not scoped:
        return _result(tag, n, kind, "SKIP", "no in-scope files in this change")
    if kind == "grep" and not scoped and rule.get("must", "absent") == "present":
        # A rule that requires a pattern before the first file it governs exists has nothing to judge (#994):
        # IDMPT and ZVAL are switched on before the first mutating handler or route is written. The first
        # in-scope file makes the rule real again, and a changed file that matches nothing still FAILs.
        return _result(tag, n, kind, "SKIP", "no in-scope files yet")
    if kind == "file_exists":
        exists = (root / rule["file_exists"]).exists()
        want = rule.get("must", True)
        if exists == want:
            return _result(tag, n, kind, "PASS")
        msg = rule.get("message") or f"{rule['file_exists']} {'is missing' if want else 'must not exist'}"
        return _result(tag, n, kind, "FAIL", msg, [_violation(tag, rule["file_exists"], None, msg)])
    if kind == "grep":
        pattern = re.compile(rule["grep"])
        allow = re.compile(rf"dk:allow\s+{re.escape(tag['id'])}\s+\S")
        must = rule.get("must", "absent")
        hits: list[tuple[str, int]] = []
        for rel in scoped:
            if (lines := _read(root, rel)) is None:
                continue
            for number, line in enumerate(lines, 1):
                if pattern.search(line) and not allow.search(line):
                    hits.append((rel, number))
                    if must == "present":
                        break
            if must == "present" and hits:
                break
        if must == "absent":
            if not hits:
                return _result(tag, n, kind, "PASS")
            msg = rule.get("message") or f"matches /{rule['grep']}/"
            return _result(tag, n, kind, "FAIL", f"{len(hits)} line(s)", [_violation(tag, p, l, msg) for p, l in hits])
        if hits:
            return _result(tag, n, kind, "PASS")
        msg = rule.get("message") or f"/{rule['grep']}/ is required but found in no in-scope file"
        return _result(tag, n, kind, "FAIL", msg, [_violation(tag, "", None, msg)])
    from dkify import proc  # its whole group, on a timeout or a signal to dkify

    command = rule["command"]
    code, out, err, late = proc.run(command, cwd=root, timeout=int(rule.get("timeout_s", COMMAND_TIMEOUT_S)))
    if late:
        msg = rule.get("message") or f"timed out: {command}"
        return _result(tag, n, kind, "FAIL", msg, [_violation(tag, "", None, msg)])
    want = int(rule.get("must_exit", 0))
    if code == want:
        return _result(tag, n, kind, "PASS")
    tail = (out + err).decode("utf-8", "replace").strip().splitlines()
    detail = f": {tail[-1]}" if tail else ""  # the child's own last line, even when the tag names a message (#985)
    msg = (rule.get("message") or f"`{command}` exited {code} (want {want})") + detail
    return _result(tag, n, kind, "FAIL", msg, [_violation(tag, "", None, msg)])


def _selected(tags: list[dict], severity: str | None, only: list[str] | None) -> list[dict]:
    floor = _ORDER.get(severity, len(SEVERITIES)) if severity else len(SEVERITIES)
    wanted = {t.strip("[]") for t in only} if only else None
    return [t for t in tags if t["active"] and _ORDER[t["severity"]] <= floor and (wanted is None or t["id"] in wanted)]


def run(root: Path, cfg: dict, *, files: list[str] | None = None, severity: str | None = None,
        only: list[str] | None = None, per_edit: bool = False) -> list[dict]:
    """Every selected check's result. files=None walks the whole tree."""
    import time

    global command_seconds
    tags, _ = load(cfg)
    selected = _selected(tags, severity, only)
    if not selected:
        return []
    narrowed = files is not None
    pool = _relative(root, files) if narrowed else all_files(root)
    results = []
    for tag in selected:
        scoped = [f for f in pool if in_scope(tag, f)]
        for n, rule in enumerate(tag["enforce"]):
            started = time.perf_counter()
            results.append(run_rule(root, tag, n, rule, scoped, narrowed, per_edit))
            if _kind(rule) == "command":
                command_seconds += time.perf_counter() - started
    return results


def check(root: Path, cfg: dict, files: list[str] | None = None, severity: str | None = "error",
          per_edit: bool = False) -> list[dict]:
    """Violations only: [{tag, path, line, message, severity}]. The tag-gate hook's API (per_edit=True)."""
    return [v for r in run(root, cfg, files=files, severity=severity, per_edit=per_edit) for v in r["violations"]]


def exit_code(results: list[dict]) -> int:
    if any(r["status"] == "FAIL" for r in results):
        return 1
    if not any(r["status"] == "PASS" for r in results):
        return 3
    return 0


def github_lines(violations: list[dict]) -> list[str]:
    level = {"error": "error", "warn": "warning", "info": "notice"}
    out = []
    for v in violations:
        where = ",".join(p for p in (f"file={v['path']}" if v["path"] else "",
                                     f"line={v['line']}" if v.get("line") else "") if p)
        props = f"{where},title=[{v['tag']}]" if where else f"title=[{v['tag']}]"
        text = f"{v['message']} — fix: {v.get('fix') or DEFAULT_FIX}".replace("%", "%25").replace("\n", "%0A")
        out.append(f"::{level.get(v['severity'], 'error')} {props}::{text}")
    return out


# ----------------------------------------------------------------------------- CLI

def _project() -> Path | None:
    project = paths.find_project()
    if project is None:
        emit.event("error", paths.no_project(), log=False)
    return project


def self_test(only: list[str] | None = None) -> list[dict]:
    """Each shipped tag against its fixtures: control/ must exit 0, violation/ exit 1 (FR-022). [{id, control, violation}]"""
    import shutil
    import tempfile

    shipped = catalog()
    wanted = {t.strip("[]") for t in only} if only else None
    rows = []
    for tag_id in sorted(i for i in shipped if wanted is None or i in wanted):
        row: dict = {"id": tag_id}
        for kind, want in (("control", 0), ("violation", 1)):
            src = paths.PACKAGE_SHARE / "data" / "tag-tests" / tag_id / kind
            with tempfile.TemporaryDirectory(prefix="dk-tag-") as tmp:
                code = None
                if src.is_dir():
                    shutil.copytree(src, tmp, dirs_exist_ok=True)
                    paths.git(Path(tmp), "init", "-q")
                    code = exit_code(run(Path(tmp), {"tags": {tag_id: shipped[tag_id]}}, only=[tag_id]))
            row[kind] = code
            row[f"{kind}_ok"] = code == want
            emit.event("tag.self-test", f"[{tag_id}] {kind}: exit {code} (want {want})", tag=tag_id, fixture=kind, exit=code, ok=code == want)
        rows.append(row)
    return rows


def cmd_self_test(args: argparse.Namespace) -> int:
    rows = self_test(args.tag)
    ok = bool(rows) and all(r["control_ok"] and r["violation_ok"] for r in rows)
    emit.result({"ok": ok, "tags": [{k: r[k] for k in ("id", "control", "violation")} for r in rows]},
                f"tag self-test: {'pass' if ok else 'FAIL'} ({len(rows)} tag(s))" if rows else "tag self-test: no such shipped tag")
    return 0 if ok else 1


def cmd_check(args: argparse.Namespace) -> int:
    from dkify import config

    if args.self_test:
        return cmd_self_test(args)
    project = _project()
    if project is None:
        return 2
    root = Path(args.root) if args.root else project
    if not root.is_dir():
        emit.event("error", f"--root {args.root} is not a directory", log=False)
        return 2
    try:
        cfg = config.load(project)[0]
        for hint in (h for t in load(cfg, strict=False)[0] for h in hints(t, package_scripts(project))):
            emit.warn(hint)
        results = run(root, cfg, files=changed_files(project) if args.changed else None,
                      severity=args.severity, only=args.tag)
    except TagError as exc:  # a config nobody can read is a ConfigError: main() names it, exit 2
        emit.event("error", f"tags refused: {exc}", log=False)
        return 1
    code = exit_code(results)
    violations = [v for r in results for v in r["violations"]]
    if args.format == "github":
        for line in github_lines(violations):
            print(line, flush=True)
    else:
        for r in results:
            emit.say(f"{r['status']:<4} [{r['tag']}] {r['kind']}#{r['index']}" + (f"  {r['detail']}" if r["detail"] else ""))
        for v in violations:
            loc = f"{v['path']}:{v['line']}" if v.get("line") else (v["path"] or "(project)")
            emit.say(f"  - [{v['tag']}] {loc} {v['message']}")
    counts = {s: sum(r["status"] == s for r in results) for s in ("PASS", "FAIL", "SKIP")}
    summary = {0: "tags: pass", 1: "tags: violation", 3: "tags: no runnable checks"}[code]
    emit.result({"exit": code, "counts": counts, "results": results, "violations": violations},
                f"{summary} ({counts['PASS']} pass, {counts['FAIL']} fail, {counts['SKIP']} skip)")
    return code


def catalog() -> dict[str, dict]:
    """Tags dkify ships ready to add, from the packaged data only: what `tag add` copies is what this version tested."""
    from dkify import config

    return config.read_toml(paths.PACKAGE_SHARE / "data" / "tags.toml").get("tags") or {}


def cmd_list(args: argparse.Namespace) -> int:
    from dkify import config

    project = _project()
    if project is None:
        return 2
    cfg = config.load(project)[0]
    tags, problems = load(cfg, strict=False)
    rows = [{"id": t["id"], "title": t.get("title", ""), "severity": t["severity"], "active": t["active"],
             "checks": [_kind(r) for r in t["enforce"]]} for t in tags]
    for r in rows:
        emit.say(f"[{r['id']}] {r['severity']:<5} {'active' if r['active'] else 'inactive':<8} "
                 f"{','.join(r['checks'])}  {r['title']}")
    for problem in problems + [h for t in tags for h in hints(t, package_scripts(project))]:
        emit.warn(problem)
    configured = cfg.get("tags") if isinstance(cfg.get("tags"), dict) else {}
    available = [{"id": i, "title": t.get("title", "")} for i, t in catalog().items() if i not in configured]
    for a in available:
        emit.say(f"[{a['id']}] available  {a['title']}  (`dkify tag add {a['id']}`)")
    emit.result({"tags": rows, "problems": problems, "available": available}, f"{len(rows)} tag(s)" + (f", {len(problems)} refused" if problems else ""))
    return 1 if problems else 0


def cmd_add(args: argparse.Namespace) -> int:
    project = _project()
    if project is None:
        return 2
    tag_id = args.id.strip("[]")
    rule: dict = {}
    shipped = None if args.grep or args.command or args.file_exists else catalog().get(tag_id)
    if shipped:  # copied as tested; explicit flags replace those fields
        body, rule = dict(shipped), shipped["enforce"]
    else:
        if args.grep:
            rule = {"grep": args.grep, "must": args.must or "absent"}
        elif args.command:
            rule = {"command": args.command, "must_exit": args.must_exit}
        elif args.file_exists:
            rule = {"file_exists": args.file_exists, "must": (args.must or "present") != "absent"}
        else:
            emit.event("error", "a tag needs a check: pass --grep, --command or --file-exists", log=False)
            return 2
        if not args.title:
            emit.event("error", "a tag needs --title", log=False)
            return 2
        if args.message:
            rule["message"] = args.message
        body = {"title": args.title, "severity": "error", "enforce": [rule]}
    body.update({k: v for k, v in (("title", args.title), ("severity", args.severity), ("fix", args.fix)) if v})
    if args.include or args.exclude:
        body["scope"] = {k: v for k, v in (("include", args.include), ("exclude", args.exclude)) if v}
    return write_tag(project, tag_id, body, rule)


def write_tag(project: Path, tag_id: str, body: dict, rule: object) -> int:
    """Validate `body` and write it as [tags.<ID>] in .dk/config.toml: what `tag add` and `constitution apply` share."""
    from dkify import config

    tag, problems = validate(tag_id, body)
    if problems:
        for problem in problems:
            emit.event("error", problem, log=False)
        return 2
    for hint in hints(tag, package_scripts(project)):
        emit.warn(hint)
    target = project / ".dk" / "config.toml"
    try:
        cfg = config.read_toml(target)
        if tag_id in (cfg.get("tags") or {}):
            emit.event("error", f"[{tag_id}] already exists in {target}; edit it there", log=False)
            return 2
        for key, value in body.items():
            config.set_value(target, f"tags.{tag_id}.{key}", value)
    except config.ConfigError as exc:
        emit.event("error", str(exc), log=False)
        return 2
    emit.event("tag.add", f"added [{tag_id}] to {target.relative_to(project)}", tag=tag_id, rule=rule)
    return 0


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("tag", help="principle tags: run and list the checks they declare")
    tsub = p.add_subparsers(dest="tag_action", metavar="<action>", required=True)

    c = tsub.add_parser("check", help="run active tags' checks (exit 0 pass, 1 violation, 3 no runnable checks)")
    where = c.add_mutually_exclusive_group()
    where.add_argument("--changed", action="store_true",
                       help="only files changed vs the merge-base with the default branch, plus the working tree")
    where.add_argument("--root", metavar="DIR", help="check DIR's files with this project's tags (a tag's planted "
                       "and control fixtures; scopes are relative to DIR)")
    c.add_argument("--self-test", action="store_true", help="run each shipped tag against its control/ and "
                   "violation/ fixtures in a temp git repo (control must exit 0, violation 1); --tag narrows it")
    c.add_argument("--severity", choices=SEVERITIES, help="only tags at or above this severity")
    c.add_argument("--tag", action="append", metavar="ID", help="only this tag (repeatable)")
    c.add_argument("--format", choices=["text", "github"], default="text",
                   help="github prints ::error workflow annotations")
    c.set_defaults(fn=cmd_check)

    ls = tsub.add_parser("list", help="list tags (exit 1 if any tag is refused, e.g. has no enforce)")
    ls.set_defaults(fn=cmd_list)

    a = tsub.add_parser("add", help="write a new [tags.<ID>] table to .dk/config.toml")
    a.add_argument("id", help="tag id, e.g. NOLOG, or a shipped one `dkify tag list` shows as available, e.g. MEMHY")
    a.add_argument("--title", help="one-line statement of the constraint (required unless ID is a shipped tag)")
    a.add_argument("--severity", choices=SEVERITIES, help="default error (a shipped tag's own)")
    check_kind = a.add_mutually_exclusive_group()
    check_kind.add_argument("--grep", help="regex checked line by line over in-scope files")
    check_kind.add_argument("--command", help="shell command run at the project root")
    check_kind.add_argument("--file-exists", help="path that must (or with --must absent, must not) exist")
    a.add_argument("--must", choices=["absent", "present"], help="grep: absent (default) or present")
    a.add_argument("--must-exit", type=int, default=0, help="command: required exit code (default 0)")
    a.add_argument("--message", help="what a violation says")
    a.add_argument("--fix", help="how to fix a violation (shown in annotations)")
    a.add_argument("--include", action="append", metavar="GLOB", help="scope include glob (repeatable)")
    a.add_argument("--exclude", action="append", metavar="GLOB", help="scope exclude glob (repeatable)")
    a.set_defaults(fn=cmd_add)
