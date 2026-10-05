"""`dkify harness verify`: checks a-e, the describe subprocess, the CLI (spec 015 US-3).

FR-023-FR-027, research R9, clarifications Q1, Q4, Q5. Every input is built with
`make_harness` and `fake_cli`; every "writes nothing" claim is a tree hash taken before
and after. [NOHRN] [NOLOG]
"""
from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from dkify.app_harness import verify as v
from dkify.cli import app
from dkify.scaffold import manifest as mf
from tests.app_harness_fixtures import fake_cli, make_harness

runner = CliRunner()
AGENTS = ("claude", "codex", "goose")


def _tree(root) -> tuple:
    """File contents AND directories: `tree_hash` sees files only, so an empty directory
    created by a "writes nothing" command would otherwise pass unnoticed."""
    ignore = mf.TREE_IGNORE + (".git",)
    dirs = sorted(p.relative_to(root).as_posix() for p in root.rglob("*")
                  if p.is_dir() and not set(p.relative_to(root).parts) & set(ignore))
    return mf.tree_hash(root, ignore=ignore), dirs


def _checks(report) -> dict:
    return {c.id: c for c in report.checks}


def _one(root, name="dataset"):
    reports = v.verify(root, name)
    assert [r.harness for r in reports] == [name]
    return _checks(reports[0])


def _invoke(argv: list[str]) -> str:
    """How a skill body spells the fake CLI's invocation (its argv, space-separated)."""
    return " ".join(argv)


def _project(scaffold_factory, tmp_path, *, commands=None, skills=None, agents=AGENTS,
             upgrade=True, **cli_kwargs):
    """A project with harness `dataset` whose CLI is a fake; rendered by one upgrade."""
    root = scaffold_factory(agents=agents)
    argv = fake_cli(tmp_path / "cli", commands=commands, **cli_kwargs)
    if callable(skills):
        skills = skills(argv)
    make_harness(root, "dataset", skills=skills, cli=argv)
    if upgrade:
        result = runner.invoke(app, ["upgrade"])
        assert result.exit_code == 0, result.output
    return root, argv


# ---------- T014: checks a-e ----------


def test_a_coherent_harness_passes_every_check_and_writes_nothing(scaffold_factory, tmp_path):
    root, _ = _project(
        scaffold_factory, tmp_path,
        commands=[{"name": "onboard"}, {"name": "catalog lint", "description": "Lint."}],
        skills=lambda argv: {
            "onboard": f"Run `{_invoke(argv)} onboard <dataset>` first.\n",
            "lint": f"```\n{_invoke(argv)} catalog lint ds1\n```\n",
        })
    store = root / ".dk/dkify.sqlite"
    before, had_store = _tree(root), store.exists()
    stamp = store.stat().st_mtime_ns if had_store else None
    checks = _one(root)
    assert {cid: c.status for cid, c in checks.items()} == {
        "a": "pass", "b": "pass", "c": "pass", "d": "pass", "e": "pass"}
    assert _tree(root) == before
    assert store.exists() == had_store
    assert (store.stat().st_mtime_ns if had_store else None) == stamp


def test_a_named_command_missing_from_describe_fails_d(scaffold_factory, tmp_path):
    root, _ = _project(scaffold_factory, tmp_path, commands=[{"name": "onboard"}],
                       skills=lambda argv: {"onboard": f"{_invoke(argv)} catalog lnt ds1\n"})
    d = _one(root)["d"]
    assert d.status == "fail"
    assert d.failures == ("skill onboard: 'catalog lnt ds1' is not in --describe",)


def test_the_longest_described_prefix_names_the_command(scaffold_factory, tmp_path):
    """`catalog` and `catalog lint` are both described; `catalog lint x` is `catalog lint`."""
    root, argv = _project(
        scaffold_factory, tmp_path,
        commands=[{"name": "catalog"}, {"name": "catalog lint"}],
        skills=lambda argv: {"onboard": f"'{_invoke(argv)}' catalog lint my-set --fix\n"})
    assert _one(root)["d"].status == "pass"
    assert v.named_commands(f"{_invoke(argv)} catalog lint my-set --fix", tuple(argv)) == [
        ["catalog", "lint", "my-set"]]
    assert v._matches(["catalog", "lint", "my-set"], [["catalog"], ["catalog", "lint"]]) == [
        "catalog", "lint"]


