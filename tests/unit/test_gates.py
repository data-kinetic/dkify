from __future__ import annotations

import json
import os
import shutil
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
    monkeypatch.delenv("DK_GATE_SLOT_PID", raising=False)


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
    assert [g.run for g in gates.preset(tmp_path, "node")] == ["pnpm run --if-present lint", "pnpm test"]  # #727: after the script, pnpm 10 passes it on
    (tmp_path / "tsconfig.json").write_text("{}")
    assert "pnpm exec tsc --noEmit" in [g.run for g in gates.preset(tmp_path, "node")]


def test_preset_gates_ask_for_a_bounded_share_of_the_budget_and_extra_gates_for_their_own(tmp_path: Path) -> None:
    """#734: a preset gate without `workers` asked for every slot on the machine, so one pytest gate starved a 1-slot
    docs gate. Lint and typecheck now ask for 1, tests for min(4, budget); an extra gate keeps its own (unset = all)."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\n[tool.ruff]\n[tool.mypy]\n')
    extra = [{"name": "docs", "run": "true", "workers": 2}, {"name": "e2e", "run": "true"}]
    _, gs = gates.configured(tmp_path, {"gates": {"preset": "python", "budget": 9, "extra": extra}})
    assert {g.name: g.workers for g in gs} == {"ruff": 1, "mypy": 1, "pytest": 4, "docs": 2, "e2e": None}
    assert [g.workers for g in gates.configured(tmp_path, {"gates": {"preset": "python", "budget": 2}})[1]] == [1, 1, 2]
    for stack, serial, tests in (("node", "lint", "test"), ("go", "go-vet", "go-test"), ("rust", "cargo-check", "cargo-test")):
        by_name = {g.name: g.workers for g in gates.configured(tmp_path, {"gates": {"preset": stack, "budget": 8}})[1]}
        assert (by_name[serial], by_name[tests]) == (1, 4)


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


def _affected_repo(root: Path) -> Path:
    for rel in ("src/app/foo.py", "src/app/orphan.py", "tests/test_foo.py", "tests/conftest.py", "web/bar.ts",
                "web/bar.test.ts", "README.md"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text("x\n")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    return root


def test_affected_hands_the_test_gate_tests_only_and_runs_whole_when_a_change_has_none(tmp_path: Path) -> None:
    """#759 C2: `pytest:changed` handed pytest `src/app/foo.py` (0 collected, forbid_output) and failed a correct task."""
    root = _affected_repo(tmp_path)
    assert gates.affected(root, ["src/app/foo.py"]) == ["tests/test_foo.py"]
    assert gates.affected(root, ["tests/test_foo.py", "web/bar.ts"]) == ["tests/test_foo.py", "web/bar.test.ts"]
    (root / "src/app/new.py").write_text("x\n")
    (root / "tests/test_new.py").write_text("x\n")  # a task's new module and its new test, both untracked
    assert gates.affected(root, ["src/app/new.py", "tests/test_new.py"]) == ["tests/test_new.py"]
    for none_of_its_own in (["tests/conftest.py"], ["README.md"], ["src/app/foo.py", "src/app/orphan.py"], ["src/gone.py"]):
        assert gates.affected(root, none_of_its_own) is None, none_of_its_own  # the whole gate
    assert gates.affected(root, ["tests/test_deleted.py"]) == []  # only a deleted test: nothing to check
    lane = gates.lane_gates({"gates": {"lane": ["t:affected"]}}, [gates.Gate("t", "pytest")])
    assert lane[0].changed_only == "affected"


def test_an_affected_gate_runs_on_its_tests_or_whole(tmp_path: Path) -> None:
    root = _affected_repo(tmp_path)
    gate = gates.Gate("t", "echo ran", changed_only="affected")
    narrow = _run(root, gate, ["src/app/foo.py"])
    assert narrow.outcome == "pass" and narrow.record()["command"] == "echo ran tests/test_foo.py"
    assert _run(root, gate, ["tests/conftest.py"]).record()["command"] == "echo ran"  # whole: no file appended
    assert _run(root, gate, ["tests/test_gone.py"]).reason == "nothing to check"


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


