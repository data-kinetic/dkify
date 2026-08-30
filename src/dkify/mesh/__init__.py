"""dkify mesh — cross-project agent-mesh coordination.

The mesh is a filesystem-backed primitive shared across all dkified DK projects.
Each project writes only to its own status file + its own handoffs; readers are
lock-free. See https://github.com/data-kinetic-projects/dk-mesh-coordinator for
the protocol spec.

Four modes — WHERE the mesh lives and how it syncs:
- off            — mesh disabled for this project
- on-local       — filesystem only, no git sync (solo single-machine)
- on-gh-default  — cloned from `mesh.default_remote` (shipped: dk-mesh-coordinator)
- on-gh-custom   — cloned from a user-supplied git remote

One orthogonal flag — WHETHER this project may write:
- read_only      — reads peer state, refuses every write until `mesh enroll`

Tag scope: every mesh path is scoped by `.dk/config.yaml:mesh.tag`, which is
the first nested component of projects/, handoffs/, decisions/ paths. Default
tag is "default"; teams sharing the coordinator repo use distinct tags so
their files never collide.

THREE THINGS THIS MODULE IS CAREFUL ABOUT, and why:

1. The default coordinator remote is DATA, not a literal. `on-gh-default` used to
   hardcode one organisation's private repository. Anyone else running
   `dkify init --mesh-mode on-gh-default` was pointed at a repo they cannot read,
   and the failure arrived as a raw `git clone` error in the middle of a scaffold
   run — the least diagnosable moment there is. The remote now comes from
   `mesh.default_remote` (shipped default unchanged), a clone failure is an
   *expected* outcome rather than an exception, and the message names the remote
   it tried and the two ways to change it.

2. Read-only is a FLAG, not a fifth mode. See `_require_writable`.

3. Handoff expiry is DERIVED, never stamped. See `describe_handoff`.
"""

import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import typer
import yaml
from rich.console import Console
from rich.table import Table

console = Console()

DEFAULT_MESH_DIR = Path.home() / ".dk-mesh"

#: The remote `on-gh-default` clones when nothing overrides it. This is a SHIPPED DEFAULT,
#: not a constant the code may assume: read it through `mesh_config()["default_remote"]` so a
#: project that set `mesh.default_remote` in `.dk/config.yaml` wins. Kept exported because
#: init/upgrade and the test suite pin "the shipped value did not change under existing users".
DEFAULT_GH_REMOTE = "https://github.com/data-kinetic-projects/dk-mesh-coordinator.git"
DEFAULT_TAG = "default"
DEFAULT_STALE_DAYS = 7

#: Days of silence after which an OPEN handoff is reported as expired. Thirty days is one
#: full working month with nobody answering: long enough that a slow reply is not insulted,
#: short enough that the six-week-old request the roadmap complains about is flagged.
DEFAULT_HANDOFF_EXPIRY_DAYS = 30

VALID_MODES = ("off", "on-local", "on-gh-default", "on-gh-custom")

ATTRIBUTION_TRAILER = (
    "Buy the ticket. Take the ride.\n"
    "\n"
    "Co-Authored-By: Dkify <dkify@datakinetic.com>"
)

_DEFAULT_MESH_README = """# dk-mesh

Filesystem-backed cross-project coordination primitive managed by `dkify mesh`.

Every DK project with `mesh.mode != off` in its `.dk/config.yaml` writes here:

- `projects/<tag>/<name>.md` — living status doc (one writer per project).
- `handoffs/<tag>/open/*.md` — directed requests between projects.
- `handoffs/<tag>/closed/*.md` — resolved handoffs (moved here by the closer).
- `decisions/<tag>/*.md` — append-only cross-project decision records.

Readers are lock-free. Single-writer-per-path convention holds.

See <https://github.com/data-kinetic-projects/dk-mesh-coordinator> for the
protocol, schemas, and tag conventions.
"""


# ---------- time/name helpers ----------

def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _date_slug() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _slugify(s: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "-" for c in s.lower()).strip("-")


# ---------- project config I/O ----------

def _read_project_config(project_root: Path) -> dict:
    path = project_root / ".dk" / "config.yaml"
    if not path.exists():
        return {}
    with open(path) as f:
        return yaml.safe_load(f) or {}


def _write_project_config(project_root: Path, config: dict) -> None:
    path = project_root / ".dk" / "config.yaml"
    with open(path, "w") as f:
        yaml.dump(config, f, default_flow_style=False, sort_keys=False)


