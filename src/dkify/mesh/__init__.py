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

mesh_app = typer.Typer(
    name="mesh",
    help="Cross-project agent-mesh coordination (dk.mesh).",
    no_args_is_help=True,
)


def _require_mode_on(cfg: dict) -> None:
    if cfg["mode"] == "off":
        console.print("[red]mesh.mode is 'off' for this project.[/red]")
        raise typer.Exit(1)


def _require_writable(cfg: dict, action: str) -> None:
    """Refuse a write when this project is participating read-only.

    WHY A FLAG AND NOT A FIFTH MODE. The mode axis answers "where does the mesh live and how
    does it sync" — off / a local dir / a clone of the default remote / a clone of yours.
    Read-only answers a different question: "may this project write to whatever it found
    there?" Folding the second question into the first multiplies the enum — on-local-ro,
    on-gh-default-ro, on-gh-custom-ro — and every `mode == "on-local"` comparison in the tree
    (here, init, upgrade, doctor, the session-start hook) silently stops matching the case it
    was written for. A boolean is orthogonal: every existing mode check keeps its meaning, the
    shipped VALID_MODES tuple is unchanged, and `read_only` composes with a mode that has not
    been invented yet.

    The refusal names the fix, because the point of read-only is to be a WAY STATION: you land
    on a new machine, read the mesh to orient, then enroll. `mesh enroll` clears the flag.
    """
    if cfg.get("read_only"):
        console.print(
            f"[red]Refusing to {action}: this project is enrolled read-only "
            "(mesh.read_only: true), so it reads peer state and publishes nothing.[/red]\n"
            "[dim]Run `dkify mesh enroll` to enroll properly — that registers the project and "
            "clears mesh.read_only. Or set `mesh.read_only: false` in .dk/config.yaml.[/dim]"
        )
        raise typer.Exit(1)


def _require_project_name(name: Optional[str]) -> str:
    if not name:
        console.print("[red]Project name missing in .dk/config.yaml[/red]")
        raise typer.Exit(1)
    return name


@mesh_app.command("init")
def cmd_init(
    mode: str = typer.Option("on-gh-default", "--mode", "-m",
                             help="off | on-local | on-gh-default | on-gh-custom"),
    remote: Optional[str] = typer.Option(None, "--remote", "-r",
                                         help="Git remote URL (required for on-gh-custom)"),
    path: Optional[Path] = typer.Option(None, "--path",
                                        help="Override mesh directory (default ~/.dk-mesh)"),
    read_only: bool = typer.Option(
        False, "--read-only",
        help="Participate read-only: read peer state, write nothing until `mesh enroll`.",
    ),
):
    """Initialize the shared mesh directory."""
    if mode not in VALID_MODES:
        console.print(f"[red]Invalid mode: {mode}. Must be one of {', '.join(VALID_MODES)}.[/red]")
        raise typer.Exit(1)
    root = path.expanduser() if path else mesh_root()
    project_root = Path.cwd()
    m = mesh_config(project_root)

    if mode == "off":
        console.print("[yellow]Mode is off; nothing to initialize.[/yellow]")
        return

    # `on-gh-default` resolves through config so a team that is not data-kinetic-projects can
    # own the default without patching the package. An explicit --remote still wins, because
    # someone who typed a URL meant it.
    is_default_remote = False
    if mode == "on-gh-default":
        effective_remote = remote or m["default_remote"]
        is_default_remote = not remote
    elif mode == "on-gh-custom":
        if not remote:
            console.print("[red]--remote URL is required for on-gh-custom[/red]")
            raise typer.Exit(1)
        effective_remote = remote
    else:
        effective_remote = None

    if effective_remote:
        if (root / ".git").exists():
            console.print(f"[dim]Mesh repo already at {root}; pulling...[/dim]")
            git_pull(root)
        elif root.exists() and any(root.iterdir()):
            console.print(f"[red]{root} exists but is not a git repo. Remove it or pass --path.[/red]")
            raise typer.Exit(1)
        else:
            console.print(f"[dim]Cloning {effective_remote} to {root}...[/dim]")
            try:
                git_clone(effective_remote, root)
            except MeshRemoteError as exc:
                # A private-repo refusal is the ordinary case for a new user, not an
                # exceptional one: say what happened in a sentence and stop, rather than
                # letting a CalledProcessError traceback land in the middle of a scaffold run.
                console.print("[red]" + remote_failure_message(
                    exc.remote, exc.dest, exc.detail, is_default=is_default_remote
                ) + "[/red]")
                raise typer.Exit(1)

    ensure_mesh(root, m["tag"])

    if read_only:
        # Recorded in the project, not the mesh: read-only is a property of THIS checkout's
        # participation, and the mesh dir is shared with projects that do publish.
        if (project_root / ".dk" / "config.yaml").exists():
            set_mesh_config(project_root, read_only=True)
            console.print(
                "[yellow]Read-only participation: this project will read peer state and "
                "refuse every write. Run `dkify mesh enroll` when you are ready to publish."
                "[/yellow]"
            )
        else:
            console.print(
                "[yellow]--read-only had nothing to record: no .dk/config.yaml here. "
                "Run it from inside a dkified project.[/yellow]"
            )

    console.print(f"[green]Mesh ready at {root}[/green]")


