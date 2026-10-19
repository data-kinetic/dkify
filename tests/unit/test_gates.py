from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from dkify import gates


@pytest.fixture(autouse=True)
def _own_dk_home(tmp_path_factory, monkeypatch):
    """Gates take slots under `<dk home>/gate-budget/` (DKOSPLAT-101): never the real ~/.dk. The grant this
    suite inherited, when it runs as a gate itself, must not count as a "smaller inherited value"."""
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path_factory.mktemp("dkhome")))
    monkeypatch.delenv("PYTEST_XDIST_AUTO_NUM_WORKERS", raising=False)


def names(gs: list[gates.Gate]) -> list[str]:
    return [g.name for g in gs]


def test_python_preset_adds_ruff_and_mypy_only_when_configured(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\n')
    assert names(gates.preset(tmp_path, "python")) == ["pytest"]
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\n[tool.ruff]\n[tool.mypy]\nstrict = true\n')
    gs = gates.preset(tmp_path, "python")
    assert names(gs) == ["ruff", "mypy", "pytest"]
    assert gs[0].changed_only == [".py"] and gs[1].changed_only == [".py"]
    pytest_gate = gs[2]
    assert pytest_gate.run == "pytest -x --verbosity=-1"
    assert pytest_gate.forbid_output == ["no tests ran", "collected 0 items"]
    (tmp_path / "uv.lock").write_text("")
    assert gates.preset(tmp_path, "python")[-1].run == "uv run pytest -x --verbosity=-1"


def test_uv_workspace_uses_the_projects_toolchain(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.uv.workspace]\nmembers = ["a"]\n[tool.ruff]\n')
    runs = [g.run for g in gates.preset(tmp_path, "uv-workspace")]
    assert runs == ["uv run --all-packages ruff check", "uv run --all-packages pytest -x --verbosity=-1"]


def test_node_preset_uses_detected_runner_and_tsconfig(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text("{}")
    (tmp_path / "pnpm-lock.yaml").write_text("")
    assert [g.run for g in gates.preset(tmp_path, "node")] == ["pnpm run lint --if-present", "pnpm test"]
    (tmp_path / "tsconfig.json").write_text("{}")
    assert "pnpm exec tsc --noEmit" in [g.run for g in gates.preset(tmp_path, "node")]


def test_go_rust_none_and_unknown(tmp_path: Path) -> None:
    assert [g.run for g in gates.preset(tmp_path, "go")] == ["go vet ./...", "go test ./..."]
    assert names(gates.preset(tmp_path, "rust")) == ["cargo-check", "cargo-test"]
    assert gates.preset(tmp_path, "none") == []
    with pytest.raises(gates.GateConfigError):
        gates.preset(tmp_path, "cobol")


def test_extra_gates_validated(tmp_path: Path) -> None:
    cfg = {"gates": {"preset": "none", "extra": [{"name": "e2e", "run": "true", "timeout_s": 5}]}}
    chosen, gs = gates.configured(tmp_path, cfg)
    assert chosen == "none" and gs[0].source == "extra" and gs[0].timeout_s == 5
    with pytest.raises(gates.GateConfigError, match="unknown key"):
        gates.configured(tmp_path, {"gates": {"preset": "none", "extra": [{"name": "a", "run": "x", "bogus": 1}]}})
    with pytest.raises(gates.GateConfigError, match="unique"):
        gates.configured(tmp_path, {"gates": {"preset": "none", "extra": [{"name": "a", "run": "x"}] * 2}})


def test_redact_before_cap() -> None:
    secret = "sk-ant-" + "a" * 40
    text = f"export OPENAI_API_KEY={secret}\nAuthorization: Bearer abcdefghijklmnopqrstuvwxyz\nghp_{'b' * 36}\n"
    clean = gates.redact(text)
    assert secret not in clean and "abcdefghijklmnop" not in clean and "bbbbbbbb" not in clean
    assert "OPENAI_API_KEY=[REDACTED]" in clean
    capped = gates.cap("H" * 1000 + "T" * 1000, 200)
    assert capped.startswith("H" * 100) and capped.endswith("T" * 100) and "bytes elided" in capped


def test_environment_signatures_are_named_only() -> None:
    assert gates.environment_signature("bash: ruff: command not found", 127)[0] == "tool_missing"
    assert gates.environment_signature("", 127)[0] == "tool_missing"
    assert gates.environment_signature("error: Failed to spawn: `ruff`", 2)[0] == "tool_missing"
    assert gates.environment_signature("AssertionError: assert 1 == 2", 1) is None
    # a test that asserts a 401 is the code's problem, not missing credentials
    assert gates.environment_signature("assert resp.status == 401 Unauthorized", 1) is None
    assert gates.environment_signature("HTTP 401 Unauthorized", 1, source="agent")[0] == "credentials"
    assert gates.environment_signature("429 Too Many Requests", 1, source="agent")[0] == "quota"


def _run(tmp_path: Path, gate: gates.Gate, changed: list[str] | None = None) -> gates.GateResult:
    return gates.run_one(tmp_path, gate, run_id="r1", changed=changed, env=gates.gate_env(tmp_path, {}), cfg={})


def test_outcomes_are_distinct(tmp_path: Path) -> None:
    assert _run(tmp_path, gates.Gate("ok", "echo 3 passed")).outcome == "pass"
    red = _run(tmp_path, gates.Gate("red", "sh -c 'echo boom; exit 1'"))
    assert red.outcome == "fail" and red.exit == 1
    gone = _run(tmp_path, gates.Gate("gone", "sh -c 'exit 127'"))
    assert gone.outcome == "unavailable" and gone.exit == 127
    slow = _run(tmp_path, gates.Gate("slow", "echo partial; sleep 5", timeout_s=1))
    assert slow.outcome == "timeout" and slow.exit == -1
    log = (tmp_path / slow.log).read_text()
    assert "partial" in log and "TIMEOUT after 1s" in log


def test_policies(tmp_path: Path) -> None:
    zero = _run(tmp_path, gates.Gate("t", "echo collected 0 items", forbid_output=["collected 0 items"]))
    assert zero.outcome == "fail" and "forbidden" in zero.reason
    few = _run(tmp_path, gates.Gate("t", "echo 1 passed", min_tests=2))
    assert few.outcome == "fail" and "at least 2" in few.reason
    skips = _run(tmp_path, gates.Gate("t", "echo '3 passed, 2 skipped'", max_skips=1))
    assert skips.outcome == "fail" and "skipped" in skips.reason
    assert _run(tmp_path, gates.Gate("t", "printf '\\033[32m2 passed\\033[0m'", min_tests=2)).passed


def test_policies_ignore_case_as_3x_did(tmp_path: Path) -> None:
    """dk-web-v3 (3.7.2 adoption, defect 8): 3.0 lower-cased the output and each pattern before matching. A gate
    ported unchanged from gates.yaml must still catch the other spelling."""
    found = _run(tmp_path, gates.Gate("t", "printf 'error: no tests found\\n'", forbid_output=["No tests found"]))
    assert found.outcome == "fail" and "forbidden 'No tests found'" in found.reason
    assert _run(tmp_path, gates.Gate("t", "echo '2 PASSED, 1 Skipped'", min_tests=2, max_skips=0)).outcome == "fail"
    assert _run(tmp_path, gates.Gate("t", "echo '2 PASSED'", min_tests=2)).passed


def test_changed_only_scoping(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("")
    (tmp_path / "b.md").write_text("")
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor/c.py").write_text("")
    gate = gates.Gate("lint", "echo checking", changed_only=[".py"])
    got = _run(tmp_path, gate, ["a.py", "b.md", "vendor/c.py", "deleted.py"])
    assert got.passed and "checking a.py" in (tmp_path / got.log).read_text()
    assert "vendor" not in (tmp_path / got.log).read_text()
    nothing = _run(tmp_path, gate, ["b.md"])
    assert nothing.passed and nothing.reason == "nothing to check" and nothing.log is None
    refused = _run(tmp_path, gate, None)
    assert refused.outcome == "fail" and "refusing green" in refused.reason


def test_gate_env_and_full_log(tmp_path: Path) -> None:
    gate = gates.Gate("env", "echo $DK_TASK_ID $DK_RUN_ID; echo token=supersecretvalue123 >&2")
    env = gates.gate_env(tmp_path, {"DK_TASK_ID": "T009", "DK_RUN_ID": "r1"}, {"PATH": "/usr/bin:/bin", "PYTHONPATH": "x"})
    assert "PYTHONPATH" not in env
    got = gates.run_one(tmp_path, gate, run_id="r1", changed=[], env=env, cfg={})
    log = (tmp_path / got.log).read_text()
    assert got.log == ".dk/runs/r1/gates/env.log"
    assert "T009 r1" in log and "supersecretvalue123" not in log and "===== stderr =====" in log


def test_run_all_stops_at_first_failure_and_preflights(tmp_path: Path) -> None:
    gs = [gates.Gate("a", "true"), gates.Gate("b", "false"), gates.Gate("c", "true")]
    got = gates.run_all(tmp_path, gs, run_id="r", changed=[], context={}, cfg={})
    assert [r.name for r in got] == ["a", "b"] and gates.verdict(got) == "fail"
    missing = gates.run_all(tmp_path, [gates.Gate("x", "true"), gates.Gate("y", "no-such-tool-dkify-xyz")],
                            run_id="r", changed=[], context={}, cfg={})
    assert [r.name for r in missing] == ["y"] and gates.verdict(missing) == "unavailable"


def test_working_changes_raises_when_git_fails(tmp_path: Path) -> None:
    with pytest.raises(gates.GitError):
        gates.working_changes(tmp_path)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "new.txt").write_text("x")
    with pytest.raises(gates.GitError):
        gates.working_changes(tmp_path, "HEAD")  # no commits yet: HEAD does not resolve


def test_record_shape() -> None:
    rec = gates.GateResult("pytest", "fail", 1, 12, ".dk/runs/r/gates/pytest.log", reason="pytest: exit 1").record()
    assert {"name", "exit", "passed", "ms", "log"} <= set(rec) and rec["passed"] is False
    json.dumps(rec)


def test_record_carries_the_redacted_command(tmp_path: Path) -> None:
    assert _run(tmp_path, gates.Gate("ok", "echo 3 passed")).record()["command"] == "echo 3 passed"
    assert _run(tmp_path, gates.Gate("red", "sh -c 'exit 1'")).record()["command"] == "sh -c 'exit 1'"
    gate = gates.Gate("lint", "echo checking", changed_only=[".py"])
    nothing = _run(tmp_path, gate, ["b.md"])
    assert nothing.reason == "nothing to check" and nothing.record()["command"] == "echo checking"
    gone = gates.run_all(tmp_path, [gates.Gate("y", "no-such-tool-dkify-xyz")], run_id="r", changed=[], context={}, cfg={})
    assert gone[0].outcome == "unavailable" and gone[0].record()["command"] == "no-such-tool-dkify-xyz"


def test_record_command_is_redacted(tmp_path: Path) -> None:
    rec = _run(tmp_path, gates.Gate("sec", "API_TOKEN=abcdef123456 true")).record()
    assert "abcdef123456" not in rec["command"] and "[REDACTED]" in rec["command"]
    key = "sk-ant-" + "a" * 40
    rec = gates.GateResult("k", "pass", 0, 1, None, command=f"curl -H 'x: {key}'").record()
    assert key not in rec["command"] and "[REDACTED]" in rec["command"]


def test_gate_result_event_carries_the_redacted_command(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from dkify import emit

    emit.configure(json_mode=True, project=None)
    try:
        gates.run_all(tmp_path, [gates.Gate("sec", "API_TOKEN=abcdef123456 true")], run_id="r", changed=[], context={}, cfg={})
    finally:
        emit.configure(json_mode=False, project=None)
    out = capsys.readouterr().out
    events = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
    ev = next(e for e in events if e.get("event") == "gate.result")
    assert "abcdef123456" not in out and "[REDACTED]" in ev["command"]


@pytest.mark.parametrize("addopts", ["", "-q", "-qq"])
def test_the_pytest_preset_counts_tests_whatever_the_repo_addopts(tmp_path: Path, addopts: str) -> None:
    """#515: under a repo's own `addopts = -q`, the preset's `pytest -x -q` ran at -qq, printed no
    "N passed" line, and failed min_tests on a green run. --verbosity=-1 sets the level outright."""
    import shutil

    (tmp_path / "pytest.ini").write_text(f"[pytest]\naddopts = {addopts}\n")
    (tmp_path / "test_x.py").write_text("def test_a():\n    pass\n")
    gate = gates.preset(tmp_path, "python")[-1]
    assert not shutil.which("uv") or gate.run.startswith(("pytest", "uv run"))
    gate = gates.Gate("pytest", gate.run.removeprefix("uv run "), 120, min_tests=1,
                      forbid_output=gate.forbid_output)  # this test's own pytest, not a uv-managed one
    result = gates.run_one(tmp_path, gate, run_id="t", changed=[], env=dict(__import__("os").environ), cfg={})
    assert result.passed, (result.reasons if hasattr(result, "reasons") else result)


def test_lane_gates_pick_named_gates_and_scope_them_to_changed_files() -> None:  # #666
    full = [gates.Gate("typecheck", "tsc"), gates.Gate("test", "pytest"), gates.Gate("build", "make")]
    assert gates.lane_gates({}, full) == full  # no [gates] lane: every gate
    picked = gates.lane_gates({"gates": {"lane": ["test:changed", "typecheck", "build:.py,.pyi"]}}, full)
    assert names(picked) == ["test", "typecheck", "build"]
    assert picked[0].changed_only is True and picked[1].changed_only is None and picked[2].changed_only == [".py", ".pyi"]
    assert full[1].changed_only is None  # the full set is untouched
    for bad in (["lint"], ["test:"]):
        with pytest.raises(gates.GateConfigError, match="no gate"):
            gates.lane_gates({"gates": {"lane": bad}}, full)


def test_verify_timeout_sums_the_gates_and_is_capped_at_the_tool_limit() -> None:  # #666
    two = [gates.Gate("a", "true", timeout_s=100), gates.Gate("b", "true", timeout_s=200)]
    assert gates.verify_timeout_ms({}, two) == 600_000  # the default budget wait (3600 s) alone passes the cap
    cfg = {"gates": {"budget_timeout_s": 30, "plugins": ["jev"], "plugin_timeout_s": 50, "teardown": "x",
                     "teardown_timeout_s": 10}}
    assert gates.verify_timeout_ms(cfg, two) == (100 + 200 + 30 + 50 + 10 + 60) * 1000
    assert gates.verify_timeout_ms({"gates": {"budget_timeout_s": 30}}, two) == 390_000
    assert gates.verify_timeout_ms({}, two, wait=False) == 360_000  # the run alone: under the cap, no warning
    assert gates.verify_timeout_ms({}, two * 3, wait=False) == 960_000  # over it: the brief and doctor say so


# --- dkify#708: HEAD took in the default branch and no full run of the gates has seen the merged tree ---

from _entries import env, git  # noqa: E402,F401
from dkify import paths, runlog  # noqa: E402

RED_T004 = pytest.mark.xfail(strict=True, raises=AttributeError,
                             reason="red until T004: gates.record_full and gates.merged_head do not exist")
FEATURE = "001-demo"
BASE_MOVED = ("NOT VERIFIED: HEAD took in origin/main at {fork} (a merge or a rebase) after the last run of every gate; "
              "run them on the committed head: `dkify gates run` on a clean tree")
RED_LINE = "NOT VERIFIED: gate both failed on {head} (both: exit 1); fix it, commit, then `dkify gates run`"


def stamp(n: int) -> str:
    return f"2026-10-18T10:00:{n:02d}+0000"


def add_commit(repo: Path, name: str) -> str:
    (repo / name).write_text(name + "\n")
    git(repo, "add", name)
    git(repo, "commit", "-qm", name)
    return git(repo, "rev-parse", "HEAD").strip()


def scene(env: Path, sub: str = "", own: int = 2) -> Path:
    """A clone `w` of a bare origin whose HEAD is main, on branch `feat` with `own` commits of its own, under
    `env/sub`."""
    env = env / sub
    env.mkdir(exist_ok=True)
    bare = env / "origin.git"
    git(env, "init", "-q", "--bare", "-b", "main", str(bare))
    repo = env / "w"
    git(env, "clone", "-q", str(bare), str(repo))
    add_commit(repo, "base.txt")
    git(repo, "branch", "-M", "main")
    git(repo, "push", "-q", "origin", "main")
    git(repo, "remote", "set-head", "origin", "main")
    git(repo, "switch", "-q", "-c", "feat")
    for i in range(own):
        add_commit(repo, f"own{i}.txt")
    return repo


def advance_main(repo: Path, name: str = "main1.txt") -> None:
    git(repo, "switch", "-q", "main")
    add_commit(repo, name)
    git(repo, "push", "-q", "origin", "main")
    git(repo, "switch", "-q", "feat")
    git(repo, "fetch", "-q", "origin")


def head(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD").strip()


def write_run(repo: Path, at: str, n: int, *, verdict: str = "pass", source: str = "gates run",
              feature: str | None = FEATURE, failed: str | None = None, reason: str | None = None) -> None:
    path = repo / ".dk" / "runs" / "full-gates.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as out:
        out.write(json.dumps({"ts": stamp(n), "head": at, "feature": feature, "source": source, "run_id": f"r{n}",
                              "verdict": verdict, "failed": failed, "reason": reason}) + "\n")


def write_attempt(repo: Path, commit: str, n: int, **extra) -> None:
    runlog.record_attempt(repo, feature=FEATURE, task=f"T{n:03d}", outcome="done", commit=commit, ts=stamp(n), **extra)


@RED_T004
def test_record_full_appends_one_line_per_run(env) -> None:
    repo = scene(env)
    green = [gates.GateResult("ruff", "pass", 0, 5, None), gates.GateResult("pytest", "pass", 0, 9, None)]
    red = [green[0], gates.GateResult("both", "fail", 1, 7, None, reason="both: exit 1")]
    gates.record_full(repo, green, head(repo), FEATURE, "gates run", "run-1")
    gates.record_full(repo, red, head(repo), FEATURE, "swarm merge", "run-2")
    path = repo / ".dk" / "runs" / gates.FULL_GATES
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert [set(r) for r in rows] == [{"ts", "head", "feature", "source", "run_id", "verdict", "failed", "reason"}] * 2
    assert rows[0]["head"] == head(repo) and rows[0]["feature"] == FEATURE and rows[0]["source"] == "gates run"
    assert (rows[0]["verdict"], rows[0]["failed"], rows[0]["reason"]) == ("pass", None, None)
    assert (rows[1]["verdict"], rows[1]["failed"], rows[1]["reason"]) == ("fail", "both", "both: exit 1")
    assert rows[1]["run_id"] == "run-2"
    with path.open("a") as out:
        out.write('{"ts": "2026-10-18T10:00:09+0000", "he')  # a torn line after a crash
    assert len(runlog.read_jsonl(path)) == 2


@RED_T004
def test_merged_head_rule_table(env) -> None:
    # 1: a fresh feature, records on its two task commits
    repo = scene(env)
    assert gates.merged_head(repo, FEATURE) is None  # 1b: no records at all
    write_attempt(repo, git(repo, "rev-parse", "HEAD~1").strip(), 1)
    write_attempt(repo, head(repo), 2)
    assert gates.merged_head(repo, FEATURE) is None
    # 2: main advanced, not merged
    advance_main(repo)
    assert gates.merged_head(repo, FEATURE) is None
    # 3: main merged in, only the old records
    git(repo, "merge", "-q", "--no-edit", "origin/main")
    fork = git(repo, "rev-parse", "origin/main").strip()[:12]
    assert gates.merged_head(repo, FEATURE) == BASE_MOVED.format(fork=fork)
    # 4: a full run on the merge commit
    write_run(repo, head(repo), 3)
    assert gates.merged_head(repo, FEATURE) is None
    # 5b: a hand commit with no new record raises nothing
    add_commit(repo, "hand.txt")
    assert gates.merged_head(repo, FEATURE) is None
    # 5: after 3, a task commit verified after the merge (fresh scene)
    repo = scene(env, "five")
    write_attempt(repo, head(repo), 1)
    advance_main(repo)
    git(repo, "merge", "-q", "--no-edit", "origin/main")
    assert gates.merged_head(repo, FEATURE) is not None
    write_attempt(repo, add_commit(repo, "after.txt"), 2)
    assert gates.merged_head(repo, FEATURE) is None
    # a verified attempt that ran lane gates only is not a full run
    write_attempt(repo, add_commit(repo, "lane.txt"), 3, lane_gates={"verdict": "pass"})
    write_attempt(repo, add_commit(repo, "lane2.txt"), 4, lane_gates={"verdict": "pass"})
    assert gates.merged_head(repo, FEATURE) is None  # the full-gate attempt at 2 still covers


@RED_T004
def test_merged_head_other_shapes_of_history(env) -> None:
    # 6: merge of a sibling branch, no new commit on main
    repo = scene(env, "a")
    write_attempt(repo, head(repo), 1)
    git(repo, "switch", "-q", "-c", "sibling")
    add_commit(repo, "sibling.txt")
    git(repo, "switch", "-q", "feat")
    git(repo, "merge", "-q", "--no-ff", "--no-edit", "sibling")
    assert gates.merged_head(repo, FEATURE) is None
    # 7: a lane-style --no-ff merge of a verified lane commit
    git(repo, "switch", "-q", "-c", "lane")
    write_attempt(repo, add_commit(repo, "lane.txt"), 2)
    git(repo, "switch", "-q", "feat")
    git(repo, "merge", "-q", "--no-ff", "--no-edit", "lane")
    assert gates.merged_head(repo, FEATURE) is None
    # 8 and 9: before and after a rebase onto the moved main, with the old record
    advance_main(repo)
    assert gates.merged_head(repo, FEATURE) is None
    git(repo, "rebase", "-q", "origin/main")
    assert gates.merged_head(repo, FEATURE) == BASE_MOVED.format(fork=git(repo, "rev-parse", "origin/main").strip()[:12])


@RED_T004
def test_merged_head_fast_forward_and_a_branch_inside_main(env) -> None:
    # 10: a branch with no commits of its own, fast-forwarded to main
    repo = scene(env, own=0)
    write_attempt(repo, head(repo), 1)
    advance_main(repo)
    git(repo, "merge", "-q", "--ff-only", "origin/main")
    assert gates.merged_head(repo, FEATURE) is None  # HEAD is an ancestor of origin/main


@RED_T004
def test_merged_head_red_run_is_named_and_the_newest_decides(env) -> None:
    repo = scene(env)
    write_attempt(repo, head(repo), 1)
    advance_main(repo)
    git(repo, "merge", "-q", "--no-edit", "origin/main")
    write_run(repo, head(repo), 2, verdict="fail", failed="both", reason="both: exit 1")
    assert gates.merged_head(repo, FEATURE) == RED_LINE.format(head=head(repo)[:12])
    write_run(repo, head(repo), 3, verdict="pass")
    assert gates.merged_head(repo, FEATURE) is None
    write_run(repo, head(repo), 4, verdict="timeout", failed="both", reason="both timed out after 180s (ran 180.0s)")
    assert gates.merged_head(repo, FEATURE) == RED_LINE.format(head=head(repo)[:12]).replace(
        "(both: exit 1)", "(both timed out after 180s (ran 180.0s))")


@RED_T004
def test_merged_head_ignores_a_red_swarm_run_and_undecisive_runs(env, monkeypatch) -> None:
    repo = scene(env)
    write_attempt(repo, head(repo), 1)
    advance_main(repo)
    git(repo, "merge", "-q", "--no-edit", "origin/main")
    moved = BASE_MOVED.format(fork=git(repo, "rev-parse", "origin/main").strip()[:12])
    write_run(repo, head(repo), 2, verdict="fail", source="swarm merge", failed="both", reason="both: exit 1")
    assert gates.merged_head(repo, FEATURE) is None  # a red swarm run is #666's to report
    write_run(repo, head(repo), 3, verdict="pass")
    write_run(repo, head(repo), 4, verdict="unavailable", failed="pytest", reason="pytest: environment fault")
    write_run(repo, head(repo), 5, verdict="interrupted", failed="pytest", reason="pytest: interrupted by SIGINT")
    assert gates.merged_head(repo, FEATURE) is None  # the newer undecisive runs do not undo the pass
    other = scene(env, "b")
    write_attempt(other, head(other), 1)
    advance_main(other)
    git(other, "merge", "-q", "--no-edit", "origin/main")
    write_run(other, head(other), 2, feature=None)  # a run with no feature never counts for one
    assert gates.merged_head(other, FEATURE) == BASE_MOVED.format(fork=git(other, "rev-parse", "origin/main").strip()[:12])
    assert moved.startswith("NOT VERIFIED: HEAD took in origin/main at ")


@RED_T004
def test_merged_head_without_a_default_branch_or_a_merge_base_or_runs(env, monkeypatch) -> None:
    repo = env / "solo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    add_commit(repo, "a.txt")
    write_attempt(repo, head(repo), 1)
    assert gates.merged_head(repo, FEATURE) is None  # no default branch: nothing to compare
    repo = scene(env, "c")
    write_attempt(repo, head(repo), 1)
    git(repo, "switch", "-q", "--orphan", "alien")
    git(repo, "rm", "-rfq", ".")
    add_commit(repo, "alien.txt")
    assert gates.merged_head(repo, FEATURE) is None  # unrelated histories: no merge base
    # no runs: no git call at all; with runs: at most four
    calls: list[tuple] = []
    real = paths.git

    def counted(root, *args, **kw):
        calls.append(args)
        return real(root, *args, **kw)

    monkeypatch.setattr(paths, "git", counted)
    fresh = scene(env, "d")
    assert gates.merged_head(fresh, FEATURE) is None and calls == []
    write_attempt(fresh, head(fresh), 1)
    advance_main(fresh)
    git(fresh, "merge", "-q", "--no-edit", "origin/main")
    calls.clear()
    assert gates.merged_head(fresh, FEATURE) is not None
    assert 0 < len(calls) <= 4, calls
