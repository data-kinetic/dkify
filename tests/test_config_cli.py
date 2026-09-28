"""`dkify config` — the four verbs, and the refusals that matter (T030/T031).

US-2 is the reason this command exists: *"I want to ask where a resolved value
came from, so that I do not grep sixteen files and guess at precedence."* So the
tests that matter most are not "does it print a value" but "does it name the
layer that won, and does it refuse the things it must refuse".
"""

import subprocess

import pytest
import yaml
from typer.testing import CliRunner

from dkify.cli import app

runner = CliRunner()


@pytest.fixture(autouse=True)
def _isolate_uv_tool_receipts(tmp_path, monkeypatch):
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "uv-tools"))


@pytest.fixture
def project(tmp_path, monkeypatch):
    subprocess.run(["git", "init", str(tmp_path)], capture_output=True)
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(
        app, ["init", "demo", "--ai", "claude", "--no-git", "--profile", "full"]
    )
    assert result.exit_code == 0, result.output
    return tmp_path


# ---------- explain: the command US-2 asked for ----------

def test_explain_names_the_layer_the_file_and_the_line(project):
    """The spec's worked example, run for real.

    The spec writes it as `distributor.gates_path`; that key was deleted in T042 as
    unread, so this uses the sibling next to it in the same block. `config_path` is the
    better example anyway — it is one the distributor genuinely resolves
    (`distributor_config(root)["config_path"]`), so explaining it answers a question
    somebody can actually have about a running system.
    """
    result = runner.invoke(app, ["config", "explain", "distributor.config_path"])
    assert result.exit_code == 0, result.output
    assert ".dk/distributor.yaml" in result.output   # the value
    assert "file" in result.output                    # the layer that won
    assert ".dk/config.yaml:" in result.output        # the file AND a line number


def test_explain_says_when_the_environment_won(project, monkeypatch):
    """The case that sends people grepping: the file says one thing, the run used another."""
    monkeypatch.setenv("DK_DISTRIBUTOR_CONFIG_PATH", "/tmp/override-distributor.yaml")
    result = runner.invoke(app, ["config", "explain", "distributor.config_path"])
    assert result.exit_code == 0, result.output
    assert "/tmp/override-distributor.yaml" in result.output
    assert "env" in result.output
    assert "DK_DISTRIBUTOR_CONFIG_PATH" in result.output


def test_explain_names_the_variable_even_when_it_is_unset(project):
    """Half of answering "why is this value that" is saying how to change it."""
    result = runner.invoke(app, ["config", "explain", "mesh.stale_days"])
    assert "DK_MESH_STALE_DAYS" in result.output


# ---------- get: the half meant for a script ----------

def test_get_prints_the_value_and_nothing_else(project):
    """`$(dkify config get ...)` — anything else on stdout is a bug in every caller."""
    result = runner.invoke(app, ["config", "get", "distributor.config_path"])
    assert result.exit_code == 0, result.output
    assert result.output.strip() == ".dk/distributor.yaml"


def test_get_refuses_an_undeclared_key_rather_than_printing_nothing(project):
    """An empty line is indistinguishable from an empty value in a shell."""
    result = runner.invoke(app, ["config", "get", "nope.nope"])
    assert result.exit_code == 1
    assert "no key" in result.output


def test_an_unregistered_file_lists_the_ones_that_exist(project):
    result = runner.invoke(app, ["config", "get", "x", "-f", ".dk/invented.yaml"])
    assert result.exit_code == 2
    assert "not a declared config file" in result.output
    assert ".dk/config.yaml" in result.output


# ---------- [NOLOG] ----------

@pytest.mark.parametrize("verb", ["get", "explain"])
def test_a_secret_file_is_refused_outright_not_redacted(project, verb):
    """A command that sometimes prints `***` is one flag away from printing the value.

    `validate` still works on these — whether a file is *correct* is a different
    question from what it holds — and the refusal says so rather than leaving the
    user with no way to check it.
    """
    result = runner.invoke(app, ["config", verb, "schema", "-f", ".dk/secrets.yaml"])
    assert result.exit_code == 2
    assert "will not render" in result.output
    assert "validate" in result.output


# ---------- validate ----------

def test_validate_checks_every_typed_file_and_exits_zero_on_a_clean_project(project):
    result = runner.invoke(app, ["config", "validate"])
    assert result.exit_code == 0, result.output
    assert ".dk/config.yaml" in result.output
    assert ".dk/pipelines/auto.yaml" in result.output


def test_validate_fails_on_the_2026_09_19_break(project):
    """The same file that made `doctor` print `0 to fix`, addressable on its own."""
    path = project / ".dk" / "pipelines" / "auto.yaml"
    path.write_text(yaml.dump({"phases": [{"command": "dk-speciffy"}]}))

    result = runner.invoke(app, ["config", "validate", ".dk/pipelines/auto.yaml"])
    assert result.exit_code == 1
    assert "dk-speciffy" in result.output
    assert "dk-specify" in result.output          # the closest match


