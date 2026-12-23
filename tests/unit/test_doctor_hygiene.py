"""doctor: attempt refs are counted and sized (#333); a JS lockfile without worktree_setup is named (#605)."""

from __future__ import annotations

from pathlib import Path

from obs_fixtures import git, project  # noqa: F401

from dkify import cli


def _doctor(capsys) -> str:
    capsys.readouterr()
    cli.main(["doctor"])
    return capsys.readouterr().out


def test_doctor_counts_attempt_refs_and_warns_past_the_threshold(project: Path, capsys) -> None:
    assert "attempt ref" not in _doctor(capsys)  # none: nothing said
    (project / "big.txt").write_bytes(__import__("os").urandom(50_000))  # incompressible
    git(project, "add", "big.txt")
    tree = git(project, "write-tree")
    git(project, "reset", "-q")
    commit = git(project, "commit-tree", tree, "-p", "HEAD", "-m", "attempt")
    for n in range(3):
        git(project, "update-ref", f"refs/dkify/attempts/r{n}/T00{n}", commit)
    out = _doctor(capsys)
    assert "3 attempt ref(s) under refs/dkify/attempts (" in out and "the oldest 0 day(s) old" in out
    assert any(f"({n}." in out for n in range(48, 52)) and " KB)" in out  # big.txt is reached only from the attempt refs
    assert "retention.attempt_refs_warn" not in out  # 3 <= 200
    (project / ".dk" / "config.toml").write_text('agents = ["claude"]\n[retention]\nattempt_refs_warn = 2\n')
    out = _doctor(capsys)
    assert "more than retention.attempt_refs_warn (2)" in out and "fix: `dkify report prune --landed`" in out


def _config(project: Path, extra: str = "") -> None:
    (project / ".dk" / "config.toml").write_text('agents = ["claude"]\n' + extra)


