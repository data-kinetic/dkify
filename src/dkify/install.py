"""Install, update, remove and eject marketplace entries: one transaction for both kinds.

    resolve (network)  ->  cache (content-addressed, re-hashed)  ->  validate  ->
    Transaction: seed config (if absent) -> render every agent (sync) -> lock LAST

Any failure before the lock restores the project tree byte for byte. An interrupted run
leaves lock != rendered-from record, which `plugin list` / `sync --check` report as
"re-render required" rather than "up to date".
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import time
from collections.abc import Mapping
from pathlib import Path

from dkify import emit, gitsrc, lock, paths, stepkind, validate

RESULT_SCHEMA = "dk.plugin.result.v1"


def _fail(message: str, code: int = 1, **data: object) -> int:
    emit.event("error", message, log=False, **data)
    return code


def _locked(project: Path) -> dict[str, dict] | None:
    try:
        return lock.load(project)
    except lock.LockError as exc:
        _fail(str(exc))
        return None


def _record_files(project: Path) -> dict[str, dict]:
    return (paths.json_doc(project / ".dk" / ".sync.json") or {}).get("files", {})


def owner_files(project: Path, owner: str) -> dict[str, str]:
    """rel -> state (`ok` | `edited` | `missing`) for every file the record gives `owner`."""
    from dkify.render import owner_of

    out = {}
    for rel, rec in _record_files(project).items():
        if owner_of(rec.get("source", "")) != owner:
            continue
        path = project / rel
        if not path.is_file():
            out[rel] = "missing"
        elif hashlib.sha256(path.read_bytes()).hexdigest() != rec.get("sha256"):
            out[rel] = "edited"
        else:
            out[rel] = "ok"
    return out


def entry_state(project: Path, name: str, row: dict) -> str:
    """ok | re-render required | drift."""
    if lock.state(name, row, lock.owners_record(project)) != "ok":
        return "re-render required"
    files = owner_files(project, f"{row['kind']}:{name}")
    return "drift" if any(s != "ok" for s in files.values()) else "ok"


def _apply(project: Path, kind: str, name: str, new_lock: dict[str, dict], *, entry=None,
           force: bool = False, extra=None) -> tuple[int, list[str], list[str]]:
    """The transaction. Returns (code, written rels, seeded rels)."""
    from dkify import config, scaffold

    config.load(project)  # a config nobody can read stops here, before the transaction: main() names it, exit 2
    tx = scaffold.Transaction(project)
    seeded: list[str] = []
    try:
        if extra is not None:
            extra(tx)
        for example in (entry.config if entry is not None else ()):
            base = Path(example).name.replace(".example.yaml", ".yaml")
            rel = f".dk/plugins/{name}/{base}"
            if not (project / rel).exists():
                tx.write(rel, (entry.root / example).read_bytes())
                seeded.append(rel)
        if scaffold.sync(project, tx=tx, quiet=True, force=force, lock_entries=new_lock):
            raise RuntimeError("sync refused; see the problems above")
        lock.write(project, new_lock, tx=tx)  # LAST
    except BaseException as exc:  # noqa: BLE001 - anything, including ^C, restores the tree
        tx.rollback()
        if isinstance(exc, KeyboardInterrupt):  # and stays an interruption: the CLI exits 128 + the signal
            emit.warn(f"{kind} {name}: nothing changed")
            raise
        return _fail(f"{kind} {name}: nothing changed ({exc})"), [], []
    return 0, [rel for _, rel in tx.changes], seeded


def _stage(project: Path, release: gitsrc.Release) -> tuple[validate.Entry | None, str]:
    """Cache the release and validate it from the cache. (entry, content_hash)."""
    target, digest = gitsrc.store(release.name, release.sha, list(release.files), {
        "visibility": release.visibility, "scope": release.scope, "source": release.source.location,
        "ref": release.ref, "kind": release.kind})
    core = validate.core_names(project)
    entry, problems = validate.load_entry(release.kind, target, core=core, name=release.name,
                                          file_prefix=f"{release.kind}:{release.name}")
    for p in problems:
        emit.event("error", f"  {p}", log=False)
    if entry is not None and (why := validate.requires_problem(entry.requires_dkify)):
        emit.event("error", f"{release.kind}:{release.name}: {why}", log=False)
        entry = None
    return entry, digest


def _finish(project: Path, action: str, release: gitsrc.Release, digest: str, entry, written, seeded) -> int:
    missing_env = [n for n in entry.requires_env if not os.environ.get(n)]
    payload = {"schema": RESULT_SCHEMA, "action": action, "kind": release.kind, "name": release.name,
               "version": release.version, "source": release.source.location, "ref": release.ref,
               "sha": release.sha, "content_hash": digest, "written": written, "seeded": seeded,
               "commands": sorted(entry.command_ids), "requires_env": list(entry.requires_env),
               "env_missing": missing_env, "visibility": release.visibility, "scope": release.scope}
    emit.event(f"{release.kind}.{action}", f"{release.kind} {release.name} {release.version} "
               f"({release.ref} @ {release.sha[:12]}) from {release.source.label}", **{
                   k: payload[k] for k in ("name", "version", "ref", "sha", "source")})
    human = [f"{action}ed {release.kind} {release.name} {release.version}: " + ", ".join(
        f"/{c}" for c in sorted(entry.command_ids))]
    if seeded:
        human.append("seeded config: " + ", ".join(seeded))
    if entry.requires_env:
        human.append("needs env: " + ", ".join(entry.requires_env)
                     + (f" (not set here: {', '.join(missing_env)})" if missing_env else ""))
    emit.result(payload, "\n".join(human))
    return 0


def _source_errors():
    return (gitsrc.SourceError, gitsrc.ResolveError, gitsrc.SourceConfigError, ValueError)


def add(project: Path, kind: str, request: str, *, source: str | None = None) -> int:
    locked = _locked(project)
    if locked is None:
        return 1
    try:
        name, version = gitsrc.parse_request(request)
    except gitsrc.ResolveError as exc:
        return _fail(str(exc), 2)
    if name in locked:
        row = locked[name]
        if row["kind"] != kind:
            return _fail(f"{name} is already installed as a {row['kind']}")
        if version in (None, row["version"]):
            emit.result({"schema": RESULT_SCHEMA, "action": "add", "name": name, "noop": True,
                         "version": row["version"]}, f"{kind} {name} {row['version']} is already installed")
            return 0
        return _fail(f"{name} is locked at {row['version']}; run `dkify {kind} update {name}@{version}`")
    if kind == "harness" and (paths.harness_base(project) / name).exists():
        return _fail(f"{paths.harness_base(project).name}/{name}/ already exists in this repo; a marketplace harness cannot share its name")
    problem = None
    try:
        release = gitsrc.resolve(request, gitsrc.configured(project), kind=kind, choose=source, project=project)
        entry, digest = _stage(project, release)
    except _source_errors() as exc:
        problem = str(exc)
    if problem:
        return _fail(problem)
    if entry is None:
        return _fail(f"{kind} {name}: refused; nothing changed")
    new_lock = {**locked, name: lock.row(kind, release.source.location, name, release.version, release.sha, digest)}
    code, written, seeded = _apply(project, kind, name, new_lock, entry=entry)
    return code or _finish(project, "add", release, digest, entry, written, seeded)


def update(project: Path, kind: str, requests: list[str], *, force: bool = False) -> int:
    locked = _locked(project)
    if locked is None:
        return 1
    if not requests:
        requests = sorted(n for n, r in locked.items() if r["kind"] == kind)
        if not requests:
            emit.result({"schema": RESULT_SCHEMA, "action": "update", "noop": True}, f"no {kind}s installed")
            return 0
    worst = 0
    for request in requests:
        worst = max(worst, _update_one(project, kind, request, force=force))
        locked = lock.load(project)
    return worst


def _update_one(project: Path, kind: str, request: str, *, force: bool) -> int:
    locked = lock.load(project)
    try:
        name, version = gitsrc.parse_request(request)
    except gitsrc.ResolveError as exc:
        return _fail(str(exc), 2)
    row = locked.get(name)
    if row is None or row["kind"] != kind:
        return _fail(f"{kind} {name} is not installed; run `dkify {kind} add {name}`")
    problem = None
    try:
        release = gitsrc.resolve(request, gitsrc.configured(project), kind=kind, choose=row["source"], project=project)
        if release.version == row["version"] and release.sha != row["sha"] and not gitsrc.is_dir(release.source):
            # a release tag is immutable; a dir: source is a working tree, where edits are the point (#545)
            raise gitsrc.IntegrityError(f"tag moved: {release.ref} in {release.source.label} now points at "
                                        f"{release.sha[:12]}, the lock pins {row['sha'][:12]}; refused")
        entry, digest = _stage(project, release)
        if release.sha == row["sha"] and digest != row["content_hash"]:
            raise gitsrc.IntegrityError(f"content changed: {release.ref} in {release.source.label} no longer "
                                        "matches the lock's content hash; refused")
    except _source_errors() as exc:
        problem = str(exc)
    if problem:
        return _fail(problem)
    if entry is None:
        return _fail(f"{kind} {name}: refused; nothing changed")
    if release.sha == row["sha"] and entry_state(project, name, row) == "ok" and not force:
        emit.result({"schema": RESULT_SCHEMA, "action": "update", "name": name, "noop": True,
                     "version": row["version"]}, f"{kind} {name} {row['version']} is up to date")
        return 0
    new_lock = {**locked, name: lock.row(kind, release.source.location, name, release.version, release.sha, digest)}
    code, written, seeded = _apply(project, kind, name, new_lock, entry=entry, force=force)
    return code or _finish(project, "update", release, digest, entry, written, seeded)


def _dependents(project: Path, name: str, locked: dict) -> list[str]:
    """Harnesses (repo-local or installed) whose requires.plugins names `name`."""
    core = validate.core_names(project)
    found = []
    base = paths.harness_base(project)
    if base.is_dir():
        for child in sorted(base.iterdir()):
            if (child / validate.HARNESS_FILE).is_file():
                entry, _ = validate.load_harness(child, core=core)
                if entry is not None and name in entry.requires_plugins:
                    found.append(f"app:{child.name}")
    for other, row in sorted(locked.items()):
        if row["kind"] != "harness":
            continue
        cache = gitsrc.cached(other, row["sha"], row["content_hash"])
        entry = validate.load_harness(cache, core=core, name=other)[0] if cache else None
        if entry is not None and name in entry.requires_plugins:
            found.append(f"harness:{other}")
    return found


def _backup_edited(project: Path, owner: str) -> list[str]:
    edited = [rel for rel, s in owner_files(project, owner).items() if s == "edited"]
    if edited:
        backup = project / ".dk" / "runs" / "backup" / time.strftime("%Y%m%d-%H%M%S")
        backup.mkdir(parents=True, exist_ok=True)
        for rel in edited:
            shutil.copy2(project / rel, backup / rel.replace("/", "__"))
        emit.event("backup", f"backed up {len(edited)} edited render(s) to {backup}", path=str(backup))
    return edited


def remove(project: Path, kind: str, name: str, *, force: bool = False) -> int:
    locked = _locked(project)
    if locked is None:
        return 1
    row = locked.get(name)
    if row is None or row["kind"] != kind:
        return _fail(f"{kind} {name} is not installed")
    try:
        if kind == "plugin" and (needs := _dependents(project, name, locked)):
            return _fail(f"{', '.join(needs)} require{'s' if len(needs) == 1 else ''} plugin {name}; "
                         "remove or change them first")
    except gitsrc.SourceError as exc:
        return _fail(str(exc))
    owner = f"{kind}:{name}"
    edited = [rel for rel, s in owner_files(project, owner).items() if s == "edited"]
    if edited and not force:
        return _fail(f"{owner}: {len(edited)} render(s) edited since dkify wrote them "
                     f"({', '.join(edited)}); rerun with --force (backs them up first)")
    if force:
        _backup_edited(project, owner)
    new_lock = {n: r for n, r in locked.items() if n != name}
    code, written, _ = _apply(project, kind, name, new_lock, force=force)
    if code:
        return code
    kept = sorted(str(p.relative_to(project)) for p in (project / ".dk" / "plugins" / name).glob("*")) \
        if (project / ".dk" / "plugins" / name).is_dir() else []
    emit.event(f"{kind}.remove", f"removed {kind} {name}", name=name)
    emit.result({"schema": RESULT_SCHEMA, "action": "remove", "kind": kind, "name": name, "removed": written,
                 "kept": kept}, f"removed {kind} {name}" + (f"; kept your config: {', '.join(kept)}" if kept else ""))
    return 0


def eject(project: Path, name: str) -> int:
    """Copy an installed marketplace harness into harness/<name>/ (owner harness: -> app:)
    and drop its lock row. The only way to fork one."""
    locked = _locked(project)
    if locked is None:
        return 1
    row = locked.get(name)
    if row is None or row["kind"] != "harness":
        return _fail(f"harness {name} is not installed from a marketplace")
    base = paths.harness_base(project)
    target = base / name
    if target.exists():
        return _fail(f"{base.name}/{name}/ already exists; nothing changed")
    problem = None
    try:
        files = gitsrc.dir_files(gitsrc.hydrate(project, name, row))
    except gitsrc.SourceError as exc:
        problem, files = str(exc), None
    if problem:
        return _fail(problem)

    def copy(tx) -> None:
        for rel, data in files:
            tx.write(f"{base.name}/{name}/{rel}", data)

    new_lock = {n: r for n, r in locked.items() if n != name}
    code, written, _ = _apply(project, "harness", name, new_lock, extra=copy)
    if code:
        return code
    emit.event("harness.eject", f"ejected harness {name} into {base.name}/{name}/ (owner app:{name})", name=name)
    emit.result({"schema": RESULT_SCHEMA, "action": "eject", "kind": "harness", "name": name, "written": written},
                f"harness {name} is now repo-local at {base.name}/{name}/; edit it there and run `dkify sync`")
    return 0


def list_rows(project: Path, kind: str) -> list[dict]:
    locked = lock.load(project)
    return [{"name": n, "kind": r["kind"], "version": r["version"], "source": r["source"], "sha": r["sha"],
             "ref": r["ref"], "state": entry_state(project, n, r)}
            for n, r in sorted(locked.items()) if r["kind"] == kind]


# What a plugin child must never be handed, whatever the variable is called. The names are what this tree uses; the
# shapes are what any GitHub credential looks like, so the next badly-named PAT cannot cross the boundary. A clean-proof
# run failed on exactly this leak: a token-shaped value reached the child (issue #123, publish refusals 2026-11-09).
_SECRET_SHAPES = (
    re.compile(r"gh[pousr]_[A-Za-z0-9]{16,}"),  # classic, OAuth, user, server, refresh
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),  # fine-grained
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),  # an App or deploy key
)
_SECRET_NAMES = frozenset({"GH_ENTERPRISE_TOKEN", "GH_RUNNER_TOKEN", "GIT_ASKPASS", "SSH_ASKPASS",
                           "DKIFY_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"})
_INTERPRETER_NAMES = frozenset({"VIRTUAL_ENV", "UV_PYTHON"})


def _is_secret(name: str, value: str) -> bool:
    return name in _SECRET_NAMES or any(shape.search(value) for shape in _SECRET_SHAPES)


def child_env(source: Mapping[str, str], *, connected: bool) -> tuple[dict[str, str], list[str]]:
    """The plugin child's environment, and the credential names it dropped (never their values).

    Four rules, in this order: the interpreter is the runtime's choice, so `VIRTUAL_ENV` and `UV_PYTHON` go; a
    credential-shaped value goes whatever its variable is called; the names above go by name; and a connected tree
    (D034) hands no plugin an OpenRouter key. Everything else survives, including non-credential tokens such as
    `NPM_TOKEN`. The caller logs the dropped names, so a leak becomes a record instead of a failure."""
    env: dict[str, str] = {}
    dropped: list[str] = []
    for name, value in source.items():
        if name in _INTERPRETER_NAMES or (connected and name == "OPENROUTER_API_KEY"):
            continue
        if _is_secret(name, value):
            dropped.append(name)
            continue
        env[name] = value
    return env, sorted(dropped)


def plugin_exec(project: Path, name: str, args: list[str], *, stdin: str | None = None,
                timeout: float | None = None, kind: str | None = None,
                env: dict[str, str] | None = None) -> int | tuple[int, str]:
    """Run the plugin's runtime entry with `uv run --project <copy>` in its own environment,
    as a child process; never inside dkify. The runtime is copied out of the (hashed) cache
    once per sha, so uv's venv and lockfile never alter the cached entry. uv and all it starts
    lead their own session (`dkify.proc`): a signal to dkify ends them and exits 128 + it, and what
    the plugin leaves running when uv exits goes a second later. A gate (`stdin`) that outlives
    `timeout` seconds loses its whole group the same way, and raises TimeoutError.

    With `kind`, the entry is the kind's own console script (`entry`, else `runtime.entry`) and the
    kind is its `argv[1]`; `stdin` carries the step's input mapping as one JSON object."""
    from dkify import config, proc

    locked = _locked(project)
    if locked is None:
        return 1
    row = locked.get(name)
    if row is None or row["kind"] != "plugin":
        return _fail(f"plugin {name} is not installed", 2)
    problem = None
    try:
        cache = gitsrc.hydrate(project, name, row)
    except gitsrc.SourceError as exc:
        problem, cache = str(exc), None
    if problem:
        return _fail(problem)
    entry, problems = validate.load_plugin(cache, core=validate.core_names(project), name=name)
    if entry is None:
        return _fail("; ".join(map(str, problems)))
    if not entry.runtime:
        return _fail(f"plugin {name} declares no runtime", 2)
    script = entry.runtime["entry"]
    if kind is not None:
        found = declared(entry, kind)
        if found is None:
            return _fail(f'plugin {name} declares no step kind "{kind}"', 2)
        script = found.entry
    uv = shutil.which("uv")
    if uv is None:
        return _fail("`dkify plugin exec` needs uv on PATH (https://docs.astral.sh/uv/)", 2)
    runtime = paths.dk_home() / "share" / "runtimes" / name / row["sha"]
    if not runtime.is_dir():
        runtime.parent.mkdir(parents=True, exist_ok=True)
        tmp = runtime.parent / f".{row['sha']}.tmp-{os.getpid()}"
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(cache / entry.runtime["path"], tmp, symlinks=False)
        try:
            os.replace(tmp, runtime)
        except OSError:
            shutil.rmtree(tmp, ignore_errors=True)  # a concurrent copy won; identical content
    # The runtime's own requires-python picks its interpreter (dk-core: <3.13, dkify: 3.14). Connected to DK-OS
    # (its egress marker, a worktree's in its main checkout), no plugin gets an OpenRouter key: D034, as nudges.
    connected = (config.ops_dir(project) / "egress.json").is_file()
    extra = dict(env or {})  # the caller's own variables (#747): passed to the child, never set in os.environ
    env, dropped = child_env(os.environ, connected=connected)
    if dropped:
        emit.event("plugin.env", "", name=name, dropped=dropped, log=True)  # names, never values
    shim = paths.dk_home() / "bin" / "dkify"
    # DK_PROJECT_ROOT: the task's files. DK_CONNECTION_ROOT: where the DK-OS connection lives (paths.connection_root).
    env.update({"DK_PROJECT_ROOT": str(project), "DK_CONNECTION_ROOT": str(paths.connection_root(project)),
                "DK_PLUGIN_CONFIG": str(project / ".dk" / "plugins" / name),
                "UV_PROJECT_ENVIRONMENT": str(runtime / ".venv"),  # DKIFY_BIN: this dkify, not PATH's (#516)
                "DKIFY_BIN": str(shim) if shim.is_file() else (shutil.which("dkify") or sys.argv[0])})
    env.update(gitsrc.credential_env(env))
    env.update(extra)
    tail = [kind, *args] if kind is not None else list(args)  # the kind is always argv[1]
    argv = [uv, "run", "--quiet", "--project", str(runtime), script, *tail]
    emit.event("plugin.exec", "", name=name, entry=entry.runtime["entry"], log=True)
    if stdin is None:
        code = proc.run(argv, cwd=project, env=env, stdin=None, stdout=None, stderr=None, reap=1.0)[0]
        return code if code >= 0 else 128 - code  # uv killed by a signal: the shell's convention
    # A plugin gate (task verify): the request on stdin, stdout captured for the result line.
    code, out, _, late = proc.run(argv, cwd=project, env=env, input=stdin.encode(), stderr=None, timeout=timeout,
                                  reap=1.0)
    if late:
        raise TimeoutError(f"plugin {name} timed out after {timeout}s")
    return code, out.decode("utf-8", "replace")