def test_validate_reports_a_retired_spelling_without_failing(project):
    """A dotted id resolves, so it warns. Failing would be wrong; silence was the bug."""
    path = project / ".dk" / "pipelines" / "auto.yaml"
    path.write_text(yaml.dump({"phases": [{"command": "dk.specify"}]}))

    result = runner.invoke(app, ["config", "validate", ".dk/pipelines/auto.yaml"])
    assert result.exit_code == 0, result.output
    assert "WARN" in result.output
    assert "dk.specify" in result.output
    assert "dk-specify" in result.output


def test_validate_says_so_for_a_registered_but_untyped_file(project):
    """Reporting an untyped file as `ok` would claim a check that did not happen.

    This used to name `tags.yaml`, which is typed now. The distinction it guards is
    not — files still enter the registry before they have a schema, and the day one
    of them starts reporting `ok` is the day this command starts lying.
    """
    result = runner.invoke(app, ["config", "validate", ".dk/plane-bindings.yaml"])
    assert "not yet typed" in result.output


def test_validate_reports_every_problem_not_just_the_first(project):
    """The command is called `validate`, and the question behind it is "what do I
    have to fix" — not "what is the first thing wrong"."""
    path = project / ".dk" / "tags.yaml"
    path.write_text(yaml.dump({"tags": [
        {"id": "A", "title": "t", "severity": "loud", "enforce": [{"kind": "manual"}]},
        {"id": "B", "title": "t", "severity": "quiet", "enforce": [{"kind": "manual"}]},
    ]}))

    result = runner.invoke(app, ["config", "validate", ".dk/tags.yaml"])

    assert result.exit_code == 1
    assert "tags[A].severity" in result.output
    assert "tags[B].severity" in result.output, "the second problem is the point"


def test_a_broken_tag_does_not_take_the_file_with_it(project):
    """`tags.yaml` is collecting: the row that cannot name itself drops alone."""
    path = project / ".dk" / "tags.yaml"
    path.write_text(yaml.dump({"tags": [
        {"title": "no id here", "enforce": [{"kind": "manual"}]},
        {"id": "KEPT", "title": "t", "enforce": [{"kind": "manual"}]},
    ]}))

    from dkify.tags import load_tags

    assert [t.id for t in load_tags(project).tags] == ["KEPT"]


# ---------- set ----------

def test_set_writes_the_value_and_reports_the_change(project):
    result = runner.invoke(app, ["config", "set", "mesh.stale_days", "14"])
    assert result.exit_code == 0, result.output
    assert "7 -> 14" in result.output

    written = yaml.safe_load((project / ".dk" / "config.yaml").read_text())
    # An integer, not the string "14": the type is what makes the difference,
    # and a quoted number here would fail its own schema on the next read.
    assert written["mesh"]["stale_days"] == 14


def test_set_refuses_a_key_the_schema_does_not_declare(project):
    """D104. A `set` that invents keys lets a typo create a second spelling."""
    before = (project / ".dk" / "config.yaml").read_text()
    result = runner.invoke(app, ["config", "set", "mesh.stale_dayz", "14"])
    assert result.exit_code == 1
    assert "no key" in result.output
    assert (project / ".dk" / "config.yaml").read_text() == before


def test_set_refuses_a_value_the_type_rejects_and_writes_nothing(project):
    before = (project / ".dk" / "config.yaml").read_text()
    result = runner.invoke(app, ["config", "set", "branch_numbering", "weekly"])
    assert result.exit_code == 1
    assert "sequential" in result.output          # the members, not just a refusal
    assert (project / ".dk" / "config.yaml").read_text() == before


def test_set_refuses_a_machine_scoped_file(project):
    """Machine config is shared by every repo on the box.

    A project-scoped command that could rewrite it is a footgun pointed at every
    other checkout on the machine.
    """
    result = runner.invoke(
        app, ["config", "set", "version", "1", "-f", ".dk/namespace.yaml"]
    )
    assert result.exit_code == 2
    assert "machine-scoped" in result.output


# ---------- execution.mode: declared, so a typo is reported rather than ignored ----------

def test_execution_mode_is_declared_and_round_trips(project):
    """The interactive transport's switch. Undeclared, D104 would reject the block."""
    result = runner.invoke(app, ["config", "set", "execution.mode", "interactive"])
    assert result.exit_code == 0, result.output

    got = runner.invoke(app, ["config", "get", "execution.mode"])
    assert got.exit_code == 0, got.output
    assert got.output.strip() == "interactive"


def test_execution_mode_refuses_a_transport_that_does_not_exist(project):
    before = (project / ".dk" / "config.yaml").read_text()
    result = runner.invoke(app, ["config", "set", "execution.mode", "detached"])
    assert result.exit_code == 1
    assert "headless" in result.output            # the members, not just a refusal
    assert (project / ".dk" / "config.yaml").read_text() == before


def test_the_dispatch_reader_falls_back_where_validate_reports(project):
    """Two readers, two jobs: dispatch must not die on a typo, validate must name it."""
    from dkify.config import execution_mode

    config = project / ".dk" / "config.yaml"
    assert execution_mode(project) == "headless", "unset means headless"

    data = yaml.safe_load(config.read_text())
    data["execution"] = {"mode": "bogus"}
    config.write_text(yaml.safe_dump(data))

    assert execution_mode(project) == "headless"
    result = runner.invoke(app, ["config", "validate"])
    assert result.exit_code != 0
    assert "execution" in result.output


