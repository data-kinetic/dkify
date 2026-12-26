"""The implement loop: `dkify task begin` → the agent works → `dkify task verify` (or `abandon`).

    begin    refuse held rows and rows whose [needs:] have not landed; snapshot HEAD and
             the untracked set (plus a copy of any file already dirty) BEFORE the agent writes
    verify   reject an empty "done" or one that left every declared output untouched;
             preflight and run the gates;
             GREEN → commit only the task's paths + the tick, trailer `Run-Id:`, attribution
             RED   → save the attempt to refs/dkify/attempts/<run_id>/<task> (HEAD untouched),
                     then roll back ONLY what the task changed. Pipeline and protected paths
                     are never touched, and a rollback that would remove > max_files files or
                     > max_mb MB is refused and reported (a blanket `git clean -fd` once
                     deleted an 8.6 GB evidence corpus and `.claude/` — SEV-1)
             ENV   → a missing tool, credentials, quota: outcome env_failed, a blocker, the
                     tree is left as it is. No model can fix the environment.
             PLUGIN→ after the gates (green or red), each `[gates] plugins` judge (dk.plugin-gate.v1:
                     the jev connector, #546) runs; a non-zero exit turns green into red. The task's own
                     delta reaches it as a JSON list at `$DK_CHANGED_FILES` (#714, #728). Results are the
                     attempt's `plugin_gates`, and jev's is mirrored into its `jev` field.
    abandon  roll back as above and record `abandoned`.
    wait     block until a running verify records its attempt (`<T>.verifying`, then `<T>.reported`), and print it.

Every outcome is one `dk.task-attempt.v1` line in `.dk/runs/tasks.jsonl`; a non-green one
also writes the capture bundle (`dkify.runlog` defines its layout).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path

from dkify import emit, gates, paths, proc, runlog

# Never committed as task work, never saved to an attempt ref, never rolled back.
LOCAL_ONLY = (".dk/runs/", ".dk/config.local.toml", ".dk/.sync.json")  # this machine's, never committed
#: Machine-local by suffix: a build's per-attempt bookkeeping (#936). Two verifies on one feature both wrote it, so
#: the two commits collided on a file neither task's code is about.
LOCAL_SUFFIXES = ("/memory/build.json",)
PIPELINE_PATHS = (".dk/runs/", ".dk/telemetry/", ".dk/specs/", ".dk/graph/", ".dk/memory/", ".dk/intents/", ".dk/plans/",
                  ".dk/bugs/", ".dk/packs/", ".dk/overrides/", ".dk/config.local.toml", ".dk/.sync.json")
# Files `dkify sync` also writes (its marked block, hook entries, ignore lines, renders). They
# are ordinary task files — committed on green, rolled back on red — but a change to one that
# the row did not declare is not evidence of the task's work (a setup task that runs sync must
# not pass the empty-done check on AGENTS.md alone). tilly-tally: declared .gitignore edits
# were silently left uncommitted when these sat in PIPELINE_PATHS.
SYNC_MANAGED = ("AGENTS.md", "CLAUDE.md", ".gitignore", ".gitattributes", ".env.example", ".claude/settings.json",
                ".claude/settings.local.json", ".codex/hooks.json", ".claude/skills/", ".agents/skills/",
                ".agents/rules/", ".agents/hooks.json", ".claude/agents/", ".codex/agents/", ".omp/agents/",
                ".omp/skills/", ".omp/extensions/")
KIND_LANE = {"setup": "fast", "test": "fast", "docs": "docs", "refactor": "premium", "code": "mid"}
SUBJECT_MAX = 72


class TaskError(Exception):
    """A precondition failed. Exit 2 with the message, which names the remedy."""


# ----------------------------------------------------------------------------- git


def git(project: Path, *args: str, env: dict | None = None, check: bool = True, binary: bool = False,
        input: bytes | None = None) -> str | bytes:
    """git in its own session (`dkify.proc`): the hooks `git commit` runs end with it on a signal or the timeout."""
    full_env = {**os.environ, **(env or {})}
    try:
        code, out, err, late = proc.run(["git", *args], cwd=project, env=full_env, input=input, timeout=300,
                                        watchdog=False)
    except OSError as exc:
        raise gates.GitError(f"git {' '.join(args)}: {exc}") from None
    if late or (check and code != 0):
        raise gates.GitError(f"git {' '.join(args[:3])}: " + ("timed out after 300s" if late else
                                                              err.decode(errors="replace").strip()))
    return out if binary else out.decode(errors="replace")


def _z(text: str) -> list[str]:
    return [p for p in text.split("\0") if p]


SYNC_RECORD = ".dk/.sync.json"


def _ignored(project: Path, paths: list[str]) -> set[str]:
    """The declared paths git refuses to add without `-f` (#960): a dkify-owned render is the scaffold's, and
    `commit_renders` decides whether it is committed, never a task row."""
    if not paths:
        return set()
    out = str(git(project, "check-ignore", "-z", "--stdin", input=("\0".join(paths) + "\0").encode(), check=False))
    return set(_z(out))


def head(project: Path) -> str:
    return str(git(project, "rev-parse", "HEAD")).strip()


def untracked(project: Path) -> list[str]:
    return sorted(r for r in _z(str(git(project, "ls-files", "--others", "--exclude-standard", "-z")))
                  if not is_plugin_runtime(r))


def is_plugin_runtime(rel: str) -> bool:
    """A plugin's own output under `.dk/plugins/` (jev.jsonl …), never task work (#729). The user's
    committed config, `.dk/plugins/<name>/<name>.yaml`, is an ordinary file."""
    parts = rel.split("/")
    return rel.startswith(".dk/plugins/") and not (len(parts) == 4 and parts[3] == parts[2] + ".yaml")


def is_pipeline(rel: str) -> bool:
    return is_plugin_runtime(rel) or any(rel.startswith(p) or rel == p.rstrip("/") for p in PIPELINE_PATHS)


def is_sync_managed(rel: str) -> bool:
    return any(rel.startswith(p) or rel == p.rstrip("/") for p in SYNC_MANAGED)


MANIFEST_FILES = frozenset({"package.json", "pyproject.toml", "Cargo.toml"})
LOCKFILE_NAMES = frozenset({"pnpm-lock.yaml", "package-lock.json", "yarn.lock", "bun.lock", "bun.lockb", "uv.lock", "Cargo.lock", "poetry.lock"})


def _companion_lockfiles(commit_paths: list[str], touched: list[str] | set[str],
                         protected: list[str] = ()) -> list[str]:
    """Modified lockfiles that accompany a declared manifest edit (tasks grammar allows unlisted lockfiles)."""
    if not any(Path(r).name in MANIFEST_FILES for r in commit_paths):
        return []
    existing = set(commit_paths)
    return sorted(
        r for r in touched
        if Path(r).name in LOCKFILE_NAMES and r not in existing
        and not (is_protected(r, protected) and not is_pipeline(r))
    )


def is_protected(rel: str, protected: list[str]) -> bool:
    if is_pipeline(rel) or rel == ".git" or rel.startswith(".git/"):
        return True
    for pattern in map(str.strip, protected):
        base = pattern.rstrip("/")
        if pattern and (rel == base or rel.startswith(base + "/") or fnmatch(rel, pattern)):
            return True
    return False


def _hash(project: Path, rel: str) -> str | None:
    path = project / rel
    if not path.is_file() and not path.is_symlink():
        return None
    return str(git(project, "hash-object", "--", rel)).strip()


# ----------------------------------------------------------------------------- config, identity


def settings(cfg: dict) -> dict:
    rollback = cfg.get("rollback", {}) if isinstance(cfg.get("rollback"), dict) else {}
    return {
        "protected": [str(p) for p in rollback.get("protected_paths", []) or []],
        "max_files": int(rollback.get("max_files", 100)),
        "max_bytes": int(float(rollback.get("max_mb", 100)) * 1024 * 1024),
        "attribution": cfg.get("attribution", "none"),
    }


def detect_agent() -> str:
    if explicit := os.environ.get("DKIFY_AGENT"):
        return explicit
    # #974: OMP sets its own variables and Claude Code cannot set OMP's, so an OMP session that also carries
    # CLAUDECODE (a wrapper, an inherited shell) is recorded as omp — the outermost agent owns the attempt.
    if os.environ.get("OMP") or os.environ.get("OMP_SESSION_ID"):
        return "omp"
    if os.environ.get("CLAUDECODE") or os.environ.get("CLAUDE_CODE_ENTRYPOINT"):
        return "claude"
    if any(k.startswith("CODEX_") for k in os.environ):
        return "codex"
    return "unknown"


def lane_for(row) -> str:
    """The row's [model:] marker, else the allocation rule table by kind."""
    return row.model or KIND_LANE.get(row.kind, "mid")


# ----------------------------------------------------------------------------- attribution


@dataclass
class Attribution:
    author: str | None = None
    trailer: str = ""


def parse_attribution(text: str) -> Attribution:
    """`Author: Name <email>` on one line; the first fenced block after a line starting
    `Trailer` is appended verbatim to the end of the commit message. See templates/attribution.md."""
    found, authors = Attribution(), set()
    lines = text.splitlines()
    for i, line in enumerate(lines):
        bare = line.strip().lstrip("-* ").replace("**", "")
        if re.match(r"(?i)author(\s+identity)?\s*[:—-]", bare):  # 3.5 `Author: …` and 3.x `**Author identity** — `…``
            authors |= {a.strip() for a in re.findall(r"[^`<>:—-]+<[^<>@\s]+@[^<>\s]+>", bare.split(maxsplit=1)[-1])}
            found.author = min(authors, default=None)
        if re.match(r"(?i)trailer\b", bare) and not found.trailer:
            block, inside = [], False
            for follow in lines[i + 1:]:
                if follow.strip().startswith("```"):
                    if inside:
                        break
                    inside = True
                    continue
                if inside:
                    block.append(follow.strip())
            found.trailer = "\n".join(block).strip()
    if len(authors) > 1:  # a silent first pick once committed as the wrong author
        raise TaskError(f".dk/memory/attribution.md names {len(authors)} author identities ({'; '.join(sorted(authors))}); keep one")
    return found


def attribution(project: Path, cfg: dict) -> Attribution:
    from dkify import config

    if config.choice(cfg, "attribution", "none") != "dkify":  # a misspelt value is a ConfigError, never "none"
        return Attribution()
    own = project / ".dk" / "memory" / "attribution.md"
    source = own if own.is_file() else (paths.resolve("templates/attribution.md", project) or (None, None))[1]
    if source is None:
        return Attribution()
    return parse_attribution(Path(source).read_text(encoding="utf-8"))


def commit_message(task_id: str, description: str, run_id: str, attrib: Attribution) -> str:
    subject = f"{task_id}: {' '.join(description.split())}"
    if len(subject) > SUBJECT_MAX:
        subject = subject[: SUBJECT_MAX - 1].rstrip() + "…"
    run_line = f"Run-Id: {run_id}"
    if not attrib.trailer:
        return f"{subject}\n\n{run_line}\n"
    paragraphs = attrib.trailer.split("\n\n")
    last = paragraphs[-1].splitlines()
    if last and all(re.match(r"^[A-Za-z][A-Za-z0-9-]*: ", l) for l in last):
        paragraphs[-1] = "\n".join([run_line, *last])  # stays a git trailer; the block still ends the message
        return f"{subject}\n\n" + "\n\n".join(paragraphs) + "\n"
    return f"{subject}\n\n{attrib.trailer}\n\n{run_line}\n"


# ----------------------------------------------------------------------------- blockers


BLOCKER_HEAD = re.compile(r"^##\s+(?P<id>T\d+-B(?P<n>\d+))\s+—\s+(?P<title>.+?)(?:\s+\((?P<date>\d{4}-\d{2}-\d{2})\))?\s*$")


def blockers_file(spec_dir: Path) -> Path:
    return spec_dir / "memory" / "blockers.md"


ANY_BLOCKER = re.compile(r"^(?P<lead>##\s+)(?P<id>(?:T\d+-)?B\d+)(?P<rest>\s+—.*)$")


def next_blocker_id(text: str, task_id: str) -> str:  # the ONE allocator: after the task's highest id
    ns = [int(m["n"]) for line in text.splitlines() if (m := BLOCKER_HEAD.match(line)) and m["id"].startswith(task_id + "-")]
    return f"{task_id}-B{max(ns, default=0) + 1:03d}"


def renumber_blockers(path: Path, task_id: str, base_text: str) -> list[tuple[str, str]]:
    """Headings this task ADDED that are unscoped (`## B077 — …`) or reuse a defined id get `<task>-B<next>` (#461)."""
    lines, base = path.read_text(encoding="utf-8").split("\n"), base_text.split("\n")
    defined, changes = {m["id"] for line in base if (m := ANY_BLOCKER.match(line))}, []
    for i, line in enumerate(lines):
        if (m := ANY_BLOCKER.match(line)) and line in base:
            base.remove(line)
        elif m:
            if not re.fullmatch(r"T\d+-B\d+", m["id"]) or m["id"] in defined:
                changes.append((m["id"], new := next_blocker_id("\n".join(lines), task_id)))
                lines[i] = m["lead"] + new + m["rest"]
            defined.add(ANY_BLOCKER.match(lines[i])["id"])
    if changes:
        path.write_text("\n".join(lines), encoding="utf-8")
    return changes


def add_blocker(spec_dir: Path, task_id: str, title: str, *, workaround: str = "none yet", status: str = "Active",
                affects: list[str] | None = None, detail: str = "") -> tuple[str, bool]:
    """Append `## T004-B001 — title (date)`. Idempotent: the same task + title returns the
    existing id. Ids are task-scoped so parallel lanes never collide (#358)."""
    path = blockers_file(spec_dir)
    text = path.read_text(encoding="utf-8") if path.is_file() else "# Blockers\n"
    for line in text.splitlines():
        m = BLOCKER_HEAD.match(line)
        if m and m.group("id").startswith(task_id + "-") and m.group("title").strip() == title.strip():
            return m.group("id"), False
    bid = next_blocker_id(text, task_id)
    entry = (f"\n## {bid} — {title.strip()} ({time.strftime('%Y-%m-%d')})\n"
             f"**Workaround**: {workaround}\n**Status**: {status}\n**Affects**: {', '.join(affects or [task_id])}\n")
    if detail:
        entry += f"\n{detail.strip()}\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".blockers.md.tmp")
    tmp.write_text(text.rstrip("\n") + "\n" + entry, encoding="utf-8")
    os.replace(tmp, path)
    return bid, True


def archive_env_blockers(spec_dir: Path, task_id: str, run_id: str) -> list[str]:
    """On green, move this task's Active `environment failure (…)` blockers, the ones verify wrote (#796), verbatim
    to memory/archive/blockers-resolved.md, leaving the `>` pointer line /dk-implement asks for. Others stay."""
    path, archive = blockers_file(spec_dir), spec_dir / "memory" / "archive" / "blockers-resolved.md"
    lines = path.read_text(encoding="utf-8").split("\n") if path.is_file() else []
    keep, moved, ids, i = [], [], [], 0
    while i < len(lines):
        m = BLOCKER_HEAD.match(lines[i])
        end = next((j for j in range(i + 1, len(lines)) if lines[j].startswith(("## ", "> "))), len(lines))
        if (m and m["id"].startswith(task_id + "-") and m["title"].startswith("environment failure (")
                and "**Status**: Active" in lines[i:end]):
            block = "\n".join(lines[i:end]).rstrip("\n")
            moved.append(f"{block}\n**Resolved**: green verify, run {run_id} ({time.strftime('%Y-%m-%d')})\n")
            keep += [f"> {m['id']} resolved: see memory/archive/blockers-resolved.md", ""]
            ids.append(m["id"])
            i = end
            continue
        keep.append(lines[i])
        i += 1
    if ids:
        old = archive.read_text(encoding="utf-8") if archive.is_file() else "# Resolved blockers\n"
        archive.parent.mkdir(parents=True, exist_ok=True)
        for target, text in ((archive, old.rstrip("\n") + "\n\n" + "\n".join(moved)), (path, "\n".join(keep))):
            tmp = target.with_name(f".{target.name}.tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, target)
    return ids


def _restore(saved: dict[Path, bytes | None]) -> None:
    for path, data in saved.items():
        if data is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(data)


# ----------------------------------------------------------------------------- state


def current_dir(project: Path) -> Path:
    return runlog.runs_dir(project) / "current"


def marker(project: Path, task_id: str, kind: str) -> Path:
    """`<T>.verifying` ({pid}) while `task verify` runs; `<T>.reported`, the attempt it recorded last (#666)."""
    return current_dir(project) / f"{task_id}.{kind}"


def open_tasks(project: Path) -> dict[str, dict]:
    found = {}
    base = current_dir(project)
    if base.is_dir():
        for path in sorted(base.glob("T*.json")):
            try:
                found[path.stem] = json.loads(path.read_text())
            except ValueError:
                continue
    return found


def load_row(project: Path, feature: str | None, task_id: str):
    from dkify import features, tasks

    try:
        spec_dir = features.resolve(project, feature)
    except features.FeatureError as exc:
        raise TaskError(str(exc)) from None
    tasks_md = spec_dir / "tasks.md"
    if not tasks_md.is_file():
        raise TaskError(f"{tasks_md.relative_to(project)} does not exist; /dk-tasks writes it")
    parsed = tasks.parse(tasks_md)
    row = parsed.by_id().get(task_id)
    if row is None:
        raise TaskError(f"{task_id} is not a task in {tasks_md.relative_to(project)}")
    return spec_dir, tasks_md, parsed, row


@dataclass
class Changes:
    files: list[str]                              # task paths: non-pipeline, tracked diff + new untracked
    touched: list[str]                            # everything that changed, pipeline included
    tracked: list[str] = field(default_factory=list)
    new_untracked: list[str] = field(default_factory=list)
    foreign: list[str] = field(default_factory=list)  # changed, undeclared: not this task's to commit or roll back
    kept_new: list[str] = field(default_factory=list)  # new, undeclared: committed on green, never removed on red


def changes(project: Path, snap: dict, declared: list[str] | None = None, undeclared: str = "commit") -> Changes:
    """What this task changed. A sync-managed file (AGENTS.md, .gitignore, renders …) belongs to
    the task only when its row declares it; otherwise its change came from `dkify sync` (often
    a background `setup --sync-all`) or an earlier task, and is neither committed nor rolled
    back here (tilly-tally). With declared files, `undeclared="leave"` makes any other change `foreign` (#754);
    "new" commits a new unstaged file but never removes it on red: it may still be another session's."""
    pre = snap["pre_sha"]
    dirty: dict[str, str | None] = snap.get("dirty", {})
    diff = set(_z(str(git(project, "diff", "--name-only", "-z", "--no-renames", "--relative", pre))))
    tracked = set()
    declared = declared or []
    for rel in diff | set(dirty):
        if rel in dirty and _hash(project, rel) == dirty[rel] and not declared_touched(declared, [rel])[0]:
            continue  # already dirty before begin and left alone: someone else's, unless the row declares it
        tracked.add(rel)
    before = set(snap.get("untracked", []))
    now = untracked(project)
    new = {rel for rel in now if rel not in before}
    # Written before `task begin` (a swarm lane's agent often writes first) but declared by the row:
    # the task's to commit, like a declared dirty file above. Not in new_untracked: never rolled back.
    early = {rel for rel in now if rel in before and declared_touched(declared, [rel])[0]}
    touched = sorted(tracked | new | early)

    def owned(r: str) -> bool:  # pipeline and sync-managed files are the task's only when its row declares them
        if is_pipeline(r):  # a declared intent/legacy plan commits too; machine-local paths never do
            return not (r.startswith(LOCAL_ONLY) or r.endswith(LOCAL_SUFFIXES)) and bool(declared_touched(declared, [r])[0])
        return not is_sync_managed(r) or bool(declared_touched(declared, [r])[0])

    # Sync-managed files too: not this task's to commit, so not its to roll back either (#881 review)
    foreign = {r for r in touched if undeclared != "commit" and declared and not is_pipeline(r)
               and not (undeclared == "new" and r in new) and not declared_touched(declared, [r])[0]}  # #752
    kept = {r for r in new - foreign if undeclared == "new" and declared and not declared_touched(declared, [r])[0]}
    return Changes(files=[r for r in touched if owned(r) and r not in foreign], touched=touched, tracked=sorted(tracked - foreign),
                   new_untracked=sorted(new - foreign - kept), foreign=sorted(foreign), kept_new=sorted(kept))


def declared_touched(declared: list[str], touched: list[str]) -> tuple[list[str], list[str]]:
    hit, missed = [], []
    for decl in declared:
        bare = decl.removeprefix("./")
        ok = any(t.startswith(bare) for t in touched) if decl.endswith("/") else bare in touched
        (hit if ok else missed).append(decl)
    return hit, missed


# ----------------------------------------------------------------------------- rollback


@dataclass
class RollbackPlan:
    restore: list[str]      # tracked, exists at pre_sha → checkout
    rewrite: list[str]      # dirty before begin → write the saved blob back
    remove: list[str]       # created by the task (untracked, or added to the index)
    skipped: list[str]      # protected
    remove_bytes: int = 0


def plan_rollback(project: Path, snap: dict, ch: Changes, protected: list[str]) -> RollbackPlan:
    dirty = snap.get("dirty", {})
    at_pre = set()
    if ch.tracked:
        at_pre = set(_z(str(git(project, "ls-tree", "-r", "--name-only", "-z", snap["pre_sha"], "--", *ch.tracked))))
    plan = RollbackPlan([], [], [], [])
    for rel in ch.tracked:
        if is_protected(rel, protected):
            plan.skipped.append(rel)
        elif rel in dirty:
            plan.rewrite.append(rel)
        elif rel in at_pre:
            plan.restore.append(rel)
        else:
            plan.remove.append(rel)
    for rel in ch.new_untracked:
        (plan.skipped if is_protected(rel, protected) else plan.remove).append(rel)
    for rel in plan.remove:
        try:
            plan.remove_bytes += (project / rel).lstat().st_size
        except OSError:
            pass
    return plan


def guard(plan: RollbackPlan, limits: dict) -> str | None:
    if len(plan.remove) > limits["max_files"]:
        return f"rollback would remove {len(plan.remove)} files (limit {limits['max_files']})"
    if plan.remove_bytes > limits["max_bytes"]:
        return (f"rollback would remove {plan.remove_bytes / 1048576:.1f} MB "
                f"(limit {limits['max_bytes'] / 1048576:.0f} MB)")
    return None


def apply_rollback(project: Path, snap: dict, plan: RollbackPlan) -> None:
    for chunk in _chunks(plan.restore):
        git(project, "checkout", snap["pre_sha"], "--", *chunk)
    for rel in plan.rewrite:
        blob = snap["dirty"][rel]
        target = project / rel
        if blob is None:
            target.unlink(missing_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(git(project, "cat-file", "blob", blob, binary=True))
    staged = [r for r in plan.remove if r not in set(snap.get("untracked", []))]
    for chunk in _chunks(staged):
        git(project, "rm", "--cached", "-f", "-q", "--ignore-unmatch", "--", *chunk)
    for rel in plan.remove:
        target = project / rel
        if target.is_symlink() or target.is_file():
            target.unlink()
    if "sync_record" in snap:  # #964: the record must describe the tree the rollback put back, or the next sync refuses
        blob = snap["sync_record"]
        record = project / SYNC_RECORD
        if blob is None:
            record.unlink(missing_ok=True)
        else:
            record.parent.mkdir(parents=True, exist_ok=True)
            record.write_bytes(git(project, "cat-file", "blob", blob, binary=True))


def _stage(project: Path, rels: list[str], env: dict | None = None) -> None:
    """Stage the task's paths. A path gone from the tree is a deletion: `git rm --cached` stages it, since
    `git add -A` refuses one in neither tree nor index (a deletion already staged) and exits 1 on one under an
    ignored directory, `__pycache__/`, after staging it (#888)."""
    gone = {r for r in rels if not (project / r).exists() and not (project / r).is_symlink()}
    for chunk in _chunks([r for r in rels if r not in gone]):
        git(project, "add", "-A", "--", *chunk, env=env)
    for chunk in _chunks(sorted(gone)):
        git(project, "rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", *chunk, env=env)


def _chunks(items: list[str], size: int = 200):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def save_attempt(project: Path, snap: dict, run_id: str, task_id: str, files: list[str], why: str) -> str | None:
    """Commit the task's paths to refs/dkify/attempts/<run_id>/<task> through a temporary
    index. HEAD, the index and the working tree are not touched."""
    if not files:
        return None
    index = runlog.run_dir(project, run_id) / "attempt.index"
    env = {"GIT_INDEX_FILE": str(index)}
    try:
        git(project, "read-tree", snap["pre_sha"], env=env)
        _stage(project, files, env)
        tree = str(git(project, "write-tree", env=env)).strip()
        message = f"{task_id}: preserve {why} attempt {run_id} — never merged\n\nRun-Id: {run_id}\n"
        commit = str(git(project, "commit-tree", tree, "-p", snap["pre_sha"], "-m", message, env=env)).strip()
        ref = f"refs/dkify/attempts/{run_id}/{task_id}"
        git(project, "update-ref", ref, commit)
        return ref
    finally:
        index.unlink(missing_ok=True)


def diff_text(project: Path, snap: dict, ch: Changes) -> str:
    """The task's diff at this moment (tracked changes plus the names of new files)."""
    try:
        text = str(git(project, "diff", "--no-renames", snap["pre_sha"], "--", *ch.tracked)) if ch.tracked else ""
    except gates.GitError:
        text = ""
    if ch.new_untracked:
        text += "\n# new untracked files:\n" + "\n".join(f"#   {r}" for r in ch.new_untracked) + "\n"
    return text


# ----------------------------------------------------------------------------- begin


def begin(project: Path, task_id: str, feature: str | None) -> int:
    spec_dir, tasks_md, parsed, row = load_row(project, feature, task_id)
    feature_name = spec_dir.name
    if paths.git_root(project) is None:
        raise TaskError("not a git repository; the implement loop commits and rolls back with git")
    stray = lead_edits(project, row.files)  # #840: the work would land in the lead checkout, which nothing verifies
    if stray:
        emit.warn(f"{task_id}: the lead checkout already has changes to {', '.join(stray[:5])}"
                  f"{' …' if len(stray) > 5 else ''} since this wave was cut. Your tools may be resolving paths there: "
                  "work inside this worktree, and put those changes back with `git checkout --` in the lead before "
                  "verifying", task=task_id, files=stray)
    opened = open_tasks(project)
    if task_id in opened:
        pointer = opened[task_id]
        emit.result({"task": task_id, "feature": pointer["feature"], "run_id": pointer["run_id"], "already_open": True},
                    f"{task_id} is already open (run {pointer['run_id']}); do the work, then `dkify task verify {task_id}`")
        return 0
    if opened:
        others = ", ".join(opened)
        raise TaskError(f"{others} is open in this working tree; finish it with `dkify task verify` or "
                        "`dkify task abandon` first (parallel tasks need their own worktree: /dk-swarm)")
    if row.done:
        raise TaskError(f"{task_id} is already ticked in {tasks_md.relative_to(project)}")
    from dkify import state

    try:
        view = state.view(project, spec_dir)
    except state.StateError as exc:
        raise TaskError(str(exc)) from None
    now_state = view.tasks[task_id]
    why = "; ".join(now_state.reasons)
    if now_state.state == state.HELD:
        raise TaskError(f"{task_id} is held ({why}); held rows never run — clear the glyph or the blocker to release it")
    if now_state.state in (state.LANDED, state.AWAITING):
        raise TaskError(f"{task_id} is {now_state.state.replace('_', ' ')} ({why}); it does not run again")
    if now_state.state == state.WAITING:
        first = next((d for d in view.graph.deps[task_id] if view.tasks[d].state == state.RUNNABLE), None)
        raise TaskError(f"{task_id} waits: {why}; land those first"
                        + (f" (`dkify task begin {first}`)" if first else ""))
    pre = head(project)
    dirty: dict[str, str | None] = {}
    feature_rel = f".dk/specs/{feature_name}/"
    for rel in _z(str(git(project, "diff", "--name-only", "-z", "--no-renames", "--relative", "HEAD"))):
        if is_pipeline(rel) and not rel.startswith(feature_rel):
            continue  # the feature's own docs are snapshotted too: verify commits what the task changes there
        path = project / rel
        dirty[rel] = str(git(project, "hash-object", "-w", "--", rel)).strip() if path.is_file() else None
    run_id = runlog.new_run_id()
    now = time.time()
    snap = {"schema": "dk.task-snapshot.v1", "run_id": run_id, "feature": feature_name, "task": task_id,
            "pre_sha": pre, "untracked": untracked(project), "dirty": dirty, "begun": now, "attempt_started": now,
            "sync_record": (str(git(project, "hash-object", "-w", "--", SYNC_RECORD)).strip()
                            if (project / SYNC_RECORD).is_file() else None),
            "lane": lane_for(row), "agent": detect_agent()}
    runlog.write_json(runlog.run_dir(project, run_id) / "snapshot.json", snap)
    runlog.write_json(current_dir(project) / f"{task_id}.json",
                {"task": task_id, "feature": feature_name, "run_id": run_id, "pre_sha": pre, "begun": now})
    marker(project, task_id, "reported").unlink(missing_ok=True)  # a fresh begin has reported nothing yet
    emit.event("task.begin", f"{task_id} open: {row.description}", task=task_id, feature=feature_name, run_id=run_id,
               pre_sha=pre, lane=snap["lane"], declared=row.files, untracked=len(snap["untracked"]), dirty=len(dirty))
    if dirty:
        emit.warn(f"{len(dirty)} tracked file(s) were already modified; a copy is kept and rollback restores it")
    emit.result({"task": task_id, "feature": feature_name, "run_id": run_id, "pre_sha": pre, "lane": snap["lane"],
                 "declared": row.files},
                f"next: do {task_id} (touch {', '.join(row.files) or 'what it describes'}), do not commit or tick, "
                f"then `dkify task verify {task_id}`")
    return 0


# ----------------------------------------------------------------------------- verify / abandon


def _open(project: Path, task_id: str) -> tuple[dict, dict]:
    pointer_path = current_dir(project) / f"{task_id}.json"
    if not pointer_path.is_file():
        raise TaskError(f"{task_id} is not open; run `dkify task begin {task_id}` before doing the work")
    pointer = json.loads(pointer_path.read_text())
    snap_path = runlog.runs_dir(project) / pointer["run_id"] / "snapshot.json"
    if not snap_path.is_file():
        raise TaskError(f"snapshot for {task_id} is missing ({snap_path.relative_to(project)}); "
                        f"`dkify task abandon {task_id} --forget` closes it without touching the tree")
    return pointer, json.loads(snap_path.read_text())


def _rotate(project: Path, task_id: str, snap: dict) -> str:
    """After a non-green verify the task stays open under a fresh run id, so the next attempt
    gets its own logs and its own attempt ref."""
    run_id = runlog.new_run_id()
    fresh = {**snap, "run_id": run_id, "attempt_started": time.time()}
    runlog.write_json(runlog.run_dir(project, run_id) / "snapshot.json", fresh)
    # Written from the snapshot, never read back: the pointer can be gone by now (a lane cleaned up, an
    # abandon in another shell), and reading it crashed verify after the attempt was recorded (28d6fbed).
    runlog.write_json(current_dir(project) / f"{task_id}.json", {"task": task_id, "feature": snap["feature"],
                      "run_id": run_id, "pre_sha": snap["pre_sha"], "begun": snap.get("begun", time.time())})
    return run_id


def _close(project: Path, task_id: str) -> None:
    (current_dir(project) / f"{task_id}.json").unlink(missing_ok=True)


def _record(project: Path, snap: dict, row, outcome: str, **extra: object) -> dict:
    prior = max((a.get("attempt") or 0 for a in runlog.attempts(project, snap["feature"]) if a.get("task") == snap["task"]), default=0)
    fields = {
        "feature": snap["feature"], "task": snap["task"], "attempt": prior + 1, "run_id": snap["run_id"],
        "agent": detect_agent() if detect_agent() != "unknown" else snap.get("agent", "unknown"),
        "lane": lane_for(row) if row is not None else snap.get("lane"),
        "outcome": outcome, "gates": [], "files": [], "commit": None, "attempt_ref": None, "blockers": [],
        "duration_ms": int((time.time() - snap.get("attempt_started", snap.get("begun", time.time()))) * 1000),
    }
    if os.environ.get("DKIFY_WAVE"):
        wave = os.environ["DKIFY_WAVE"]
        fields["wave"] = int(wave) if wave.isdigit() else wave
    if os.environ.get("DKIFY_SWARM_RUN"):
        fields["swarm_run"] = os.environ["DKIFY_SWARM_RUN"]
    elif project.parent.name == "worktrees" and project.name == snap["task"]:
        # Native callers can run the full gates without exporting the shell brief.
        # Only the lead's prepared manifest can bind their attempt to this wave.
        lead = paths.connection_root(project)
        run = project.parent.parent.name
        directory = runlog.runs_dir(lead) / run
        if lead != project and (directory / "worktrees" / snap["task"]).resolve() == project.resolve():
            try:
                manifest = json.loads((directory / "swarm.json").read_text())
            except (OSError, ValueError):
                manifest = {}
            if (manifest.get("status") == "prepared" and manifest.get("run") == run
                    and snap["task"] in manifest.get("tasks", []) and manifest.get("feature") == snap["feature"]
                    and manifest.get("base") == snap.get("pre_sha")):
                fields.update(swarm_run=run, wave=manifest["wave"])
    if detect_agent() == "claude" and os.environ.get("CLAUDE_CODE_SESSION_ID"):
        fields["agent_session_id"] = os.environ["CLAUDE_CODE_SESSION_ID"]
    fields.update(extra)
    line = runlog.record_attempt(project, **fields)
    runlog.write_json(marker(project, snap["task"], "reported"), {**line, "at": time.time()})
    from dkify import usage

    usage.after_attempt(project, line)  # task.usage, best effort: never a verdict, never a result line (#615)
    return line


@dataclass
class Verify:
    """One `task verify` attempt: what it saw, how long each phase took, what Jev said."""
    project: Path
    snap: dict
    row: object
    cfg: dict
    origin: dict
    ch: Changes | None = None
    spans: runlog.Spans = field(default_factory=runlog.Spans)
    jev: dict | None = None
    plugin_gates: dict | None = None
    not_judged: dict = field(default_factory=dict)  # plugin gate -> why it did not judge the task
    started: float = field(default_factory=time.time)

    def capture(self, green: bool, diff: str | None) -> dict:
        """The capture bundle per `[capture] mode`; returns the attempt's `diff` field if any."""
        from dkify import config

        mode, max_bytes = runlog.capture_settings(self.cfg)
        if mode == "off" or (green and mode != "all"):
            return {}
        config_diff = {k: {"value": config.get(self.cfg, k), "layer": layer}
                       for k, layer in sorted(self.origin.items()) if layer != "packaged"}
        written = runlog.capture(self.project, self.snap["run_id"], spans=self.spans, diff=diff, max_bytes=max_bytes,
                                 invocation={"feature": self.snap["feature"], "task": self.snap["task"],
                                             "lane": self.snap.get("lane"), "config_diff": config_diff})
        return {"diff": written[runlog.DIFF]} if runlog.DIFF in written else {}

    def record(self, outcome: str, diff: str | None = None, **extra: object) -> dict:
        extra.update(self.capture(outcome == "done", diff), verify_ms=int((time.time() - self.started) * 1000))
        if self.jev is not None:
            extra.setdefault("jev", self.jev)
        if self.plugin_gates:
            extra.setdefault("plugin_gates", self.plugin_gates)
        return _record(self.project, self.snap, self.row, outcome, **extra)


def _env_failed(v: Verify, spec_dir: Path, results: list, category: str, reason: str, signature: str) -> int:
    project, snap = v.project, v.snap
    title = f"environment failure ({category}) — {reason}"
    bid, _ = add_blocker(spec_dir, snap["task"], title,
                         detail=f"Not escalated: no model can fix this. Signature: `{signature}`")
    emit.event("blocker.add", f"  blocker {bid}: {title}", task=snap["task"], blocker=bid,
               file=str(blockers_file(spec_dir).relative_to(project)))
    v.record("env_failed", diff=diff_text(project, snap, v.ch) if v.ch else None, gates=[r.record() for r in results],
             files=v.ch.files if v.ch else [], blockers=[bid], env_category=category, signature=signature)
    _rotate(project, snap["task"], snap)
    emit.result({"task": snap["task"], "outcome": "env_failed", "run_id": snap["run_id"], "blocker": bid,
                 "category": category, "reason": reason},
                f"env_failed: {reason}. Nothing was rolled back — your changes are still in the tree.\n"
                f"next: fix the environment ({signature}), then `dkify task verify {snap['task']}` again; "
                f"blocker {bid} is in {blockers_file(spec_dir).relative_to(project)}")
    return 1


def _plugin_gates(v: Verify, results: list) -> str | None:
    """`[gates] plugins`: installed plugins that judge the task (dk.plugin-gate.v1, #546). Each runs as
    `plugin exec <name> gate` with the request as JSON on stdin and prints a JSON result as its last
    stdout line ({verdict, reasons, …}). Exit 0 passes; anything else blocks, a listed plugin that is
    not installed included (fail closed), and so does one still running after `[gates] plugin_timeout_s`
    (verdict `timeout`; its whole group is ended). Results land in the attempt as `plugin_gates`.
    The request carries no new key (jev forbids extras); the task's delta against its snapshot, `v.ch.files`,
    is a JSON list in the run dir whose path is the plugin's env `DK_CHANGED_FILES` (#714, #728)."""
    section = v.cfg.get("gates") or {}
    names = [n for n in section.get("plugins", []) if isinstance(n, str)]
    if not names:
        return None
    from dkify import install

    request = json.dumps({"schema": "dk.plugin-gate.v1", "project": str(v.project), "feature": v.snap["feature"],
                          "task": v.snap["task"], "description": v.row.description.strip(" —-,"),
                          "files": list(v.row.files), "base": v.snap["pre_sha"], "run_id": v.snap["run_id"]})
    v.plugin_gates, blocks, timeout = {}, [], section.get("plugin_timeout_s") or 300
    delta = runlog.run_dir(v.project, v.snap["run_id"]) / "changed-files.json"
    runlog.write_json(delta, list(v.ch.files) if v.ch else [])
    for name in names:
        late = None
        try:
            with v.spans(f"plugin:{name}"):
                got = install.plugin_exec(v.project, name, ["gate"], stdin=request, timeout=timeout,
                                          env={"DK_CHANGED_FILES": str(delta)})  # #747: for this child only
        except proc.Signalled as exc:
            exc.why = f"plugin gate {name}: interrupted by {exc.name}"
            raise
        except TimeoutError:
            got, late = (-1, json.dumps({"verdict": "timeout"})), f"plugin gate {name}: timed out after {timeout}s"
        code, out = got if isinstance(got, tuple) else (got, "")  # an early refusal (not installed) is a bare code
        try:
            result = json.loads((out.strip().splitlines() or ["{}"])[-1])
        except ValueError:
            result = {}
        result = result if isinstance(result, dict) else {}
        v.plugin_gates[name] = {"exit": code, **result}
        if name == "jev":
            v.jev = v.plugin_gates[name]  # dk.task-attempt.v1 keeps its `jev` field (fields are only added)
        if code:
            why = late or f"plugin gate {name}: " + ("; ".join(map(str, result.get("reasons") or [])) or
                                                      str(result.get("verdict") or f"exit {code}, no result"))
            results.append({"name": f"plugin:{name}", "exit": code, "passed": False, "ms": v.spans.rows[-1]["ms"],
                            "log": None, "reason": why, "outcome": "timeout" if late else "fail",
                            "command": f"dkify plugin exec {name} gate"})
            blocks.append(why)
    v.not_judged = {n: verdict + (f" ({why})" if why else "")
                    for n, (verdict, why) in runlog.unjudged(v.plugin_gates).items()}
    for name, why in v.not_judged.items():  # an exit-0 skip used to show only in tasks.jsonl
        emit.warn(f"plugin gate {name} did not judge {v.snap['task']}: {why}", task=v.snap["task"], gate=name)
    return "; ".join(blocks) or None


def _interrupted(v: Verify, why: str, status: int) -> int:
    """A signal while a gate, a plugin gate or the commit ran: not green, not red. Their processes are gone;
    nothing is committed, rolled back or recorded, and the task stays open with the tree as the agent left it."""
    task_id = v.snap["task"]
    emit.result({"task": task_id, "outcome": "interrupted", "run_id": v.snap["run_id"], "reason": why},
                f"interrupted: {why}. Nothing was committed or rolled back; your changes are still in the tree.\n"
                f"next: `dkify task verify {task_id}` again")
    return status


def kept_new_warning(ch: Changes) -> None:
    if ch.kept_new:
        emit.warn(f"{len(ch.kept_new)} new file(s) the row does not declare are kept, not removed (another session may "
                  f"own them; the attempt ref has a copy): {', '.join(ch.kept_new[:5])}", kept=ch.kept_new)


def _red(v: Verify, why: str, results: list, extra: dict | None = None) -> int:
    """Save the attempt, roll back what the task changed, record gate_failed."""
    project, snap, ch = v.project, v.snap, v.ch
    limits = settings(v.cfg)
    run_id = snap["run_id"]
    task_id = snap["task"]
    plan = plan_rollback(project, snap, ch, limits["protected"])
    diff = diff_text(project, snap, ch)
    refused = guard(plan, limits)
    attempt_ref = None
    if refused:
        emit.event("task.rollback.refused", f"  rollback REFUSED: {refused}; nothing was removed",
                   task=task_id, run_id=run_id, remove=len(plan.remove), bytes=plan.remove_bytes)
    else:
        with v.spans("rollback"):
            saveable = [r for r in ch.files if not is_protected(r, limits["protected"])]
            attempt_ref = save_attempt(project, snap, run_id, task_id, saveable, "gate_failed")
            if attempt_ref:  # #872: new files with their content, so applying the patch brings all of it back
                diff = str(git(project, "diff", "--no-renames", snap["pre_sha"], attempt_ref))
            apply_rollback(project, snap, plan)
        kept_new_warning(ch)
        emit.event("task.rollback", f"  rolled back {len(plan.restore) + len(plan.rewrite)} restored, "
                   f"{len(plan.remove)} removed" + (f", {len(plan.skipped)} protected kept" if plan.skipped else "")
                   + (f"; attempt saved at {attempt_ref}" if attempt_ref else ""),
                   task=task_id, run_id=run_id, restored=plan.restore + plan.rewrite, removed=plan.remove,
                   protected=plan.skipped, attempt_ref=attempt_ref)
    line = v.record("gate_failed", diff=diff, gates=[r.record() if hasattr(r, "record") else r for r in results],
                    files=ch.files, attempt_ref=attempt_ref, rollback="refused" if refused else "done", **(extra or {}))
    _rotate(project, task_id, snap)
    log = next((r.log for r in results if hasattr(r, "log") and r.log and not r.passed), None)
    if refused:
        nxt = (f"red: {why}. The rollback was refused ({refused}) so your changes are still in the tree.\n"
               f"next: remove what should not be there (or add it to [rollback] protected_paths), then "
               f"`dkify task verify {task_id}` again, or `dkify task abandon {task_id}`")
    else:
        nxt = (f"red: {why}" + (f" — see {log}" if log else "") + ".\n"
               f"The tree is back where {task_id} started; the attempt is kept at {attempt_ref or '(nothing to keep)'}"
               f" (`git diff {snap['pre_sha'][:12]} {attempt_ref}` shows it).\n"
               + (f"next: `git diff {snap['pre_sha'][:12]} {attempt_ref} | git apply` brings this task's change back "
                  f"(a blanket `git checkout <ref> -- .` would revert unrelated work, #918); fix it and run "
                  if attempt_ref else "next: fix and run ")
               + f"`dkify task verify {task_id}` again, or `dkify task abandon {task_id}`")
    emit.result({"task": task_id, "outcome": "gate_failed", "run_id": run_id, "reason": why, "log": log,
                 "attempt_ref": attempt_ref, "rollback": "refused" if refused else "done", "diff": line.get("diff"),
                 "jev": v.jev, "not_judged": v.not_judged}, nxt)
    return 1


def lead_edits(project: Path, declared: list[str]) -> list[str]:
    """#840: a lane worker whose tools resolve a relative path against the lead checkout edits a tree nothing verifies.
    At `task begin` inside a prepared swarm lane, name the declared files the lead worktree already has modified since
    the wave was cut, so the worker can stop before its work lands in the wrong place."""
    run = os.environ.get("DKIFY_SWARM_RUN") or ""
    lead = paths.connection_root(project)
    if not run or lead == project or not declared:
        return []
    try:
        base = json.loads((runlog.runs_dir(lead) / run / "swarm.json").read_text()).get("base") or ""
    except (OSError, ValueError):
        return []
    if not base:
        return []
    try:
        moved = sorted(_z(str(git(lead, "diff", "--name-only", "-z", "--no-renames", "--relative", base, check=False))))
    except gates.GitError:
        return []
    return declared_touched(declared, moved)[0]


def in_lane(project: Path, task_id: str) -> bool:
    """`project` is <task_id>'s worktree in a swarm run that its swarm.json still lists as prepared ($DKIFY_SWARM_RUN)."""
    run, lead = os.environ.get("DKIFY_SWARM_RUN") or "", paths.connection_root(project)
    try:
        m = json.loads((runlog.runs_dir(lead) / run / "swarm.json").read_text()) if run and lead != project else {}
    except (OSError, ValueError):
        return False
    return (m.get("status") == "prepared" and task_id in m.get("tasks", [])
            and project.resolve() == (runlog.runs_dir(lead) / run / "worktrees" / task_id).resolve())


def verify(project: Path, task_id: str, feature: str | None) -> int:
    from dkify import config, tasks

    pointer, snap = _open(project, task_id)
    if feature and features_name(project, feature) != snap["feature"]:
        raise TaskError(f"{task_id} was opened in {snap['feature']}, not {feature}")
    spec_dir, tasks_md, parsed, row = load_row(project, snap["feature"], task_id)
    cfg, origin = config.load(project)
    for key, default in (("attribution", "none"), ("capture.mode", "failures")):
        config.choice(cfg, key, default)  # a misspelt one stops verify here: before a gate, a record or the tick
    v = Verify(project, snap, row, cfg, origin)
    v.spans.add("work", snap.get("attempt_started", snap.get("begun", time.time())))
    run_id = snap["run_id"]
    current = head(project)
    if current != snap["pre_sha"]:
        raise TaskError(f"HEAD moved from {snap['pre_sha'][:12]} to {current[:12]} since `task begin`; the agent must "
                        f"not commit. `dkify task rebegin {task_id}` keeps those commits and verifies only the "
                        "uncommitted work from the new HEAD")
    scope = "commit" if in_lane(project, task_id) else config.choice(cfg, "verify.undeclared", "new")  # lane: its own tree
    try:
        with v.spans("changes"):
            ch = v.ch = changes(project, snap, v.row.files, str(scope))
    except gates.GitError as exc:
        raise TaskError(f"git could not list what {task_id} changed ({exc}); refusing green") from None
    emit.event("task.verify", f"{task_id} verify (run {run_id}): {len(ch.files)} changed file(s)",
               task=task_id, run_id=run_id, files=ch.files)
    if ch.foreign:
        emit.warn(f"{len(ch.foreign)} changed file(s) outside {task_id}'s declared paths are left as they are, neither "
                  f"committed nor rolled back: {', '.join(ch.foreign[:5])}{' …' if len(ch.foreign) > 5 else ''}. If they "
                  "are this task's, add them to its row in tasks.md and verify again", task=task_id, foreign=ch.foreign)

    # G3: an empty done, or a change row that touched none of its declared outputs, is not done. A docs or
    # verify row may legitimately change only pipeline files (its own evidence), which `files` excludes; it
    # still has to touch something — three rows were ticked with `files: []` and nothing written (#1006).
    exempt = row.intent == "verify" or row.kind in ("docs", "ops")
    if not ch.files and not (exempt and ch.touched):
        emit.event("task.rejected", f"  rejected: {task_id} changed nothing outside the pipeline", task=task_id)
        v.record("gate_failed", gates=[{"name": "changes", "exit": 1, "passed": False, "ms": 0,
                 "log": None, "reason": "no change outside .dk/"}], rejected="empty_done")
        _rotate(project, task_id, snap)
        emit.result({"task": task_id, "outcome": "gate_failed", "reason": "empty_done"},
                    f"rejected: {task_id} changed nothing" + (" it declares" if ch.foreign else "") +
                    f". next: do the work, then `dkify task verify {task_id}`; "
                    f"if it truly needs no change, mark the row [intent:verify]")
        return 1
    untouched: list[str] = []
    if row.intent == "change" and row.files and ch.files:
        hit, untouched = declared_touched(row.files, ch.touched)
        if not hit:
            why = f"none of the declared outputs were touched ({', '.join(row.files)})"
            emit.event("task.rejected", f"  rejected: {why}", task=task_id, declared=row.files)
            return _red(v, why, [{"name": "declared-outputs", "exit": 1, "passed": False, "ms": 0, "log": None,
                                  "reason": why}], {"rejected": "declared_untouched"})
        if untouched:
            emit.warn(f"declared output(s) not touched: {', '.join(untouched)}", task=task_id, untouched=untouched)

    try:
        full = gate_list = gates.configured(project, cfg)[1]
        if in_lane(project, task_id):
            gate_list = gates.lane_gates(cfg, full)  # a lane: `swarm merge` runs the full set on the merged head
    except gates.GateConfigError as exc:
        raise TaskError(str(exc)) from None
    with v.spans("gates"):
        results = gates.run_all(project, gate_list, run_id=run_id, changed=ch.files, context=context(project, snap), cfg=cfg)
    outcome = gates.verdict(results)
    extra = {"untouched_declared": untouched} if untouched else {}
    if gate_list is not full:
        extra["lane_gates"] = [g.name for g in gate_list]

    if outcome == "interrupted":
        return _interrupted(v, results[-1].reason, 128 - results[-1].exit)
    if outcome == "unavailable":
        bad = next(r for r in results if r.outcome == "unavailable")
        hint = ("; this worktree may be missing its dependencies: set [execution] worktree_setup"
                if (bad.env_category or "tool_missing") == "tool_missing" and paths.connection_root(project) != project
                and cfg.get("execution", {}).get("worktree_setup") in (None, "", []) else "")  # #605
        return _env_failed(v, spec_dir, results, bad.env_category or "tool_missing",
                           f"gate {bad.name}: {bad.reason}{hint}", bad.signature or bad.reason)
    try:
        plugin_block = _plugin_gates(v, results)  # on red too: Jev-vs-gates agreement needs both kinds of attempt
    except proc.Signalled as exc:
        return _interrupted(v, getattr(exc, "why", f"a plugin gate: interrupted by {exc.name}"), exc.status)
    if outcome in ("fail", "timeout"):
        bad = next(r for r in results if not getattr(r, "passed", True))
        return _red(v, bad.reason or f"{bad.name} failed", results, {**extra, "failure": outcome})
    if plugin_block:
        return _red(v, plugin_block, results, {**extra, "failure": "plugin"})

    # GREEN: commit only the task's paths plus the tick.
    original = tasks_md.read_bytes()
    ticked = tasks.tick(tasks_md, task_id)
    tasks_rel = str(tasks_md.relative_to(project))
    protected = settings(cfg)["protected"]
    # Pipeline paths are protected from rollback, not from this commit: ch.files holds one only when
    # the row declares it (an intent/work order), and then it lands with the task's code.
    kept = [r for r in ch.files if is_protected(r, protected) and not is_pipeline(r)]
    early = [r for r in ch.files if r in snap.get("untracked", []) and r not in ch.new_untracked
             or r in snap.get("dirty", {}) and _hash(project, r) == snap["dirty"][r]]
    if early:  # dkify feedback dec33171: work done before `task begin` is still the declared task's
        emit.warn(f"{len(early)} declared file(s) already changed before `task begin` are committed as this "
                  f"task's: {', '.join(early[:5])}")
    if kept:
        emit.warn(f"{len(kept)} changed file(s) under protected paths are left uncommitted: {', '.join(kept[:5])}")
    # The feature's own docs the task changed (a contract amended to match the code, the
    # changelog, blockers) land in the same commit as the code that follows them.
    feature_rel = f".dk/specs/{snap['feature']}/"
    spec_changes = {r for r in ch.touched if r.startswith(feature_rel)}
    blocker_bytes = {f: f.read_bytes() if f.is_file() else None  # put back with the tick if the commit fails
                     for f in (blockers_file(spec_dir), spec_dir / "memory" / "archive" / "blockers-resolved.md")}
    if resolved := archive_env_blockers(spec_dir, task_id, run_id):
        spec_changes |= {feature_rel + "memory/blockers.md", feature_rel + "memory/archive/blockers-resolved.md"}
        emit.event("blocker.resolve", f"  blocker {', '.join(resolved)} archived: the environment is fixed",
                   task=task_id, blockers=resolved)
    for rel in [r for r in spec_changes if r.endswith("/memory/blockers.md") and (project / r).is_file()]:
        for old, new in renumber_blockers(project / rel, task_id, str(git(project, "show", f"{snap['pre_sha']}:{rel}", check=False))):
            emit.warn(f"{rel}: blocker {old} renumbered to {new} (ids are task-scoped; never allocate them by hand)")
    commit_paths = sorted({r for r in ch.files if r not in kept} | spec_changes | ({tasks_rel} if ticked else set()))
    if extra_locks := _companion_lockfiles(commit_paths, ch.touched, protected):
        commit_paths = sorted(set(commit_paths) | set(extra_locks))
    late_files = [r for r in changes(project, snap, row.files, scope).files
                  if r not in commit_paths and not (is_protected(r, protected) and not is_pipeline(r))]
    if late_files:  # a gate wrote a declared file after the change set was taken (a lockfile, #962)
        emit.warn(f"{len(late_files)} declared file(s) changed while the gates ran and land with the task: "
                  f"{', '.join(late_files[:5])}{' …' if len(late_files) > 5 else ''}")
        commit_paths = sorted(set(commit_paths) | set(late_files))
    if ignored := _ignored(project, commit_paths):  # #960: a gitignored render is the scaffold's, not the task's
        emit.warn(f"{len(ignored)} declared path(s) are gitignored and stay out of the commit: "
                  f"{', '.join(sorted(ignored)[:5])}{' …' if len(ignored) > 5 else ''}")
        commit_paths = [r for r in commit_paths if r not in ignored]
    attrib = attribution(project, cfg)
    message = commit_message(task_id, row.description, run_id, attrib)
    try:
        with v.spans("commit"):
            _stage(project, commit_paths)
            argv = ["commit", "-q", "-F", "-"]
            if attrib.author:
                argv.append(f"--author={attrib.author}")
            git(project, *argv, "--", *commit_paths, input=message.encode())
            sha = head(project)
    except proc.Signalled as exc:  # git and its hooks are gone; untick unless the commit landed first
        if (sha := head(project)) == snap["pre_sha"]:
            tasks_md.write_bytes(original)
            _restore(blocker_bytes)
            return _interrupted(v, f"the commit: interrupted by {exc.name}", exc.status)
        stopped = exc  # it landed (a post-commit hook was running): the task is done, and the exit says what stopped
    except gates.GitError as exc:
        tasks_md.write_bytes(original)
        _restore(blocker_bytes)
        v.record("gate_failed", diff=diff_text(project, snap, ch), gates=[r.record() for r in results]
                 + [{"name": "git-commit", "exit": 1, "passed": False, "ms": 0, "log": None, "reason": str(exc)}],
                 files=ch.files, **extra)
        _rotate(project, task_id, snap)
        emit.result({"task": task_id, "outcome": "gate_failed", "reason": f"commit failed: {exc}"},
                    f"gates passed but the commit failed: {exc}\nnext: fix the commit hook or repo state, then "
                    f"`dkify task verify {task_id}` again (nothing was rolled back)")
        return 1
    else:
        stopped = None
    late = {"interrupted": stopped.name} if stopped else {}
    if ch.kept_new:  # `verify.undeclared = new` committed them: name them, a parallel session may own them (#1005)
        emit.warn(f"{len(ch.kept_new)} undeclared new file(s) are committed with {task_id}: "
                  f"{', '.join(ch.kept_new[:5])}{' …' if len(ch.kept_new) > 5 else ''}. Another session may own them; "
                  "declare them in the row, or set [verify] undeclared = \"leave\" to keep them out of the commit",
                  task=task_id, kept=ch.kept_new)
    v.record("done", gates=[r.record() for r in results], files=ch.files, commit=sha, **extra, **late)
    _close(project, task_id)
    emit.event("task.done", f"{task_id} green: committed {sha[:12]} ({len(ch.files)} file(s)"
               + (", ticked" if ticked else "") + ")", task=task_id, commit=sha, files=ch.files, run_id=run_id)
    unjudged = "".join(f"; plugin gate {n} did not judge it: {why}" for n, why in v.not_judged.items())
    emit.result({"task": task_id, "outcome": "done", "commit": sha, "run_id": run_id, "files": ch.files,
                 "untouched_declared": untouched, "kept_new": ch.kept_new, "jev": v.jev, "not_judged": v.not_judged,
                 **late},
                f"done: {task_id} committed as {sha[:12]}{unjudged}"
                + (f"; {stopped.name} arrived after the commit landed (its post-commit hook was ended)" if stopped else "")
                + ". next: `dkify task begin <next task>`")
    return stopped.status if stopped else 0


def features_name(project: Path, feature: str) -> str:
    from dkify import features

    try:
        return features.resolve(project, feature).name
    except features.FeatureError as exc:
        raise TaskError(str(exc)) from None


def tick(project: Path, task_id: str, feature: str | None) -> int:
    """`dkify task tick <T>` (#941): reconcile a row the record proves landed but nobody ticked. The proof is the
    task's latest attempt's commit, contained in `origin`'s default branch; anything less is a claim, and a claim is
    what `stage close --no-evidence` is for. Touches `tasks.md` alone and commits it."""
    from dkify import config, state, tags, tasks

    spec_dir, tasks_md, _parsed, row = load_row(project, feature, task_id)
    if row.done:
        emit.result({"task": task_id, "ticked": False, "already": True}, f"{task_id} is already ticked")
        return 0
    attempt = runlog.latest_by_task(project, spec_dir.name).get(task_id) or {}
    sha = str(attempt.get("commit") or "")
    if attempt.get("outcome") not in ("done", "merged") or not sha:
        raise TaskError(f"{task_id}: no attempt records a done or merged commit, so nothing proves it landed "
                        f"(`dkify tasks` says its state; a row that is not landed is not ticked by hand)")
    base = tags.default_branch(project) or ""
    if not base or not state.commits_in(project, f"origin/{base}", [sha]):
        raise TaskError(f"{task_id}: {sha[:12]} is not in origin/{base or 'the default branch'}; a tick without proof "
                        f"is a claim")
    if not tasks.tick(tasks_md, task_id):
        raise TaskError(f"{task_id}: {tasks_md.name} did not change; check the row's id")
    cfg, _ = config.load(project)
    rel = str(tasks_md.relative_to(project))
    message = commit_message(task_id, f"reconciled: {sha[:12]} is in origin/{base}", runlog.new_run_id(),
                             attribution(project, cfg))
    git(project, "add", "--", rel)
    git(project, "commit", "-q", "-F", "-", "--", rel, input=message.encode())
    emit.event("task.tick", f"{task_id} ticked: {sha[:12]} is in origin/{base}", task=task_id, commit=sha)
    emit.result({"task": task_id, "ticked": True, "commit": sha, "base": base},
                f"{task_id} ticked: {sha[:12]} is in origin/{base} (tasks.md committed)")
    return 0


def rebegin(project: Path, task_id: str, feature: str | None) -> int:
    """Adopt the current HEAD as an open task's base without touching a file (#874). The commits made since
    `task begin` stay; verify then judges only what is still uncommitted. HEAD must descend from the old base."""
    pointer, snap = _open(project, task_id)
    if feature and features_name(project, feature) != snap["feature"]:
        raise TaskError(f"{task_id} was opened in {snap['feature']}, not {feature}")
    old, current = snap["pre_sha"], head(project)
    if current == old:
        emit.result({"task": task_id, "pre_sha": old, "adopted": []}, f"{task_id}: HEAD has not moved; nothing to do")
        return 0
    if str(git(project, "merge-base", old, current, check=False)).strip() != old:
        raise TaskError(f"HEAD {current[:12]} does not descend from {task_id}'s base {old[:12]} (history was rewritten); "
                        f"`dkify task abandon {task_id} --forget`, then `dkify task begin {task_id}`")
    adopted = [line for line in str(git(project, "log", "--format=%h %s", f"{old}..{current}")).splitlines() if line]
    still = set(_z(str(git(project, "diff", "--name-only", "-z", "--no-renames", "--relative", current))))
    dirty = {rel: blob for rel, blob in snap.get("dirty", {}).items() if rel in still}  # committed since: no longer dirt
    fresh = {**snap, "pre_sha": current, "dirty": dirty, "rebegun_from": [*snap.get("rebegun_from", []), old]}
    runlog.write_json(runlog.run_dir(project, snap["run_id"]) / "snapshot.json", fresh)
    runlog.write_json(current_dir(project) / f"{task_id}.json", {**pointer, "pre_sha": current})
    emit.event("task.rebegin", f"{task_id} rebased from {old[:12]} to {current[:12]}, adopting:" + "".join(
               f"\n  {line}" for line in adopted), task=task_id, old=old, new=current, adopted=adopted)
    emit.result({"task": task_id, "pre_sha": current, "adopted": adopted},
                f"next: `dkify task verify {task_id}` (it judges only the uncommitted work from {current[:12]})")
    return 0


def abandon(project: Path, task_id: str, feature: str | None, forget: bool = False) -> int:
    from dkify import config

    pointer_path = current_dir(project) / f"{task_id}.json"
    if forget:
        if not pointer_path.is_file():
            raise TaskError(f"{task_id} is not open")
        _close(project, task_id)
        emit.result({"task": task_id, "forgotten": True}, f"{task_id} closed; the tree was not touched")
        return 0
    pointer, snap = _open(project, task_id)
    cfg, _ = config.load(project)
    limits = settings(cfg)
    try:
        row = load_row(project, snap["feature"], task_id)[3]
    except TaskError:
        row = None
    if head(project) != snap["pre_sha"]:
        raise TaskError(f"HEAD moved since `task begin`; abandon rolls back to {snap['pre_sha'][:12]} only when "
                        f"HEAD is still there. `dkify task rebegin {task_id}` adopts the new HEAD first, or `--forget` "
                        "closes the task without touching the tree")
    ch = changes(project, snap, row.files if row else [], str(config.choice(cfg, "verify.undeclared", "new")))
    plan = plan_rollback(project, snap, ch, limits["protected"])
    refused = guard(plan, limits)
    if refused:
        emit.event("task.rollback.refused", f"  rollback REFUSED: {refused}; nothing was removed", task=task_id)
        emit.result({"task": task_id, "outcome": None, "rollback": "refused", "reason": refused},
                    f"abandon refused: {refused}. next: remove what should not be there, or add it to "
                    f"[rollback] protected_paths, then `dkify task abandon {task_id}` again")
        return 1
    saveable = [r for r in ch.files if not is_protected(r, limits["protected"])]
    attempt_ref = save_attempt(project, snap, snap["run_id"], task_id, saveable, "abandoned")
    apply_rollback(project, snap, plan)
    kept_new_warning(ch)
    _record(project, snap, row, "abandoned", files=ch.files, attempt_ref=attempt_ref, rollback="done")
    _close(project, task_id)
    emit.event("task.abandoned", f"{task_id} abandoned: {len(plan.restore) + len(plan.rewrite)} restored, "
               f"{len(plan.remove)} removed", task=task_id, attempt_ref=attempt_ref, removed=plan.remove)
    emit.result({"task": task_id, "outcome": "abandoned", "attempt_ref": attempt_ref},
                f"abandoned {task_id}; tree is back where it started" +
                (f", the work is kept at {attempt_ref}" if attempt_ref else ""))
    return 0


# ----------------------------------------------------------------------------- CLI


def _project() -> Path:
    project = paths.find_project()
    if project is None:
        raise TaskError(paths.no_project())
    return project


def context(project: Path, snap: dict) -> dict[str, str]:
    """What the gates and `[gates] teardown` are told: label what they start with these (DKOSPLAT-103)."""
    return {"DK_TASK_ID": snap["task"], "DK_FEATURE": snap["feature"], "DK_PRE_SHA": snap["pre_sha"],
            "DK_RUN_ID": snap["run_id"], "DK_WORKTREE": str(project)}


def _out(*argv: str) -> str | None:
    import subprocess

    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def lstart(pid: int) -> str | None:
    """When the process started (Linux /proc, else `ps`): with the pid it names one process, never a reused pid.
    None: this machine cannot say."""
    try:
        return "proc:" + Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return (_out("ps", "-o", "lstart=", "-p", str(pid)) or "").strip() or None


def _verifying(project: Path, task_id: str) -> bool | None:
    """A dkify process running `task verify <T>` in this checkout (`task wait`'s first moments, before its marker); never
    the wait itself or a shell that started it. None: no `ps` here to tell."""
    listing = _out("ps", "-axo", "pid=,ppid=,command=")
    if listing is None:
        return None
    rows = [r for r in (line.split(None, 2) for line in listing.splitlines()) if len(r) == 3]
    parent, mine, pid = {r[0]: r[1] for r in rows}, set(), str(os.getpid())
    while pid in parent and pid not in mine:  # the wait's own ancestors
        mine.add(pid)
        pid = parent[pid]
    for pid, _, command in rows:
        argv = command.split()
        head = [Path(a).name for a in argv[:3]]
        if pid in mine or not (head[:1] == ["dkify"] or head[1:2] == ["dkify"] or head[1:3] == ["-m", "dkify"]):
            continue
        if not re.search(rf"\stask\s+verify\s+{task_id}(\s|$)", " ".join(a for a in argv if a != "--json"), re.I):
            continue
        cwd = None
        try:
            cwd = os.readlink(f"/proc/{pid}/cwd")
        except OSError:
            cwd = next((line[1:] for line in (_out("lsof", "-a", "-p", pid, "-d", "cwd", "-Fn") or "").splitlines()
                        if line.startswith("n")), None)
        here = Path(cwd).resolve() if cwd else None
        if here and here.is_relative_to(project.resolve()) and not here.is_relative_to(runlog.runs_dir(project).resolve()):
            return True
    return False


def _gone(held: dict) -> bool:
    """The verify that wrote the marker has ended: its pid is free, or names a process that started since."""
    try:
        os.kill(int(held["pid"]), 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        pass
    now = lstart(int(held["pid"]))
    return bool(now and held.get("lstart") and now != held["lstart"])


WAIT_POLL_S, WAIT_GRACE_S, WAIT_TIMEOUT = 2.0, 10.0, 4  # exit 4 on timeout, as `dkify watch`


def wait(project: Path, task_id: str, timeout: float) -> int:
    """Block until `task verify <T>` has recorded its attempt; print it. A stat or two and a `ps` a poll, no busy loop."""
    started, mark, reported = time.monotonic(), marker(project, task_id, "verifying"), marker(project, task_id, "reported")
    pointer = current_dir(project) / f"{task_id}.json"
    while True:
        try:
            held = json.loads(mark.read_text())
        except FileNotFoundError:
            held = None
        except (OSError, ValueError):
            held = {}
        if held is not None and (not isinstance(held, dict) or type(held.get("pid")) is not int):
            raise TaskError(f"{mark} is unreadable; if no `task verify {task_id}` runs, delete it") from None
        if held and _gone(held):
            mark.unlink(missing_ok=True)
            raise TaskError(f"`task verify {task_id}` (pid {held['pid']}) died before recording an attempt; "
                            "read its output, then run it again")
        running = held is not None or _verifying(project, task_id)
        if not running and reported.is_file():
            try:
                line = json.loads(reported.read_text())
                fresh = float(line.get("at") or 0) >= float(json.loads(pointer.read_text()).get("begun") or 0) \
                    if pointer.is_file() else True
            except (OSError, ValueError, TypeError, AttributeError):
                raise TaskError(f"{reported} is unreadable; delete it and run `dkify task verify {task_id}` "
                                "again") from None
            if fresh:
                emit.result(line, json.dumps({k: line.get(k) for k in ("task", "outcome", "commit", "run_id", "attempt")}))
                return 0 if line.get("outcome") == "done" else 1
        if not running and not (pointer.is_file() and time.monotonic() - started < WAIT_GRACE_S):
            elsewhere = [str(wt) for wt in runlog.runs_dir(project).glob(f"*/worktrees/{task_id}")
                         if (current_dir(wt) / f"{task_id}.json").is_file() or marker(wt, task_id, "reported").is_file()]
            raise TaskError(f"run this in the task's worktree {elsewhere[-1]}" if elsewhere else
                            f"no `task verify {task_id}` is running here and none has recorded since `task begin`: "
                            "read your backgrounded verify's output first; do not start a second verify while one may run"
                            + (" (no `ps` here, so a verify that has not marked itself yet is invisible)" if running is None else ""))
        if time.monotonic() - started >= timeout:
            emit.result({"task": task_id, "outcome": None, "waiting": True},
                        f"{task_id}: verify still running after {timeout:g}s; run `dkify task wait {task_id}` again"
                        + ("" if not held or held.get("lstart") else f" (this machine cannot tell when pid {held['pid']} "
                           f"started: if that verify was killed and the pid reused, delete {mark})"))
            return WAIT_TIMEOUT
        time.sleep(WAIT_POLL_S)


def _handler(action: str):
    def run(args: argparse.Namespace) -> int:
        from dkify import config

        task_id, mark = args.task.upper(), None
        try:
            project = _project()
            if action == "verify":  # first, before config or a lock: `task wait` must never see the last attempt as this one
                mark = marker(project, task_id, "verifying")
                runlog.write_json(mark, {"pid": os.getpid(), "lstart": lstart(os.getpid()), "started": time.time()})
                marker(project, task_id, "reported").unlink(missing_ok=True)
            if action == "begin":
                return begin(project, task_id, args.feature)
            if action == "rebegin":
                return rebegin(project, task_id, args.feature)
            if action == "tick":
                return tick(project, task_id, args.feature)
            if action == "wait":
                return wait(project, task_id, args.timeout)
            if action == "abandon" and args.forget:
                return abandon(project, task_id, args.feature, forget=True)
            with gates.task_run(project, config.load(project)[0], context(project, _open(project, task_id)[1])):
                return (verify if action == "verify" else abandon)(project, task_id, args.feature)
        except (TaskError, config.ConfigError) as exc:
            emit.event("error", str(exc), log=False)
            return 2
        except gates.GitError as exc:
            emit.event("error", f"git failed: {exc}", log=False)
            return 2
        finally:
            if mark is not None:  # after the teardown: verify is over only once its `[gates] teardown` is
                mark.unlink(missing_ok=True)
    return run


def register(sub) -> None:
    p = sub.add_parser("task", help="the implement loop: begin a task, verify it (commit or roll back), or abandon it")
    tsub = p.add_subparsers(dest="task_action", metavar="<action>")
    helps = {
        "begin": "snapshot the tree and open a task (refuses held rows and unmet [needs:])",
        "verify": "check the change, run the gates; green commits + ticks, red saves the attempt and rolls back",
        "abandon": "roll back what the task changed (the attempt is kept under refs/dkify/attempts/)",
        "rebegin": "adopt the current HEAD as an open task's base when commits landed since begin; touches no file",
        "tick": "tick a row whose attempt records a commit the default branch contains (a reconciliation, not a skip)",
        "wait": "block until a running `task verify` records its attempt, then print it: exit 0 done, 1 not done, "
                "2 no verify running or recorded (or it died), 4 timed out (run it again)",
    }
    for action, text in helps.items():
        q = tsub.add_parser(action, help=text, description=text)
        q.add_argument("task", help="task id, e.g. T012")
        if action == "wait":
            q.add_argument("--timeout", type=float, default=590, help="seconds to wait before exit 4 (default 590, "
                           "under a 600000 ms shell-tool timeout)")
        else:
            q.add_argument("--feature", help="feature name, number or slug (default: the current branch's feature)")
        if action == "abandon":
            q.add_argument("--forget", action="store_true",
                           help="close the open task without touching the tree or recording an attempt")
        q.set_defaults(fn=_handler(action))
    p.set_defaults(fn=lambda args: (p.print_help(), 2)[1])
    gates.register_cli(sub)