def mesh_root() -> Path:
    """Resolve the mesh directory. $DK_MESH_DIR overrides the default."""
    env = os.environ.get("DK_MESH_DIR")
    if env:
        return Path(env).expanduser()
    return DEFAULT_MESH_DIR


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


# ---------- mesh directory scaffold ----------

def ensure_mesh(root: Path, tag: str = DEFAULT_TAG) -> None:
    """Idempotently create the mesh directory layout for a given tag."""
    root.mkdir(parents=True, exist_ok=True)
    for sub in (
        f"projects/{tag}",
        f"handoffs/{tag}/open",
        f"handoffs/{tag}/closed",
        f"decisions/{tag}",
    ):
        (root / sub).mkdir(parents=True, exist_ok=True)

    registry = root / "mesh.yaml"
    if not registry.exists():
        registry.write_text(yaml.dump({"version": 1, "tags": {}}, sort_keys=False))

    readme = root / "README.md"
    if not readme.exists():
        readme.write_text(_DEFAULT_MESH_README)


# ---------- registry ----------

def read_registry(root: Path) -> dict:
    path = root / "mesh.yaml"
    if not path.exists():
        return {"version": 1, "tags": {}}
    with open(path) as f:
        data = yaml.safe_load(f) or {}
    data.setdefault("version", 1)
    data.setdefault("tags", {})
    return data


def write_registry(root: Path, data: dict) -> None:
    path = root / "mesh.yaml"
    with open(path, "w") as f:
        yaml.dump(data, f, default_flow_style=False, sort_keys=False)


def upsert_project(root: Path, tag: str, name: str, info: dict) -> None:
    reg = read_registry(root)
    tag_entry = reg["tags"].setdefault(tag, {"projects": {}})
    projects = tag_entry.setdefault("projects", {})
    existing = projects.get(name) or {}
    existing.update(info)
    projects[name] = existing
    write_registry(root, reg)


# ---------- attribution-aware writes ----------

def _strip_trailer(body: str) -> str:
    if ATTRIBUTION_TRAILER in body:
        return body.rsplit(ATTRIBUTION_TRAILER, 1)[0].rstrip()
    return body.rstrip()


def _with_trailer(body: str) -> str:
    body = _strip_trailer(body)
    return body + "\n\n---\n\n" + ATTRIBUTION_TRAILER + "\n"


def _write_with_attribution(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_with_trailer(body))


# ---------- status ----------

def status_path(root: Path, tag: str, name: str) -> Path:
    return root / "projects" / tag / f"{name}.md"


def _render_status(name: str, data: dict) -> str:
    lines = [
        f"# {name} — Mesh Status",
        f"**Updated**: {data.get('updated') or _now_iso()}",
        f"**Repo**: {data.get('repo', '')}",
        f"**Branch**: {data.get('branch', '')}",
        f"**Active spec**: {data.get('active_spec') or 'none'}",
        f"**Stage**: {data.get('stage') or 'none'}",
        "",
        "## Blocking on (external)",
    ]
    blocking = data.get("blocking_on") or []
    lines.extend([f"- {b}" for b in blocking] if blocking else ["_none_"])
    lines.append("")
    lines.append("## Blocked by us (external projects waiting on me)")
    waiting = data.get("blocked_by_us") or []
    lines.extend([f"- {b}" for b in waiting] if waiting else ["_none_"])

    notes = (data.get("notes") or "").strip()
    if notes:
        lines.extend(["", "## Notes", notes])
    return "\n".join(lines) + "\n"


def write_status(root: Path, tag: str, name: str, data: dict) -> Path:
    ensure_mesh(root, tag)
    path = status_path(root, tag, name)
    _write_with_attribution(path, _render_status(name, data))
    return path


def read_status(root: Path, tag: str, name: str) -> Optional[dict]:
    path = status_path(root, tag, name)
    if not path.exists():
        return None
    return {
        "path": path,
        "mtime": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc),
        "body": path.read_text(),
    }


def list_projects(
    root: Path,
    tag: str = DEFAULT_TAG,
    stale_days: int = DEFAULT_STALE_DAYS,
) -> list[dict]:
    d = root / "projects" / tag
    if not d.exists():
        return []
    now = datetime.now(timezone.utc)
    out = []
    for path in sorted(d.glob("*.md")):
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        age_days = (now - mtime).total_seconds() / 86400.0
        out.append({
            "name": path.stem,
            "path": path,
            "mtime": mtime,
            "age_days": age_days,
            "stale": age_days > stale_days,
        })
    return out


