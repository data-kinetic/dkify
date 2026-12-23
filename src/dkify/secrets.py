"""`dkify secrets`: one front door to an app's Kubernetes Secrets in a PQ SOPS custody repository (intent 930).

Agents and CI run the read-only verbs; they never decrypt:

    dkify secrets check                  # .dk/secrets.toml against the custody tree; exit 1 on a finding
    dkify secrets list [--namespace NS]  # what the custody tree holds: names, keys, age, flags
    dkify secrets inventory --write      # in the custody repo: .dk/secrets-inventory.json, value-free
    dkify secrets request NS NAME KEY    # ask the custody repo's owners for a value (an issue; never the value)

The person who holds the operator key runs the writing verbs on a custody checkout. A value only ever arrives on
stdin and leaves through `sops`' stdin; it is never an argument, printed or logged:

    dkify secrets set NS NAME KEY < value     # add or replace one key (creates the file if new)
    dkify secrets edit NS NAME                # sops edit, in your editor
    dkify secrets rotate NS NAME              # sops rotate: a fresh data key, same recipients
    ... --commit                              # then commit on a new branch in the custody repo

The custody checkout is `--custody`, else `[secrets] custody`, else `$DKIFY_SECRETS_CUSTODY`, else the project itself
when it has a `secrets/` folder (run inside the custody repo).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from dkify import config, emit, paths

ENV_CUSTODY = "DKIFY_SECRETS_CUSTODY"


# ----------------------------------------------------------------------------- resolution


def _project_cfg() -> tuple[Path | None, dict]:
    project = paths.find_project()
    if project is None:
        return None, {}
    cfg, _ = config.load(project)
    return project, cfg


def custody_root(args: argparse.Namespace, project: Path | None, cfg: dict) -> Path | None:
    """The custody checkout: flag, then config (relative to the project), then the environment, then the project
    itself when it is the custody repo."""
    raw = getattr(args, "custody", None) or (config.get(cfg, "secrets.custody") if cfg else None) \
        or os.environ.get(ENV_CUSTODY)
    if not raw:
        # Inside the custody repo itself: its own secrets/ tree.
        return project.resolve() if project is not None and (project / "secrets").is_dir() else None
    path = Path(raw).expanduser()
    if not path.is_absolute() and project is not None and not getattr(args, "custody", None):
        path = project / path
    return path.resolve()


def _need_custody(args: argparse.Namespace, project: Path | None, cfg: dict) -> Path | None:
    root = custody_root(args, project, cfg)
    if root is None:
        emit.event("error", f"no custody checkout: pass --custody, set [secrets] custody, or {ENV_CUSTODY}",
                   log=False)
        return None
    if not (root / "secrets").is_dir():
        emit.event("error", f"{root} has no secrets/ folder: not a custody checkout", log=False)
        return None
    return root


def _secret_file(custody: Path, target: str, namespace: str, name: str) -> Path:
    """The file that defines NAME in NAMESPACE, found by its metadata; a new one is `<ns>/<name>.sops.yaml`."""
    from dkify import secrets_store as store

    for item in store.scan(custody, target).files:
        if item.namespace == namespace and item.name == name:
            return custody / item.path
    return store.target_root(custody, target) / namespace / f"{name}.sops.yaml"


def _target(args: argparse.Namespace, project: Path | None) -> str | None:
    """The target folder: the flag, else the project's own declaration."""
    if getattr(args, "target", None):
        return args.target
    if project is not None:
        from dkify import secrets_store as store

        manifest = project / store.MANIFEST
        if manifest.is_file():
            try:
                return store.load_manifest(manifest).target
            except store.ManifestError:
                return None
    return None


# ----------------------------------------------------------------------------- read-only verbs


def cmd_check(args: argparse.Namespace) -> int:
    from dkify import secrets_store as store

    project, cfg = _project_cfg()
    if project is None:
        emit.event("error", paths.no_project(), log=False)
        return 2
    manifest_path = project / store.MANIFEST
    if not manifest_path.is_file():
        emit.event("error", f"no {store.MANIFEST}: declare the Secrets this app reads (see /dk-secrets)", log=False)
        return 2
    try:
        manifest = store.load_manifest(manifest_path)
    except store.ManifestError as exc:
        emit.event("error", f"{store.MANIFEST}{exc}" if str(exc).startswith("/") else str(exc), log=False)
        return 2
    custody = _need_custody(args, project, cfg)
    if custody is None:
        return 2
    found = store.findings(manifest, custody)
    errors = [f for f in found if f.level == "error"]
    if not emit.JSON:
        for f in found:
            emit.say(f"{f.level.upper():5}  {f.rule:20} {f.pointer}: {f.message}")
    declared = sum(len(s.namespaces) for s in manifest.secrets)
    human = (f"secrets check: {declared} declared Secret(s) in {manifest.target}, "
             f"{len(errors)} error(s), {len(found) - len(errors)} warning(s)")
    emit.result({"ok": not errors, "target": manifest.target, "declared": declared,
                 "findings": [f.as_dict() for f in found]}, human)
    return 1 if errors else 0


