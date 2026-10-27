"""A git worktree belongs to the DK-OS connection of its main checkout (the contract dkify and dkify-ops share).

The connection's root is the parent of `git rev-parse --path-format=absolute --git-common-dir`. Its marker,
`.dk/runs/ops/`, is read there and never copied into a worktree; a plugin still gets the worktree as
DK_PROJECT_ROOT (the task's files) and the main checkout as DK_CONNECTION_ROOT. A worktree of an unconnected
checkout stays unconnected. Before this, a task worktree read the marker at its own root, found none, and the
jev connector skipped the gate there (`no_api_key`), or judged it through OpenRouter, which D034 forbids for
a connected checkout.
"""

from __future__ import annotations

import json
import subprocess

import pytest

from _entries import Market, env, git, plugin_files, project, use_sources  # noqa: F401
from dkify import config, hooks, install, nudge, paths, swarm


@pytest.fixture
def worktree(project, tmp_path):
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "base")
    path = tmp_path / "wt"
    git(project, "worktree", "add", "-q", "-b", "task", str(path))
    return path.resolve()


def connect(root, **files) -> None:
    ops = root / config.OPS_DIR
    ops.mkdir(parents=True, exist_ok=True)
    for name, text in {"egress.json": "{}", **files}.items():
        (ops / name).write_text(text)