@mesh_app.command("enroll")
def cmd_enroll(
    project_root_arg: Optional[Path] = typer.Option(
        None, "--project-root", help="Override project root (default: cwd)"
    ),
):
    """Enroll the current project in the mesh registry and enable the SessionStart hook."""
    project_root = (project_root_arg or Path.cwd()).resolve()
    cfg = _read_project_config(project_root)
    if not cfg:
        console.print(f"[red].dk/config.yaml not found in {project_root}[/red]")
        raise typer.Exit(1)

    m = mesh_config(project_root)
    _require_mode_on(m)

    name = _require_project_name(cfg.get("name"))
    root = mesh_root()
    ensure_mesh(root, m["tag"])
    upsert_project(root, m["tag"], name, {
        "path": str(project_root),
        "agents": cfg.get("ai", []),
        "enrolled_at": _now_iso(),
    })

    # Enrolling IS the transition out of read-only — it is the command every refusal points
    # at, so it must clear the flag or the advice is a loop. Enroll is deliberately the one
    # write a read-only project may perform.
    was_read_only = m["read_only"]
    set_mesh_config(project_root, session_start_hook=True, read_only=False)
    if was_read_only:
        console.print("[dim]Cleared mesh.read_only — this project now publishes.[/dim]")

    agents = cfg.get("ai", [])
    if isinstance(agents, str):
        agents = [agents]
    if "claude" in agents:
        from dkify.agents.claude import ClaudeIntegration
        ClaudeIntegration().scaffold_extras(project_root)

    console.print(f"[green]Enrolled {name} under tag '{m['tag']}' at {root}[/green]")


@mesh_app.command("status")
def cmd_status(
    tag: Optional[str] = typer.Option(
        None, "--tag",
        help="Tag to show (default: this project's tag; use 'all' for cross-tag)",
    ),
    brief: bool = typer.Option(False, "--brief",
                               help="One-line-per-project digest (used by SessionStart hook)"),
):
    """Show a digest of mesh state."""
    project_root = Path.cwd()
    m = mesh_config(project_root)
    root = mesh_root()
    if not root.exists():
        if not brief:
            console.print("[yellow]Mesh dir not found. Run `dkify mesh init`.[/yellow]")
        return

    effective_tag = tag or m["tag"]
    if effective_tag == "all":
        projects_root = root / "projects"
        tags = sorted(p.name for p in projects_root.iterdir() if p.is_dir()) if projects_root.exists() else []
    else:
        tags = [effective_tag]

    name = project_name(project_root)
    if m["read_only"] and not brief:
        console.print("[dim]read-only participation — `dkify mesh enroll` to publish[/dim]")
    for t in tags:
        entries = list_projects(root, t, m["stale_days"])
        if brief:
            if not entries:
                continue
            console.print(f"[bold]mesh[{t}][/bold]")
            for p in entries:
                mark = "stale" if p["stale"] else "fresh"
                console.print(f"  - {p['name']} ({mark}, {p['age_days']:.1f}d)")
        else:
            table = Table(title=f"Mesh projects — tag: {t}")
            table.add_column("Project", style="bold")
            table.add_column("Age")
            table.add_column("Stale?")
            for p in entries:
                stale_mark = "[red]yes[/red]" if p["stale"] else "[green]no[/green]"
                table.add_row(p["name"], f"{p['age_days']:.1f}d", stale_mark)
            console.print(table)

        if name:
            involving = list_open_handoffs(
                root, t, project=name, expiry_days=m["handoff_expiry_days"]
            )
            live = [h for h in involving if not h["expired"]]
            expired = [h for h in involving if h["expired"]]
            if brief:
                # The session-start digest gets counts, not a list: a reader who sees
                # "2 expired" can ask for the detail, and a hook that prints twenty lines
                # gets ignored, which is the same as not running.
                if live or expired:
                    tail = f", {len(expired)} expired" if expired else ""
                    console.print(f"  handoffs involving {name}: {len(live)} live{tail}")
            else:
                if live:
                    console.print(f"\n[bold]Open handoffs involving {name} (tag {t}):[/bold]")
                    for h in live:
                        console.print(f"  - {handoff_label(h)}")
                if expired:
                    # Listed under their own heading and NOT removed: somebody is still
                    # waiting on every one of these.
                    console.print(
                        f"\n[bold]Expired (no activity in > {m['handoff_expiry_days']}d, "
                        f"still open):[/bold]"
                    )
                    for h in expired:
                        console.print(f"  - [red]EXPIRED[/red] {handoff_label(h)}")


