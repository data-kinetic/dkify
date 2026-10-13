"""dkify doctor: every finding names its fix. Exit 0 = nothing to fix, 1 = something to fix."""

from __future__ import annotations

import shutil
from pathlib import Path

from dkify import __version__, build_sha, config, emit, paths, runlog

AGENT_BINARIES = {"claude": "claude", "codex": "codex", "omp": "omp"}
AGENTS_BLOCK_BUDGET = 8 * 1024
TOOL_TIMEOUT_S = {"claude": 120}  # an agent's default shell-tool timeout: a longer call is moved to the background
CODEX_EVENTS = ("pre_tool_use", "post_tool_use", "session_start", "stop")
LOCKFILES = (("pnpm-lock.yaml", "pnpm install --frozen-lockfile --prefer-offline"),
             ("package-lock.json", "npm ci --prefer-offline"), ("yarn.lock", "yarn install --frozen-lockfile"),
             ("bun.lock", "bun install --frozen-lockfile"), ("bun.lockb", "bun install --frozen-lockfile"))


def ci_check_workflows(project: Path) -> list[str]:
    """Recognize direct check steps in PR workflows, whatever the filename. This is discovery,
    not proof of branch protection or shell failure propagation; indirect/reusable checks need review."""
    import re

    import yaml

    from dkify.hooks import shell_code

    def blocking(row: dict) -> bool:
        condition = str(row.get("if", "")).strip().removeprefix("${{").removesuffix("}}").strip().lower()
        return condition not in ("false", "0") and str(row.get("continue-on-error", "false")).lower() == "false"

    found = []
    directory = project / ".github/workflows"
    for path in sorted(directory.glob("*")):
        if path.suffix not in (".yml", ".yaml") or not path.is_file():
            continue
        try:
            # BaseLoader preserves `on` and scalar strings; YAML 1.1 otherwise treats `on` as True.
            workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        except (OSError, UnicodeError, yaml.YAMLError):
            continue
        if not isinstance(workflow, dict):
            continue
        events = workflow.get("on", [])
        if isinstance(events, str):
            events = [events]
        jobs = workflow.get("jobs", {})
        if not isinstance(events, (list, dict)) or "pull_request" not in events or not isinstance(jobs, dict):
            continue
        for job in jobs.values():
            if not isinstance(job, dict) or not blocking(job) or not isinstance(job.get("steps"), list):
                continue
            if any(isinstance(step, dict) and blocking(step) and isinstance(step.get("run"), str)
                   and re.search(r"(?m)^[ \t]*dkify[ \t]+(?:--json[ \t]+)?check(?:[ \t;&|]|$)", shell_code(step["run"])[0])
                   for step in job["steps"]):
                found.append(str(path.relative_to(project)))
                break
    return found


def lockfile_install(project: Path) -> tuple[str, str] | None:
    """(lockfile, the frozen install a worktree needs) for a JS project. Never `--offline`: a cold cache fails.
    Yarn Berry (`.yarnrc.yml`, or `packageManager: yarn@2+`) takes `--immutable`; classic, `--frozen-lockfile`."""
    import json

    lock = next(((name, cmd) for name, cmd in LOCKFILES if (project / name).is_file()), None)
    if lock and lock[0] == "yarn.lock":
        try:
            manager = str(json.loads((project / "package.json").read_text()).get("packageManager") or "")
        except (OSError, ValueError, AttributeError):
            manager = ""
        major = manager.removeprefix("yarn@").split(".")[0]
        if (project / ".yarnrc.yml").is_file() or manager.startswith("yarn@") and major.isdigit() and int(major) >= 2:
            lock = ("yarn.lock", "yarn install --immutable")
    return lock