def cmd_list(args: argparse.Namespace) -> int:
    from dkify import secrets_store as store

    project, cfg = _project_cfg()
    custody = _need_custody(args, project, cfg)
    if custody is None:
        return 2
    doc = store.inventory(custody)
    rows = [r for r in doc["secrets"]
            if (not args.namespace or r["namespace"] == args.namespace)
            and (not args.target or r["target"] == args.target)]
    if not emit.JSON:
        for r in rows:
            flags = f"  [{', '.join(r['flags'])}]" if r["flags"] else ""
            emit.say(f"{r['target']}/{r['namespace']}/{r['name']}  keys: {', '.join(r['keys'])}  "
                     f"modified {r['lastmodified'] or '?'}{flags}")
    emit.result({"secrets": rows}, f"{len(rows)} Secret(s)")
    return 0


def cmd_inventory(args: argparse.Namespace) -> int:
    from dkify import secrets_store as store

    project, cfg = _project_cfg()
    custody = _need_custody(args, project, cfg)
    if custody is None:
        return 2
    body = json.dumps(store.inventory(custody), indent=2, sort_keys=True) + "\n"
    out = custody / store.INVENTORY
    current = out.read_text(encoding="utf-8") if out.is_file() else None
    if args.check:
        ok = current == body
        emit.result({"ok": ok, "path": store.INVENTORY},
                    f"{store.INVENTORY} is current" if ok else
                    f"{store.INVENTORY} is stale: run `dkify secrets inventory --write`")
        return 0 if ok else 1
    if args.write:
        if current != body:
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".json.tmp")
            tmp.write_text(body, encoding="utf-8")
            os.replace(tmp, out)
            emit.event("secrets.inventory", f"wrote {store.INVENTORY}", path=str(out))
        emit.result({"ok": True, "path": store.INVENTORY, "changed": current != body},
                    f"{store.INVENTORY} {'written' if current != body else 'unchanged'}")
        return 0
    if emit.JSON:  # --json keeps its one-event-per-line contract
        emit.result(json.loads(body))
    else:
        sys.stdout.write(body)
    return 0


def cmd_request(args: argparse.Namespace) -> int:
    from dkify import proc

    project, cfg = _project_cfg()
    repo = args.repo or (config.get(cfg, "secrets.repo") if cfg else None)
    if not repo:
        emit.event("error", "no custody repo: pass --repo or set [secrets] repo (owner/name)", log=False)
        return 2
    from dkify import secrets_store as store

    for value, pattern, what in ((args.namespace, store.PART, "namespace"), (args.name, store.NAME, "Secret name"),
                                 (args.key, store.KEY, "key")):
        if not pattern.match(value):
            emit.event("error", f"{what} {value!r} is not valid", log=False)
            return 2
    target = _target(args, project) or "<target>"
    origin = ""
    if project is not None:
        remote = paths.git(project, "remote", "get-url", "origin") or ""
        origin = remote.strip()
    title = f"secret: {args.namespace}/{args.name} key {args.key}"
    body = "\n".join([
        f"A value is needed for key `{args.key}` of Secret `{args.name}` in namespace `{args.namespace}`.",
        "",
        f"- File: `secrets/{target}/{args.namespace}/` (the file whose metadata names `{args.name}`)",
        f"- Why: {args.reason or 'not given'}",
        f"- Asked from: {origin or 'unknown repo'}",
        "",
        "Set it on a host with the operator key, value on stdin only:",
        "",
        "```",
        f"dkify secrets set {args.namespace} {args.name} {args.key} --target {target} --commit < /path/to/value",
        "```",
        "",
        "Never paste the value into this issue.",
    ])
    if args.dry_run:
        emit.result({"repo": repo, "title": title, "body": body}, f"{title}\n\n{body}")
        return 0
    code, out, err, _ = proc.run(["gh", "issue", "create", "--repo", repo, "--title", title, "--body-file", "-"],
                                 cwd=project or Path.cwd(), input=body.encode("utf-8"), timeout=60)
    if code != 0:
        emit.event("error", f"gh issue create failed ({code}): {err.decode('utf-8', 'replace').strip()[:300]}",
                   log=False)
        return 1
    url = out.decode("utf-8", "replace").strip()
    emit.event("secrets.request", f"asked {repo} for {args.namespace}/{args.name} {args.key}: {url}", url=url)
    emit.result({"url": url, "title": title}, url)
    return 0


# ----------------------------------------------------------------------------- operator verbs