def test_an_invocation_followed_by_a_flag_names_nothing(scaffold_factory, tmp_path):
    root, _ = _project(scaffold_factory, tmp_path, commands=[],
                       skills=lambda argv: {"onboard": f"See `{_invoke(argv)} --help`.\n"})
    assert _one(root)["d"].status == "pass"


@pytest.mark.parametrize("kwargs, expected", [
    ({"stdout": "not json at all"}, "not JSON"),
    ({"contract": "dk.app-harness-cli.v9"}, "does not match dk.app-harness-cli.v1"),
    ({"exit_code": 3, "stderr": "database unreachable\n"}, "(exit 3); stderr: database unreachable"),
])
def test_a_broken_describe_fails_d_with_its_exit_code(scaffold_factory, tmp_path, kwargs,
                                                      expected):
    root, _ = _project(scaffold_factory, tmp_path, **kwargs)
    d = _one(root)["d"]
    assert d.status == "fail"
    assert len(d.failures) == 1 and expected in d.failures[0], d.failures


def test_stderr_is_cut_to_twenty_lines_and_redacted(scaffold_factory, tmp_path):
    secret = "sk-" + "a" * 24
    stderr = "".join(f"line {i}\n" for i in range(30)) + f"key {secret}\n"
    root, _ = _project(scaffold_factory, tmp_path, exit_code=1,
                       stderr=f"token {secret}\n" + stderr)
    failure = _one(root)["d"].failures[0]
    assert secret not in failure
    assert "line 18" in failure and "line 19" not in failure


SECRET = "sk-ant-api03-" + "Q" * 40


def test_a_token_straddling_the_cut_is_redacted_before_the_cut(scaffold_factory, tmp_path):
    """[NOLOG] Cut first, and the token's head is too short to be recognised."""
    pad = "x" * (v.STDERR_CHARS - 20)
    root, _ = _project(scaffold_factory, tmp_path, agents=("claude",), exit_code=1,
                       stderr=f"{pad} {SECRET}\n")
    failure = _one(root)["d"].failures[0]
    assert "QQQQQQ" not in failure and "sk-ant-api03-Q" not in failure
    assert v.clip(f"{pad} {SECRET}") == v.clip(f"{pad} {SECRET}")[:v.STDERR_CHARS]


def test_the_echoed_contract_value_is_redacted(scaffold_factory, tmp_path):
    root, _ = _project(scaffold_factory, tmp_path, agents=("claude",), contract=SECRET)
    failure = _one(root)["d"].failures[0]
    assert "does not match" in failure and "QQQQ" not in failure


def _script(tmp_path, body: str) -> list[str]:
    import sys
    import textwrap

    path = tmp_path / "cli.py"
    path.write_text(textwrap.dedent(body))
    return [sys.executable, str(path)]


def test_a_grandchild_in_its_own_session_cannot_stretch_the_timeout(scaffold_factory, tmp_path,
                                                                    monkeypatch):
    """It escapes the process group kill and holds stdout; verify must not wait on it."""
    import time

    monkeypatch.setattr(v, "DESCRIBE_TIMEOUT", 1)
    argv = _script(tmp_path, """
        import subprocess, sys, time
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(8)"],
                         start_new_session=True)
        time.sleep(30)
    """)
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset", cli=argv)
    started = time.monotonic()
    d = _one(root)["d"]
    assert time.monotonic() - started < 4
    assert d.failures == ("--describe --json timed out after 1s and was killed",)


def test_a_background_child_left_on_stdout_does_not_fail_a_good_describe(scaffold_factory,
                                                                        tmp_path, monkeypatch):
    import time

    monkeypatch.setattr(v, "DESCRIBE_TIMEOUT", 2)
    argv = _script(tmp_path, """
        import json, subprocess, sys
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])
        sys.stdout.write(json.dumps({"contract": "dk.app-harness-cli.v1", "commands": []}))
    """)
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset", cli=argv)
    started = time.monotonic()
    d = _one(root)["d"]
    assert time.monotonic() - started < 2
    assert d.status == "pass", d.failures