def attempt_ref_findings(project: Path, cfg: dict) -> list[tuple[str, str, str]]:
    """Report refs/dkify/attempts/*: their count, the oldest's age, and their size: `git rev-list --disk-usage`
    over the objects those refs reach and no branch, tag or remote does (what deleting them all would free once
    git gc runs). Past `retention.attempt_refs_warn` refs it is a finding (#333)."""
    import time

    stamps = sorted(int(s) for s in (paths.git(project, "for-each-ref", "refs/dkify/attempts",
                                               "--format=%(committerdate:unix)") or "").split() if s.isdigit())
    if not stamps:
        return []
    used = (paths.git(project, "rev-list", "--disk-usage", "--objects", "--glob=refs/dkify/attempts",
                      "--not", "--branches", "--tags", "--remotes") or "").strip()
    size, days = int(used) if used.isdigit() else None, int((time.time() - stamps[0]) // 86400)
    shown = "size unknown" if size is None else f"{size / 1048576:.1f} MB" if size >= 1048576 else f"{size / 1024:.1f} KB"
    what = f"{len(stamps)} attempt ref(s) under refs/dkify/attempts ({shown}), the oldest {days} day(s) old"
    emit.event("doctor.attempt_refs", f"info   {what}", count=len(stamps), bytes=size, oldest_days=days, log=False)
    limit = config.get(cfg, "retention.attempt_refs_warn", 200)
    if not isinstance(limit, int) or isinstance(limit, bool) or len(stamps) <= limit:
        return []
    return [("warn", f"{what}: more than retention.attempt_refs_warn ({limit})", "`dkify report prune --landed` "
             "deletes the refs of tasks that landed; `dkify report prune`, those older than retention.failures_days")]


def verify_time_findings(project: Path, cfg: dict) -> list[tuple[str, str, str]]:
    """A median `task verify` past the agent's shell-tool timeout is backgrounded, and workers improvise waits; gates
    whose timeouts add up past the longest shell call can be cut off even in the foreground (#666)."""
    import statistics

    from dkify import gates

    limit = min((TOOL_TIMEOUT_S[a] for a in cfg.get("agents", []) if a in TOOL_TIMEOUT_S), default=None)
    if limit is None:
        return []
    found = []
    try:
        run_s = gates.verify_timeout_ms(cfg, gates.configured(project, cfg)[1], wait=False) / 1000
    except (gates.GateConfigError, config.ConfigError):
        run_s = 0
    if run_s > gates.TOOL_TIMEOUT_MS / 1000:
        found.append(("warn", f"the gates' timeouts add up to {run_s:.0f}s, past the {gates.TOOL_TIMEOUT_MS // 1000}s "
                      "a shell call can wait: even a foreground `task verify` can be cut off",
                      "lower their timeout_s or set `[gates] lane`; after a verify that was cut off or backgrounded, "
                      "`dkify task wait <T>`"))
    times = [a.get("verify_ms") or sum(g.get("ms") or 0 for g in a.get("gates") or [] if isinstance(g, dict))
             for a in runlog.attempts(project)]
    times = [t / 1000 for t in times if isinstance(t, (int, float)) and t > 0]
    if len(times) >= 3 and statistics.median(times) > limit:
        found.append(("warn", f"the median `task verify` here takes {statistics.median(times):.0f}s ({len(times)} "
                      f"attempts), over the agent's {limit}s shell-tool timeout: the call is moved to the background",
                      "run verify in the foreground with `verify_timeout_ms` from `dkify --json gates list` (`swarm "
                      "prepare` puts it in each brief), and set `[gates] lane` (e.g. [\"typecheck\", \"test:changed\"]) "
                      "for cheaper lane gates"))
    return found


def codex_findings(project: Path) -> list[tuple[str, str, str]]:
    """Codex runs a project's hooks only if it trusts the project and `/hooks` approved each hook's
    exact hash, and it skips a changed hook silently (#548). Read-only: $CODEX_HOME/config.toml
    (default ~/.codex) and the marker Codex's session-start hook writes (hooks.note_codex_hooks)."""
    import hashlib
    import json
    import os
    import tomllib

    from dkify import hooks as hook_mod

    hooks = project / ".codex" / "hooks.json"
    if not hooks.is_file():
        return []  # sync's drift check reports a missing render
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    try:
        cfg = tomllib.loads((home / "config.toml").read_text())
    except FileNotFoundError:
        cfg = {}
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        return [("warn", f"cannot read {home / 'config.toml'} ({exc}), so Codex's trust in this project is unknown",
                 "fix or check that file")]
    fix = "open this repo in Codex, run /hooks and approve dkify's hooks, then start a session"
    projects = cfg.get("projects") or {}
    if not any((projects.get(str(r)) or {}).get("trust_level") == "trusted" for r in (project, paths.git_root(project)) if r):
        return [("warn", "Codex does not trust this project, so it loads none of dkify's hooks; only CI guards Codex edits",
                 "open this repo in Codex and trust it, then approve dkify's hooks in /hooks")]
    state = (cfg.get("hooks") or {}).get("state") or {}
    approved = {key[len(str(hooks)) + 1:].split(":", 1)[0] for key in state if key.startswith(f"{hooks}:")}
    if missing := [e for e in CODEX_EVENTS if e not in approved]:
        return [("warn", f"Codex never approved dkify's {', '.join(missing)} hook(s), so it skips them", fix)]
    try:
        seen = json.loads((project / hook_mod.CODEX_SEEN).read_text()).get("hooks_sha256")
    except (OSError, ValueError, AttributeError):
        seen = None
    if seen != hashlib.sha256(hooks.read_bytes()).hexdigest():
        return [("warn", "Codex has not run dkify's current hooks: .codex/hooks.json changed since a Codex session last "
                 "ran them, and Codex skips changed hooks until you approve them again" if seen else
                 "no Codex session has run dkify's hooks here yet, so their approval is unconfirmed", fix)]
    return []


def run(project: Path | None) -> int:
    findings: list[tuple[str, str, str]] = []  # (level, what, fix)

    def check(ok: bool, level: str, what: str, fix: str) -> None:
        if not ok:
            findings.append((level, what, fix))

    check(shutil.which("git") is not None, "error", "git is not on PATH", "install git")
    check((paths.dk_home() / "bin" / "dkify").is_file(), "error",
          "hook shim ~/.dk/bin/dkify is missing, so agent hooks cannot run", "run `dkify setup`")
    on_path = shutil.which("dkify")
    if on_path:
        import subprocess

        try:
            seen = subprocess.run([on_path, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            seen = ""
        check(seen.startswith(f"dkify {__version__}"), "warn",
              f"`dkify` on PATH ({on_path}) is {seen or 'unreadable'}, not {__version__}: skills that run "
              "`dkify …` will use it", "re-run install.sh, or put the right bin directory first on PATH")
    from dkify import feedback

    findings += feedback.doctor_findings()
    shim = paths.dk_home() / "bin" / "dkify"
    if shim.is_file():  # hooks run the shim's dkify: it must be this build (#550)
        import subprocess

        try:
            hooked = subprocess.run([str(shim), "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            hooked = ""
        sha = build_sha()
        mine = f"dkify {__version__}" + (f" ({sha[:12]})" if sha else "")
        check(hooked.startswith(mine), "warn", f"agent hooks run {hooked or 'an unreadable dkify'} "
              f"(~/.dk/bin/dkify), not {mine}", "run `dkify setup` (or re-run install.sh)")
    share_version = paths.central_share() / "VERSION"
    check(share_version.is_file(), "warn", "central share missing (~/.dk/share)", "run `dkify setup`")
    if share_version.is_file():
        found = share_version.read_text().strip()
        check(found == __version__, "warn", f"central share is {found}, dkify is {__version__}", "run `dkify setup`")

    try:
        cfg = config.load(project)[0]
    except config.ConfigError as exc:  # doctor still runs, so it can say which file, line and column
        cfg = {}  # and skips what reads the config
        findings.append(("error", f"config cannot be read: {exc}", "mend that line in an editor (an agent may: an edit to a config file always passes the guards), or `dkify config unset <the key on it>`"))
    if project is not None:
        check(paths.git_root(project) is not None, "warn",
              f"{project} is not a git repository: features get no branch, and task verify, swarm and "
              "rollback need git", "run `git init` (then commit), or accept feature-without-branch mode")
        for key, layer, mine, theirs in (config.rejected_overrides(project) if cfg else []):  # DK-OS locks (#580)
            findings.append(("warn", f"{key} is locked by DK-OS to {theirs!r}; your {layer} setting {mine!r} is ignored",
                             f"remove it from the {layer} config, or ask your DK-OS admin to unlock {key}"))
        for problem in (config.unknown_keys(project) if cfg else []):
            fix = ("Jev is the jev connector now (#546): with data-kinetic/dk-harnesses in marketplace.sources, "
                   "`dkify plugin add jev`, set gates.plugins = [\"jev\"], move mode/model/on_error to "
                   ".dk/plugins/jev/jev.yaml, then remove [jev]"
                   if problem.startswith("jev.") else "remove it, or check `dkify config explain`")
            findings.append(("warn", f"unknown config key {problem}", fix))
        for problem, _, fix in (p.partition("; fix: ") for p in (config.wrong_values(project) if cfg else [])):
            findings.append(("error", problem, fix))
        for agent in cfg.get("agents", []):
            binary = AGENT_BINARIES.get(agent)
            check(binary is None or shutil.which(binary) is not None, "warn",
                  f"agent `{agent}` is configured but `{binary}` is not on PATH", f"install {agent} or remove it from agents")
        if "codex" in cfg.get("agents", []):
            findings += codex_findings(project)
        for agent in [a for a in cfg.get("agents", []) if a in ("codex", "omp")]:
            lanes = ("fast", "docs", "mid", "premium", "judge")  # every lane a worker or the judge runs on (#550)
            unpinned = [lane for lane in lanes if not str((cfg.get("lanes", {}).get(lane) or {}).get(agent) or "").strip()]
            check(not unpinned, "warn",
                  f"no model pinned for {agent} on lane(s) {', '.join(unpinned)}: those workers run the session's "
                  "model" + (", so escalation changes nothing" if len(unpinned) == len(lanes) else ""),
                  f"`dkify config set --machine lanes.<lane>.{agent} <model id>` for {', '.join(unpinned)}")
        agents_md = project / "AGENTS.md"
        if agents_md.is_file():
            text = agents_md.read_text()
            if "<!-- dk:generated:start -->" in text:
                block = text.split("<!-- dk:generated:start -->", 1)[1].split("<!-- dk:generated:end -->", 1)[0]
                check(len(block.encode()) <= AGENTS_BLOCK_BUDGET, "warn",
                      f"AGENTS.md dkify block is {len(block.encode())} bytes (budget {AGENTS_BLOCK_BUDGET})",
                      "trim share/templates/agents-block.md or its override")
        from dkify import scaffold

        live_3x = (project / scaffold.MANIFEST_3X).is_file()  # config.toml beside a 3.x install: only adopt moves it
        check(not live_3x, "warn", f"a dkify 3.x install is still here ({scaffold.MANIFEST_3X}) beside .dk/config.toml: its "
              "hooks, skills and context block stay live, and `dkify sync` renders nothing next to them",
              "run `dkify adopt` (`--dry-run` lists every change first); it keeps your config.toml")
        from dkify import adopt

        tops = sorted({"/".join(rel.split("/")[:3]) for rel, _, proof in ([] if live_3x else adopt.legacy_files(project)) if proof})
        check(not tops, "warn", f"{len(tops)} legacy dk.* render(s) dkify before 2.5.1 wrote (their bytes match its "  # #445
              f"render), which 3.5 neither renders nor reads: {', '.join(tops)}",
              "review each and delete it by hand (`git rm -r <path>`) once it holds nothing of yours")
        emit_json, emit.JSON = emit.JSON, True  # silence the dry run's own lines
        try:
            import contextlib, io

            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                drift = scaffold.sync(project, check=True) if cfg else 0
        finally:
            emit.JSON = emit_json
        check(drift == 0 or live_3x, "warn", "agent surfaces are out of date", "run `dkify sync`")
        check(not any((project / r).is_symlink() for r in ("AGENTS.md", "CLAUDE.md")), "warn", "AGENTS.md or CLAUDE.md is a symlink: "
              "sync never updates it, so its dkify block can be stale", "update the target by hand, or replace the link with a file")
        if cfg.get("attribution") == "dkify":  # DKOSPLAT-61
            from dkify import taskrun

            try:
                rule = taskrun.attribution(project, cfg)
                check(bool(rule.author and rule.trailer), "error", ".dk/memory/attribution.md parses to no author or no "
                      "trailer, so commits go out without them", "follow `dkify path templates/attribution.md`")
            except taskrun.TaskError as exc:
                findings.append(("error", str(exc), "edit .dk/memory/attribution.md"))
            hook = (paths.git(project, "rev-parse", "--git-path", "hooks/commit-msg") or "").strip()
            check(bool(hook) and "dkify commit-msg" in ((project / hook).read_text(errors="replace") if (project / hook).is_file() else ""),
                  "warn", "the commit-msg hook is not installed: agent commits skip .dk/memory/attribution.md",
                  "run `dkify sync`, or have your hook manager run hooks/commit-msg.sh (`dkify path hooks/commit-msg.sh`)")
        findings += attempt_ref_findings(project, cfg) + verify_time_findings(project, cfg) if cfg else []
        if cfg:
            from dkify import nudge

            findings += nudge.doctor_findings(project, cfg)
        lock = lockfile_install(project) if cfg else None
        if lock and config.get(cfg, "execution.worktree_setup") in (None, "", []):  # #605
            what = (f"{lock[0]} but no [execution] worktree_setup: a swarm or spawned worktree starts without its "
                    "dependencies, so its gates fail as tool_missing")
            fix = f"`dkify config set execution.worktree_setup \"{lock[1]}\"`"
            # A warning only where worktrees are in use: a swarm run on record, or [build] mode swarm or lane.
            if config.get(cfg, "build.mode") in ("swarm", "lane") or any(runlog.runs_dir(project).glob("*/swarm.json")):
                findings.append(("warn", what, fix))
            else:
                emit.event("doctor.note", f"info   {what} (no worktree used here yet)\n       fix: {fix}",
                           what=what, fix=fix, log=False)
        check(bool(ci_check_workflows(project)), "warn",
              "no GitHub Actions workflow running `dkify check` on pull requests was detected: "
              "work the hooks never saw needs CI coverage",
              "add a blocking `dkify check` run step to your PR CI (or `dkify init --force --ci`); "
              "if a script or reusable workflow runs it, review that coverage manually")

    for level, what, fix in findings:
        emit.event("doctor.finding", f"{level:5}  {what}\n       fix: {fix}", level=level, what=what, fix=fix, log=False)
    errors = sum(1 for f in findings if f[0] == "error")
    emit.result({"findings": len(findings), "errors": errors},
                "doctor: all clear" if not findings else f"doctor: {len(findings)} finding(s), {errors} error(s)")
    return 1 if findings else 0


LEDGER = Path(__file__).resolve().parents[2] / "capabilities.toml"


def run_self(ledger: Path = LEDGER) -> int:
    """dkify's own capability ledger: what is proven, what is red, what is still planned."""
    import tomllib

    if not ledger.is_file():
        emit.event("error", f"no capability ledger at {ledger} (it ships only in a source checkout)", log=False)
        return 2
    rows = tomllib.loads(ledger.read_text())
    for name, row in rows.items():
        tests = row.get("tests", [])
        note = f" — {row['notes']}" if row.get("status") == "red" and row.get("notes") else ""
        emit.event("doctor.capability", f"{row.get('status', '?'):<8} {row.get('stage', '?'):<4} {name}"
                   f" ({len(tests)} test{'s' if len(tests) != 1 else ''}){note}",
                   capability=name, status=row.get("status"), stage=row.get("stage"), tests=tests, log=False)
    counts = {s: sum(1 for r in rows.values() if r.get("status") == s) for s in ("green", "red", "planned")}
    emit.result({"ledger": str(ledger), **counts},
                f"ledger: {counts['green']} green, {counts['red']} red, {counts['planned']} planned")
    return 1 if counts["red"] else 0
