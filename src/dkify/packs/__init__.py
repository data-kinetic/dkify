"""dkify pack — installable domain harnesses ("packs").

A pack is a self-contained domain harness scaffolded as `.dk-<slug>/` next to
the core `.dk/`. Pack templates live under `templates/packs/<name>/`:

    templates/packs/<name>/
      pack.yaml          # manifest: slug, description, commands, requires{services,env,mcp}
      *.example.yaml     # each -> .dk-<slug>/*.yaml (config, capabilities, ...)
      bootstrap.md
      memory/ processes/ templates/   # copied verbatim
      commands/<cmd>.md  # rendered per agent into each agent's command dir
      runtime/           # Python package vendored to .dk-<slug>/runtime/

This module owns pack discovery + the reusable `scaffold_pack()` used by both
`dkify init --packs ...` and `dkify pack add <name>`.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import typer
import yaml
from rich.table import Table

from dkify.agents import INTEGRATIONS

from dkify.output import console
from dkify import output

pack_app = typer.Typer(help="Install and manage domain packs (.dk-<slug>/ harnesses).")

# Neutral MCP server shapes per logical integration a pack may require. Wired
# per-agent via the integration's scaffold_mcp() when a pack declares it in
# requires.mcp. URLs/commands are best-effort defaults; users adjust as needed.
#
# These are the SHARED ones — hosted services several packs want. A pack that needs a server
# only it knows about declares it inline instead, under `requires.mcp_servers` (see
# `_pack_mcp_servers` below), which is how a pack ships its own launcher script without every
# other project carrying a registry entry for it.
PACK_MCP_SERVERS = {
    "hubspot": {"hubspot": {"transport": "http", "url": "https://mcp.hubspot.com/mcp"}},
    "gmail": {"gmail": {"transport": "http", "url": "https://mcp.google.com/gmail"}},
    "gdrive": {"gdrive": {"transport": "http", "url": "https://mcp.google.com/drive"}},
}


def _pack_mcp_servers(manifest: dict, pack_root: Path) -> dict:
    """Every MCP server this pack needs: the shared logical ones, plus its own declarations.

        requires:
          mcp: [hubspot]                    # a shared server from PACK_MCP_SERVERS
          mcp_servers:                      # this pack's own, self-contained
            qbo-mcp:
              transport: stdio
              command: scripts/bash/qbo-mcp-launch.sh   # relative to the PACK root
              description: QuickBooks Online MCP server (read-only by default)
              env: { QBO_READ_ONLY: "true" }

    The inline form exists because the alternative — a registry entry in this file for every
    pack-specific server — makes a pack's requirements something the CLI has to know about
    rather than something the pack states. That is how a pack comes to be installable but not
    runnable: its manifest names a server the generator has never heard of, and nothing says so.
    """
    from dkify.agents.base import normalize_mcp_spec

    requires = manifest.get("requires") or {}
    out: dict = {}
    for logical in requires.get("mcp") or []:
        for name, spec in (PACK_MCP_SERVERS.get(logical) or {}).items():
            out[name] = normalize_mcp_spec(spec, pack_root=pack_root)
    for name, spec in (requires.get("mcp_servers") or {}).items():
        out[name] = normalize_mcp_spec(spec, pack_root=pack_root)
    return out


def _find_templates_dir() -> Path:
    from dkify.scaffold.init import _find_templates_dir as _ft

    return _ft()


def _dkify_version() -> str:
    from dkify import __version__

    return __version__


from dkify.packs.validate import (  # noqa: E402
    PackError,
    PackManifestError,
    assert_valid,
    validate_manifest,
)

def _packs_dir(templates_dir: Optional[Path] = None) -> Path:
    return (templates_dir or _find_templates_dir()) / "packs"


def available_packs(templates_dir: Optional[Path] = None) -> dict[str, dict]:
    """Discover packs by scanning templates/packs/*/pack.yaml. Keyed by name."""
    packs: dict[str, dict] = {}
    root = _packs_dir(templates_dir)
    if not root.is_dir():
        return packs
    for child in sorted(root.iterdir()):
        manifest = child / "pack.yaml"
        if child.is_dir() and manifest.exists():
            data = yaml.safe_load(manifest.read_text()) or {}
            # Validated here, and raising, because this is the tree dkify SHIPS: a bad
            # manifest in `templates/packs/` is a release defect, and the alternative is
            # what this replaces — `.get()`-with-fallback that installed a manifest whose
            # `require:` typo silently dropped every service, env var and MCP server it
            # declared. dkify's own suite validates all of them, so this should never fire
            # in a release; it fires for whoever is editing a pack right now.
            assert_valid(data, dirname=child.name, source=str(manifest))
            data.setdefault("name", child.name)
            data.setdefault("slug", data["name"])
            packs[data["name"]] = data
    return packs


def installed_manifest_errors(project_root: Path, slug: str) -> list:
    """Problems with a pack manifest already on disk in a project.

    Reported, never raised. An installed `pack.yaml` may have been written by a dkify that
    had no schema, and making a project unusable over a manifest it did not choose is the
    wrong trade — `doctor` says so instead (DK018/DK019).
    """
    try:
        path = pack_dir(project_root, slug) / "pack.yaml"
        data = yaml.safe_load(path.read_text()) or {}
    except (OSError, RuntimeError, yaml.YAMLError) as exc:
        return [PackError("pack.yaml", f"unreadable: {exc}")]
    return validate_manifest(data, dirname=slug, source=str(path))


# ---------- project config helpers ----------


def _project_config_path(project_root: Path) -> Path:
    return project_root / ".dk" / "config.yaml"


def _read_project_config(project_root: Path) -> dict:
    p = _project_config_path(project_root)
    return (yaml.safe_load(p.read_text()) or {}) if p.exists() else {}


def _write_project_config(project_root: Path, cfg: dict) -> None:
    # The comment-preserving writer (#255), not `yaml.dump`, which dropped every comment.
    from dkify.config import write_config

    write_config(project_root, cfg)


def _record_pack(project_root: Path, manifest: dict) -> None:
    cfg = _read_project_config(project_root)
    packs = list(cfg.get("packs") or [])
    slug = manifest["slug"]
    if slug not in packs:
        packs.append(slug)
    cfg["packs"] = packs
    _write_project_config(project_root, cfg)


ENV_EXAMPLE_HEADER = """\
# .env.example — environment template for this dk project.
#
# Copy to .env.local (gitignored) and fill in the values:
#     cp .env.example .env.local
#
# `dkify check` validates that each installed pack's required vars are set. Pack
# requirements are appended below by `dkify init --packs …` / `dkify pack add …`.
"""


def ensure_env_example(project_root: Path) -> Path:
    """Create the committed `.env.example` template (with the usage header) if absent. Idempotent.

    The companion `.env.local` (gitignored) holds the real values and is read by the runtime +
    `dkify check`. Called by `init` (always) and by each pack scaffold (before appending its vars)."""
    example = project_root / ".env.example"
    if not example.exists():
        example.write_text(ENV_EXAMPLE_HEADER)
    return example


def _aggregate_env(project_root: Path, manifest: dict):
    """Append a pack's required env vars to .env.example (idempotent)."""
    from dkify import __version__
    from dkify.scaffold import manifest as mf
    from dkify.scaffold.owned import env_artifact
    from dkify.scaffold.refresh import apply
    m = mf.load(project_root)
    mf.require_writable(m)  # before .env.example is touched, not only before the save
    report = apply([env_artifact(project_root, _read_project_config(project_root), [manifest])],
                   m, project_root, dkify_version=__version__)
    mf.save(project_root, m, dkify_version=__version__)
    return report


# ---------- the reusable scaffolder ----------


class VendoredTreeDivergence(RuntimeError):
    """A vendored tree holds files this template does not, so a vendor would delete them.

    Vendoring used to be rmtree-then-copy. Anything a project added under a vendored tree
    (`.dk/runtime-base/`, `.dk/distributor/`, `.dk/plane/`) and did not upstream goes on the
    next `pack add` or `upgrade`, with no diff and a zero exit — at the moment the operator is
    least suspicious, because they ran an upgrade.

    It has happened. dk-ops lost `dk_runtime/connectors/hubspot.py` (527 lines, four importers)
    from a clean tree mid-session; it was logged as blocker B001 with the cause guessed as
    "likely a dkify upgrade" and restored from git. On 2026-08-10 the guess was confirmed — that
    file plus 105 lines of `SyncResult` in `connectors/__init__.py` were in the project and not
    in the template. Git made it recoverable, which is luck about where the file lived, not a
    property of this tool.

    Not silently skipping the delete instead: a file removed upstream on purpose would then
    linger forever and the vendored tree would drift from what this template describes. The tool
    cannot tell those two cases apart; the project can. So it stops and says what it found.

    THE REVERSE HAZARD, for whoever edits a template tree. Enlarging
    `templates/scaffold-runtime-base/` is always safe — orphans are `project - template`, so
    adding a file can only shrink that set. REMOVING one is not: every project that has the
    file and has not deleted it locally starts reporting a divergence at once, on a file they
    never touched. Deprecate in place (see `dk_shared/__init__.py`, kept as a shim for exactly
    this reason) and delete a release later.
    """


class RuntimeBaseDivergence(VendoredTreeDivergence):
    """The runtime-base flavour of the above.

    Kept as a distinct name because `upgrade` and `doctor` catch it by name around the
    runtime-base vendor specifically, and because a distributor divergence reported as a
    "runtime base" problem sends the reader to the wrong directory. Catch
    `VendoredTreeDivergence` when you mean "any vendored tree".
    """


#: Not local work — regenerated by any test run or bootstrap script, and reporting it would make
#: the check fire constantly and get it switched off. `.venv` is here for a second reason too:
#: see `vendor_tree`, which must not delete a bootstrapped environment.
_VENDOR_IGNORE = ("__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".venv")


def _orphans(src: Path, dst: Path, retired: frozenset[str] = frozenset()) -> list[str]:
    """Files under `dst` with no counterpart under `src` — what a vendor would destroy.

    `retired` are paths (relative to `dst`) already established as dkify's own, untouched
    retired files — see `RETIRED_VENDORED_FILES`. They are removed by the vendor, but they are
    not the user's work, so they are not orphans.
    """
    def rel(root: Path) -> set:
        return {
            p.relative_to(root)
            for p in root.rglob("*")
            if p.is_file() and not p.name.endswith(".pyc")
            and not any(part in _VENDOR_IGNORE for part in p.relative_to(root).parts)
        }

    return sorted(str(p) for p in (rel(dst) - rel(src)) if p.as_posix() not in retired)


def _tree_differs(src: Path, dst: Path) -> bool:
    """Would a vendor change anything? Byte-compared, not timestamped.

    So `dkify upgrade` can say "already up to date" on a project whose vendored trees are
    current. Reporting a refresh unconditionally is not free: it is the line that stops the
    summary ever reading clean, and a summary that always has something in it is one people stop
    reading — which is how the drift it exists to report goes unnoticed.
    """
    for f in src.rglob("*"):
        rel = f.relative_to(src)
        if not f.is_file() or f.suffix == ".pyc":
            continue
        if any(part in _VENDOR_IGNORE for part in rel.parts):
            continue
        target = dst / rel
        if not target.is_file() or target.read_bytes() != f.read_bytes():
            return True
    return False


#: Every tree dkify vendors wholesale into a project: template directory → destination, relative
#: to the project root. One table rather than three near-identical code paths, because the three
#: had already diverged: `.dk/runtime-base/` was refreshed with a divergence guard, `.dk/plane/`
#: was rmtree'd and refreshed with no guard at all, and `.dk/distributor/` — the largest of the
#: three, with a provider layer talking to three paid APIs — was install-if-absent and therefore
#: frozen at whatever dkify version each project was born at. A provider fix or a pricing
#: correction reached nobody. Anything added here gets the guard for free.
VENDORED_TREES = {
    "runtime-base": ("scaffold-runtime-base", ".dk/runtime-base"),
    "distributor": ("scaffold-distributor", ".dk/distributor"),
    "plane": ("scaffold-orchestrate", ".dk/plane"),
}

#: Files dkify itself shipped in a vendored tree and has since deleted from the template:
#: tree key (as in `VENDORED_TREES`) → path relative to the tree → sha256 of EVERY version
#: dkify ever shipped at that path.
#:
#: WHY. The orphan guard cannot tell a file dkify retired from one a user added — both are
#: "under dst, not under src". So retiring a single file from a template blocked the whole
#: tree refresh in every existing project, permanently: DK-OS PR 4 task 3 deleted the two
#: below, and `.dk/distributor/` stopped refreshing everywhere, DK-OS-v3 included, so no
#: project received any later `dkd` change. A retired file whose on-disk bytes are one of the
#: hashes here is dkify's own, untouched: not an orphan, and deleted by the refresh. Any other
#: bytes mean the user edited it — it stays an orphan and the refresh stays Blocked.
#:
#: Vendoring is a byte-for-byte `copytree`, so the hashes are of the committed template file.
#: Derived with, per path:
#:     for c in $(git log --all --format=%H -- templates/<template>/<path>); do
#:       git cat-file -e $c:templates/<template>/<path> 2>/dev/null &&
#:         git show $c:templates/<template>/<path> | shasum -a 256
#:     done
#: (the deleting commit has no blob and is skipped). Each file below had two committed
#: versions: 187e144 (v1.0) and 7e75e0b, the one v2.6.0 shipped. The second was missing
#: until #414's fix round 2, so every stock 2.6.0 project's `.dk/distributor/` read as
#: "edited" and never refreshed — leaving it on a dkd that cannot read 3.0's lanes.
#:
#: Retiring another file: add it here with every hash that command prints. Re-adding a file
#: to its template: remove its entry (`test_every_retired_file_is_absent_from_the_current_
#: template` enforces this).
_INLINE_RETIRED_VENDORED_FILES: dict[str, dict[str, frozenset[str]]] = {
    "distributor": {
        "src/dkd/verify/gates.py": frozenset({
            "377041248af9971e27cd24c2abfbb54de8db658a28cd109677cbfe526ac0148b",  # 187e144
            "1f6f8c38c0bf805a7e1e10422f9b211a555bbf83ac223f972a2740ec7b3ffaf9",  # v2.6.0
        }),
        "tests/test_gates.py": frozenset({
            "ef1eeab710101434790d4b634382756414f22b5e3999bd9522d0a0e8d7f0acdf",  # 187e144
            "70566ee647299da38bab586208179bb41b91ca0f309d6ed20c547767151e445f",  # v2.6.0
        }),
    },
}

_retired_register = json.loads(Path(__file__).with_name("retired_vendored.json").read_text())
RETIRED_VENDORED_FILES: dict[str, dict[str, frozenset[str]]] = {
    tree: {rel: frozenset(hashes) for rel, hashes in files.items()}
    for tree, files in _retired_register.items()
}
for _tree, _files in _INLINE_RETIRED_VENDORED_FILES.items():
    for _rel, _hashes in _files.items():
        RETIRED_VENDORED_FILES.setdefault(_tree, {})[_rel] = (
            RETIRED_VENDORED_FILES.get(_tree, {}).get(_rel, frozenset()) | _hashes
        )


def _inside(path: Path, dst: Path) -> bool:
    """Does `path` really live under `dst`, once every symlink on the way is followed?

    `dst / rel` follows a symlinked parent directory, so a retired path can name a file
    OUTSIDE the vendored tree. Nothing outside the tree is dkify's to delete.
    """
    return path.resolve().is_relative_to(dst.resolve())


def _retired_escaping(tree: str, src: Path, dst: Path) -> list[str]:
    """Retired paths present under `dst` that resolve OUTSIDE it (a symlinked parent).

    Never deleted, and never passed over quietly either: `vendored_orphans` reports them, so
    the refresh stays Blocked until someone looks.
    """
    return sorted(
        rel for rel in RETIRED_VENDORED_FILES.get(tree, {})
        if not (src / rel).exists()
        and ((dst / rel).exists() or (dst / rel).is_symlink())
        and not _inside(dst / rel, dst)
    )


def _retired_untouched(tree: str, src: Path, dst: Path) -> list[str]:
    """Retired files present under `dst` with bytes dkify shipped — safe for the vendor to delete.

    A path the template carries again is skipped: it is not an orphan anyway, and the copy
    overwrites it. So is one that resolves outside `dst` — see `_retired_escaping`.
    """
    found = []
    for rel, shipped in RETIRED_VENDORED_FILES.get(tree, {}).items():
        target = dst / rel
        if (src / rel).exists() or not target.is_file() or target.is_symlink():
            continue
        if not _inside(target, dst):
            continue
        if hashlib.sha256(target.read_bytes()).hexdigest() in shipped:
            found.append(rel)
    return sorted(found)


def _retired_edited(tree: str, src: Path, dst: Path) -> list[str]:
    """Known retired paths with local edits; unknown paths remain ordinary orphans."""
    found = []
    for rel, shipped in RETIRED_VENDORED_FILES.get(tree, {}).items():
        target = dst / rel
        if (src / rel).exists() or not target.is_file() or target.is_symlink():
            continue
        if _inside(target, dst) and hashlib.sha256(target.read_bytes()).hexdigest() not in shipped:
            found.append(rel)
    return sorted(found)


def _backup_retired(project_root: Path, target: Path, rel: str, backup_dir: Path | None) -> Path:
    """Copy and verify edited bytes before unlinking; refuse linked backup components."""
    from dkify.scaffold.safe_paths import safe_project_path

    base = project_root / ".dk/.upgrade-backup"
    if backup_dir is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup_dir = base / stamp
    if not backup_dir.is_relative_to(base):
        raise VendoredTreeDivergence(f"unsafe backup directory: {backup_dir}")
    saved = backup_dir / rel
    if not safe_project_path(project_root, target):
        raise VendoredTreeDivergence(f"unsafe backup source path: {target}")
    if not safe_project_path(project_root, saved):
        raise VendoredTreeDivergence(f"unsafe backup directory: {saved}")
    saved.parent.mkdir(parents=True, exist_ok=True)
    if not safe_project_path(project_root, saved):
        raise VendoredTreeDivergence(f"unsafe backup directory: {saved}")
    before = target.read_bytes()
    with saved.open("xb") as stream:
        stream.write(before)
        stream.flush()
        os.fsync(stream.fileno())
    if saved.read_bytes() != before or target.read_bytes() != before:
        raise VendoredTreeDivergence(f"backup verification failed for {target}")
    return saved


def vendored_paths(
    tree: str, project_root: Path, templates_dir: Optional[Path] = None
) -> tuple[Path, Path, str]:
    """(source, destination, template-relative-name) for one entry in `VENDORED_TREES`."""
    template_rel, dst_rel = VENDORED_TREES[tree]
    return (
        (templates_dir or _find_templates_dir()) / template_rel,
        project_root / dst_rel,
        template_rel,
    )


def vendored_orphans(
    tree: str, project_root: Path, templates_dir: Optional[Path] = None
) -> list[str]:
    """What a vendor would DELETE from this project's copy of `tree`. Read-only.

    Split out of the vendor itself so `dkify upgrade --check` and `dkify doctor` can ask the
    question without the answer costing a rmtree — the whole point of a check being that
    running it changes nothing.
    """
    src, dst, _ = vendored_paths(tree, project_root, templates_dir)
    if not src.is_dir() or not dst.exists():
        return []
    retired = frozenset(_retired_untouched(tree, src, dst) + _retired_edited(tree, src, dst))
    orphans = _orphans(src, dst, retired)
    return sorted(set(orphans) | set(_retired_escaping(tree, src, dst)))


def vendored_retired(
    tree: str, project_root: Path, templates_dir: Optional[Path] = None
) -> list[str]:
    """Retired, untouched dkify files a vendor of `tree` would remove. Read-only.

    For `--check`: removing them is a change to report even when every carried file is current.
    """
    src, dst, _ = vendored_paths(tree, project_root, templates_dir)
    if not src.is_dir() or not dst.exists():
        return []
    return sorted(_retired_untouched(tree, src, dst) + _retired_edited(tree, src, dst))


def _remove_retired(src: Path, dst: Path, retired: list[str]) -> list[str]:
    """Delete dkify's retired files, then any directory that leaves empty and the template lacks.

    Every deletion — the file and each directory step — must resolve inside `dst`; a path
    that escapes (a symlinked parent) is left alone and returned, for the caller to report.
    """
    kept = []
    for rel in retired:
        target = dst / rel
        if not _inside(target, dst):
            kept.append(rel)
            continue
        target.unlink()
        parent = target.parent
        while parent != dst and not (src / parent.relative_to(dst)).is_dir():
            if parent.is_symlink() or not _inside(parent, dst):
                break
            try:
                parent.rmdir()  # only succeeds on an empty directory
            except OSError:
                break
            parent = parent.parent
    return kept


def retire_vendored_files(
    tree: str, project_root: Path, templates_dir: Optional[Path] = None,
    *, dry_run: bool = False, backup_dir: Path | None = None,
) -> tuple[list[str], list[str]]:
    """Retire known old paths without refreshing a disabled vendored runtime."""
    src, dst, _ = vendored_paths(tree, project_root, templates_dir)
    if not dst.is_dir():
        return [], []
    untouched = _retired_untouched(tree, src, dst)
    edited = _retired_edited(tree, src, dst)
    if not dry_run:
        for rel in edited:
            target = dst / rel
            _backup_retired(project_root, target, str(target.relative_to(project_root)), backup_dir)
        kept = _remove_retired(src, dst, untouched + edited)
        if kept:
            raise VendoredTreeDivergence(vendored_divergence_message(tree, project_root, kept))
    return untouched, edited


def vendored_divergence_message(tree: str, project_root: Path, orphans: list[str]) -> str:
    # Deliberately does NOT go through `vendored_paths`: that resolves the templates directory,
    # and formatting an error message must not be able to fail with a second, unrelated one.
    template_rel, dst_rel = VENDORED_TREES[tree]
    dst = project_root / dst_rel
    return (
        f"{dst} holds {len(orphans)} file(s) this template does not carry, and vendoring "
        f"would delete them: {', '.join(orphans)}. Upstream them into "
        f"templates/{template_rel}/ first, or run `dkify upgrade --force` having read "
        f"that list: it copies them to .dk/.upgrade-backup/ before removing them."
    )


def vendor_tree(
    tree: str,
    project_root: Path,
    templates_dir: Optional[Path] = None,
    *,
    force: bool = False,
    backup_dir: Path | None = None,
) -> bool:
    """Vendor one entry of `VENDORED_TREES` into the project (idempotent).

    Returns True when it actually changed something, so a caller can report a refresh that
    happened rather than one that was attempted.

    Raises `VendoredTreeDivergence` when the project's copy holds files this template does not,
    rather than deleting them — except dkify's own retired files, unmodified
    (`RETIRED_VENDORED_FILES`), which are deleted as part of the refresh. `force=True` proceeds anyway — deleting local work is a
    legitimate thing to want; it just has to be a decision someone made rather than a side
    effect of running an upgrade.

    WHY THE UNFORCED PATH NO LONGER RMTREES. It used to, and for `.dk/runtime-base/` that was
    harmless: nothing lives inside it that a copy would not put back. `.dk/distributor/` and
    `.dk/plane/` are different — `distributor-bootstrap.sh` and `plane-bootstrap.sh` build a
    `.venv` *inside* the vendored tree, and `.dk/plane/`'s unguarded rmtree was deleting it on
    every single `dkify upgrade`. The symptom is not an error; it is `dkd` or `plane` failing to
    import days later, attributed to anything but the upgrade that caused it.

    The guard above makes the rmtree redundant anyway: past it, every non-ignored file under
    `dst` also exists under `src`, so a `dirs_exist_ok` copy overwrites all of them and leaves
    only the ignored paths (venvs, caches) standing. `force=True` keeps the rmtree, because
    force's whole job is to remove the orphans the guard found.
    """
    if tree == "distributor":
        from dkify.scaffold.retirement import retire_tree
        result = retire_tree(project_root, ".dk/distributor", RETIRED_VENDORED_FILES[tree], False)
        if result.kept:
            raise VendoredTreeDivergence("; ".join(result.kept))
        return bool(result.deleted or result.backed_up)
    src, dst, _ = vendored_paths(tree, project_root, templates_dir)
    if not src.is_dir():
        return False
    changed = True
    retired: list[str] = []
    edited: list[str] = []
    if dst.exists():
        orphans = [] if force else vendored_orphans(tree, project_root, templates_dir)
        if orphans:
            raise VendoredTreeDivergence(
                vendored_divergence_message(tree, project_root, orphans)
            )
        changed = _tree_differs(src, dst)
        if force:
            shutil.rmtree(dst)
            changed = True
        else:
            retired = _retired_untouched(tree, src, dst)
            edited = _retired_edited(tree, src, dst)
            if retired or edited:
                changed = True
            for rel in edited:
                target = dst / rel
                _backup_retired(project_root, target, str(target.relative_to(project_root)), backup_dir)
    shutil.copytree(
        src,
        dst,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(
            "__pycache__", ".venv", ".mypy_cache", ".pytest_cache", ".ruff_cache", "*.pyc"
        ),
    )
    # AFTER the copy, never before: a copy that fails part way must leave the old tree whole,
    # not already pruned of the files the new one was about to replace.
    if retired or edited:
        kept = _remove_retired(src, dst, retired + edited)
        if kept:
            raise VendoredTreeDivergence(vendored_divergence_message(tree, project_root, kept))
    return changed


# ---- runtime-base: the original spellings, kept working -----------------------------------
#
# `doctor.collect()` and `upgrade` call these by name and catch `RuntimeBaseDivergence`
# specifically. They are wrappers, not a second implementation — the moment they are two
# implementations, one of them stops getting the fix.


def runtime_base_orphans(
    project_root: Path, templates_dir: Optional[Path] = None
) -> list[str]:
    return vendored_orphans("runtime-base", project_root, templates_dir)


def divergence_message(project_root: Path, orphans: list[str]) -> str:
    return vendored_divergence_message("runtime-base", project_root, orphans)


def vendor_runtime_base(
    project_root: Path,
    templates_dir: Optional[Path] = None,
    *,
    force: bool = False,
) -> bool:
    """Vendor the shared dk_runtime base into .dk/runtime-base/ (idempotent).

    Raises `RuntimeBaseDivergence` — the subclass, not the base — so callers written against
    the old name keep catching it. Returns whether anything actually changed.
    """
    try:
        return vendor_tree("runtime-base", project_root, templates_dir, force=force)
    except VendoredTreeDivergence as e:
        raise RuntimeBaseDivergence(str(e)) from None


def pack_dir(project_root: Path, slug: str) -> Path:
    """Where pack `slug` lives, or should be created, in this project.

    Two layouts are supported (see `dk_runtime.config.find_pack_root`, which must agree with
    this function): `.dk/packs/<slug>/` and the original `.dk-<slug>/`.

    Resolution order, and the reasoning:

    1. An INSTALLED pack wins, wherever it sits. Otherwise `pack remove` on a sibling pack in a
       project that has since created `.dk/packs/` would report it absent and leave it in place.
    2. Both installed raises. Same rule the resolver applies: a half-migrated pack would resolve
       to whichever this function preferred and the two copies would drift apart unnoticed.
    3. Otherwise the project's existing layout decides — `.dk/packs/` present means nested.
       This is not a flag with a default on purpose: a project's layout is a fact already
       written on disk, and asking an operator to restate it on every `pack add` is a way to
       get it wrong once and end up with the state rule 2 refuses.
    """
    nested = project_root / ".dk" / "packs" / slug
    legacy = project_root / f".dk-{slug}"

    installed = [d for d in (nested, legacy) if (d / "config.yaml").exists() or d.is_dir()]
    if len(installed) > 1:
        raise RuntimeError(
            f"pack {slug!r} exists in both layouts: "
            f"{nested.relative_to(project_root)} and {legacy.relative_to(project_root)}. "
            f"Delete the one that is not current — a pack in both places resolves to "
            f"whichever the resolver prefers, and the copies drift apart from there."
        )
    if installed:
        return installed[0]
    return nested if (project_root / ".dk" / "packs").is_dir() else legacy


def _copy_new_only(src: Path, dst: Path) -> None:
    """Copy a tree, skipping any file already present.

    For seeded content: the template ships a starting point (a header-only ledger, one worked
    scenario) and the project replaces it with its own records. A plain copytree would put the
    example back over the real thing on the next `pack add`.
    """
    for f in sorted(src.rglob("*")):
        if not f.is_file() or f.suffix == ".pyc":
            continue
        target = dst / f.relative_to(src)
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, target)


def scaffold_pack(
    project_root: Path,
    name: str,
    agents: list[str],
    templates_dir: Optional[Path] = None,
    quiet: bool = False,
) -> list[str]:
    """Scaffold a pack into the project. Returns the list of created file paths."""
    from dkify.scaffold import manifest as mf

    # Before the first write: a pack whose files were copied and rendered and then refused
    # at the manifest save would be left on disk with nothing recording it.
    mf.require_writable(mf.load(project_root))
    templates_dir = templates_dir or _find_templates_dir()
    packs = available_packs(templates_dir)
    if name not in packs:
        raise ValueError(f"Unknown pack '{name}'. Available: {', '.join(packs) or '(none)'}")
    manifest = packs[name]
    slug = manifest["slug"]
    src = _packs_dir(templates_dir) / name
    dest = pack_dir(project_root, slug)
    created: list[str] = []

    if not quiet:
        console.print(f"[dim]Scaffolding pack [bold]{slug}[/bold] "
                      f"({dest.relative_to(project_root)}/)...[/dim]")

    # 1. Copy verbatim trees (memory/processes/templates/runtime) + bootstrap.md.
    dest.mkdir(parents=True, exist_ok=True)
    # `scripts` was absent from this list, so `templates/packs/cf/scripts/bash/*.sh` —
    # setup-runtime.sh, common.sh, check-prerequisites.sh, verify-folder.sh — had never reached
    # a single project. cf's own `cf-setup` command tells the operator to run one of them.
    # `secrets` carries only a .gitkeep; it is here so the directory exists (and is ignored)
    # before anything tries to write a token into it.
    # `ledgers` and `scenarios` are seeded, not generated — see `artifacts.build_pack_plan`.
    # Copied with `_copy_new_only` so a re-add never overwrites the project's own records.
    for tree in ("ledgers", "scenarios"):
        s = src / tree
        if s.is_dir():
            _copy_new_only(s, dest / tree)

    for tree in ("memory", "processes", "templates", "runtime", "data", "design", "scripts", "secrets"):
        s = src / tree
        if s.is_dir():
            shutil.copytree(
                s,
                dest / tree,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns(
                    "__pycache__", ".venv", "*.pyc", ".pytest_cache"
                ),
            )
    # Every other top-level file the pack template carries — `bootstrap.md`, a seed
    # `facts.json`, a pack-local `.gitignore`. Seeded, never overwritten.
    #
    # A general rule rather than a hardcoded list, because the list was one (`bootstrap.md`)
    # and the second pack to ship a top-level file found it silently absent after install:
    # the file was in the template, `pack add` reported success, and the pack's own tests
    # failed on a fresh project. A pack author should be able to add a file without editing
    # the CLI. `pack.yaml` and `*.example.yaml` are excluded — both are handled above, with
    # their own rules.
    for f in sorted(src.glob("*")):
        if not f.is_file() or f.name == "pack.yaml" or f.name.endswith(".example.yaml"):
            continue
        if not (dest / f.name).exists():
            shutil.copy2(f, dest / f.name)

    # 2. <name>.example.yaml -> <dest>/<name>.yaml for every top-level example
    #    (config.example.yaml, capabilities.example.yaml, ...). Packs that ship a
    #    single config (cf/gtm/kw) are unaffected; multi-config packs (ci) get each.
    #
    #    SKIP IF PRESENT. This was an unconditional copy2, which means `dkify pack add gtm` in a
    #    project that already had gtm silently overwrote the pack's live `config.yaml` — the file
    #    holding that project's raise figures, database bindings and source paths, hand-written
    #    over months. It is the seed of a user-owned file, not a managed one; a re-add is a
    #    perfectly reasonable thing to do (to pick up new processes or a new command) and it must
    #    not cost the operator their configuration.
    for example in sorted(src.glob("*.example.yaml")):
        target = dest / example.name.replace(".example.yaml", ".yaml")
        if target.exists():
            continue
        shutil.copy2(example, target)

    # 3. Vendor the shared runtime base.
    vendor_runtime_base(project_root, templates_dir)

    # 4. Render pack commands per agent.
    cmd_dir = src / "commands"
    pack_commands = manifest.get("commands") or []
    if cmd_dir.is_dir():
        for agent_name in agents:
            integration = INTEGRATIONS[agent_name]()
            for entry in pack_commands:
                cmd_name = entry["name"] if isinstance(entry, dict) else entry
                description = entry.get("description", "") if isinstance(entry, dict) else ""
                template_file = cmd_dir / f"{cmd_name}.md"
                if not template_file.exists():
                    continue
                rendered = integration.render_command(cmd_name, description, template_file.read_text())
                cmd_path = integration.command_path(project_root, cmd_name)
                cmd_path.parent.mkdir(parents=True, exist_ok=True)
                cmd_path.write_text(rendered)
                created.append(str(cmd_path.relative_to(project_root)))

    # 5. Aggregate required env vars + wire MCP servers.
    #
    # One call per agent with the full server set, rather than one per logical name: each
    # integration's merge is add-only and rewrites its config file, so calling it three times
    # for three servers means three reads and three writes of the same file to reach a state
    # one call produces.
    from dkify.scaffold.refresh import IncompleteSetupError, Status

    env_report = _aggregate_env(project_root, manifest)
    blocked = [o.artifact.rel for o in env_report.of(Status.BLOCKED)]
    if _pack_mcp_servers(manifest, dest):
        from dkify import __version__
        from dkify.scaffold import manifest as mf
        from dkify.scaffold.owned import mcp_artifact
        from dkify.scaffold.refresh import apply

        m = mf.load(project_root)
        mf.require_writable(m)
        report = apply([mcp_artifact(project_root, agent, extra_packs=[manifest])
                        for agent in agents], m, project_root, dkify_version=__version__)
        created.extend(o.artifact.rel for o in report.of(Status.MERGED))
        blocked.extend(o.artifact.rel for o in report.of(Status.BLOCKED))
        mf.save(project_root, m, dkify_version=__version__)

    # 6. Write the manifest INTO the installed pack.
    #
    # It was read from templates/ and never written out, so an installed pack carried no record
    # of its own commands or requirements — and `check` could only describe a pack whose
    # template this CLI still ships. A project that pinned an older dkify, or carries a pack
    # since removed upstream, got "no requirements" rather than "I cannot tell you", and those
    # are very different answers to give someone about a pack that needs a database password.
    installed_manifest = dict(manifest)
    installed_manifest["installed_from"] = _dkify_version()
    (dest / "pack.yaml").write_text(
        yaml.dump(installed_manifest, default_flow_style=False, sort_keys=False)
    )
    created.append(str((dest / "pack.yaml").relative_to(project_root)))

    # 7. Record the pack in .dk/config.yaml.
    _record_pack(project_root, manifest)

    # 8. Register with the build system, if the project has one. A pack with a test suite
    #    and no runner reports as tested by never running — the defect `lint-suites` exists to
    #    make loud, and it can only do that if `pack add` registers what it installs.
    from dkify.scaffold import makefiles

    try:
        registered = makefiles.install_pack(project_root, slug, manifest)
    except IncompleteSetupError as exc:
        blocked.extend(exc.paths)
        registered = None
    if registered:
        created.append(registered)

    # 9. Record what we just wrote in .dk/manifest.json.
    #
    # Without this, `dkify pack refresh` has no history for any pack file and must treat every
    # one of them as possibly-the-user's — which means it can never refresh anything, which
    # means it is not a refresh. Recording here (rather than making the caller do it) keeps the
    # invariant simple: whoever writes a file records it in the same breath.
    _record_pack_manifest(project_root, manifest, agents, templates_dir)
    if blocked:
        raise IncompleteSetupError(blocked, retry=f"dkify pack add {name} --yes")

    return created


def _record_pack_manifest(
    project_root: Path, manifest: dict, agents: list[str], templates_dir: Path
) -> None:
    """Hash every file this pack owns and record it. Best-effort: never fails an install."""
    from dkify import __version__
    from dkify.scaffold import manifest as mf
    from dkify.scaffold.artifacts import build_pack_plan

    slug = manifest.get("slug", manifest.get("name"))
    try:
        plan = build_pack_plan(project_root, slug, manifest, templates_dir, agents=agents)
    except Exception:  # pragma: no cover — bookkeeping must not break an install
        return
    m = mf.load(project_root)
    if m.state in mf.REFUSED_STATES:
        return
    from dkify.scaffold.refresh import record_existing
    for art in plan:
        record_existing(m, art, project_root, __version__)
    mf.save(project_root, m, dkify_version=__version__)


# ---------- commands ----------


@pack_app.command("list")
def list_packs():
    """List available packs and which are installed in this project."""
    from dkify.scaffold.prompts import build_choices, render_choice_table

    packs = available_packs()
    if not packs:
        console.print("No packs available in templates/packs/.")
        return
    installed = set(_read_project_config(Path.cwd()).get("packs") or [])
    # One renderer, shared with the interactive picker, so the two presentations cannot drift.
    render_choice_table(build_choices(packs, installed))
    console.print("  [dim]`dkify pack info <slug>` for the full manifest[/dim]")


@pack_app.command("info")
def pack_info(
    slug: str = typer.Argument(..., help="Pack slug."),
):
    """Show a pack's full manifest — every command, and everything it requires."""
    from dkify.scaffold.prompts import summarize

    packs = available_packs()
    manifest = packs.get(slug) or next(
        (m for m in packs.values() if m.get("slug") == slug), None
    )
    project_root = Path.cwd()
    if manifest is None:
        # Prefer the INSTALLED manifest when this CLI no longer ships the template. A project
        # can outlive a pack, and "unknown pack" is the wrong answer about one sitting on disk.
        try:
            installed_path = pack_dir(project_root, slug) / "pack.yaml"
        except RuntimeError:
            installed_path = None
        if installed_path and installed_path.exists():
            manifest = yaml.safe_load(installed_path.read_text()) or {}
            console.print(
                "[dim]Read from the installed pack — this dkify ships no template for it.[/dim]"
            )
        else:
            import difflib

            close = difflib.get_close_matches(slug, list(packs), n=1)
            hint = f" Did you mean [cyan]{close[0]}[/cyan]?" if close else ""
            console.print(f"[red]No pack '{slug}'.[/red]{hint}")
            console.print(f"Available: {', '.join(packs) or '(none)'}")
            raise typer.Exit(1)

    installed = slug in (_read_project_config(project_root).get("packs") or [])
    console.print(f"\n[bold cyan]{manifest.get('slug', slug)}[/bold cyan]" + (
        "  [green]✓ installed[/green]" if installed else ""
    ))
    console.print(f"[dim]{summarize(manifest, width=200)}[/dim]\n")
    if manifest.get("description"):
        console.print(manifest["description"] + "\n")

    commands = manifest.get("commands") or []
    if commands:
        table = Table(show_header=True, header_style="bold", box=None, pad_edge=False)
        table.add_column("command", style="cyan", no_wrap=True)
        table.add_column("what it does")
        for entry in commands:
            if isinstance(entry, dict):
                table.add_row(entry.get("name", ""), entry.get("description", ""))
            else:
                table.add_row(str(entry), "")
        console.print(table)

    requires = manifest.get("requires") or {}
    console.print("\n[bold]Requires[/bold]")
    console.print(f"  services  {', '.join(requires.get('services') or []) or '—'}")
    console.print(f"  mcp       {', '.join(requires.get('mcp') or []) or '—'}")
    console.print(f"  consumes  {', '.join(requires.get('consumes') or []) or '—'}")
    env = requires.get("env") or []
    console.print(f"  env       {', '.join(env) if env else '—'}")
    console.print(f"\n  runtime   {(manifest.get('runtime') or {}).get('package') or '—'}")


#: Spec 015 FR-030. Printed to stderr only, so the install, stdout and exit code are unchanged.
PACK_DEPRECATION = ("packs are deprecated and will be removed in dkify 4.0; "
                    "move app tooling to harness/<name>/harness.yaml")


@pack_app.command("add")
def add_pack(
    names: Optional[list[str]] = typer.Argument(
        None, help="Pack slug(s) to install. Omit to choose from a list."
    ),
    ai: Optional[str] = typer.Option(None, "--ai", "-a", help="Agents (comma-separated). Defaults to project config."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip the confirmation panel."),
):
    """Install one or more packs into the current project (retrofit).

    With no argument and a terminal attached, this opens the same picker `dkify init` uses —
    the retrofit path used to require knowing the exact slug in advance, which meant reading
    the source or guessing.
    """
    import sys

    typer.echo(PACK_DEPRECATION, err=True)

    from dkify.scaffold.prompts import (
        PromptAborted,
        SelectionError,
        build_choices,
        install_plan,
        parse_selection,
        render_choice_table,
        render_install_plan,
        select_many,
    )

    project_root = Path.cwd()
    if not (project_root / ".dk").is_dir():
        console.print("[red]No .dk/ here. Run `dkify init` first.[/red]")
        raise typer.Exit(1)
    from dkify.scaffold import manifest as mf

    mf.require_writable(mf.load(project_root))  # refuse before the picker, not mid-install
    cfg = _read_project_config(project_root)
    agents = [a.strip().lower() for a in ai.split(",")] if ai else list(cfg.get("ai") or ["claude"])

    registry = available_packs()
    installed = set(cfg.get("packs") or [])
    choices = build_choices(registry, installed)

    if names:
        try:
            selected = parse_selection(",".join(names), choices)
        except SelectionError as e:
            console.print(f"[red]{e}[/red]\n")
            render_choice_table(choices)
            raise typer.Exit(1)
    else:
        try:
            selected = select_many(choices, interactive=sys.stdin.isatty())
        except PromptAborted:
            # Fatal here, unlike in `init`: installing a pack was the whole invocation.
            console.print("[red]No pack selected.[/red] Name one, or run in a terminal to pick.")
            raise typer.Exit(1)

    if not selected:
        console.print("[dim]Nothing selected.[/dim]")
        return

    manifests = [
        registry.get(s) or next(m for m in registry.values() if m.get("slug") == s)
        for s in selected
    ]
    plan = install_plan(
        manifests,
        project_root=project_root,
        project_name=cfg.get("name", "<project>"),
        agents=agents,
        installed=installed,
    )
    if not yes:
        render_install_plan(plan)

    total = 0
    for manifest in manifests:
        name = manifest.get("name", manifest.get("slug"))
        try:
            created = scaffold_pack(project_root, name, agents)
        except ValueError as e:
            output.error(e, console=console)
            raise typer.Exit(1)
        total += len(created)
        console.print(
            f"[green]✓[/green] installed pack [bold]{manifest['slug']}[/bold] ({len(created)} files)"
        )
    if plan.followups:
        console.print("\n[dim]Next:[/dim]")
        for cmd in plan.followups:
            console.print(f"  [cyan]{cmd}[/cyan]")


@pack_app.command("refresh")
def refresh_pack(
    slug: Optional[str] = typer.Argument(None, help="Pack to refresh. Omit with --all."),
    all_packs: bool = typer.Option(False, "--all", help="Refresh every installed pack."),
    check_only: bool = typer.Option(False, "--check", "--dry-run", help="Report only; write nothing."),
    force: bool = typer.Option(False, "--force", help="Overwrite conflicting files."),
    show_diff: bool = typer.Option(False, "--diff", help="Show a diff for each conflict."),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
):
    """Update an installed pack's processes, templates, runtime and commands.

    The pack equivalent of `dkify upgrade`, and it exists for the same reason: re-running
    `pack add` was the only way to pick up an improved process doc, and that used to overwrite
    the pack's live config and any memory the project had written. This routes every write
    through `.dk/manifest.json`, so an unmodified file refreshes and an edited one is reported.

    Never touches `data/`, `secrets/` or `ledgers/` — run state, outputs and tokens are the
    project's, and a refresh that reached them would be a data loss rather than an upgrade.
    """
    from dkify import __version__
    from dkify.scaffold import manifest as mf
    from dkify.scaffold.artifacts import build_pack_plan
    from dkify.scaffold.refresh import Mode, Status, apply

    project_root = Path.cwd()
    if not (project_root / ".dk").is_dir():
        console.print("[red]No .dk/ here. Run `dkify init` first.[/red]")
        raise typer.Exit(1)
    cfg = _read_project_config(project_root)
    installed = list(cfg.get("packs") or [])
    if not (slug or all_packs):
        console.print("[red]Name a pack, or pass --all.[/red]")
        console.print(f"Installed: {', '.join(installed) or '(none)'}")
        raise typer.Exit(1)
    targets = installed if all_packs else [slug]
    unknown = [t for t in targets if t not in installed]
    if unknown:
        console.print(f"[red]Not installed here: {', '.join(unknown)}[/red]")
        console.print(f"Installed: {', '.join(installed) or '(none)'}")
        raise typer.Exit(1)

    templates_dir = _find_templates_dir()
    registry = available_packs(templates_dir)
    agents = list(cfg.get("ai") or ["claude"])
    manifest_obj = mf.load(project_root)
    mf.require_writable(manifest_obj)

    plan = []
    for target in targets:
        entry = registry.get(target) or next(
            (m for m in registry.values() if m.get("slug") == target), None
        )
        if entry is None:
            console.print(
                f"[yellow]{target}: this dkify ships no template for it, so there is nothing "
                f"to refresh from.[/yellow]"
            )
            continue
        plan.extend(build_pack_plan(project_root, target, entry, templates_dir, agents=agents))

    report = apply(
        plan,
        manifest_obj,
        project_root,
        mode=Mode.CHECK if check_only else Mode.UPGRADE,
        force=force,
        want_diff=show_diff,
        dkify_version=__version__,
    )
    if not check_only:
        mf.save(project_root, manifest_obj, dkify_version=__version__)

    added = report.of(Status.ADD)
    updated = report.of(Status.UPDATE)
    conflicts = report.of(Status.CONFLICT)
    kept = report.of(Status.LOCAL, Status.SEEDED_PRESENT)

    console.print(f"\n[bold]Pack refresh[/bold] [cyan]{', '.join(targets)}[/cyan]")
    console.print(f"  [green]added[/green]:   {len(added)}")
    console.print(f"  [cyan]updated[/cyan]: {len(updated)}")
    console.print(f"  [dim]kept[/dim]:    {len(kept)} (yours)")
    if conflicts:
        console.print(f"  [yellow]conflicts[/yellow]: {len(conflicts)}")
        for o in conflicts:
            console.print(f"    [yellow]![/yellow] {o.artifact.rel}")
            if o.diff:
                console.print(o.diff, highlight=False, markup=False)
    if verbose:
        for o in [*added, *updated]:
            console.print(f"    {o.artifact.rel}")
    if check_only and report.has_drift:
        raise typer.Exit(1)


@pack_app.command("remove")
def remove_pack(
    name: str = typer.Argument(..., help="Pack slug to remove."),
    keep_data: bool = typer.Option(True, "--keep-data/--delete-data", help="Preserve .dk-<slug>/data/ outputs."),
):
    """Remove an installed pack's .dk-<slug>/ directory and deregister it."""
    project_root = Path.cwd()
    dest = pack_dir(project_root, name)
    if not dest.exists():
        console.print(f"[yellow]{dest.relative_to(project_root)}/ not present.[/yellow]")
    else:
        if keep_data and (dest / "data").exists():
            console.print(f"[dim]Preserving {dest.relative_to(project_root)}/data/ — "
                          f"remove manually if desired.[/dim]")
        # Remove everything except data/ when keep_data.
        for child in dest.iterdir():
            if keep_data and child.name == "data":
                continue
            shutil.rmtree(child) if child.is_dir() else child.unlink()
        if not keep_data:
            shutil.rmtree(dest, ignore_errors=True)
    cfg = _read_project_config(project_root)
    cfg["packs"] = [p for p in (cfg.get("packs") or []) if p != name]
    _write_project_config(project_root, cfg)

    # Deregister from the build system and forget its manifest rows. A registration pointing at
    # a tree that no longer exists fails the whole build, not just that pack's target.
    from dkify.scaffold import makefiles
    from dkify.scaffold import manifest as mf

    makefiles.remove_pack(project_root, name)
    m = mf.load(project_root)
    if m.state == "ok" and mf.forget_owner(m, f"pack:{name}"):
        from dkify import __version__

        mf.save(project_root, m, dkify_version=__version__)

    console.print(f"[green]✓[/green] removed pack [bold]{name}[/bold]")



@pack_app.command("validate")
def validate_pack(
    slug: str = typer.Argument(None, help="A pack slug. Omit with --all."),
    check_all: bool = typer.Option(False, "--all", help="Every installed pack."),
    shipped: bool = typer.Option(False, "--shipped", help="Every pack dkify ships."),
    strict: bool = typer.Option(False, "--strict", help="Exit non-zero on any problem."),
):
    """Check a pack manifest against `dk.pack.v1`.

    Exists so a pack author can find a malformed manifest before `pack add` refuses it,
    and so CI can gate on it. The failure this guards against is not loud: `require:`
    instead of `requires:` used to install perfectly cleanly and silently drop every
    service, environment variable and MCP server the pack declared.
    """
    project_root = Path.cwd()
    targets: list[tuple[str, Path]] = []

    if shipped:
        root = _packs_dir(_find_templates_dir())
        targets = [(c.name, c / "pack.yaml") for c in sorted(root.iterdir()) if c.is_dir()]
    elif check_all:
        cfg = _read_project_config(project_root)
        for name in cfg.get("packs") or []:
            try:
                targets.append((name, pack_dir(project_root, name) / "pack.yaml"))
            except RuntimeError as exc:
                console.print(f"[red]{name}: {exc}[/red]")
                raise typer.Exit(1)
    elif slug:
        targets = [(slug, pack_dir(project_root, slug) / "pack.yaml")]
    else:
        console.print("[red]Name a pack, or pass --all / --shipped.[/red]")
        raise typer.Exit(1)

    if not targets:
        console.print("[dim]No packs to validate.[/dim]")
        return

    failures = 0
    for name, path in targets:
        if not path.exists():
            console.print(f"  [red]x[/red] {name}  [dim]{path} is missing[/dim]")
            failures += 1
            continue
        try:
            data = yaml.safe_load(path.read_text()) or {}
        except yaml.YAMLError as exc:
            console.print(f"  [red]x[/red] {name}  [dim]{exc}[/dim]")
            failures += 1
            continue
        problems = validate_manifest(data, dirname=name, source=str(path))
        if problems:
            failures += 1
            console.print(f"  [red]x[/red] {name}")
            for problem in problems:
                console.print(f"      {problem}")
        else:
            console.print(f"  [green]ok[/green] {name}")

    if failures:
        console.print(f"\n[red]{failures} pack(s) did not validate.[/red]\n")
        raise typer.Exit(1)
    if strict:
        console.print(f"\n[green]{len(targets)} pack(s) valid.[/green]\n")

@pack_app.command("new")
def new_pack(
    name: str = typer.Argument(..., help="New pack name (slug)."),
):
    """Scaffold an empty pack skeleton under templates/packs/<name>/ for authoring."""
    templates_dir = _find_templates_dir()
    dest = _packs_dir(templates_dir) / name
    if dest.exists():
        console.print(f"[red]Pack '{name}' already exists at {dest}.[/red]")
        raise typer.Exit(1)
    for sub in ("memory", "processes", "templates", "commands", f"runtime/{name}"):
        (dest / sub).mkdir(parents=True, exist_ok=True)
    from dkify.packs.validate import SCHEMA, assert_valid

    manifest = {
        "schema": SCHEMA,
        "name": name,
        "version": "0.1.0",
        "dkify": ">=1.0",
        "slug": name,
        "summary": f"TODO: one line, under 100 chars — this is the picker row.",
        "description": f"TODO: describe the {name} domain harness.",
        "commands": [{"name": f"{name}-setup", "description": "Set up the pack runtime."}],
        "requires": {"services": [], "env": [], "mcp": []},
        "runtime": {"package": name},
    }
    # The skeleton must pass the gate it will be measured against, or `pack new` hands the
    # author a manifest that `pack add` refuses — which is the worst possible first
    # experience of a schema.
    assert_valid(manifest, dirname=name, source=f"templates/packs/{name}/pack.yaml")
    (dest / "pack.yaml").write_text(yaml.dump(manifest, default_flow_style=False, sort_keys=False))
    (dest / "config.example.yaml").write_text(f"name: {name}\n# Pack config — placeholder values.\n")
    (dest / "bootstrap.md").write_text(f"# .dk-{name} — bootstrap\n\nTODO.\n")
    # `## User Input` LAST, matching every shipped command. A model's prompt cache is a
    # prefix cache, so the one section that changes per invocation belongs at the end —
    # the skeleton teaches the layout rather than leaving a pack author to copy the old one.
    (dest / "commands" / f"{name}-setup.md").write_text(
        "## Overview\n\nTODO: describe what this command does.\n\n"
        "## User Input\n\n```text\n$ARGUMENTS\n```\n"
    )
    (dest / "runtime" / name / "__init__.py").write_text("")
    console.print(f"[green]✓[/green] created pack skeleton at {dest}")
