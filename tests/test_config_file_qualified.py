"""`dkify config get/set/explain` for `gates.yaml` and `distributor.yaml` (brief item 3).

A `gates.` or `distributor.<routing|policy|routes|escalation_chain>.` prefix routes a key
to that file; every other key is config.yaml's, unchanged. `distributor.mode` and its
config.yaml siblings stay where they are — the routing rule is by the SECOND segment for
`distributor.`, and the test below pins the two namespaces as disjoint.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.config import qualified
from dkify.config.layered import effective
from dkify.config.registry import _DISTRIBUTOR, CONFIG_SCHEMA

runner = CliRunner()


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "uv-tools"))


def _dkd_modules() -> dict:
    return {n: m for n, m in sys.modules.items() if n == "dkd" or n.startswith("dkd.")}


@pytest.fixture(autouse=True)
def _restore_dkd_imports():
    """Several tests here plant a vendored dkd (stripped, or broken) and import it in
    process. Whatever `dkd` and `sys.path` looked like before the test is what the next
    test in this worker sees — `test_openrouter_roster` imports `dkd.config` directly."""
    modules, path = _dkd_modules(), list(sys.path)
    yield
    for name in _dkd_modules():
        del sys.modules[name]
    sys.modules.update(modules)
    sys.path[:] = path


@pytest.fixture
def project(tmp_path, scaffold_factory):
    return scaffold_factory(profile="full", agents=("claude",), distributor="on",
                            pre_init={"pyproject.toml": "[project]\nname = 'demo'\nversion = '0'\n"},
                            destination=tmp_path)


@pytest.fixture
def project_off(tmp_path, scaffold_factory):
    return scaffold_factory(profile="full", agents=("claude",), distributor="off",
                            pre_init={"pyproject.toml": "[project]\nname = 'demo'\nversion = '0'\n"},
                            destination=tmp_path)


def _comments(text: str) -> int:
    return sum(1 for line in text.splitlines() if line.lstrip().startswith("#"))


def _changed(before: str, after: str) -> list[tuple[str, str]]:
    old, new = before.splitlines(), after.splitlines()
    assert len(old) == len(new), after
    return [(a, b) for a, b in zip(old, new) if a != b]


def _invoke(*args: str):
    return runner.invoke(app, ["config", *args])


# ---------- the routing rule ----------

@pytest.mark.parametrize(
    "key, target, inner",
    [
        ("gates.reviewer.enabled", "gates", "reviewer.enabled"),
        ("gates.preset", "gates", "preset"),
        ("distributor.routing.mode", "distributor", "routing.mode"),
        ("distributor.policy.max_parallel", "distributor", "policy.max_parallel"),
        ("distributor.routes.by_task_kind.code", "distributor", "routes.by_task_kind.code"),
        ("distributor.escalation_chain.code", "distributor", "escalation_chain.code"),
    ],
)
def test_a_file_prefix_routes_to_that_file(key, target, inner):
    route = qualified.route(key)
    assert route is not None
    assert (route.target, route.key) == (target, inner)


@pytest.mark.parametrize(
    "key", ["distributor.mode", "distributor.prices_path", "distributor.config_path",
            "mesh.mode", "jev.mode", "name"],
)
def test_every_config_yaml_key_stays_unqualified(key):
    assert qualified.route(key) is None


def test_the_two_distributor_namespaces_cannot_collide():
    """config.yaml's `distributor:` block and distributor.yaml's sections share a prefix.
    The rule is sound only while no config.yaml key is named like a distributor.yaml
    section, and no config.yaml top-level key is called `gates`."""
    assert not set(_DISTRIBUTOR.fields) & set(qualified.DISTRIBUTOR_SECTIONS)
    assert "gates" not in CONFIG_SCHEMA.fields


# ---------- the acceptance check ----------

def test_acceptance_reviewer_and_max_parallel_round_trip_keep_comments_and_validate(project):
    gates = project / ".dk" / "gates.yaml"
    dist = project / ".dk" / "distributor.yaml"
    gates_before, dist_before = gates.read_text(), dist.read_text()

    result = _invoke("set", "gates.reviewer.enabled", "true")
    assert result.exit_code == 0, result.output
    assert ".dk/gates.yaml" in result.output
    result = _invoke("set", "distributor.policy.max_parallel", "2")
    assert result.exit_code == 0, result.output
    assert ".dk/distributor.yaml" in result.output

    gates_after, dist_after = gates.read_text(), dist.read_text()
    assert gates_after.startswith(gates_before)
    assert yaml.safe_load(gates_after)["reviewer"] == {"enabled": True}
    assert _changed(dist_before, dist_after) == [("  max_parallel: 4", "  max_parallel: 2")]
    assert _comments(gates_after) == _comments(gates_before)
    assert _comments(dist_after) == _comments(dist_before)

    assert _invoke("get", "gates.reviewer.enabled").output.strip() == "true"
    assert _invoke("get", "distributor.policy.max_parallel").output.strip() == "2"

    result = _invoke("validate")
    assert result.exit_code == 0, result.output
    assert ".dk/gates.yaml" in result.output
    assert ".dk/distributor.yaml" in result.output


def test_the_reviewer_agent_can_be_set_and_is_checked_against_known_agents(project):
    assert _invoke("set", "gates.reviewer.agent", "codex").exit_code == 0
    assert yaml.safe_load((project / ".dk/gates.yaml").read_text())["reviewer"]["agent"] == "codex"
    result = _invoke("set", "gates.reviewer.agent", "clade")
    assert result.exit_code == 1
    assert "claude" in result.output  # the closest match


# ---------- explain: file, line, allowed values ----------

def test_explain_a_gates_key_names_the_file_line_and_allowed_values(project):
    result = _invoke("explain", "gates.reviewer.enabled")
    assert result.exit_code == 0, result.output
    flat = " ".join(result.output.split())
    assert "packaged default" in flat
    assert ".dk/gates.yaml" in flat
    assert "true, false" in flat


def test_explain_a_distributor_yaml_key(project):
    result = _invoke("explain", "distributor.routing.mode")
    assert result.exit_code == 0, result.output
    flat = " ".join(result.output.split())
    assert "'static'" in flat
    assert ".dk/distributor.yaml:" in flat
    assert "static, leaderboard, hybrid" in flat


def test_explain_a_by_task_kind_key_lists_the_roster(project):
    result = _invoke("explain", "distributor.routes.by_task_kind.code")
    assert result.exit_code == 0, result.output
    flat = " ".join(result.output.split())
    assert "'mid'" in flat
    for alias in ("fast", "mid", "premium", "docs", "judge"):
        assert alias in flat


def test_explain_says_distributor_mode_is_config_yaml(project):
    result = _invoke("explain", "distributor.mode")
    assert result.exit_code == 0, result.output
    assert "file   .dk/config.yaml" in result.output


# ---------- the configured path, not a hard-coded one ----------

def test_distributor_keys_follow_distributor_config_path(project):
    dk = project / ".dk"
    (dk / "custom").mkdir()
    (dk / "distributor.yaml").rename(dk / "custom" / "dist.yaml")
    assert _invoke("set", "distributor.config_path", ".dk/custom/dist.yaml").exit_code == 0

    result = _invoke("set", "distributor.policy.max_parallel", "3")
    assert result.exit_code == 0, result.output
    assert ".dk/custom/dist.yaml" in result.output
    assert yaml.safe_load((dk / "custom" / "dist.yaml").read_text())["policy"]["max_parallel"] == 3
    assert not (dk / "distributor.yaml").exists()
    assert _invoke("get", "distributor.policy.max_parallel").output.strip() == "3"


def test_distributor_keys_without_a_distributor_yaml_say_how_to_get_one(project_off):
    result = _invoke("set", "distributor.policy.max_parallel", "2")
    assert result.exit_code == 1
    assert "dkify upgrade --distributor on" in " ".join(result.output.split())
    assert not (project_off / ".dk" / "distributor.yaml").exists()


# ---------- refusals ----------

@pytest.mark.parametrize(
    "key, value, needle",
    [
        ("distributor.routing.mode", "fastest", "static"),
        ("distributor.policy.max_parallel", "0", "at least 1"),
        ("distributor.policy.budget_usd_per_run", "0", "greater than 0"),
        ("distributor.routes.by_task_kind.bogus", "flash", "not a task kind"),
        ("distributor.routes.by_task_kind.code", "sonet", "mid"),
        ("distributor.escalation_chain.review", "[judge]", "not an implementer kind"),
        ("distributor.escalation_chain.code", "[flash, gpt]", "not a model alias"),
        # dkd's own loader refuses a reviewer alias on an implementer chain.
        ("distributor.escalation_chain.code", "[sonnet, judge]", "review/judge"),
        ("distributor.policy.auto_commit", "false", "config set supports"),
        ("gates.reviewer.enabled", "maybe", "true or false"),
        ("gates.nope", "1", "config set supports"),
        ("distributor.routes.by_task_kind.plan", "flash", "not a task kind"),
    ],
)
def test_a_bad_value_is_refused_and_nothing_is_written(project, key, value, needle):
    files = [project / ".dk" / "gates.yaml", project / ".dk" / "distributor.yaml"]
    before = [p.read_bytes() for p in files]
    result = _invoke("set", key, value)
    assert result.exit_code != 0, result.output
    assert needle in " ".join(result.output.split())
    assert [p.read_bytes() for p in files] == before


def test_budget_and_chain_and_route_writes(project):
    assert _invoke("set", "distributor.policy.budget_usd_per_run", "20").exit_code == 0
    assert _invoke("set", "distributor.escalation_chain.code", "[sonnet, opus, flash]").exit_code == 0
    assert _invoke("set", "distributor.routes.by_task_kind.docs", "flash").exit_code == 0
    assert _invoke("set", "distributor.routing.mode", "hybrid").exit_code == 0
    data = yaml.safe_load((project / ".dk" / "distributor.yaml").read_text())
    assert data["policy"]["budget_usd_per_run"] == 20
    assert data["escalation_chain"]["code"] == ["sonnet", "opus", "flash"]
    assert data["routes"]["by_task_kind"]["docs"] == "flash"
    assert data["routing"]["mode"] == "hybrid"
    assert _invoke("get", "distributor.escalation_chain.code").output.strip() == '["sonnet", "opus", "flash"]'
    assert _invoke("validate").exit_code == 0


def test_validate_fails_on_a_distributor_yaml_dkd_would_refuse(project):
    dist = project / ".dk" / "distributor.yaml"
    dist.write_text(dist.read_text().replace("default: mid", "default: nosuch"))
    result = _invoke("validate")
    assert result.exit_code == 1
    flat = " ".join(result.output.split())
    assert ".dk/distributor.yaml" in flat
    assert "nosuch" in flat


# ---------- gates.preset ----------

def _gate_names(root: Path) -> list[str]:
    return [g["name"] for g in effective("gates", root)["gates"]]


def test_the_scaffold_reads_as_the_python_preset(project):
    assert _invoke("get", "gates.preset").output.strip() == "python"


def test_a_preset_change_that_removes_gates_needs_force(project):
    gates = project / ".dk" / "gates.yaml"
    before = gates.read_bytes()
    result = _invoke("set", "gates.preset", "ts")
    assert result.exit_code == 1
    flat = " ".join(result.output.split())
    assert "--force" in flat
    for name in ("ruff", "mypy", "pytest"):
        assert name in flat
    assert gates.read_bytes() == before


def test_a_preset_keeps_jev_last_and_the_users_own_gates(project):
    gates = project / ".dk" / "gates.yaml"
    data = effective("gates", project)
    data["gates"].insert(1, {"name": "lint-docs", "command": "make lint-docs"})
    gates.write_text("# mine\n" + yaml.safe_dump({"_dk": {"schema": "dk.layered.v1", "mode": "sparse", "inherit": "none"}, **data}, sort_keys=False))

    result = _invoke("set", "gates.preset", "ts", "--force")
    assert result.exit_code == 0, result.output
    assert _gate_names(project) == ["eslint", "tsc", "vitest", "lint-docs", "jev"]
    assert _invoke("get", "gates.preset").output.strip() == "ts"
    text = gates.read_text()
    assert text.startswith("# mine\n")
    assert _invoke("validate", ".dk/gates.yaml").exit_code == 0

    result = _invoke("set", "gates.preset", "none", "--force")
    assert result.exit_code == 0, result.output
    assert _gate_names(project) == ["lint-docs", "jev"]
    assert _invoke("get", "gates.preset").output.strip() == "none"

    # Nothing to remove, so no --force needed. With no preset rows to replace, the new
    # ones go just ahead of `jev`.
    result = _invoke("set", "gates.preset", "go")
    assert result.exit_code == 0, result.output
    assert _gate_names(project) == ["lint-docs", "vet", "gotest", "jev"]


def test_a_preset_change_keeps_the_reviewer_block_and_its_comments(project):
    gates = project / ".dk" / "gates.yaml"
    gates.write_text(gates.read_text() + "# my reviewer choice\nreviewer:\n  enabled: true\n")
    before = gates.read_text()
    assert _invoke("set", "gates.preset", "go", "--force").exit_code == 0
    after = gates.read_text()
    assert "# my reviewer choice" in after
    assert effective("gates", project)["reviewer"]["enabled"] is True
    assert after.startswith(before.splitlines()[0] + "\n")
    assert yaml.safe_load(after)["_dk"]["inherit"] == "none"


def test_an_unknown_preset_is_refused(project):
    result = _invoke("set", "gates.preset", "rust", "--force")
    assert result.exit_code == 1
    assert "python, ts, go, none" in " ".join(result.output.split())


def test_explain_preset_lists_the_presets(project):
    result = _invoke("explain", "gates.preset")
    assert result.exit_code == 0, result.output
    flat = " ".join(result.output.split())
    assert "'python'" in flat
    assert "python, ts, go, none" in flat


def _template_gates() -> str:
    from dkify.scaffold.init import _find_templates_dir

    return (_find_templates_dir() / "scaffold" / "gates.yaml").read_text()


def _stub_block(text: str, header: str) -> list[dict]:
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if header in line) + 1
    block = []
    for line in lines[start:]:
        if line.strip().startswith("# ---") or not line.strip():
            break
        block.append(line.replace("# ", "", 1))
    return yaml.safe_load("\n".join(block))


def test_the_presets_are_the_stubs_the_scaffold_ships():
    """The presets are the template's own stubs; this pins them so the two cannot drift."""
    from dkify.pipeline.gate_presets import PRESETS

    text = _template_gates()
    shipped = [g for g in yaml.safe_load(text)["gates"] if g["name"] != "jev"]
    assert [dict(g) for g in PRESETS["python"]] == shipped
    assert [dict(g) for g in PRESETS["ts"]] == _stub_block(text, "--- TypeScript")
    assert [dict(g) for g in PRESETS["go"]] == _stub_block(text, "--- Go")
    assert PRESETS["none"] == ()