@mesh_app.command("publish")
def cmd_publish(
    notes: str = typer.Option("", "--notes", "-n", help="Free-form notes section"),
    active_spec: Optional[str] = typer.Option(None, "--active-spec", help="Current feature path"),
    stage: Optional[str] = typer.Option(None, "--stage", help="Current stage pointer"),
):
    """Publish the current project's status to the mesh."""
    project_root = Path.cwd()
    m = mesh_config(project_root)
    _require_mode_on(m)
    _require_writable(m, "publish status")
    name = _require_project_name(project_name(project_root))

    data = {
        "updated": _now_iso(),
        "repo": str(project_root),
        "branch": _current_git_branch(project_root),
        "active_spec": active_spec,
        "stage": stage,
        "notes": notes,
    }
    path = write_status(mesh_root(), m["tag"], name, data)
    console.print(f"[green]Published {path}[/green]")


@mesh_app.command("handoff")
def cmd_handoff(
    to: str = typer.Argument(..., help="Target project name"),
    topic: str = typer.Argument(..., help="Short slug describing the ask"),
    body_file: Optional[Path] = typer.Option(None, "--body-file",
                                             help="File with the handoff body"),
    body: Optional[str] = typer.Option(None, "--body",
                                       help="Inline body string (alternative to --body-file)"),
):
    """Open a directed request to another project."""
    project_root = Path.cwd()
    m = mesh_config(project_root)
    _require_mode_on(m)
    _require_writable(m, "open a handoff")
    frm = _require_project_name(project_name(project_root))
    body_text = body if body is not None else (body_file.read_text() if body_file else "")
    path = open_handoff(mesh_root(), m["tag"], frm, to, topic, body_text)
    console.print(f"[green]Opened handoff {path}[/green]")


@mesh_app.command("respond")
def cmd_respond(
    handoff_file: Path = typer.Argument(..., help="Path to the handoff file"),
    message: str = typer.Option(..., "--message", "-m", help="Response message"),
):
    """Append a response to an existing handoff."""
    _require_writable(mesh_config(Path.cwd()), "respond to a handoff")
    responder = project_name(Path.cwd()) or "unknown"
    respond_handoff(handoff_file, responder, message)
    console.print(f"[green]Responded on {handoff_file}[/green]")


@mesh_app.command("close")
def cmd_close(
    handoff_file: Path = typer.Argument(..., help="Path to the handoff file (in open/)"),
    reason: str = typer.Option(..., "--reason", "-r", help="Why it's closing"),
):
    """Close a handoff (move from open/ to closed/)."""
    project_root = Path.cwd()
    m = mesh_config(project_root)
    _require_writable(m, "close a handoff")
    new_path = close_handoff(mesh_root(), m["tag"], handoff_file, reason)
    console.print(f"[green]Closed -> {new_path}[/green]")


