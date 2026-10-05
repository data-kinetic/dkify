"""A key dkify scaffolded itself must not stop the project it scaffolded (DKOSPLAT-92). [NOLOG]

`templates/scaffold/gates.yaml` wrote `reviewer.prompt_template` from 187e1448
(2026-08-29) until 4556d5c1 (2026-09-11). Nothing ever read it. When 009 typed the file,
D104 turned the undeclared key into an error, so `dkify implement` refused every project
enrolled in that window:

    GateConfigError: .dk/gates.yaml: reviewer.prompt_template: is not a declared key; ...

The two fixtures are those templates byte for byte (`git show <sha>:templates/scaffold/
gates.yaml`): 187e1448 carries the key with an inline comment, c1cf14d1 (2026-09-09) with
an "Inert today" comment above it. Each must load, with one warning naming what was
removed, where, and that it is safe to delete. `doctor` must report it and `upgrade` must
delete it. A key nobody ever declared must still fail loudly.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app
from dkify.config import load as config_load
import sys
from dkify.config.types import Context, Field, Mapping, Retired, Str, Where
from dkify.pipeline.gates import GateConfigError, load_gates
from dkify.pipeline.reviewer import ReviewerConfigError, select_reviewer

runner = CliRunner()

FIXTURES = Path(__file__).resolve().parent / "fixtures"
LEGACY = {
    "187e1448": FIXTURES / "gates-187e1448.yaml",
    "c1cf14d1": FIXTURES / "gates-c1cf14d1.yaml",
}
GATES = ".dk/gates.yaml"
DEAD_END = "is not a declared key"


@pytest.fixture(autouse=True)
def _fresh_process(monkeypatch, tmp_path):
    """The warning is once per process; give each test a process of its own."""
    monkeypatch.setattr(sys.modules["dkify.config.resolve"], "_ANNOUNCED", set())
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "uv-tools"))


def _project(root: Path, fixture: str) -> Path:
    path = root / GATES
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(LEGACY[fixture].read_bytes())
    return path


def _warnings(stderr: str) -> list[str]:
    return [line for line in stderr.splitlines() if "prompt_template" in line]


# ---------- the fixtures are what dkify shipped ----------

def test_the_fixtures_still_carry_the_line_this_is_about():
    """A fixture that lost the key would make every test below pass for nothing."""
    for fixture in LEGACY.values():
        reviewer = yaml.safe_load(fixture.read_text())["reviewer"]
        assert reviewer["prompt_template"] == ".dk/templates/reviewer-prompt.md"
        assert "schema" not in reviewer


# ---------- the loader ----------

@pytest.mark.parametrize("fixture", sorted(LEGACY))
def test_a_2026_08_scaffold_runs_its_gates_with_one_warning(tmp_path, capsys, fixture):
    _project(tmp_path, fixture)

    gates = load_gates(tmp_path)
    load_gates(tmp_path)  # implement loads the file more than once per run

    assert [g.name for g in gates] == ["ruff", "mypy", "pytest"]
    err = capsys.readouterr().err
    assert DEAD_END not in err
    [line] = _warnings(err)
    assert line.startswith("dkify: warning: ")
    assert "reviewer.prompt_template" in line
    assert "4556d5c1" in line
    assert "safe to delete" in line


@pytest.mark.parametrize("fixture", sorted(LEGACY))
def test_the_reviewer_reads_the_same_file_and_stays_off(tmp_path, capsys, fixture):
    """`enabled: true` without `schema: dk.reviewer.v1` was never consent (4556d5c1)."""
    _project(tmp_path, fixture)

    config = select_reviewer(tmp_path, "claude")

    assert config.enabled is False
    assert len(_warnings(capsys.readouterr().err)) == 1


def test_the_retired_key_is_dropped_and_recorded(tmp_path):
    _project(tmp_path, "187e1448")

    document = config_load(GATES, tmp_path)

    assert "prompt_template" not in document.data["reviewer"]
    assert document.explain("reviewer.prompt_template") is None
    [note] = document.deprecations
    assert note.where.key == "reviewer.prompt_template"
    assert note.new is None  # nothing to write instead: delete it


def test_a_collecting_read_reports_a_deprecation_not_a_problem(tmp_path):
    _project(tmp_path, "c1cf14d1")

    document = config_load(GATES, tmp_path, collect=True)

    assert document.problems == []
    assert [n.where.key for n in document.deprecations] == ["reviewer.prompt_template"]


def test_the_loader_itself_prints_nothing(tmp_path, capsys):
    """resolve.py: a loader on a hot path must not print. The consumer about to act does."""
    _project(tmp_path, "187e1448")

    config_load(GATES, tmp_path)

    assert capsys.readouterr().err == ""


# ---------- [LOUD]: what was never ours still fails ----------

@pytest.mark.parametrize("body", [
    # A typo of the retired key is not the retired key.
    "reviewer:\n  enabled: false\n  prompt_templat: x\n",
    # A key nobody ever declared.
    "reviewer:\n  enabled: false\n  bogus: 1\n",
    # The retired name, somewhere dkify never wrote it.
    "prompt_template: x\n",
    "gates:\n  - name: t\n    command: 'true'\n    prompt_template: x\n",
])
def test_a_genuinely_unknown_key_still_fails_loudly(tmp_path, capsys, body):
    """[LOUD] Retiring one key must not open a hole: anything else undeclared is fatal."""
    path = tmp_path / GATES
    path.parent.mkdir(parents=True)
    path.write_text(body)

    with pytest.raises(GateConfigError, match=f"{DEAD_END}.*no task dispatched"):
        load_gates(tmp_path)
    with pytest.raises(ReviewerConfigError, match=DEAD_END):
        select_reviewer(tmp_path, "claude")
    assert _warnings(capsys.readouterr().err) == []


def test_a_retired_key_beside_an_unknown_one_still_fails(tmp_path):
    """[LOUD] The retired key is forgiven; its unknown neighbour is not."""
    path = _project(tmp_path, "187e1448")
    path.write_text(path.read_text() + "  bogus: 1\n")

    with pytest.raises(GateConfigError, match="reviewer.bogus: is not a declared key"):
        load_gates(tmp_path)


def test_a_key_cannot_be_both_declared_and_retired():
    with pytest.raises(ValueError, match="both declared and retired"):
        Mapping({"a": Field(Str(), default=None)}, retired={"a": Retired("x", "y")})


def test_retirement_applies_wherever_the_schema_is_used():
    """`config set`, preset swaps and layered diffs coerce the schema directly."""
    from dkify.config.registry import GATES_SCHEMA

    raw = yaml.safe_load(LEGACY["187e1448"].read_text())
    ctx = Context()

    data = GATES_SCHEMA.coerce(raw, Where(GATES, ""), ctx)

    assert "prompt_template" not in data["reviewer"]
    assert [n.where.key for n in ctx.deprecations] == ["reviewer.prompt_template"]


# ---------- doctor, config validate, config set ----------

def _git_project(tmp_path, monkeypatch, fixture: str) -> Path:
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True, check=True)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "demo", "--ai", "claude", "--no-git", "--no-interactive",
                                 "--no-runtime", "--distributor", "off"])
    assert result.exit_code == 0, result.output
    _project(tmp_path, fixture)
    return tmp_path


def test_doctor_reports_it_as_a_warning_with_the_fix(tmp_path, monkeypatch):
    from dkify.doctor import collect

    _git_project(tmp_path, monkeypatch, "187e1448")

    every = collect(tmp_path)
    findings = [f for f in every if f.code == "DK006"]

    # DK016 loads the gates too; it crashed into DK055 ("doctor check DK016 failed").
    assert [f for f in every if f.code == "DK055"] == []
    [finding] = findings
    assert finding.level == "warn"
    assert "reviewer.prompt_template" in finding.detail
    assert "4556d5c1" in finding.detail
    assert "dkify upgrade" in finding.remedy
    assert DEAD_END not in finding.detail


def test_config_validate_passes_with_a_warning(tmp_path, monkeypatch):
    _git_project(tmp_path, monkeypatch, "187e1448")

    result = runner.invoke(app, ["config", "validate", GATES])

    assert result.exit_code == 0, result.output
    assert "WARN" in result.output and "reviewer.prompt_template" in result.output


def test_config_set_works_on_a_legacy_file_and_keeps_the_line(tmp_path, monkeypatch):
    """`set` edits one value; removing the retired line is `upgrade`'s job."""
    path = _git_project(tmp_path, monkeypatch, "187e1448") / GATES

    result = runner.invoke(app, ["config", "set", "gates.reviewer.enabled", "false"])

    assert result.exit_code == 0, result.output
    reviewer = yaml.safe_load(path.read_text())["reviewer"]
    assert reviewer["enabled"] is False
    assert "prompt_template" in reviewer