# ---------- upgrade: a written file is a user edit ----------

def test_a_set_file_is_kept_by_upgrade(project):
    gates = project / ".dk" / "gates.yaml"
    assert _invoke("set", "gates.reviewer.enabled", "true").exit_code == 0
    after_set = gates.read_bytes()

    result = runner.invoke(app, ["upgrade", "--check", "-v"])
    flat = " ".join(result.output.split())
    assert "~ .dk/gates.yaml" not in flat, result.output
    assert gates.read_bytes() == after_set

    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    assert gates.read_bytes() == after_set
    assert effective("gates", project)["reviewer"]["enabled"] is True
    assert runner.invoke(app, ["upgrade", "--check"]).exit_code == 0


# ---------- fix round 1: presets edit in place ----------

USER_GATES = """\
# header
gates:
  # my own gate
  - name: pre
    command: make pre
  - name: ruff
    command: "bash .dk/scripts/bash/gate-changed.sh ruff check"
    must_exit: 0
    timeout_s: 60
  - name: mypy
    command: "bash .dk/scripts/bash/gate-changed.sh mypy --strict"
    must_exit: 0
    timeout_s: 120
  # Unscoped on purpose: about pytest only.
  - name: pytest
    command: '"${DK_VENV:-.dk/.venv}/bin/pytest" -x -q'
    must_exit: 0
    timeout_s: 180
    min_tests: 1
    max_skips: 0  # raise explicitly
    forbid_output: ["no tests ran", "collected 0 items"]
  # jev comes last
  - name: jev
    command: "python3 .dk/scripts/typesafe/jev_gate.py"
    must_exit: 0
    timeout_s: 90
  # after jev, on purpose
  - name: post
    command: make post
"""