def _sops_env() -> dict[str, str]:
    """`sops` sees the operator's own key configuration, nothing added."""
    return dict(os.environ)


def _git(custody: Path, *argv: str) -> int:
    """One git child as a session leader (`proc.run`): a timeout or ^C ends its hooks too, not git alone."""
    from dkify import proc

    code, _, _, timed_out = proc.run(["git", *argv], cwd=custody, timeout=120)
    return 124 if timed_out else code


def _index_clean(custody: Path) -> bool:
    """True when nothing is staged in the custody checkout, so `--commit` records the Secret alone."""
    code = _git(custody, "diff", "--cached", "--quiet")
    if code == 0:
        return True
    why = "staged changes" if code == 1 else f"git exited {code}"
    emit.event("error", f"the index in {custody} is not clean ({why}): commit or unstage them first, "
                        "or drop --commit", log=False)
    return False


def _commit(custody: Path, path: Path, message: str) -> int:
    stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    slug = path.name.removesuffix(".sops.yaml")
    branch = f"secrets/{path.parent.name}-{slug}-{stamp}"
    rel = str(path.relative_to(custody))
    for argv in (["switch", "-c", branch], ["add", "--", rel], ["commit", "-m", message, "--", rel]):
        if _git(custody, *argv) != 0:
            emit.event("error", f"git {argv[0]} failed in {custody}", log=False)
            return 1
    emit.event("secrets.commit", f"committed on {branch}: push it and open the PR", branch=branch)
    return 0


def _writable(args: argparse.Namespace) -> tuple[Path, Path, str] | None:
    """custody, file, target for NS NAME; None after an error."""
    from dkify import secrets_store as store

    project, cfg = _project_cfg()
    custody = _need_custody(args, project, cfg)
    if custody is None:
        return None
    target = _target(args, project)
    if target is None:
        emit.event("error", f"no target: pass --target or run inside an app with {store.MANIFEST}", log=False)
        return None
    for value, pattern, what in ((args.namespace, store.PART, "namespace"), (args.name, store.NAME, "Secret name")):
        if not pattern.match(value):
            emit.event("error", f"{what} {value!r} is not valid", log=False)
            return None
    if getattr(args, "commit", False) and not _index_clean(custody):
        return None
    return custody, _secret_file(custody, target, args.namespace, args.name), target


def cmd_set(args: argparse.Namespace) -> int:
    from dkify import proc
    from dkify import secrets_store as store

    if not store.KEY.match(args.key):
        emit.event("error", f"key {args.key!r} is not a valid Secret key", log=False)
        return 2
    if sys.stdin.isatty():
        emit.event("error", "the value is read from stdin only: pipe or redirect it (`< file`), never type it "
                            "where it echoes", log=False)
        return 2
    located = _writable(args)
    if located is None:
        return 2
    custody, path, _ = located
    raw = sys.stdin.buffer.read()
    if raw.endswith(b"\n") and not args.keep_newline:
        raw = raw[:-1]
    if not raw:
        emit.event("error", "stdin was empty: no value to set", log=False)
        return 2
    value = raw.decode("utf-8")
    rel = path.relative_to(custody).as_posix()
    if path.is_file():
        argv = ["sops", "set", "--value-stdin", str(path), f'["stringData"]["{args.key}"]']
        code, _, err, _ = proc.run(argv, cwd=custody, env=_sops_env(), input=json.dumps(value).encode("utf-8"),
                                   timeout=120)
        verb = "set"
    else:
        doc = {"apiVersion": "v1", "kind": "Secret",
               "metadata": {"name": args.name, "namespace": args.namespace},
               "type": "Opaque", "stringData": {args.key: value}}
        path.parent.mkdir(parents=True, exist_ok=True)
        argv = ["sops", "encrypt", "--input-type", "json", "--output-type", "yaml",
                "--filename-override", str(path), "--output", str(path)]
        code, _, err, _ = proc.run(argv, cwd=custody, env=_sops_env(), input=json.dumps(doc).encode("utf-8"),
                                   timeout=120)
        verb = "created"
    del value, raw
    if code != 0:
        emit.event("error", f"sops failed ({code}) on {rel}: {_sops_error(err)}", log=False)
        return 1
    emit.event("secrets.set", f"{verb} {args.namespace}/{args.name} key {args.key} in {rel}", path=rel,
               key=args.key)
    if args.commit:
        return _commit(custody, path, f"secrets({args.namespace}): {verb} {args.name} {args.key}")
    return 0


def _sops_error(err: bytes) -> str:
    """sops' own error line, first 300 characters: it names files and keys, never decrypted values."""
    text = err.decode("utf-8", "replace").strip().splitlines()
    return (text[-1] if text else "no message")[:300]