# ---------- upgrade deletes it ----------

@pytest.mark.parametrize("fixture", sorted(LEGACY))
def test_upgrade_deletes_the_line_and_keeps_everything_else(tmp_path, monkeypatch, capsys, fixture):
    path = _git_project(tmp_path, monkeypatch, fixture) / GATES
    before = yaml.safe_load(path.read_text())
    del before["reviewer"]["prompt_template"]

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    assert "removed:  1 retired config key(s)" in result.output
    assert "reviewer.prompt_template" in result.output
    text = path.read_text()
    assert "prompt_template" not in text
    # dkify's own comment about the key goes with it; the project's comments stay.
    assert "Inert today" not in text and "optional override" not in text
    assert "# --- TypeScript / Node (uncomment for TS projects) ---" in text
    # Same gates, same reviewer, minus the one key (upgrade also adds the `_dk` marker).
    after = {k: v for k, v in yaml.safe_load(text).items() if k != "_dk"}
    assert after == before
    capsys.readouterr()
    load_gates(tmp_path)
    assert _warnings(capsys.readouterr().err) == []


def test_upgrade_check_reports_it_and_writes_nothing(tmp_path, monkeypatch):
    path = _git_project(tmp_path, monkeypatch, "187e1448") / GATES
    before = path.read_bytes()

    result = runner.invoke(app, ["upgrade", "--check"])

    assert "reviewer.prompt_template" in result.output
    assert "would remove" in result.output
    assert path.read_bytes() == before