@pytest.mark.parametrize("user_file", [False, True])
def test_setting_the_current_preset_writes_nothing(project, user_file):
    gates = project / ".dk" / "gates.yaml"
    if user_file:
        gates.write_text(USER_GATES)
    before = gates.read_bytes()
    result = _invoke("set", "gates.preset", "python")
    assert result.exit_code == 0, result.output
    assert "already" in result.output
    assert gates.read_bytes() == before


def test_a_swap_on_the_scaffold_file_replaces_the_rows_where_they_sit(project):
    gates = project / ".dk" / "gates.yaml"
    before = gates.read_text()
    result = _invoke("set", "gates.preset", "go", "--force")
    assert result.exit_code == 0, result.output
    after = gates.read_text()
    assert _gate_names(project) == ["vet", "gotest", "jev"]
    # The sparse header is preserved and the effective gate order changes.
    assert after.startswith(before.splitlines()[0] + "\n")
    assert yaml.safe_load(after)["_dk"]["inherit"] == "none"
    assert "  - name: ruff" not in after
    assert _invoke("validate", ".dk/gates.yaml").exit_code == 0


def test_a_swap_keeps_user_gates_where_they_are_with_their_comments(project):
    gates = project / ".dk" / "gates.yaml"
    gates.write_text(USER_GATES)
    result = _invoke("set", "gates.preset", "ts", "--force")
    assert result.exit_code == 0, result.output
    after = gates.read_text()
    assert _gate_names(project) == ["pre", "eslint", "tsc", "vitest", "jev", "post"]
    assert "  # my own gate\n  - name: pre\n    command: make pre\n" in after
    assert after.endswith(USER_GATES[USER_GATES.index("  # jev comes last"):])
    assert "Unscoped on purpose" not in after
    assert after.startswith("# header\ngates:\n")


