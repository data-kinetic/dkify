"""dkify doctor: every finding names its fix. Exit 0 = nothing to fix, 1 = something to fix."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from dkify import __version__, build_sha, config, emit, paths, runlog

AGENT_BINARIES = {"claude": "claude", "codex": "codex", "agy": "agy", "omp": "omp"}
AGENTS_BLOCK_BUDGET = 8 * 1024
TOOL_TIMEOUT_S = {"claude": 120}  # an agent's default shell-tool timeout: a longer call is moved to the background
CODEX_EVENTS = ("pre_tool_use", "post_tool_use", "session_start", "stop", "session_end", "user_prompt_submit")
CODEX_DOC_MAX = 32 * 1024  # Codex's project_doc_max_bytes default: AGENTS.md is its only project context (#761)
LOCKFILES = (("pnpm-lock.yaml", "pnpm install --frozen-lockfile --prefer-offline"),
             ("package-lock.json", "npm ci --prefer-offline"), ("yarn.lock", "yarn install --frozen-lockfile"),
             ("bun.lock", "bun install --frozen-lockfile"), ("bun.lockb", "bun install --frozen-lockfile"))


class Finding(tuple[str, str, str]):
    """A legacy (level, what, fix) triple with additive, stable diagnostic metadata."""

    code: str
    scope: str
    root: str | None
    path: str | None
    key: str | None
    evidence: tuple[str, ...]
    repair_class: str
    validation_required: tuple[str, ...]
    event: dict

    def __new__(cls, code: str, level: str, what: str, fix: str, *, scope: str = "project",
                root: str | None = None, path: str | None = None, key: str | None = None,
                evidence: tuple[str, ...] = (), repair_class: str | None = None,
                validation_required: tuple[str, ...] = ("doctor",)):
        item = super().__new__(cls, (level, what, fix))
        item.code, item.scope, item.root, item.path, item.key = code, scope, root, path, key
        item.evidence, item.validation_required = evidence, validation_required
        item.repair_class = repair_class or ("automatic-known" if code == "doctor.share-mismatch" else
            "unsupported" if code == "doctor.legacy-install" else "requires-choice" if code in {
                "doctor.config-invalid", "doctor.config-unknown", "doctor.agent-missing", "doctor.sync-drift",
                "doctor.ci-pin-mismatch", "doctor.model-unpinned", "doctor.model-escalation-flat"} else "manual")
        return item

    @property
    def severity(self) -> str:
        return "warning" if self[0] == "warn" else self[0]

    def as_dict(self) -> dict:
        return {"code": self.code, "severity": self.severity, "scope": self.scope, "root": self.root,
                "path": self.path, "key": self.key, "what": self[1], "fix": self[2],
                "evidence": list(self.evidence), "repair_class": self.repair_class,
                "validation_required": list(self.validation_required)}


def collect(project: Path | None, *, include_sync: bool = True) -> list[Finding]:
    """Collect without stdout/stderr or event-log writes; include_sync may hydrate render caches.

    CLI emission state is restored even on failure. Like emit itself, this adapter is process-local;
    concurrent assessments must use separate processes. Pure preview must omit sync and supply its own proof.
    """
    import contextlib
    import io

    output = io.StringIO()
    state = emit.JSON, emit._project
    emit.JSON, emit._project = True, None
    try:
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            findings = _collect(project, include_sync=include_sync)
    finally:
        emit.JSON, emit._project = state
    notes = []
    for event in map(_ndjson, output.getvalue().splitlines()):
        kind = event.get("event")
        if kind not in ("doctor.attempt_refs", "doctor.note"):
            raise ValueError(f"unmapped doctor collection event: {kind}")
        code = event.pop("code", None) or ("doctor.attempt-refs" if kind == "doctor.attempt_refs" else "doctor.nudge-budget")
        note = Finding(code, "info", event.get("what") or event["message"].removeprefix("info   "),
                       event.get("fix") or "no action required")
        note.event = event
        notes.append(note)
    for finding in notes + findings:
        if finding.scope == "project" and project is not None:
            finding.root = str(project)
    return notes + findings


def ci_findings(project: Path) -> list[tuple[str, str, str]]:
    """Any workflow running `dkify check` is the backstop, not only dk.yml; and a pin (.github/dkify.pin, a
    dkify-tools.json) naming another commit than this install means CI and the hooks judge differently (#764)."""
    import re

    github = project / ".github"
    texts = {p: p.read_text(errors="replace") for p in github.rglob("*") if p.is_file() and p.stat().st_size < 65536} \
        if github.is_dir() else {}
    found = pin_findings(project)
    if found is None:  # no repo pin: any other CI file naming a dkify commit, as before
        def dkify_pins(path: Path, text: str) -> set[str]:  # never an action's `uses: …@<sha>` (dk-os, 2026-10-20)
            if path.suffix == ".json":  # the sha or commit of an object naming data-kinetic/dkify
                return {m for o in re.findall(r"\{[^{}]*data-kinetic/dkify[^{}]*\}", text)
                        for m in re.findall(r'"(?:sha|commit)"\s*:\s*"([0-9a-f]{40})"', o)}
            return {m for line in text.splitlines() if re.search(r"data-kinetic/dkify|dkify@", line)
                    for m in re.findall(r"\b([0-9a-f]{40})\b", line)}

        shas = {s for p, t in texts.items() if "dkify" in t for s in dkify_pins(p, t)}
        installed = build_sha() or ""
        found = [Finding("doctor.ci-pin-mismatch", "warn", f"CI pins dkify {', '.join(sorted(s[:12] for s in shas))}, this machine runs "
                 f"{installed[:12]}: CI and the hooks judge with different dkify builds", "bump the CI pin when you upgrade, or "
                 "install the pinned commit")] if installed and shas and not any(s.startswith(installed) or installed.startswith(s)
                                                                                for s in shas) else []
    if not any("dkify check" in t for p, t in texts.items() if p.parent.name == "workflows"):
        found = [Finding("doctor.ci-missing", "warn", "no workflow runs `dkify check`: nothing checks work the hooks never saw (shell edits, "
                 "untrusted sessions)", "run `dkify init --force --ci`, or add `dkify check` to your own CI")] + found
    return found


def pin_findings(project: Path) -> list[Finding] | None:
    """The repo's dkify pin (#901): None when it has none; [] when its build is the one that runs here. The codes are
    the ones the upgrade v1 schemas list: a pin that is not active, or sources that disagree, is ci-pin-mismatch."""
    from dkify import pins

    try:
        pin = pins.resolve(project)
    except pins.PinError as exc:
        return [Finding("doctor.config-invalid", "error", str(exc), "set a full commit or a vX.Y.Z tag there, or remove it")]
    if pin is None:
        return None
    found = []
    if others := sorted({f"{p.source} ({p.value[:12]})" for p in pins.declared(project) if p.value != pin.value}):
        found.append(Finding("doctor.ci-pin-mismatch", "warn", f"{pin.source} pins dkify {pin.value[:12]}, but {', '.join(others)} "
                             f"name another build; {pin.source} wins", "make every pin name the same build"))
    installed = build_sha() or ""
    if not pins.active(pin, installed):
        who = "CI" if pin.source.startswith(".github/") else pin.source
        found.append(Finding("doctor.ci-pin-mismatch", "warn", f"{who} pins dkify {pin.value[:12]}, this machine runs "
                             f"{installed[:12] or '?'}: CI and the hooks judge with different dkify builds ({pin.source}; "
                             "no kept copy of the pinned build here)", f"`dkify versions add {pin.value}`, or change the pin"))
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
    return [Finding("doctor.attempt-refs-excess", "warn", f"{what}: more than retention.attempt_refs_warn ({limit})", "`dkify report prune --landed` "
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
        found.append(Finding("doctor.verify-timeout", "warn", f"the gates' timeouts add up to {run_s:.0f}s, past the {gates.TOOL_TIMEOUT_MS // 1000}s "
                      "a shell call can wait: even a foreground `task verify` can be cut off",
                      "lower their timeout_s or set `[gates] lane`; after a verify that was cut off or backgrounded, "
                      "`dkify task wait <T>`"))
    times = [a.get("verify_ms") or sum(g.get("ms") or 0 for g in a.get("gates") or [] if isinstance(g, dict))
             for a in runlog.attempts(project)]
    times = [t / 1000 for t in times if isinstance(t, (int, float)) and t > 0]
    if len(times) >= 3 and statistics.median(times) > limit:
        found.append(Finding("doctor.verify-slow", "warn", f"the median `task verify` here takes {statistics.median(times):.0f}s ({len(times)} "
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
        return [Finding("doctor.hook-trust-required", "warn", f"cannot read {home / 'config.toml'} ({exc}), so Codex's trust in this project is unknown",
                 "fix or check that file")]
    fix = "open this repo in Codex, run /hooks and approve dkify's hooks, then start a session"
    projects = cfg.get("projects") or {}
    if not any((projects.get(str(r)) or {}).get("trust_level") == "trusted" for r in (project, paths.git_root(project)) if r):
        return [Finding("doctor.hook-trust-required", "warn", "Codex does not trust this project, so it loads none of dkify's hooks; only CI guards Codex edits",
                 "open this repo in Codex and trust it, then approve dkify's hooks in /hooks")]
    state = (cfg.get("hooks") or {}).get("state") or {}
    approved = {key[len(str(hooks)) + 1:].split(":", 1)[0] for key in state if key.startswith(f"{hooks}:")}
    if missing := [e for e in CODEX_EVENTS if e not in approved]:
        return [Finding("doctor.hook-trust-required", "warn", f"Codex never approved dkify's {', '.join(missing)} hook(s), so it skips them", fix)]
    try:
        seen = json.loads((project / hook_mod.CODEX_SEEN).read_text()).get("hooks_sha256")
    except (OSError, ValueError, AttributeError):
        seen = None
    if seen != hashlib.sha256(hooks.read_bytes()).hexdigest():
        return [Finding("doctor.hook-trust-required", "warn", "Codex has not run dkify's current hooks: .codex/hooks.json changed since a Codex session last "
                 "ran them, and Codex skips changed hooks until you approve them again" if seen else
                 "no Codex session has run dkify's hooks here yet, so their approval is unconfirmed", fix)]
    return []


def stale_worktree_findings(project: Path) -> list[Finding]:
    """Lane worktrees a finished swarm run left behind: a dirty one warns (doctor exits 1), a clean one is an
    info note, and both name the inspect and remove commands. Reports; never deletes (#922)."""
    from dkify import swarm

    out: list[Finding] = []
    runs = swarm.manifests(project)
    if not runs:
        return out
    listed = swarm.git(project, "worktree", "list", "--porcelain", check=False).stdout
    registered = {line.removeprefix("worktree ").strip() for line in listed.splitlines() if line.startswith("worktree ")}
    here = project.resolve()
    for m in runs:
        if m.get("status") not in ("merged", "unverified", "aborted", "kept"):
            continue
        state = swarm.lanes(project, m)
        for tid in m.get("tasks") or []:
            raw = state.get(tid, {}).get("worktree")
            if not raw:
                continue
            wt = Path(raw)
            try:
                resolved = wt.resolve()
            except OSError:
                continue
            if not resolved.is_dir():
                continue
            if resolved == here or resolved in here.parents:  # doctor run from inside the lane
                continue
            status = swarm.git(wt, "status", "--short", check=False)
            dirty = status.stdout.strip().splitlines() if status.returncode == 0 else ["unreadable"]
            fix = (f"`git -C {wt} status --short`, then `dkify swarm abort --run {m['run']}`"
                   if m.get("status") in ("merged", "unverified")
                   else f"`git -C {wt} status --short`, then `git worktree remove --force {wt}`")
            what = (f"stale lane worktree {m['run']}/{tid} "
                    f"({'registered' if str(resolved) in registered else 'not registered'}), "
                    f"{len(dirty)} modified/untracked file(s)")
            if dirty:
                out.append(Finding("doctor.stale-worktree", "warn", what, fix, path=str(wt),
                                   evidence=(f"run: {m['run']}", f"task: {tid}")))
            else:
                emit.event("doctor.note", f"info   {what}\n       fix: {fix}", what=what, fix=fix,
                           code="doctor.stale-worktree", path=str(wt), log=False)
    return out


HOOK_FILES = (".claude/settings.local.json", ".claude/settings.json", ".codex/hooks.json", ".agents/hooks.json")


def hook_binary_findings(project: Path) -> list[Finding]:
    """#921: a rendered hook whose program is gone fails every tool call it covers, and nothing said so. Each command's
    program is resolved the way the agent runs it: `$HOME` expanded, a bare name left to PATH (the `PATH=… dkify` form
    is evaluated at run time, so doctor does not second-guess it)."""
    import json
    import shlex

    def commands(node: object) -> list[str]:
        found: list[str] = []
        if isinstance(node, dict):
            for key, value in node.items():
                found += [value] if key == "command" and isinstance(value, str) else commands(value)
        elif isinstance(node, list):
            for item in node:
                found += commands(item)
        return found

    out: list[Finding] = []
    for rel in HOOK_FILES:
        path = project / rel
        if not path.is_file():
            continue
        try:
            doc = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            out.append(Finding("doctor.hook-file", "warn", f"{rel} does not parse ({exc}): its hooks cannot run",
                               "fix or re-render it: `dkify sync --force`"))
            continue
        for command in commands(doc):
            try:
                words = shlex.split(command)
            except ValueError:
                continue
            program = next((w for w in words if "=" not in w and w not in ("||", "true")), "")
            if not program.startswith(("/", "$HOME")):
                continue  # a bare name is PATH's business, and a `PATH=…` prefix is evaluated at run time
            resolved = Path(program.replace("$HOME", str(Path.home())))
            if not resolved.is_file():
                out.append(Finding("doctor.hook-binary", "warn",
                                   f"{rel}: a hook runs {program}, which does not exist, so every tool call it covers "
                                   "fails", "run `dkify setup`, then `dkify sync --force` re-renders the hooks onto the shim"))
    return out


def _collect(project: Path | None, *, include_sync: bool) -> list[Finding]:
    findings: list[Finding] = []
    scope = "machine"

    def check(code: str, ok: bool, level: str, what: str, fix: str) -> None:
        if not ok:
            findings.append(Finding(code, level, what, fix, scope=scope))

    check("doctor.git-missing", shutil.which("git") is not None, "error", "git is not on PATH", "install git")
    check("doctor.shim-missing", (paths.dk_home() / "bin" / "dkify").is_file(), "error",
          "hook shim ~/.dk/bin/dkify is missing, so agent hooks cannot run", "run `dkify setup`")
    on_path = shutil.which("dkify")
    if on_path:
        import subprocess

        try:
            seen = subprocess.run([on_path, "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            seen = ""
        check("doctor.path-mismatch", seen.startswith(f"dkify {__version__}"), "warn",
              f"`dkify` on PATH ({on_path}) is {seen or 'unreadable'}, not {__version__}: skills that run "
              "`dkify …` will use it", "re-run install.sh, or put the right bin directory first on PATH")
    from dkify import feedback

    findings += [Finding("doctor.incident", *f, scope="machine") for f in feedback.doctor_findings()]
    shim = paths.dk_home() / "bin" / "dkify"
    if shim.is_file():  # hooks run the shim's dkify: it must be this build (#550)
        import subprocess

        try:
            hooked = subprocess.run([str(shim), "--version"], capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            hooked = ""
        sha = build_sha()
        mine = f"dkify {__version__}" + (f" ({sha[:12]})" if sha else "")
        check("doctor.shim-mismatch", hooked.startswith(mine), "warn", f"agent hooks run {hooked or 'an unreadable dkify'} "
              f"(~/.dk/bin/dkify), not {mine}", "run `dkify setup` (or re-run install.sh)")
    if project is not None:
        findings += hook_binary_findings(project)
    share_version = paths.central_share() / "VERSION"
    check("doctor.share-mismatch", share_version.is_file(), "warn", "central share missing (~/.dk/share)", "run `dkify setup`")
    if share_version.is_file():
        found = share_version.read_text().strip()
        check("doctor.share-mismatch", found == __version__, "warn", f"central share is {found}, dkify is {__version__}: ignored, renders use this "
              "dkify's own share until it matches", "run `dkify setup`")

    try:
        cfg, origin = config.load(project)
    except config.ConfigError as exc:  # doctor still runs, so it can say which file, line and column
        cfg = {}  # and skips what reads the config
        findings.append(Finding("doctor.config-invalid", "error", f"config cannot be read: {exc}", "mend that line in an editor (an agent may: an edit to a config file always passes the guards), or `dkify config unset <the key on it>`",
                                scope="project" if project else "machine"))
    if project is not None:
        scope = "project"
        check("doctor.git-project-missing", paths.git_root(project) is not None, "warn",
              f"{project} is not a git repository: features get no branch, and task verify, swarm and "
              "rollback need git", "run `git init` (then commit), or accept feature-without-branch mode")
        for key, layer, mine, theirs in (config.rejected_overrides(project) if cfg else []):  # DK-OS locks (#580)
            findings.append(Finding("doctor.config-locked", "warn", f"{key} is locked by DK-OS to {theirs!r}; your {layer} setting {mine!r} is ignored",
                             f"remove it from the {layer} config, or ask your DK-OS admin to unlock {key}", key=key))
        for problem in (config.unknown_keys(project) if cfg else []):
            fix = ("Jev is the jev connector now (#546): with data-kinetic/dk-harnesses in marketplace.sources, "
                   "`dkify plugin add jev`, set gates.plugins = [\"jev\"], move mode/model/on_error to "
                   ".dk/plugins/jev/jev.yaml, then remove [jev]"
                   if problem.startswith("jev.") else "remove it, or check `dkify config explain`")
            findings.append(Finding("doctor.config-unknown", "warn", f"unknown config key {problem}", fix))
        for problem, _, fix in (p.partition("; fix: ") for p in (config.wrong_values(project) if cfg else [])):
            findings.append(Finding("doctor.config-invalid", "error", problem, fix))
        for agent in cfg.get("agents", []):
            binary = AGENT_BINARIES.get(agent)
            check("doctor.agent-missing", binary is None or shutil.which(binary) is not None, "warn",
                  f"agent `{agent}` is configured but `{binary}` is not on PATH", f"install {agent} or remove it from agents")
        if "codex" in cfg.get("agents", []):
            findings += codex_findings(project)
        for agent in [a for a in cfg.get("agents", []) if a in ("codex", "omp")]:
            lanes = ("fast", "docs", "mid", "premium", "judge")  # every lane a worker or the judge runs on (#550)
            unpinned = [lane for lane in lanes if not str((cfg.get("lanes", {}).get(lane) or {}).get(agent) or "").strip()]
            check("doctor.model-unpinned", not unpinned, "warn",
                  f"no model pinned for {agent} on lane(s) {', '.join(unpinned)}: those workers run the session's "
                  "model" + (", so escalation changes nothing" if len(unpinned) == len(lanes) else ""),
                  f"`dkify config set --machine lanes.<lane>.{agent} <model id>` for {', '.join(unpinned)}")
            if agent == "omp":  # #742: omp resolves `provider/model`; a bare name goes to the agent's own account
                bare = sorted({str((cfg.get("lanes", {}).get(lane) or {}).get("omp")) for lane in lanes
                               if "/" not in str((cfg.get("lanes", {}).get(lane) or {}).get("omp") or "").strip()
                               and str((cfg.get("lanes", {}).get(lane) or {}).get("omp") or "").strip()})
                check("doctor.omp-model-shape", not bare, "warn",
                      f"omp lane model(s) {', '.join(bare)} name no provider: omp resolves `provider/model` and a bare "
                      "name is answered by the agent's own account, which is the `gpt-5.5` Codex refusal in the report",
                      "pin `lanes.<lane>.omp` as `provider/model` (e.g. `openrouter/<vendor>/<model>`) in .dk/config.toml")
            rungs = {tuple((cfg.get("lanes", {}).get(r) or {}).get(k) for k in (agent, f"{agent}_effort")) for r in ("fast", "mid", "premium")}
            check("doctor.model-escalation-flat", unpinned or len(rungs) > 1, "warn", f"every {agent} lane (fast, mid, premium) runs {' '.join(filter(None, rungs.pop()))}"
                  f": escalation changes nothing (#763; set in {', '.join(sorted({origin.get(f'lanes.{r}.{agent}', '?') for r in ('fast', 'mid', 'premium')}))})",
                  f"pin a cheaper fast and a stronger premium: `dkify config set --machine lanes.<lane>.{agent} <model id>`")
        agents_md = project / "AGENTS.md"
        if agents_md.is_file():
            import re  # other tools' managed blocks (turbo's BEGIN:turborepo-agent-rules) grow the file too

            text = agents_md.read_text()
            if "<!-- dk:generated:start -->" in text:
                block = text.split("<!-- dk:generated:start -->", 1)[1].split("<!-- dk:generated:end -->", 1)[0]
                block = re.sub(r"### Principle tags\n.*?(?=\n### |\Z)", "", block, flags=re.S)  # grows with the project's tags
                check("doctor.agents-block-size", len(block.encode()) <= AGENTS_BLOCK_BUDGET, "warn", f"AGENTS.md dkify block is {len(block.encode())} bytes "
                      f"without its principle-tag table (budget {AGENTS_BLOCK_BUDGET})", "trim share/templates/agents-block.md or its override")
            foreign = sorted({a or b for a, b in re.findall(r"<!--\s*(?:/|END:)([\w.-]+)\s*-->|<!--\s*([\w.-]+):end\s*-->", text)} - {"generated"})
            check("doctor.agents-doc-size", "codex" not in cfg.get("agents", []) or len(text.encode()) <= CODEX_DOC_MAX, "warn",
                  f"AGENTS.md is {len(text.encode())} bytes, past Codex's project_doc_max_bytes ({CODEX_DOC_MAX})"
                  + (f"; other tools' blocks in it: {', '.join(foreign)}" if foreign else ""),
                  "trim it, or raise project_doc_max_bytes in .codex/config.toml")
        from dkify import scaffold

        live_3x = paths.live_3x(project)  # a real 3.x install record only: an app-owned manifest.json is none (#733)
        check("doctor.legacy-install", not live_3x, "warn", "a dkify 3.x install is still here (.dk/manifest.json) beside .dk/config.toml: its "
              "hooks, skills and context block stay live, and `dkify sync` renders nothing next to them",
              "migrate it first: see UPGRADING.md (`python3 scripts/archive/adopt_3x.py` in a dkify checkout)")
        if include_sync:
            emit_json, emit.JSON = emit.JSON, True  # silence the dry run's own lines
            try:
                import contextlib, io

                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    drift = scaffold.sync(project, check=True) if cfg else 0
            finally:
                emit.JSON = emit_json
            events = [(e.get("event"), e.get("path")) for e in map(_ndjson, out.getvalue().splitlines()) if e.get("path")]
            kept, missing = ([p for k, p in events if k == kind] for kind in ("sync.refused", "sync.create"))
            if kept:  # `dkify sync` would keep these (#731): advising it is a loop
                check("doctor.sync-drift", live_3x, "warn", f"{', '.join(kept)} edited by hand or not written by dkify: sync keeps it",
                      "restore it, put your version in .dk/overrides/, or `dkify sync --force` (backs it up first)")
            elif missing:  # "out of date" undersold an empty .claude/: no skills, no agents, no hooks
                hooks = [p for p in missing if p.endswith(("settings.json", "settings.local.json", "hooks.json"))]
                check("doctor.sync-drift", live_3x, "warn", f"{len(missing)} file(s) dkify renders for the agents are missing ({sum('/skills/' in p for p in missing)} "
                      f"skill(s){f'; the hooks in {', '.join(hooks)}, so no gate runs' if hooks else ''})", "run `dkify sync`")
            else:
                check("doctor.sync-drift", drift == 0 or live_3x, "warn", "agent surfaces are out of date", "run `dkify sync`")
        else:
            findings.append(Finding("doctor.sync-unchecked", "warn", "agent surfaces were not checked",
                                    "run target-owned pure assessment, or `dkify doctor`",
                                    validation_required=("sync",)))
        check("doctor.project-unregistered", scaffold._scratch(project) or project.resolve() in {p.resolve() for p in scaffold.registered_projects()},
              "warn", "this project is not in ~/.dk/projects.txt: `dkify setup --sync-all` (install.sh) never "
              "re-renders it", "run `dkify sync` here (it registers the project)")
        check("doctor.context-symlink", not any((project / r).is_symlink() for r in ("AGENTS.md", "CLAUDE.md")), "warn", "AGENTS.md or CLAUDE.md is a symlink: "
              "sync never updates it, so its dkify block can be stale", "update the target by hand, or replace the link with a file")
        if cfg.get("attribution") == "dkify":  # DKOSPLAT-61
            from dkify import taskrun

            try:
                rule = taskrun.attribution(project, cfg)
                check("doctor.attribution-invalid", bool(rule.author and rule.trailer), "error", ".dk/memory/attribution.md parses to no author or no "
                      "trailer, so commits go out without them", "follow `dkify path templates/attribution.md`")
            except taskrun.TaskError as exc:
                findings.append(Finding("doctor.attribution-invalid", "error", str(exc), "edit .dk/memory/attribution.md"))
            hook = (paths.git(project, "rev-parse", "--git-path", "hooks/commit-msg") or "").strip()
            check("doctor.commit-hook-missing", bool(hook) and "dkify commit-msg" in ((project / hook).read_text(errors="replace") if (project / hook).is_file() else ""),
                  "warn", "the commit-msg hook is not installed: agent commits skip .dk/memory/attribution.md",
                  "run `dkify sync`, or have your hook manager run hooks/commit-msg.sh (`dkify path hooks/commit-msg.sh`)")
        findings += attempt_ref_findings(project, cfg) + verify_time_findings(project, cfg) if cfg else []
        if cfg:
            from dkify import nudge

            findings += [Finding("doctor.nudge-invalid", *f) for f in nudge.doctor_findings(project, cfg)]
        from dkify import report, validate  # DK-OS advisories name the release that fixes an open local incident (FR-026)

        def newer(release: object) -> bool:  # a fix in a release this install does not have yet
            try:
                return validate.Version.parse(str(release)).key() > validate.Version.parse(__version__).key()
            except ValueError:
                return False

        fixed = {a["fingerprint"].removeprefix("dkfp"): a["fixed_in"] for a in report.advisories(project)
                 if a.get("status") == "fixed" and newer(a.get("fixed_in"))}
        findings += [Finding("doctor.incident-fixed", "warn", f"incident dkfp{r['fp']} is fixed in {fixed[r['fp']]}: upgrade",
                      "re-run install.sh (`DKIFY_REF=<that release's tag>` pins it)")
                     for r in feedback.incidents() if r.get("status", "open") == "open" and r.get("fp") in fixed]
        lock = lockfile_install(project) if cfg else None
        if lock and config.get(cfg, "execution.worktree_setup") in (None, "", []):  # #605
            what = (f"{lock[0]} but no [execution] worktree_setup: a swarm or spawned worktree starts without its "
                    "dependencies, so its gates fail as tool_missing")
            fix = f"`dkify config set execution.worktree_setup \"{lock[1]}\"`"
            # A warning only where worktrees are in use: a swarm run on record, or [build] mode swarm or lane.
            if config.get(cfg, "build.mode") in ("swarm", "lane") or any(runlog.runs_dir(project).glob("*/swarm.json")):
                findings.append(Finding("doctor.worktree-setup-missing", "warn", what, fix))
            else:
                emit.event("doctor.note", f"info   {what} (no worktree used here yet)\n       fix: {fix}",
                           what=what, fix=fix, code="doctor.worktree-setup-missing", log=False)
        findings += stale_worktree_findings(project)
        findings += ci_findings(project)

    return findings


def run(project: Path | None) -> int:
    records = collect(project)
    findings = [f for f in records if f.severity != "info"]
    for finding in records:
        if finding.severity == "info":
            event = dict(finding.event)
            kind, message = event.pop("event"), event.pop("message", "")
            event.pop("ts", None)
            emit.event(kind, message, **event, code=finding.code, log=False)
        else:
            level, what, fix = finding
            emit.event("doctor.finding", f"{level:5}  {what}\n       fix: {fix}", level=level,
                       **finding.as_dict(), log=False)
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


def _ndjson(line: str) -> dict:
    try:
        return json.loads(line)
    except ValueError:
        return {}