def test_the_connection_root_is_the_main_checkout_of_a_worktree(project, worktree, tmp_path):
    main = project.resolve()
    common = git(worktree, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    assert paths.connection_root(worktree) == main == paths.connection_root(main) and str(main / ".git") == common
    (worktree / "sub").mkdir()
    assert paths.connection_root(worktree / "sub") == main / "sub"  # a project below the checkout's top
    (tmp_path / "nogit").mkdir()
    assert paths.connection_root(tmp_path / "nogit") == tmp_path / "nogit"
    git(tmp_path, "clone", "-q", "--bare", str(main), "bare.git")
    git(tmp_path / "bare.git", "worktree", "add", "-q", str(tmp_path / "bare-wt"))
    assert paths.connection_root(tmp_path / "bare-wt") == tmp_path / "bare-wt"  # no main checkout to belong to
    git(worktree, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(tmp_path / "bare.git"), "mod")
    assert paths.connection_root(worktree / "mod") == worktree / "mod"  # a submodule: no commondir, not a worktree
    # A separate git dir is not a worktree either, whatever it is called: dkify-ops says so (git dir == common dir).
    (tmp_path / "elsewhere").mkdir()
    git(tmp_path, "init", "-q", f"--separate-git-dir={tmp_path / 'elsewhere' / '.git'}", "apart")
    assert git(tmp_path / "apart", "rev-parse", "--path-format=absolute", "--git-common-dir").strip() \
        == git(tmp_path / "apart", "rev-parse", "--path-format=absolute", "--git-dir").strip()
    assert paths.connection_root(tmp_path / "apart") == tmp_path / "apart"


def test_a_worktree_reads_the_server_config_and_locks_of_its_main_checkout(project, worktree):
    connect(project, **{"config.toml": '[guards]\nplan_gate = "feature"\n', "locks.json": '["guards.plan_gate"]'})
    (worktree / ".dk" / "config.local.toml").write_text('[guards]\nplan_gate = "off"\n')
    cfg, origin = config.load(worktree)
    assert config.get(cfg, "guards.plan_gate") == "feature" and origin["guards.plan_gate"] == "server (locked)"
    assert config.rejected_overrides(worktree) == [("guards.plan_gate", "local", "off", "feature")]
    assert not (worktree / config.OPS_DIR).exists()


def test_a_worktree_uses_its_main_checkouts_egress_and_never_openrouter(project, worktree, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")
    assert nudge.egress(worktree) is None  # unconnected: nothing to route through
    connect(project)
    shim = paths.dk_home() / "bin" / "dkify"
    shim.parent.mkdir(parents=True, exist_ok=True)
    reply = json.dumps({"base_url": "https://llm.dk-os.test/v1", "api_key": "sk-egress"})
    shim.write_text(f"#!/bin/sh\npwd -P > {shim}.cwd\necho '{reply}'\n")
    shim.chmod(0o755)
    eg = nudge.egress(worktree)
    assert eg is not None and eg["base_url"] == "https://llm.dk-os.test/v1"
    assert "OPENROUTER_API_KEY" not in nudge.child_env("claude", eg)
    assert (paths.dk_home() / "bin" / "dkify.cwd").read_text().strip() == str(project.resolve())


def test_a_worktree_session_brief_carries_its_main_checkouts_messages(project, worktree, monkeypatch):
    calls, real = [], subprocess.Popen
    monkeypatch.setattr(subprocess, "Popen", lambda argv, **kw: real(argv, **kw) if argv[0] == "git"
                        else calls.append((argv, kw)))  # git answers; dkify-ops is only recorded
    connect(project, **{"brief.json": json.dumps({"text": "Org notice: freeze."})})
    assert "Org notice: freeze." in hooks.ops_brief(worktree)
    hooks.ops_session(worktree, {"session_id": "s1"}, "start")
    [(argv, kw)] = calls
    assert argv[1:] == ["ops", "session-start", "s1"] and kw["cwd"] == worktree  # the session's own checkout


@pytest.fixture
def market(env, tmp_path):
    return Market(tmp_path / "market", visibility="private")


def test_a_plugin_in_a_worktree_gets_the_task_root_and_the_connection_root(project, market, monkeypatch, tmp_path):
    from dkify import proc

    market.release("demo", "plugin", plugin_files("demo", runtime=True), "1.0.0")
    use_sources(project, str(market.root))
    assert install.add(project, "plugin", "demo") == 0
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "base")
    wt = tmp_path / "wt"
    git(project, "worktree", "add", "-q", "-b", "task", str(wt))
    seen = []
    monkeypatch.setattr(proc, "run", lambda argv, cwd=None, env=None, **kw: seen.append(env) or (0, b"", b"", False))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or")
    for root in (project, wt.resolve()):
        assert install.plugin_exec(root, "demo", ["status"]) == 0
    main, task = seen
    assert main["DK_PROJECT_ROOT"] == main["DK_CONNECTION_ROOT"] == str(project.resolve())
    assert task["DK_PROJECT_ROOT"] == str(wt.resolve()) and task["DK_CONNECTION_ROOT"] == str(project.resolve())
    assert main["OPENROUTER_API_KEY"] == task["OPENROUTER_API_KEY"] == "sk-or"  # unconnected: the key is the plugin's
    connect(project)
    assert install.plugin_exec(wt.resolve(), "demo", ["gate"], stdin="{}") == (0, "")
    assert "OPENROUTER_API_KEY" not in seen[-1]  # connected (D034): no plugin reaches openrouter.ai, even with a key


def test_a_lane_mirror_never_copies_connection_state_into_the_lead(tmp_path):
    lead, lane = tmp_path / "lead", tmp_path / "lane"
    connect(lead, **{"config.toml": '[nudge]\nmode = "off"\n'})
    connect(lane, **{"egress.json": '{"stale": true}', "config.toml": '[nudge]\nmode = "suggest"\n'})
    (lane / ".dk/runs/20261027T100000-abc123").mkdir(parents=True)
    (lane / ".dk/runs/20261027T100000-abc123/spans.jsonl").write_text("{}\n")
    swarm.mirror(lead, {"run": "r1"}, "T001", lane)
    assert (lead / ".dk/runs/20261027T100000-abc123/spans.jsonl").is_file()  # the lane's run bundles still come back
    assert (lead / config.OPS_DIR / "egress.json").read_text() == "{}"
    assert (lead / config.OPS_DIR / "config.toml").read_text() == '[nudge]\nmode = "off"\n'