def test_a_swap_into_no_preset_rows_lands_ahead_of_jev_not_after_a_trailing_gate(project):
    gates = project / ".dk" / "gates.yaml"
    gates.write_text(USER_GATES)
    assert _invoke("set", "gates.preset", "none", "--force").exit_code == 0
    assert _gate_names(project) == ["pre", "jev", "post"]
    assert _invoke("set", "gates.preset", "go").exit_code == 0
    assert _gate_names(project) == ["pre", "vet", "gotest", "jev", "post"]


def test_a_swap_still_needs_force_for_a_customised_row(project):
    gates = project / ".dk" / "gates.yaml"
    before = gates.read_bytes()
    result = _invoke("set", "gates.preset", "go")
    assert result.exit_code == 1
    flat = " ".join(result.output.split())
    assert "--force" in flat
    assert "are not kept" not in flat
    assert gates.read_bytes() == before


# ---------- fix round 1: get refuses what set refuses ----------

@pytest.mark.parametrize(
    "key, needle",
    [
        ("distributor.routes.by_task_kind.plan", "not a task kind"),
        ("distributor.escalation_chain.bogus", "not an implementer kind"),
        ("distributor.policy.auto_commit", "config get supports"),
        ("gates.nope", "config get supports"),
    ],
)
def test_get_refuses_an_unknown_kind_or_key(project, key, needle):
    result = _invoke("get", key)
    assert result.exit_code == 1
    assert needle in " ".join(result.output.split())