def test_a_cli_that_cannot_start_fails_d(scaffold_factory, tmp_path):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset", cli=[str(tmp_path / "no-such-tool")])
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    d = _one(root)["d"]
    assert d.status == "fail" and "could not start" in d.failures[0]


def test_a_hung_cli_is_killed_at_the_timeout(scaffold_factory, tmp_path, monkeypatch):
    monkeypatch.setattr(v, "DESCRIBE_TIMEOUT", 1)
    root, _ = _project(scaffold_factory, tmp_path, agents=("claude",), sleep=30)
    d = _one(root)["d"]
    assert d.status == "fail" and d.failures == (
        "--describe --json timed out after 1s and was killed",)


def test_the_describe_call_has_stdin_closed_and_runs_at_the_root(scaffold_factory, tmp_path,
                                                                 monkeypatch):
    seen = {}
    real = v.subprocess.Popen

    def spy(argv, **kwargs):
        seen.update(kwargs, argv=argv)
        return real(argv, **kwargs)

    root, argv = _project(scaffold_factory, tmp_path, agents=("claude",))
    monkeypatch.setattr(v.subprocess, "Popen", spy)
    _one(root)
    assert seen["argv"] == [*argv, "--describe", "--json"]
    assert seen["stdin"] is v.subprocess.DEVNULL and seen["cwd"] == root
    assert seen["start_new_session"] is True


def test_the_project_venv_is_removed_from_the_describe_env(tmp_path, monkeypatch):
    venv = tmp_path / ".dk/.venv"
    (venv / "bin").mkdir(parents=True)
    monkeypatch.setenv("VIRTUAL_ENV", str(venv))
    monkeypatch.setenv("PATH", f"{venv / 'bin'}:/usr/bin")
    env = v._clean_env(tmp_path)
    assert "VIRTUAL_ENV" not in env and env["PATH"] == "/usr/bin"
    monkeypatch.setenv("VIRTUAL_ENV", "/some/app/.venv")
    assert v._clean_env(tmp_path)["VIRTUAL_ENV"] == "/some/app/.venv"