def _fake_cache_tool(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tool: str, variable: str) -> None:
    """#877: a build tool that replays its cache ("FULL TURBO", exit 0) unless `variable` is `true`, then really runs
    and finds an error. Both variables are removed from the environment first, so the gate decides them."""
    bin_dir = tmp_path / "fakebin"
    bin_dir.mkdir()
    script = bin_dir / tool
    script.write_text(f'#!/bin/sh\nif [ "${variable}" = true ]; then echo "FAIL: a real run found an error"; exit 1; fi\n'
                      'echo "FULL TURBO (30 cached)"; exit 0\n')
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.delenv("TURBO_FORCE", raising=False)
    monkeypatch.delenv("NX_SKIP_NX_CACHE", raising=False)


def test_a_turbo_gate_does_not_pass_on_a_cache_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_cache_tool(tmp_path, monkeypatch, "turbo", "TURBO_FORCE")
    result = _run(tmp_path, gates.Gate("test", "turbo run test"))
    assert (result.outcome, result.exit) == ("fail", 1)


def test_an_nx_gate_does_not_pass_on_a_cache_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_cache_tool(tmp_path, monkeypatch, "nx", "NX_SKIP_NX_CACHE")
    result = _run(tmp_path, gates.Gate("test", "nx run-many -t test"))
    assert (result.outcome, result.exit) == ("fail", 1)