def test_upgrade_leaves_a_file_without_the_key_alone(tmp_path, monkeypatch):
    from dkify.config.migrate import remove_retired_keys

    path = _git_project(tmp_path, monkeypatch, "187e1448") / GATES
    path.write_text(path.read_text().replace(
        '  prompt_template: ".dk/templates/reviewer-prompt.md"  # optional override\n', ""))
    before = path.read_bytes()

    assert remove_retired_keys(tmp_path) == []
    assert path.read_bytes() == before


def test_a_comment_above_the_key_is_kept_unless_dkify_wrote_it(tmp_path):
    from dkify.config.migrate import remove_retired_keys

    path = tmp_path / GATES
    path.parent.mkdir(parents=True)
    path.write_text("reviewer:\n  enabled: false\n  # my note\n  prompt_template: x\n")

    [removal] = remove_retired_keys(tmp_path)

    assert not removal.skipped
    assert path.read_text() == "reviewer:\n  enabled: false\n  # my note\n"


def test_a_key_sharing_its_line_is_removed_by_the_structural_writer(tmp_path):
    """A line edit would delete `enabled` with it; the result must still read back."""
    from dkify.config.migrate import remove_retired_keys

    path = tmp_path / GATES
    path.parent.mkdir(parents=True)
    path.write_text("# mine\nreviewer: {enabled: false, prompt_template: x}\n")

    [removal] = remove_retired_keys(tmp_path)

    assert not removal.skipped
    assert yaml.safe_load(path.read_text()) == {"reviewer": {"enabled": False}}
    assert "# mine" in path.read_text()