def test_explain_names_its_own_verb(project):
    result = _invoke("explain", "distributor.policy.auto_commit")
    assert result.exit_code == 1
    assert "config explain supports" in " ".join(result.output.split())


# ---------- fix round 1: an old or broken vendored dkd ----------

def _vendored(root: Path, name: str) -> Path:
    import shutil
    from dkify.dkd_runtime import source_dir
    dst = root / ".dk/distributor/src/dkd"
    if not dst.exists():
        shutil.copytree(source_dir() / "src/dkd", dst)
    return dst / name


def _strip_to_pre_278(root: Path) -> None:
    """The vendored dkd before #278: no IMPLEMENTER_KINDS, no load_warnings."""
    tasks = _vendored(root, "tasks.py")
    text = tasks.read_text()
    text = "\n".join(l for l in text.splitlines() if not l.startswith("IMPLEMENTER_KINDS"))
    tasks.write_text(text + "\n")
    config = _vendored(root, "config.py")
    config.write_text("\n".join(
        l for l in config.read_text().splitlines()
        if "load_warnings: tuple" not in l and "load_warnings=tuple(" not in l
    ) + "\n")


def test_an_old_vendored_dkd_does_not_crash_validate_or_the_distributor_keys(project):
    _strip_to_pre_278(project)
    result = _invoke("validate")
    assert result.exit_code == 0, result.output
    assert "ok    .dk/distributor.yaml" in result.output
    result = _invoke("set", "distributor.escalation_chain.code", "[sonnet, opus]")
    assert result.exit_code == 0, result.output
    result = _invoke("explain", "distributor.escalation_chain.code")
    assert result.exit_code == 0, result.output
    assert "refactor" in result.output
    result = _invoke("set", "distributor.escalation_chain.review", "[flash]")
    assert result.exit_code == 1
    assert "not an implementer kind" in " ".join(result.output.split())