def declared(entry: validate.Entry, kind: str) -> stepkind.Kind | None:
    """The step kind `kind` that the plugin's manifest declares, or None."""
    return next((found for found in entry.steps if found.kind == kind), None)


def plugin_kind(project: Path, name: str, kind: str, pairs: list[str], *,
                timeout: float | None = None) -> tuple[stepkind.Outcome, str]:
    """Resolve a declared kind, check the step's inputs, run it, and validate its result.

    Returns the outcome and the raw result line, so the caller decides what to print and record.
    The payload never enters a run record or a log, and a failure is never a pass.
    """
    locked = _locked(project)
    if locked is None:
        return stepkind.Outcome("failed", 1, "output", "the plugin lock cannot be read"), ""
    row = locked.get(name)
    if row is None or row["kind"] != "plugin":
        return stepkind.Outcome("failed", 1, "output", f"plugin {name} is not installed"), ""
    problem = None
    try:
        cache = gitsrc.hydrate(project, name, row)
    except gitsrc.SourceError as exc:
        problem, cache = str(exc), None
    if cache is None:
        return (stepkind.Outcome("failed", 1, "output", problem or f"plugin {name} is unreadable"),
                "")
    entry, problems = validate.load_plugin(cache, core=validate.core_names(project), name=name)
    if entry is None:
        return stepkind.Outcome("failed", 1, "output", "; ".join(map(str, problems))), ""
    found = declared(entry, kind)
    if found is None:
        return (stepkind.Outcome("failed", 1, "output",
                                 f'plugin {name} declares no step kind "{kind}"'), "")
    mapping, refused = stepkind.inputs_for(found, pairs)
    if mapping is None:
        return stepkind.Outcome("failed", 1, "output", "; ".join(refused)), ""
    try:
        code, out = plugin_exec(project, name, [], kind=kind, stdin=json.dumps(mapping),
                                timeout=timeout)
    except TimeoutError as exc:
        return stepkind.Outcome("failed", 1, "budget", str(exc)), ""
    lines = out.strip().splitlines()
    return stepkind.outcome(found, int(code), out), lines[-1] if lines else ""


def declared_kinds(project: Path, name: str) -> frozenset[str]:
    """The kind slugs `name`'s manifest declares, from the lock and this machine's cache.

    Empty when the plugin is not installed or its tree is not here: `plugin exec` then passes the
    arguments through to the runtime entry, as it always has."""
    try:
        row = lock.load(project).get(name)
    except lock.LockError:
        return frozenset()
    if row is None or row.get("kind") != "plugin":
        return frozenset()
    try:
        cache = gitsrc.cached(name, row["sha"], row["content_hash"])
    except (gitsrc.SourceError, gitsrc.IntegrityError):
        return frozenset()
    if cache is None:
        return frozenset()
    found, _problems = stepkind.load_kinds(cache, name)
    return frozenset(kind.kind for kind in found.values())