# ---------- handoffs ----------

def _handoff_filename(date: str, frm: str, to: str, topic: str) -> str:
    return f"{date}-{_slugify(frm)}-to-{_slugify(to)}-{_slugify(topic)}.md"


def _render_handoff(frm: str, to: str, topic: str, body: str) -> str:
    body_section = body.strip() if body.strip() else "_(no body)_"
    return "\n".join([
        f"# Handoff: {frm} → {to} — {topic}",
        f"**Opened**: {_now_iso()}",
        f"**From**: {frm}",
        f"**To**: {to}",
        "**Status**: open",
        "",
        body_section,
        "",
        "---",
        "## Responses (append-only)",
        "",
    ]) + "\n"


def open_handoff(
    root: Path,
    tag: str,
    frm: str,
    to: str,
    topic: str,
    body: str,
) -> Path:
    ensure_mesh(root, tag)
    filename = _handoff_filename(_date_slug(), frm, to, topic)
    path = root / "handoffs" / tag / "open" / filename
    _write_with_attribution(path, _render_handoff(frm, to, topic, body))
    return path


def list_handoffs(
    root: Path,
    tag: str = DEFAULT_TAG,
    *,
    state: str = "open",
    project: Optional[str] = None,
) -> list[Path]:
    d = root / "handoffs" / tag / state
    if not d.exists():
        return []
    paths = sorted(d.glob("*.md"))
    if project is None:
        return paths
    needle_from = f"**From**: {project}"
    needle_to = f"**To**: {project}"
    return [p for p in paths if needle_from in p.read_text() or needle_to in p.read_text()]


def respond_handoff(path: Path, responder: str, message: str) -> None:
    if not path.exists():
        raise FileNotFoundError(f"Handoff not found: {path}")
    existing = _strip_trailer(path.read_text())
    block = f"\n\n### {_now_iso()} — {responder}\n{message.strip()}\n"
    _write_with_attribution(path, existing + block)


def close_handoff(root: Path, tag: str, path: Path, reason: str) -> Path:
    if not path.exists():
        raise FileNotFoundError(f"Handoff not found: {path}")
    existing = _strip_trailer(path.read_text())
    existing = existing.replace("**Status**: open", "**Status**: closed", 1)
    block = f"\n\n### {_now_iso()} — CLOSED\n**Reason**: {reason}\n"
    closed_dir = root / "handoffs" / tag / "closed"
    closed_dir.mkdir(parents=True, exist_ok=True)
    new_path = closed_dir / path.name
    _write_with_attribution(new_path, existing + block)
    path.unlink()
    return new_path


# ---------- handoff expiry (derived, never stamped) ----------
#
# WHY DERIVED. Nothing aged handoffs out, so an unanswered request from six weeks ago sat in
# `open/` looking exactly like the one filed this morning, and the live ones got lost in the
# noise. The obvious fix — have whoever notices stamp `**Status**: expired` into the file — is
# the wrong one twice over:
#
#   * `handoffs/<tag>/open/*.md` has ONE writer, the originating project. Expiry is noticed by
#     readers, in other repos, on other machines. Letting a reader stamp the file makes every
#     reader a writer of somebody else's path and breaks the single-writer invariant the whole
#     lock-free design rests on. On `on-gh-*` that is a merge conflict per reader per sync.
#   * Deleting or hiding an unanswered request is worse than showing it as stale. The person
#     who filed it is still blocked. Expiry changes how it is DISPLAYED; it never removes it
#     from `open/`, and `prune` still refuses to touch `open/` at all.
#
# So expiry is a function of the file's contents evaluated at read time. Nothing is written.
#
# WHY CONTENT TIMESTAMPS, NOT mtime. `list_projects` uses mtime for staleness and that is fine
# for `on-local`. Handoffs also live in a git repo that `on-gh-*` clones, and git does not
# preserve mtimes: every file in a fresh clone is dated the moment of checkout. Ranking by
# mtime would tell a colleague who just cloned the coordinator that every handoff in it is
# brand new — precisely at the moment they most need to know which ones have been rotting.
# `**Opened**:` and the `### <ts> —` response headers travel with the bytes, so they survive
# the clone. mtime is the fallback for a hand-authored file with no parseable header.