def cmd_edit(args: argparse.Namespace) -> int:
    import subprocess

    located = _writable(args)
    if located is None:
        return 2
    custody, path, _ = located
    if not path.is_file():
        emit.event("error", f"{args.namespace}/{args.name} has no file yet: create it with `dkify secrets set`",
                   log=False)
        return 2
    # Interactive: the editor needs the terminal, so this child is not a session leader (proc.run would make it one).
    code = subprocess.call(["sops", "edit", str(path)], cwd=custody, env=_sops_env())  # noqa: S603  [NSHLL] argv
    rel = path.relative_to(custody).as_posix()
    if code not in (0, 200):  # 200: sops' "file has not changed"
        emit.event("error", f"sops edit exited {code} on {rel}", log=False)
        return 1
    if code == 200:
        emit.result({"changed": False, "path": rel}, f"{rel} unchanged")
        return 0
    emit.event("secrets.edit", f"edited {rel}", path=rel)
    if args.commit:
        return _commit(custody, path, f"secrets({args.namespace}): edit {args.name}")
    return 0


def cmd_rotate(args: argparse.Namespace) -> int:
    from dkify import proc

    located = _writable(args)
    if located is None:
        return 2
    custody, path, _ = located
    rel = path.relative_to(custody).as_posix()
    if not path.is_file():
        emit.event("error", f"no file for {args.namespace}/{args.name}", log=False)
        return 2
    code, _, err, _ = proc.run(["sops", "rotate", "--in-place", str(path)], cwd=custody, env=_sops_env(),
                               timeout=120)
    if code != 0:
        emit.event("error", f"sops rotate failed ({code}) on {rel}: {_sops_error(err)}", log=False)
        return 1
    emit.event("secrets.rotate", f"rotated the data key of {rel}", path=rel)
    if args.commit:
        return _commit(custody, path, f"secrets({args.namespace}): rotate {args.name} data key")
    return 0


# ----------------------------------------------------------------------------- parser


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("secrets", help="an app's Kubernetes Secrets in a PQ SOPS custody repo: check, list, "
                                       "request, and (operator) set, edit, rotate")
    s = p.add_subparsers(dest="secrets_action", metavar="<action>", required=True)

    def custody(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--custody", metavar="DIR",
                            help=f"the custody repo checkout (default: [secrets] custody, then ${ENV_CUSTODY})")

    c = s.add_parser("check", help="compare .dk/secrets.toml with the custody tree, reading no value")
    custody(c)
    c.set_defaults(fn=cmd_check)

    ls = s.add_parser("list", help="every Secret in the custody tree: names, keys, last modified, flags")
    custody(ls)
    ls.add_argument("--namespace", help="only this namespace")
    ls.add_argument("--target", help="only this target folder under secrets/")
    ls.set_defaults(fn=cmd_list)

    inv = s.add_parser("inventory", help="the custody tree's value-free inventory (.dk/secrets-inventory.json)")
    custody(inv)
    mode = inv.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="write .dk/secrets-inventory.json when it differs")
    mode.add_argument("--check", action="store_true", help="exit 1 when .dk/secrets-inventory.json is stale")
    inv.set_defaults(fn=cmd_inventory)

    req = s.add_parser("request", help="open an issue in the custody repo asking for a value (never the value)")
    req.add_argument("namespace", help="the Secret's namespace")
    req.add_argument("name", help="the Secret's metadata.name")
    req.add_argument("key", help="the key that needs a value")
    req.add_argument("--reason", help="why the value is needed (no value, ever)")
    req.add_argument("--repo", help="the custody repo, owner/name (default: [secrets] repo)")
    req.add_argument("--target", help="the target folder (default: .dk/secrets.toml's)")
    req.add_argument("--dry-run", action="store_true", help="print the issue instead of opening it")
    req.set_defaults(fn=cmd_request)

    def writable(parser: argparse.ArgumentParser) -> None:
        custody(parser)
        parser.add_argument("namespace", help="the Secret's namespace")
        parser.add_argument("name", help="the Secret's metadata.name")
        parser.add_argument("--target", help="the target folder (default: .dk/secrets.toml's)")
        parser.add_argument("--commit", action="store_true",
                            help="commit the change on a new secrets/<ns>-<name>-<utc> branch in the custody repo")

    st = s.add_parser("set", help="(operator) add or replace one key; the value is read from stdin only")
    writable(st)
    st.add_argument("key", help="the Secret key to set")
    st.add_argument("--keep-newline", action="store_true", help="keep a trailing newline from stdin in the value")
    st.set_defaults(fn=cmd_set)

    ed = s.add_parser("edit", help="(operator) open the Secret in sops edit")
    writable(ed)
    ed.set_defaults(fn=cmd_edit)

    ro = s.add_parser("rotate", help="(operator) give the Secret a fresh data key (sops rotate)")
    writable(ro)
    ro.set_defaults(fn=cmd_rotate)
