"""dkify mesh — cross-project agent-mesh coordination.

WHAT LIVES HERE NOW. Config and identity, and nothing else. Where mesh records are
stored is `dkify.mesh.backends`; what a record *is* is `dkify.mesh.records`; the command
surface is `dkify.mesh.cli`.

WHAT USED TO LIVE HERE, and why it is gone. This module was the whole mesh: twelve
module-level functions that each built a path and did the filesystem I/O, with
`mesh_root()` read INSIDE every command — so the storage was welded to the commands and
there was no way to point them at a hosted mesh. v1.0 moved the commands onto
`MeshBackend`, but `check` and `doctor` kept reading through the functions here, which
left a SECOND implementation of the same reads that did not agree with the first:

  `list_projects` aged a status by the status FILE'S MTIME. Git does not preserve mtimes
  across a clone, so on `on-git` — where the mesh IS a clone — every file carries the
  timestamp of the checkout. The first `doctor` on a new machine reported every peer in
  the mesh as stale on the same day, which is the one moment the diagnostic most needed
  to be believed. Staleness is read off record CONTENT now (`records.is_stale`), which
  gives the same answer on every machine.

  Being filesystem-only, they also could not see a hosted mesh at all: on `on-http` they
  read an empty `~/.dk-mesh` and reported a perfectly healthy mesh as unenrolled.

Two invariants the original got right, carried into `records.py` rather than lost:
read-only is a FLAG orthogonal to the mode, not a fifth mode; and handoff expiry is
DERIVED at read time, never stamped, so a reader never becomes a writer of somebody
else's path.
"""

import os
import subprocess
from pathlib import Path
from typing import Optional


#: The mesh directory relative to the user's home. Resolved against `Path.home()` when
#: `mesh_root()` is called, never at import: an import-time path pinned whatever HOME the
#: importing process started with, which the test suite's per-test HOME could not reach.
DEFAULT_MESH_DIRNAME = ".dk-mesh"

#: The remote `on-git` clones when nothing overrides it. This is a SHIPPED DEFAULT,
#: not a constant the code may assume: read it through `mesh_config()["default_remote"]` so a
#: project that set `mesh.default_remote` in `.dk/config.yaml` wins. Kept exported because
#: init/upgrade and the test suite pin "the shipped value did not change under existing users".
DEFAULT_GH_REMOTE = "https://github.com/data-kinetic-projects/dk-mesh-coordinator.git"
DEFAULT_TAG = "default"
DEFAULT_STALE_DAYS = 7

#: Days of silence after which an OPEN handoff is reported as expired. Thirty days is one
#: full working month with nobody answering: long enough that a slow reply is not insulted,
#: short enough that a six-week-old request is flagged.
DEFAULT_HANDOFF_EXPIRY_DAYS = 30


# ---------- project config I/O ----------

def _read_project_config(project_root: Path) -> dict:
    """T027: one reader. Same contract — absent or unparseable is `{}`."""
    from dkify.config import read_config

    return read_config(project_root)


def _write_project_config(project_root: Path, config: dict) -> None:
    # The comment-preserving writer (#255), not `yaml.dump`, which dropped every comment.
    from dkify.config import write_config

    write_config(project_root, config)


def mesh_root() -> Path:
    """Resolve the mesh directory. $DK_MESH_DIR overrides the default."""
    env = os.environ.get("DK_MESH_DIR")
    if env:
        return Path(env).expanduser()
    return Path.home() / DEFAULT_MESH_DIRNAME


def mesh_config(project_root: Optional[Path] = None) -> dict:
    """Return the `mesh:` block of `.dk/config.yaml` with defaults applied.

    Every key is defaulted here and nowhere else. A project scaffolded before these keys
    existed has no `default_remote`, no `read_only` and no `handoff_expiry_days` in its
    config; it must keep working, and it must behave exactly as it did before — hence the
    defaults are "the value the code used to hardcode".

    `or DEFAULT_GH_REMOTE` rather than `.get(k, DEFAULT)` for the remote: `init` writes
    `remote: None` for non-custom modes, and a config that YAML-round-trips a null must not
    resolve to a remote of `None` and then hand `git clone None` to subprocess.
    """
    if project_root is None:
        project_root = Path.cwd()
    cfg = _read_project_config(project_root)
    m = cfg.get("mesh") or {}
    return {
        "mode": m.get("mode", "off"),
        "tag": m.get("tag", DEFAULT_TAG),
        "remote": m.get("remote"),
        "default_remote": m.get("default_remote") or DEFAULT_GH_REMOTE,
        "read_only": bool(m.get("read_only", False)),
        "stale_days": int(m.get("stale_days", DEFAULT_STALE_DAYS)),
        "handoff_expiry_days": int(
            m.get("handoff_expiry_days") or DEFAULT_HANDOFF_EXPIRY_DAYS
        ),
        "session_start_hook": bool(m.get("session_start_hook", False)),
    }


def set_mesh_config(project_root: Path, **updates) -> None:
    """Merge keys into the `mesh:` block of `.dk/config.yaml`."""
    cfg = _read_project_config(project_root)
    m = cfg.get("mesh") or {}
    m.update(updates)
    cfg["mesh"] = m
    _write_project_config(project_root, cfg)


def project_name(project_root: Optional[Path] = None) -> Optional[str]:
    if project_root is None:
        project_root = Path.cwd()
    return _read_project_config(project_root).get("name")


def _current_git_branch(project_root: Path) -> str:
    """The branch a status publish reports. Never raises — a status with 'unknown' for a
    branch is worth publishing; a publish that dies because the project is not a git repo
    is not."""
    try:
        out = subprocess.run(
            ["git", "-C", str(project_root), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, check=False,
        )
        return out.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


from dkify.mesh.cli import mesh_app  # noqa: E402,F401