def test_a_broken_vendored_dkd_falls_back_to_the_packaged_copy_and_says_so(project):
    config = _vendored(project, "config.py")
    config.write_text(config.read_text() + "\ndef (:\n")
    result = _invoke("validate")
    assert result.exit_code == 0, result.output
    assert "Traceback" not in result.output
    assert "ok    .dk/distributor.yaml" in result.output
    assert "does not import" not in result.output
    assert _invoke("get", "distributor.policy.max_parallel").exit_code == 0


def test_when_no_dkd_loads_at_all_validate_reports_a_fail_row(project, monkeypatch, tmp_path_factory):
    config = _vendored(project, "config.py")
    config.write_text(config.read_text() + "\ndef (:\n")
    empty = tmp_path_factory.mktemp("no-templates")
    monkeypatch.setenv("DK_TEMPLATES_DIR", str(empty))
    result = _invoke("validate")
    assert result.exit_code == 1
    assert result.exception is None or isinstance(result.exception, SystemExit), result.exception
    assert "FAIL  .dk/distributor.yaml" in result.output


def test_a_failed_load_leaves_dkd_and_sys_path_as_it_found_them(project, monkeypatch, tmp_path_factory):
    """The both-broken case must not leave the tmp tree importable: a partial `dkd` in
    sys.modules, or the tree on sys.path, and the next `import dkd.config` in this
    process would be the broken copy."""
    config = _vendored(project, "config.py")
    config.write_text(config.read_text() + "\ndef (:\n")
    monkeypatch.setenv("DK_TEMPLATES_DIR", str(tmp_path_factory.mktemp("no-templates")))
    modules, path = _dkd_modules(), list(sys.path)

    assert _invoke("validate").exit_code == 1

    assert _dkd_modules() == modules
    assert sys.path == path
    tmp_tree = str(project / ".dk" / "distributor")
    assert not any(p.startswith(tmp_tree) for p in sys.path)

    # And a plain import never reaches this test's broken tree. (Which good copy it
    # does reach depends on what earlier tests in this worker loaded successfully —
    # a successful load stays loaded by design — so only the broken one is ruled out.)
    from dkify.scaffold.init import SCAFFOLD_DISTRIBUTOR_DIR

    monkeypatch.delenv("DK_TEMPLATES_DIR")
    from dkify.scaffold.init import _find_templates_dir

    shipped = (_find_templates_dir() / SCAFFOLD_DISTRIBUTOR_DIR / "src").resolve()
    for name in _dkd_modules():
        del sys.modules[name]
    if importlib.util.find_spec("dkd") is None:
        sys.path.insert(0, str(shipped))
    loaded = importlib.import_module("dkd.config")
    assert not Path(loaded.__file__).resolve().is_relative_to(Path(tmp_tree).resolve())


def test_a_successful_fallback_holds_no_module_from_the_broken_tree(project):
    config = _vendored(project, "config.py")
    config.write_text(config.read_text() + "\ndef (:\n")
    from dkify.distributor import dkd_config_modules

    modules = dkd_config_modules(project)
    assert modules.note is None
    tmp_tree = (project / ".dk" / "distributor").resolve()
    for name, module in _dkd_modules().items():
        file = getattr(module, "__file__", None)
        assert not (file and Path(file).resolve().is_relative_to(tmp_tree)), name


# --- provenance: what `explain` names is what actually supplied the value (#325 review) ---


def test_explain_names_an_env_override_of_a_gates_key_not_a_packaged_default(project, monkeypatch):
    from dkify.config.resolve import env_name

    monkeypatch.setenv(env_name("reviewer.enabled"), "true")
    found = qualified.lookup(qualified.route("gates.reviewer.enabled"), project, "explain")
    if found.layer == "file":
        pytest.skip("the gates file wins over the environment here; nothing to mislabel")
    assert found.layer == "env"
    assert "packaged default" not in found.source


def test_a_value_in_the_file_wins_even_when_its_line_cannot_be_found(project, monkeypatch):
    """`line_of` is best effort; missing a line must not turn the file's value into a
    fallback from somewhere else."""
    path = project / ".dk" / "distributor.yaml"
    raw = yaml.safe_load(path.read_text())
    raw.setdefault("routing", {})["mode"] = "hybrid"
    path.write_text(yaml.safe_dump(raw))
    monkeypatch.setattr(qualified, "line_of", lambda text, key: None)

    found = qualified.lookup(qualified.route("distributor.routing.mode"), project)

    assert found.value == "hybrid"
    assert found.layer == "file"