def test_no_cli_block_makes_d_not_applicable(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset")
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    d = _one(root)["d"]
    assert (d.status, d.note) == ("n/a", "no cli block")


@pytest.mark.parametrize("body, token", [
    ("Ship it [Skip CI] now.\n", "[skip ci]"),
    ("Commit with:\n\n  Skip-Checks: true\n", "Skip-Checks: true"),
    ("***no_ci***\n", "***NO_CI***"),
])
def test_a_ci_skip_token_in_a_render_fails_e(scaffold_factory, body, token):
    root = scaffold_factory(agents=AGENTS)
    make_harness(root, "dataset", skills={"onboard": body})
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    e = _one(root)["e"]
    assert e.status == "fail"
    assert len(e.failures) == 3
    assert all(repr(token) in f for f in e.failures)
    assert {f.split(" contains ")[0] for f in e.failures} == {
        ".claude/skills/dataset-onboard/SKILL.md", ".codex/skills/dataset-onboard/SKILL.md",
        ".goose/recipes/dataset-onboard.yaml"}


def test_an_invalid_harness_fails_a_and_skips_c(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset", skills={"onboard": {"description": None}},
                 extra={"lanes": 1})
    checks = _one(root)
    assert checks["a"].status == "fail"
    assert any("lanes" in f for f in checks["a"].failures)
    assert any("skills[0].source" in f for f in checks["a"].failures)
    assert checks["b"].status == "pass"
    assert checks["c"].status == "n/a"
    assert checks["d"].status == "n/a"


def test_an_invalid_harness_still_runs_its_cli_check(scaffold_factory, tmp_path):
    """(a) failing does not hide (d): every failing check is reported."""
    root = scaffold_factory(agents=("claude",))
    argv = fake_cli(tmp_path / "cli", commands=[])
    make_harness(root, "dataset", cli=argv, extra={"lanes": 1},
                 skills={"onboard": f"{_invoke(argv)} ghost\n"})
    checks = _one(root)
    assert checks["a"].status == "fail"
    assert checks["d"].failures == ("skill onboard: 'ghost' is not in --describe",)


def test_a_collision_fails_a_naming_both_owners(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "data", skills={"set-onboard": "x\n"})
    make_harness(root, "data-set", skills={"onboard": "y\n"})
    for name in ("data", "data-set"):
        a = _one(root, name)["a"]
        assert a.status == "fail"
        assert any("app:data" in f and "app:data-set" in f for f in a.failures), a.failures


def test_an_unmet_requires_fails_b(scaffold_factory, monkeypatch):
    import dkify

    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset", extra={"requires": {"dkify": ">=3.1,<4"}})
    monkeypatch.setattr(dkify, "__version__", "3.0.2")
    b = _one(root)["b"]
    assert b.status == "fail"
    assert b.failures == ("harness dataset: requires.dkify: requires dkify >=3.1,<4, "
                          "but this is dkify 3.0.2",)


def test_an_unparsable_range_makes_b_not_applicable(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset", extra={"requires": {"dkify": "three point one"}})
    checks = _one(root)
    assert checks["a"].status == "fail" and checks["b"].status == "n/a"


# ---------- (c): disk == recorded == a fresh render (clarification Q1) ----------


def test_an_unrendered_harness_fails_c_as_missing(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset")
    c = _one(root)["c"]
    assert c.failures == ("missing: .claude/skills/dataset-onboard/SKILL.md",)


def test_a_hand_edited_render_fails_c_though_upgrade_check_passes(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset")
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    render = root / ".claude/skills/dataset-onboard/SKILL.md"
    render.write_text(render.read_text() + "local note\n")
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0
    assert _one(root)["c"].failures == (
        "locally modified: .claude/skills/dataset-onboard/SKILL.md",)


def test_a_stale_render_fails_c_even_when_source_sha256_claims_freshness(scaffold_factory):
    """The row's `source_sha256` is not evidence: verify renders the source afresh."""
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset")
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    source = root / "harness/dataset/skills/onboard/SKILL.md"
    source.write_text(source.read_text() + "A new step.\n")
    manifest = mf.load(root)
    rel = ".claude/skills/dataset-onboard/SKILL.md"
    manifest.entries[rel].source_sha256 = mf.sha256_file(source)
    mf.save(root, manifest, dkify_version=manifest.dkify_version)
    assert _one(root)["c"].failures == (f"stale: {rel} differs from a fresh render of its source",)


def test_a_removed_skill_fails_c_as_a_would_be_prune(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset", skills={"onboard": "a\n", "retire": "b\n"})
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    make_harness(root, "dataset", skills={"onboard": "a\n"})
    assert _one(root)["c"].failures == (
        "would prune: .claude/skills/dataset-retire/SKILL.md is no longer rendered",)


def test_a_vanished_owner_is_verified_by_c_only(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset", skills={"onboard": "a\n", "retire": "b\n"})
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    edited = root / ".claude/skills/dataset-retire/SKILL.md"
    edited.write_text("mine\n")
    (root / "harness/dataset/harness.yaml").unlink()
    reports = v.verify(root)
    assert [(r.harness, r.vanished) for r in reports] == [("dataset", True)]
    checks = _checks(reports[0])
    assert [checks[c].status for c in "abde"] == ["n/a"] * 4
    assert checks["c"].failures == (
        "would prune: .claude/skills/dataset-onboard/SKILL.md is no longer rendered",
        "kept orphan: .claude/skills/dataset-retire/SKILL.md is edited and no longer rendered",
    )


# ---------- usage errors (exit 2) ----------


def test_usage_errors(scaffold_factory, tmp_path):
    with pytest.raises(v.VerifyUsageError, match="not a dkify project"):
        v.verify(tmp_path)
    root = scaffold_factory(agents=("claude",))
    with pytest.raises(v.VerifyUsageError, match="'nope' is not a harness"):
        v.verify(root, "nope")
    assert v.verify(root) == []
    (root / ".dk/manifest.json").write_text("{not json")
    with pytest.raises(v.VerifyUsageError, match="unreadable"):
        v.verify(root)
    (root / ".dk/manifest.json").write_text(json.dumps({"schema": 99, "entries": {}}))
    with pytest.raises(v.VerifyUsageError, match="newer dkify"):
        v.verify(root)


def test_an_invalid_sources_row_is_a_usage_error_not_an_empty_manifest(scaffold_factory):
    """Spec 016 review: an untrusted `sources` row used to read as "no app: owner"."""
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset")
    manifest = root / ".dk/manifest.json"
    raw = json.loads(manifest.read_text())
    raw["schema"] = 2
    raw["sources"] = {"plugin:echo": {"ref": "echo--v1.0.0", "sha": "0" * 40,
                                      "content_hash": "sha256:" + "1" * 64,
                                      "source": "data-kinetic/dkify-plugins", "visibility": "org"}}
    manifest.write_text(json.dumps(raw))
    before = manifest.read_bytes()
    with pytest.raises(v.VerifyUsageError, match="sources.plugin:echo.visibility"):
        v.verify(root)
    result = _cli([])
    assert result.exit_code == 2, result.output
    assert "sources.plugin:echo.visibility" in " ".join(result.output.split())
    assert manifest.read_bytes() == before


def test_the_check_ids_match_the_contract():
    assert [c for c, _ in v.CHECKS] == ["a", "b", "c", "d", "e"]
    assert v.DESCRIBE_TIMEOUT == 60


# ---------- T015: `dkify harness verify [NAME] [--json]` ----------


def _cli(argv):
    return runner.invoke(app, ["harness", "verify", *argv])


def test_the_command_exits_0_on_a_coherent_harness_and_writes_nothing(scaffold_factory,
                                                                     tmp_path):
    root, _ = _project(scaffold_factory, tmp_path, commands=[{"name": "onboard"}],
                       skills=lambda argv: {"onboard": f"{_invoke(argv)} onboard x\n"})
    before = _tree(root)
    for argv in ([], ["dataset"], ["--json"]):
        result = _cli(argv)
        assert result.exit_code == 0, result.output
    assert _tree(root) == before
    lines = _cli(["dataset"]).output.splitlines()
    assert lines == ["dataset", "  ✓ a schema", "  ✓ b requires", "  ✓ c renders",
                     "  ✓ d cli", "  ✓ e ci-skip", "dataset: 0 of 5 checks failed"]


def test_the_command_exits_1_on_any_failed_check(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset", skills={"onboard": "Ship [skip ci].\n"})
    before = _tree(root)
    result = _cli([])
    assert result.exit_code == 1, result.output
    assert "  ✗ c renders: missing: .claude/skills/dataset-onboard/SKILL.md" in result.output
    assert "  - d cli: n/a (no cli block)" in result.output
    assert result.output.rstrip().endswith("dataset: 1 of 5 checks failed")
    assert _tree(root) == before


def test_json_output_is_one_verify_document(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset")
    result = _cli(["--json"])
    assert result.exit_code == 1
    doc = json.loads(result.output)
    assert doc["schema"] == "dk.harness-verify.v1"
    [report] = doc["harnesses"]
    assert report["harness"] == "dataset" and report["vanished"] is False
    assert [(c["id"], c["status"]) for c in report["checks"]] == [
        ("a", "pass"), ("b", "pass"), ("c", "fail"), ("d", "n/a"), ("e", "pass")]


def test_the_command_verifies_a_vanished_owner(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset")
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    (root / "harness/dataset/harness.yaml").unlink()
    before = _tree(root)
    for argv in ([], ["dataset"]):
        result = _cli(argv)
        assert result.exit_code == 1, result.output
        assert "dataset (removed: harness.yaml is gone)" in result.output
        assert "would prune: .claude/skills/dataset-onboard/SKILL.md" in result.output
    assert _tree(root) == before


def test_the_command_exits_2_when_it_cannot_run(scaffold_factory, tmp_path, monkeypatch):
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset")
    unknown = _cli(["nope"])
    assert unknown.exit_code == 2 and "'nope' is not a harness" in unknown.output
    manifest = root / ".dk/manifest.json"
    original = manifest.read_bytes()
    manifest.write_text("{corrupt")
    assert _cli([]).exit_code == 2
    manifest.write_text(json.dumps({"schema": 99, "entries": {}}))
    assert _cli(["dataset"]).exit_code == 2
    manifest.write_bytes(original)
    bare = tmp_path / "bare"
    bare.mkdir()
    monkeypatch.chdir(bare)
    result = _cli([])
    assert result.exit_code == 2 and "not a dkify project" in result.output
    assert list(bare.iterdir()) == []


@pytest.mark.parametrize("ai", [[], ["gemini"]])
def test_no_supported_agent_is_a_usage_error(scaffold_factory, ai):
    """Mirrors upgrade's refusal: with no agent there is nothing to verify."""
    import yaml

    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset")
    config = root / ".dk/config.yaml"
    doc = yaml.safe_load(config.read_text())
    doc["ai"] = ai
    config.write_text(yaml.safe_dump(doc, sort_keys=False))
    result = _cli(["dataset"])
    assert result.exit_code == 2, result.output
    assert "no supported agent" in result.output


def test_verify_never_refreshes_the_catalogue(scaffold_factory, monkeypatch):
    """With a key set and a stale snapshot, `harness` is exempt from the network refresh."""
    from dkify.config import refresh

    # Scaffold BEFORE the stubs. `init` is not exempt from the refresh, so on a cold scaffold
    # cache it makes the very fetch this test forbids, and `calls` would record the fixture's
    # `init`, not `harness verify` (DKOSPLAT-91; the same ordering as #498).
    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset")
    calls = []

    def fetch(**kwargs):
        calls.append(kwargs)
        raise AssertionError("network")

    monkeypatch.delenv("DK_NO_REFRESH", raising=False)  # conftest turns refresh off
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-" + "x" * 30)
    monkeypatch.setattr(refresh, "settings", lambda root=None: (True, 0))
    monkeypatch.setattr(refresh, "snapshot_age", lambda: None)
    monkeypatch.setattr(refresh, "fetch", fetch)
    for argv in ([], ["dataset"], ["--json"]):
        _cli(argv)
    assert calls == []
    # The stubs are live: a command that is not exempt does try to fetch.
    runner.invoke(app, ["profile", "show"])
    assert len(calls) == 1


def test_a_project_without_harnesses_verifies_nothing_and_exits_0(scaffold_factory):
    root = scaffold_factory(agents=("claude",))
    before = _tree(root)
    result = _cli([])
    assert result.exit_code == 0, result.output
    assert "No harness" in result.output
    assert _tree(root) == before


# ---------- T018: US-6, `harness verify` enforces `requires.dkify` (FR-021) ----------


def _require(root, dkify_range: str) -> None:
    import yaml

    path = root / "harness/dataset/harness.yaml"
    doc = yaml.safe_load(path.read_text())
    doc["requires"]["dkify"] = dkify_range
    path.write_text(yaml.safe_dump(doc, sort_keys=False))


def test_verify_fails_an_unmet_requires_and_writes_nothing(scaffold_factory, monkeypatch):
    import dkify

    root = scaffold_factory(agents=AGENTS)
    make_harness(root, "dataset")
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    _require(root, ">=3.1,<4")
    # The project is pinned to the dkify that runs it, so the installed wheel's pin check
    # (which refuses a mismatch before any command runs) lets verify reach check (b).
    import yaml

    config = root / ".dk/config.yaml"
    doc = yaml.safe_load(config.read_text())
    doc["version"] = "3.0.2"
    config.write_text(yaml.safe_dump(doc, sort_keys=False))
    monkeypatch.setattr(dkify, "__version__", "3.0.2")
    before = _tree(root)
    result = _cli(["dataset"])
    assert result.exit_code == 1, result.output
    assert ("  ✗ b requires: harness dataset: requires.dkify: requires dkify >=3.1,<4, "
            "but this is dkify 3.0.2") in result.output
    assert "dataset: 1 of 5 checks failed" in result.output
    assert _tree(root) == before


@pytest.mark.parametrize("dkify_range, status", [(">=3.1", "fail"), (">=3.1.0rc1", "pass")])
def test_verify_applies_prerelease_semantics(scaffold_factory, monkeypatch, dkify_range, status):
    import dkify

    root = scaffold_factory(agents=("claude",))
    make_harness(root, "dataset")
    _require(root, dkify_range)
    monkeypatch.setattr(dkify, "__version__", "3.1.0rc1")
    assert _one(root)["b"].status == status