def test_upgrade_does_not_write_through_a_symlinked_file(tmp_path, monkeypatch):
    from dkify.config.migrate import remove_retired_keys

    root = _git_project(tmp_path / "p", monkeypatch, "187e1448")
    outside = tmp_path / "elsewhere.yaml"
    outside.write_bytes(LEGACY["187e1448"].read_bytes())
    (root / GATES).unlink()
    (root / GATES).symlink_to(outside)

    [removal] = remove_retired_keys(root)

    assert removal.skipped
    assert outside.read_bytes() == LEGACY["187e1448"].read_bytes()


# ---------- the same class in config.yaml: distributor keys every 2.x scaffold wrote ----------

#: `DEFAULT_DISTRIBUTOR_BLOCK` as 2.6.0 wrote it (`git show v2.6.0:src/dkify/distributor.py`).
#: `gates_path` and `last_bootstrapped` were written from 187e1448 until 3.0 (#207);
#: `venv_path` until 3.0.0rc2.
DISTRIBUTOR_260 = {
    "mode": "off",
    "session_start_hook": False,
    "config_path": ".dk/distributor.yaml",
    "prices_path": ".dk/prices.yaml",
    "gates_path": ".dk/gates.yaml",
    "telemetry_dir": ".dk/telemetry",
    "venv_path": ".dk/distributor/.venv",
    "last_bootstrapped": None,
}
RETIRED_DISTRIBUTOR = ("distributor.gates_path", "distributor.last_bootstrapped",
                       "distributor.venv_path")


def _with_260_distributor(root: Path) -> Path:
    path = root / ".dk/config.yaml"
    data = yaml.safe_load(path.read_text())
    data["distributor"] = dict(DISTRIBUTOR_260)
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return path


def test_upgrade_strips_exactly_what_the_schema_retires():
    """Two declarations of one fact must not drift: the loader forgives what upgrade removes."""
    from dkify.config.registry import CONFIG_SCHEMA
    from dkify.distributor import VESTIGIAL_DISTRIBUTOR_KEYS

    retired = CONFIG_SCHEMA.fields["distributor"].type.retired
    assert set(VESTIGIAL_DISTRIBUTOR_KEYS) == set(retired)


def test_a_2_6_config_loads_before_upgrade_with_a_warning_per_key(tmp_path, monkeypatch):
    _git_project(tmp_path, monkeypatch, "187e1448")
    _with_260_distributor(tmp_path)

    document = config_load(".dk/config.yaml", tmp_path)

    assert sorted(n.where.key for n in document.deprecations) == sorted(RETIRED_DISTRIBUTOR)
    assert set(document.data["distributor"]) == {
        "mode", "session_start_hook", "config_path", "prices_path", "telemetry_dir"}
    assert document.get("execution.mode") == "headless"


def test_doctor_warns_on_them_instead_of_suggesting_prices_path(tmp_path, monkeypatch):
    from dkify.doctor import collect

    _git_project(tmp_path, monkeypatch, "187e1448")
    _with_260_distributor(tmp_path)

    findings = [f for f in collect(tmp_path) if f.code in ("DK006", "DK055")]

    assert {f.level for f in findings} == {"warn"}
    assert all("prices_path" not in f.detail for f in findings)
    assert sum("distributor." in f.detail for f in findings) == 3


def test_upgrade_still_strips_the_distributor_keys(tmp_path, monkeypatch):
    path = _with_260_distributor(_git_project(tmp_path, monkeypatch, "187e1448"))

    result = runner.invoke(app, ["upgrade"])

    assert result.exit_code == 0, result.output
    block = yaml.safe_load(path.read_text())["distributor"]
    assert not set(block) & {"gates_path", "last_bootstrapped", "venv_path"}
    assert config_load(".dk/config.yaml", tmp_path).deprecations == []