def test_a_leaf_under_an_absent_block_resolves_to_its_default(project):
    """Absence resolves to the declared defaults — including one level down.

    `config get mesh.mode` on a project with no `mesh:` block used to say the file
    "declares no key", which is false and sent `/dk-implement` down the error path
    for the normal case of a project that never opted into `execution:`.
    """
    config = project / ".dk" / "config.yaml"
    data = yaml.safe_load(config.read_text())
    data.pop("execution", None)
    config.write_text(yaml.safe_dump(data))

    got = runner.invoke(app, ["config", "get", "execution.mode"])
    assert got.exit_code == 0, got.output
    assert got.output.strip() == "headless"

    explained = runner.invoke(app, ["config", "explain", "execution.mode"])
    assert explained.exit_code == 0, explained.output
    assert "default" in explained.output


def test_keys_dkify_itself_writes_do_not_break_the_file(project):
    """`dkify mesh on-http --api-base/--org` writes mesh.api_base and mesh.org_id, and older
    scaffolds wrote a `goose:` block. Undeclared, D104 rejected the whole file, so
    `config get` failed for every key in it — found upgrading carbon, whose config has all
    three."""
    config = project / ".dk" / "config.yaml"
    data = yaml.safe_load(config.read_text())
    data.setdefault("mesh", {}).update({"mode": "on-http", "api_base": "https://api.example",
                                         "org_id": "org_1"})
    data["goose"] = {"provider": None, "model": None, "temperature": None,
                     "max_turns": None, "subrecipes": False}
    config.write_text(yaml.safe_dump(data))

    assert runner.invoke(app, ["config", "validate"]).exit_code == 0
    got = runner.invoke(app, ["config", "get", "execution.mode"])
    assert got.exit_code == 0, got.output
    assert got.output.strip() == "headless"
    assert runner.invoke(app, ["config", "get", "mesh.org_id"]).output.strip() == "org_1"


# ---------- set keeps what a person wrote (#242) ----------

def _comment_lines(text: str) -> int:
    return sum(1 for line in text.splitlines() if line.lstrip().startswith("#"))


def test_set_on_the_init_gates_file_keeps_every_comment_and_every_other_line(project):
    """The #242 reproduction, run for real: `init`, then `config set`, then count."""
    gates = project / ".dk" / "gates.yaml"
    before = gates.read_text()
    # Compared with the file's own count, not a constant: the scaffold's comments change.
    assert _comment_lines(before) > 40, "the scaffold gates.yaml should carry its comments"

    result = runner.invoke(
        app, ["config", "set", "reviewer.enabled", "true", "-f", ".dk/gates.yaml"]
    )
    assert result.exit_code == 0, result.output

    after = gates.read_text()
    assert _comment_lines(after) == _comment_lines(before)
    old_lines, new_lines = before.splitlines(), after.splitlines()
    assert len(new_lines) == len(old_lines)
    changed = [(a, b) for a, b in zip(old_lines, new_lines) if a != b]
    assert changed == [("  enabled: false", "  enabled: true")]


def test_set_a_nested_key_the_file_does_not_have_yet_keeps_the_comments(project):
    gates = project / ".dk" / "gates.yaml"
    before = gates.read_text()

    result = runner.invoke(
        app, ["config", "set", "reviewer.agent", "codex", "-f", ".dk/gates.yaml"]
    )
    assert result.exit_code == 0, result.output

    after = gates.read_text()
    assert _comment_lines(after) == _comment_lines(before)
    # Sparse gates add an override block next to the marker; the original
    # document and its comments remain in order.
    assert after.replace("  agent: codex\n", "") == before
    assert yaml.safe_load(after)["reviewer"]["agent"] == "codex"
    assert runner.invoke(app, ["config", "get", "reviewer.agent", "-f", ".dk/gates.yaml"]).output.strip() == "codex"


def test_set_a_new_block_in_config_yaml_keeps_a_comment_the_user_added(project):
    config = project / ".dk" / "config.yaml"
    # `init` writes `execution:` now; this is about a block the file does not have yet.
    without = config.read_text().replace("execution:\n  mode: headless\n", "")
    config.write_text("# owned by the platform team\n" + without)
    before = config.read_text()

    result = runner.invoke(app, ["config", "set", "execution.mode", "interactive"])
    assert result.exit_code == 0, result.output

    after = config.read_text()
    assert after == before + "execution:\n  mode: interactive\n"


def test_set_into_a_file_that_does_not_exist_yet_creates_it(project):
    gates = project / ".dk" / "gates.yaml"
    gates.unlink()

    result = runner.invoke(
        app, ["config", "set", "reviewer.enabled", "true", "-f", ".dk/gates.yaml"]
    )
    assert result.exit_code == 0, result.output
    assert yaml.safe_load(gates.read_text()) == {"reviewer": {"enabled": True}}