@mesh_app.command("decision")
def cmd_decision(
    title: str = typer.Argument(..., help="Decision title"),
    projects: str = typer.Option("", "--projects",
                                 help="Comma-separated affected projects"),
    body_file: Optional[Path] = typer.Option(None, "--body-file",
                                             help="File with the decision body"),
    body: Optional[str] = typer.Option(None, "--body", help="Inline body"),
):
    """Create an append-only cross-project decision record."""
    project_root = Path.cwd()
    m = mesh_config(project_root)
    _require_mode_on(m)
    _require_writable(m, "record a decision")
    body_text = body if body is not None else (body_file.read_text() if body_file else "")
    plist =[p.strip() for p in projects.split(",") if p.strip()]
    try:
        path = create_decision(mesh_root(), m["tag"], title, body_text, plist)
    except FileExistsError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)
    console.print(f"[green]Wrote decision {path}[/green]")


@mesh_app.command("check")
def cmd_check():
    """Audit: stale statuses and open handoffs involving this project."""
    project_root = Path.cwd()
    m = mesh_config(project_root)
    if m["mode"] == "off":
        console.print("[yellow]mesh.mode is 'off'; nothing to check.[/yellow]")
        return
    root = mesh_root()
    if not root.exists():
        console.print("[yellow]Mesh dir not found.[/yellow]")
        raise typer.Exit(1)
    name = project_name(project_root)
    warnings = 0
    for p in list_projects(root, m["tag"], m["stale_days"]):
        if p["stale"]:
            console.print(f"[yellow]STALE[/yellow] {p['name']} — {p['age_days']:.1f}d since last update")
            warnings += 1
    if name:
        for h in list_open_handoffs(
            root, m["tag"], project=name, expiry_days=m["handoff_expiry_days"]
        ):
            # EXPIRED is louder than OPEN and carries the age, because the failure mode this
            # fixes is a live request buried under six-week-old ones that read identically.
            tag_word = "[red]EXPIRED[/red]" if h["expired"] else "[yellow]OPEN[/yellow]"
            console.print(f"{tag_word} handoff {handoff_label(h)}")
            warnings += 1
    if m["read_only"]:
        console.print("[dim]read-only participation — `dkify mesh enroll` to publish[/dim]")
    if warnings == 0:
        console.print("[green]Mesh OK — no stale statuses or open handoffs targeting us.[/green]")


@mesh_app.command("prune")
def cmd_prune(
    days: int = typer.Option(30, "--days",
                             help="Move closed handoffs older than this to closed/stale/"),
):
    """Move old closed handoffs to closed/stale/.

    Deliberately touches `closed/` only. An expired handoff in `open/` is somebody's
    unanswered request; it is reported as expired by `status`/`check` and left exactly where
    it is. Filing away a request nobody answered would hide the failure instead of the noise.
    """
    project_root = Path.cwd()
    m = mesh_config(project_root)
    root = mesh_root()
    closed = root / "handoffs" / m["tag"] / "closed"
    if not closed.exists():
        console.print("[yellow]No closed handoffs to prune.[/yellow]")
        return
    stale_dir = closed / "stale"
    stale_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    moved = 0
    for p in closed.glob("*.md"):
        age_days = (now - datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc)).days
        if age_days > days:
            p.rename(stale_dir / p.name)
            moved += 1
    console.print(f"[green]Pruned {moved} handoff(s) older than {days} days.[/green]")


@mesh_app.command("sync")
def cmd_sync():
    """Pull/push the mesh repo (on-gh-* modes only)."""
    project_root = Path.cwd()
    m = mesh_config(project_root)
    root = mesh_root()
    if m["mode"] in ("off", "on-local"):
        console.print(f"[yellow]No sync for mode '{m['mode']}'.[/yellow]")
        return
    if not (root / ".git").exists():
        console.print(f"[red]{root} is not a git repo; cannot sync.[/red]")
        raise typer.Exit(1)
    git_pull(root)
    if m["read_only"]:
        # A read-only participant still needs the pull — that is how it sees peer state at
        # all — but must never push. Refusing the whole command would leave read-only users
        # on `on-gh-*` permanently looking at whatever the mesh held on the day they cloned.
        console.print(
            "[green]Mesh pulled.[/green] [dim]read-only participation: nothing pushed. "
            "`dkify mesh enroll` to publish.[/dim]"
        )
        return
    git_commit_push(root, f"chore(mesh): sync from {project_name(project_root) or 'unknown'}")
    console.print("[green]Mesh synced.[/green]")