_TS_PATTERN = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
_OPENED_RE = re.compile(rf"^\*\*Opened\*\*:\s*({_TS_PATTERN})", re.M)
_RESPONSE_TS_RE = re.compile(rf"^###\s+({_TS_PATTERN})", re.M)
_FROM_RE = re.compile(r"^\*\*From\*\*:\s*(.+?)\s*$", re.M)
_TO_RE = re.compile(r"^\*\*To\*\*:\s*(.+?)\s*$", re.M)


def _parse_iso(value: str) -> Optional[datetime]:
    """Parse one of our own `_now_iso()` stamps. Returns None for anything else."""
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def describe_handoff(
    path: Path,
    *,
    expiry_days: int = DEFAULT_HANDOFF_EXPIRY_DAYS,
    now: Optional[datetime] = None,
) -> dict:
    """Everything a reader needs to rank one handoff, without writing to it.

    `last_activity` is the most recent of the opening stamp and every response header, so a
    long-running handoff that someone answered yesterday is live even though it was opened in
    March. Age is measured from that, not from `Opened` — the defect being fixed is "nobody
    responded", not "this has been around a while".
    """
    now = now or datetime.now(timezone.utc)
    body = path.read_text()

    opened = None
    m = _OPENED_RE.search(body)
    if m:
        opened = _parse_iso(m.group(1))

    responses = [ts for ts in (_parse_iso(x) for x in _RESPONSE_TS_RE.findall(body)) if ts]
    stamps = [t for t in ([opened] + responses) if t]
    if stamps:
        last_activity = max(stamps)
    else:
        # Hand-authored or reformatted file. mtime is wrong after a clone, but a wrong
        # timestamp that says "recent" is safer than pretending the file is not there.
        last_activity = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)

    age_days = (now - last_activity).total_seconds() / 86400.0
    frm = _FROM_RE.search(body)
    to = _TO_RE.search(body)
    return {
        "path": path,
        "name": path.stem,
        "from": frm.group(1) if frm else "",
        "to": to.group(1) if to else "",
        "opened": opened,
        "responses": len(responses),
        "last_activity": last_activity,
        "age_days": age_days,
        "expired": age_days > expiry_days,
        "expiry_days": expiry_days,
    }


def list_open_handoffs(
    root: Path,
    tag: str = DEFAULT_TAG,
    *,
    project: Optional[str] = None,
    expiry_days: int = DEFAULT_HANDOFF_EXPIRY_DAYS,
    now: Optional[datetime] = None,
) -> list[dict]:
    """Open handoffs, described. Live ones first, then expired, each oldest-activity first."""
    described = [
        describe_handoff(p, expiry_days=expiry_days, now=now)
        for p in list_handoffs(root, tag, state="open", project=project)
    ]
    # Expired sink to the bottom so the live queue reads first, which is the entire point.
    return sorted(described, key=lambda d: (d["expired"], -d["age_days"]))


def handoff_label(entry: dict) -> str:
    """The one-line human summary shared by `status` and `check`, so they cannot drift."""
    if entry["expired"]:
        return (
            f"{entry['name']} — no activity in {entry['age_days']:.0f}d "
            f"(> mesh.handoff_expiry_days={entry['expiry_days']}), "
            f"{entry['responses']} response(s); still open — respond or close it"
        )
    return (
        f"{entry['name']} — {entry['age_days']:.0f}d since last activity, "
        f"{entry['responses']} response(s)"
    )


# ---------- decisions ----------

def _render_decision(title: str, body: str, projects: list[str]) -> str:
    affected = ", ".join(projects) if projects else "unspecified"
    body_section = body.strip() if body.strip() else "_(no body)_"
    return "\n".join([
        f"# Decision: {title}",
        f"**Date**: {_date_slug()}",
        f"**Projects affected**: {affected}",
        "**Status**: accepted",
        "",
        body_section,
        "",
    ]) + "\n"


def create_decision(
    root: Path,
    tag: str,
    title: str,
    body: str,
    projects: list[str],
) -> Path:
    ensure_mesh(root, tag)
    path = root / "decisions" / tag / f"{_date_slug()}-{_slugify(title)}.md"
    if path.exists():
        raise FileExistsError(
            f"Decision already exists: {path}. Decisions are append-only; pick a new title."
        )
    _write_with_attribution(path, _render_decision(title, body, projects))
    return path