def test_an_inherited_cache_setting_is_overridden(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_cache_tool(tmp_path, monkeypatch, "turbo", "TURBO_FORCE")
    monkeypatch.setenv("TURBO_FORCE", "false")
    assert _run(tmp_path, gates.Gate("test", "turbo run test")).outcome == "fail"


def test_a_gate_can_turn_its_own_cache_back_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The control: a command's own assignment beats the environment, so a project opts back in where review sees it."""
    _fake_cache_tool(tmp_path, monkeypatch, "turbo", "TURBO_FORCE")
    assert _run(tmp_path, gates.Gate("test", "TURBO_FORCE=false turbo run test")).outcome == "pass"


def _fake_go(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """#877, Go's side: `go test` replays a cached pass ("(cached)", exit 0) unless GOFLAGS holds `-count=1` as an
    entry, then really runs and finds an error. An inherited GOFLAGS is removed first, so the gate decides it."""
    bin_dir = tmp_path / "fakebin"
    bin_dir.mkdir()
    script = bin_dir / "go"
    script.write_text('#!/bin/sh\ncase " $GOFLAGS " in *" -count=1 "*) echo "FAIL: a real run found an error"; exit 1;; esac\n'
                      'echo "ok  probe (cached)"; exit 0\n')
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.delenv("GOFLAGS", raising=False)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T006: gate_env does not add -count=1 to GOFLAGS")
def test_a_go_gate_does_not_pass_on_a_cached_test_result(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_go(tmp_path, monkeypatch)
    result = _run(tmp_path, gates.Gate("test", "go test ./..."))
    assert (result.outcome, result.exit) == ("fail", 1)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T006: gate_env does not add -count=1 to GOFLAGS")
def test_a_projects_own_goflags_are_kept(tmp_path: Path) -> None:
    env = gates.gate_env(tmp_path, {}, base={"GOFLAGS": "-mod=vendor"})
    assert env["GOFLAGS"] == "-mod=vendor -count=1"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T006: gate_env does not add -count=1 to GOFLAGS")
def test_a_real_go_test_is_not_replayed_from_its_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real tool, with its caches under tmp_path: one plain run warms Go's test cache, then the gate must rerun."""
    if shutil.which("go") is None:
        pytest.skip("go is not on PATH")
    module = tmp_path / "mod"
    module.mkdir()
    (module / "go.mod").write_text("module probe\n\ngo 1.21\n")
    (module / "probe_test.go").write_text('package probe\n\nimport "testing"\n\nfunc TestProbe(t *testing.T) {}\n')
    monkeypatch.delenv("GOFLAGS", raising=False)
    monkeypatch.setenv("GOCACHE", str(tmp_path / "gocache"))
    monkeypatch.setenv("GOPATH", str(tmp_path / "gopath"))
    monkeypatch.setenv("GOTOOLCHAIN", "local")
    warm = subprocess.run(["go", "test", "./..."], cwd=module, capture_output=True, text=True, timeout=600)
    assert warm.returncode == 0, warm.stdout + warm.stderr
    result = _run(module, gates.Gate("test", "go test ./..."))
    assert result.passed, result.tail
    assert "(cached)" not in (module / result.log).read_text()


def test_a_go_gate_can_turn_its_own_test_cache_back_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The control: `GOFLAGS=` in the command beats the environment, so a project opts back in where review sees it."""
    _fake_go(tmp_path, monkeypatch)
    assert _run(tmp_path, gates.Gate("test", "GOFLAGS= go test ./...")).outcome == "pass"


def test_run_all_stops_at_first_failure_and_preflights(tmp_path: Path) -> None:
    gs = [gates.Gate("a", "true"), gates.Gate("b", "false"), gates.Gate("c", "true")]
    got = gates.run_all(tmp_path, gs, run_id="r", changed=[], context={}, cfg={})
    assert [r.name for r in got] == ["a", "b"] and gates.verdict(got) == "fail"
    missing = gates.run_all(tmp_path, [gates.Gate("x", "true"), gates.Gate("y", "no-such-tool-dkify-xyz")],
                            run_id="r", changed=[], context={}, cfg={})
    assert [r.name for r in missing] == ["y"] and gates.verdict(missing) == "unavailable"


def test_preflight_never_looks_up_a_shell_builtin(tmp_path: Path) -> None:
    """`cd sub && pytest` was unavailable on Linux, where no `cd` is on PATH (CI of #744); an empty PATH proves it."""
    gs = [gates.Gate("g", "cd sub && pytest"), gates.Gate("e", "export X=1; pytest"), gates.Gate("m", "no-such-tool")]
    assert [r.name for r in gates.preflight(tmp_path, gs, env={"PATH": str(tmp_path)})] == ["m"]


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


def _git(root: Path, *argv: str) -> str:
    env = {**__import__("os").environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}
    return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@e", "-c", "commit.gpgsign=false", *argv],
                          cwd=root, capture_output=True, text=True, check=True, env=env).stdout.strip()


def _commit(root: Path, name: str) -> str:
    (root / name).write_text(name)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", name)
    return _git(root, "rev-parse", "HEAD")


def _full(root: Path, head: str, verdict: str = "pass", failed: str | None = None) -> None:
    gates.save_full(root, {"verdict": verdict, "failed": failed, "reason": failed and f"{failed}: exit 1",
                           "exit": failed and 1, "gates": [], "head": head})


def test_a_merge_of_the_default_branch_is_not_verified_until_a_green_full_run_contains_it(tmp_path: Path) -> None:  # #708
    _git(tmp_path, "init", "-q", "-b", "main")
    _commit(tmp_path, "base")
    _git(tmp_path, "switch", "-q", "-c", "feat")
    before = _commit(tmp_path, "feature")
    assert gates.merge_unverified(tmp_path) is None  # no merge of main: nothing to say
    _git(tmp_path, "switch", "-q", "main")
    _commit(tmp_path, "upstream")
    _git(tmp_path, "switch", "-q", "feat")
    _git(tmp_path, "-c", "user.name=T", "merge", "-q", "--no-edit", "main")
    merge = _git(tmp_path, "rev-parse", "HEAD")
    line = gates.merge_unverified(tmp_path)
    assert line and line.startswith(f"NOT VERIFIED: HEAD merges main ({merge[:12]})") and "dkify gates run" in line
    _full(tmp_path, before)  # green, but before the merge
    assert "no full gates have passed since" in gates.merge_unverified(tmp_path)
    _full(tmp_path, merge, "fail", "pytest")
    assert "are not green (fail): pytest" in gates.merge_unverified(tmp_path)  # a red run names the gate
    _full(tmp_path, merge)
    assert gates.merge_unverified(tmp_path) is None
    record = json.loads((tmp_path / ".dk/runs" / gates.FULL_RECORD).read_text())
    assert {"verdict", "reason", "failed", "exit", "gates", "head", "ts"} <= set(record)  # #666's shape, plus when
    _commit(tmp_path, "later")
    assert gates.merge_unverified(tmp_path) is None  # a green run on an ancestor that holds the merge still counts
    _git(tmp_path, "switch", "-q", "main")
    _git(tmp_path, "merge", "-q", "--no-ff", "--no-edit", "feat")  # main merging a feature is not the case
    (tmp_path / ".dk/runs" / gates.FULL_RECORD).unlink()
    assert gates.merge_unverified(tmp_path) is None