def test_doctor_names_a_lockfile_without_worktree_setup(project: Path, capsys) -> None:
    assert "worktree_setup" not in _doctor(capsys)
    (project / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
    out = _doctor(capsys)  # no worktree used here yet: an info line, not a finding
    assert "info   pnpm-lock.yaml but no [execution] worktree_setup" in out and "--offline" not in out
    assert 'dkify config set execution.worktree_setup "pnpm install --frozen-lockfile --prefer-offline"' in out
    assert "warn   pnpm-lock.yaml" not in out
    (project / ".dk" / "runs" / "20260101T000000-abcdef").mkdir(parents=True)
    (project / ".dk" / "runs" / "20260101T000000-abcdef" / "swarm.json").write_text("{}")
    assert "warn   pnpm-lock.yaml but no [execution] worktree_setup" in _doctor(capsys)  # a swarm ran here
    _config(project, '[execution]\nworktree_setup = "pnpm install --frozen-lockfile --prefer-offline"\n')
    assert "no [execution] worktree_setup" not in _doctor(capsys)
    (project / "pnpm-lock.yaml").unlink()
    (project / "package-lock.json").write_text("{}\n")
    _config(project)
    assert 'worktree_setup "npm ci --prefer-offline"' in _doctor(capsys)


def test_doctor_tells_yarn_berry_from_classic(project: Path, capsys) -> None:
    _config(project, '[build]\nmode = "lane"\n')  # lanes run in worktrees: a warning
    (project / "yarn.lock").write_text("# yarn lockfile v1\n")
    out = _doctor(capsys)
    assert "warn   yarn.lock" in out and 'worktree_setup "yarn install --frozen-lockfile"' in out
    (project / "package.json").write_text('{"packageManager": "yarn@4.5.0"}')
    assert 'worktree_setup "yarn install --immutable"' in _doctor(capsys)
    (project / "package.json").write_text('{"packageManager": "yarn@1.22.22"}')
    assert 'worktree_setup "yarn install --frozen-lockfile"' in _doctor(capsys)
    (project / ".yarnrc.yml").write_text("nodeLinker: node-modules\n")
    assert 'worktree_setup "yarn install --immutable"' in _doctor(capsys)


def test_doctor_warns_when_the_median_verify_outlasts_the_agents_tool_timeout(project: Path, capsys) -> None:  # #666
    from dkify import runlog

    for ms in (300_000, 50_000, 200_000):
        runlog.record_attempt(project, feature="001-demo", task="T001", outcome="done", verify_ms=ms, gates=[])
    out = _doctor(capsys)
    assert "the median `task verify` here takes 200s (3 attempts), over the agent's 120s shell-tool timeout" in out
    assert "verify_timeout_ms" in out and "[gates] lane" in out
    for _ in range(2):  # older attempts carry no verify_ms: their gates' time counts
        runlog.record_attempt(project, feature="001-demo", task="T001", outcome="done", gates=[{"name": "t", "ms": 5_000}])
    assert "median `task verify`" not in _doctor(capsys)  # median 50 s


def test_doctor_warns_when_the_gates_can_outlast_the_longest_shell_call(project: Path, capsys) -> None:  # #666
    assert "a shell call can wait" not in _doctor(capsys)
    _config(project, '[gates]\npreset = "none"\nextra = [{ name = "slow", run = "true", timeout_s = 900 }]\n')
    out = _doctor(capsys)
    assert "the gates' timeouts add up to 960s, past the 600s a shell call can wait" in out and "dkify task wait <T>" in out


def test_collected_attempt_info_keeps_size_count_and_warning_separate(project: Path, capsys) -> None:
    from dkify import doctor, emit
    import json

    git(project, "update-ref", "refs/dkify/attempts/r1/T001", "HEAD")
    _config(project, '[retention]\nattempt_refs_warn = 0\n')
    records = doctor.collect(project)
    [info] = [f for f in records if f.code == "doctor.attempt-refs"]
    [warning] = [f for f in records if f.code == "doctor.attempt-refs-excess"]
    assert info.severity == "info" and warning.severity == "warning"
    assert info.event["count"] == 1 and info.event["bytes"] == 0
    assert info.event["oldest_days"] == 0
    assert capsys.readouterr() == ("", "")
    emit.configure(json_mode=True, project=project)
    doctor.run(project)
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    [event] = [e for e in events if e["event"] == "doctor.attempt_refs"]
    assert event["count"] == 1 and event["bytes"] == 0 and event["oldest_days"] == 0
    assert event["code"] == "doctor.attempt-refs"


def test_doctor_reports_a_stale_lane_worktree(project: Path, capsys) -> None:
    """#922: a finished run's lane worktree is reported; a dirty one warns (doctor exits 1), a clean one is
    an info note with the same removal command, and neither is removed."""
    import json

    run = "20260101T000000-abcdef"
    wt = project / ".dk" / "runs" / run / "worktrees" / "T002"
    wt.parent.mkdir(parents=True)
    branch = f"dkify/wt/{run}-T002"
    git(project, "worktree", "add", "-q", str(wt), "-b", branch)
    (project / ".dk" / "runs" / run / "swarm.json").write_text(json.dumps(
        {"run": run, "feature": "001-auth", "wave": 1, "status": "merged", "tasks": ["T002"], "base": "HEAD"}))
    (project / ".dk" / "runs" / run / "board.jsonl").write_text(json.dumps(
        {"ts": "2026-01-01T00:00:00-0600", "task": "T002", "worktree": str(wt), "branch": branch,
         "status": "prepared"}) + "\n")
    from dkify import doctor

    [clean] = [f for f in doctor.collect(project) if f.code == "doctor.stale-worktree"]
    assert clean.severity == "info" and "(registered), 0 modified/untracked file(s)" in clean[1]
    assert f"`git -C {wt} status --short`, then `dkify swarm abort --run {run}`" in clean[2]
    assert wt.is_dir()  # reported, never removed

    (wt / "scratch.txt").write_text("dirty\n")
    [dirty] = [f for f in doctor.collect(project) if f.code == "doctor.stale-worktree"]
    assert dirty.severity == "warning" and "(registered), 1 modified/untracked file(s)" in dirty[1]
    assert f"dkify swarm abort --run {run}" in dirty[2] and wt.is_dir()