# ---------- git helpers (on-gh-* modes) ----------

class MeshRemoteError(RuntimeError):
    """A git operation against the coordinator remote failed.

    Exists so `mesh init` can tell "this remote is unreachable/forbidden" — the EXPECTED
    outcome for a new user pointed at somebody else's private coordinator — apart from a
    genuine bug, and answer it with a sentence instead of a stack trace or a raw git error.
    """

    def __init__(self, remote: str, dest: Path, detail: str = ""):
        self.remote = remote
        self.dest = dest
        self.detail = detail.strip()
        super().__init__(f"git failed against {remote}: {self.detail or 'no output'}")


def _run_git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=check,
    )


#: Never let git open an interactive credential prompt from inside a scaffold run. Without
#: this, cloning a private coordinator over HTTPS stops dead on a username prompt that the
#: operator may not even see (init prints through rich, and `git` writes to /dev/tty), and the
#: scaffold appears to hang. Failing fast is what makes the message below possible.
_NONINTERACTIVE_GIT_ENV = {"GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "SSH_ASKPASS": ""}


def git_clone(remote: str, dest: Path) -> None:
    """Clone `remote` into `dest`, raising MeshRemoteError rather than leaking git's exit."""
    proc = subprocess.run(
        ["git", "clone", remote, str(dest)],
        capture_output=True,
        text=True,
        env={**os.environ, **_NONINTERACTIVE_GIT_ENV},
    )
    if proc.returncode != 0:
        raise MeshRemoteError(remote, dest, proc.stderr or proc.stdout)


def remote_failure_message(remote: str, dest: Path, detail: str = "", *,
                           is_default: bool = False) -> str:
    """The sentence a failed coordinator clone produces.

    It must answer three questions the raw git error does not: which remote was tried, why
    that remote and not another, and what to type next. The `is_default` branch exists
    because "you were sent at someone else's repository by a default you never chose" is a
    different problem from "the URL you typed is wrong", and only the first one needs to
    explain where the URL came from.
    """
    first_line = next((ln for ln in detail.splitlines() if ln.strip()), "").strip()
    lines = [f"Could not clone the mesh coordinator {remote} into {dest}."]
    if is_default:
        lines.append(
            "That URL is the shipped default for --mode on-gh-default; if it is not your "
            "team's coordinator you have no access to it, which is expected."
        )
        lines.append(
            "Point the mesh at your own: set `mesh.default_remote: <url>` in .dk/config.yaml, "
            "or run `dkify mesh init --mode on-gh-custom --remote <url>`. "
            "For a machine-local mesh with no git at all, use `--mode on-local`."
        )
    else:
        lines.append(
            "Check the URL and that this machine is authenticated for that host, then re-run "
            "`dkify mesh init --mode on-gh-custom --remote <url>`. "
            "For a machine-local mesh with no git at all, use `--mode on-local`."
        )
    if first_line:
        lines.append(f"git said: {first_line}")
    return " ".join(lines)


def git_pull(dest: Path) -> None:
    _run_git(dest, "pull", "--rebase", "--autostash", check=False)


def git_commit_push(dest: Path, message: str) -> None:
    _run_git(dest, "add", "-A", check=False)
    _run_git(
        dest,
        "commit",
        "--author=Dkify by Data Kinetic <dkify@datakinetic.com>",
        "-m", message,
        check=False,
    )
    _run_git(dest, "push", check=False)


def _current_git_branch(project_root: Path) -> str:
    try:
        out = _run_git(project_root, "rev-parse", "--abbrev-ref", "HEAD", check=False)
        return out.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


# ---------- Typer sub-app ----------

# ---------- the command surface ----------
#
# The commands moved to `dkify.mesh.cli` in v1.0 and now route through a backend. They
# used to live here and call the functions above directly, with `mesh_root()` read INSIDE
# each command — so the storage was welded to the command surface and there was no way to
# point the same commands at a hosted mesh.
#
# What remains above are the config helpers, and the record functions that `check` and
# `doctor` still use to inspect a LOCAL mesh directly. Those are the next thing to move
# onto `LocalBackend`: they are a second implementation of the same reads, and one of
# them — `list_projects` — computes staleness from FILE MTIME, which git does not
# preserve across a clone, so it calls every project stale on a fresh checkout.

from dkify.mesh.cli import mesh_app  # noqa: E402,F401
