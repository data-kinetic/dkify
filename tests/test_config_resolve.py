"""Precedence, provenance, and the `DK_*` derivation (T016).

FR-004 / D103, extended for scope by the 009 sequencing plan:

    packaged default  <  ~/.dk/<file>  <  .dk/<file>  <  DK_<PATH>  <  --flag

The tests below walk that ladder one rung at a time, because "precedence is
declared" is only true if each adjacent pair is pinned — a rule with an untested
middle is a rule that holds until somebody reorders two lines.

The provenance tests exist for US-2: an operator debugging a run that used the
wrong model asks *where did that come from*, and the answer has to be a file and
a line, not "somewhere in sixteen files".
"""

from pathlib import Path

import pytest
import yaml

from dkify.config import env_name, load, resolve
from dkify.config.registry import ConfigFile, PRECEDENCE
from dkify.config.resolve import flatten, line_of
from dkify.config.types import Bool, Field, FieldError, Int, Mapping, Str


@pytest.fixture
def project(tmp_path):
    (tmp_path / ".dk" / "pipelines").mkdir(parents=True)
    return tmp_path


def _write(project: Path, rel: str, data: dict) -> Path:
    path = project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(data, default_flow_style=False, sort_keys=False))
    return path


#: A small entry of our own rather than a real one, so these tests pin the
#: *resolver* and do not fail the day `.dk/config.yaml` gains a key.
DEMO = ConfigFile(
    rel=".dk/demo.yaml",
    owner="tests",
    schema=Mapping({
        "name": Field(Str(), default="unset"),
        "retries": Field(Int(), default=0),
        "verbose": Field(Bool(), default=False),
        "distributor": Field(Mapping({
            "gates_path": Field(Str(), default=".dk/gates.yaml"),
        }), default=None),
    }),
)


# ---------- the derivation ----------

def test_env_names_are_derived_from_the_key_path():
    """Declared as a rule, not a table somebody has to remember to extend."""
    assert env_name("distributor.gates_path") == "DK_DISTRIBUTOR_GATES_PATH"
    assert env_name("name") == "DK_NAME"
    assert env_name("mesh.stale_days") == "DK_MESH_STALE_DAYS"


def test_the_precedence_order_is_declared_lowest_first():
    assert PRECEDENCE == ("default", "machine", "file", "env", "flag")


# ---------- one rung at a time ----------

def test_an_absent_file_resolves_to_the_declared_defaults(project):
    """"Not opted in" is a normal state, not an error."""
    doc = load(DEMO, project, env={})
    assert doc.exists is False
    assert doc.get("name") == "unset"
    assert doc.explain("name").layer == "default"


def test_a_file_value_beats_the_default(project):
    _write(project, ".dk/demo.yaml", {"name": "carbon"})
    doc = load(DEMO, project, env={})
    assert doc.get("name") == "carbon"
    assert doc.explain("name").layer == "file"
    assert doc.explain("retries").layer == "default"


def test_env_beats_the_file(project):
    _write(project, ".dk/demo.yaml", {"name": "carbon"})
    doc = load(DEMO, project, env={"DK_NAME": "hydrogen"})
    assert doc.get("name") == "hydrogen"
    assert doc.explain("name").layer == "env"


def test_a_flag_beats_env(project):
    _write(project, ".dk/demo.yaml", {"name": "carbon"})
    doc = load(DEMO, project, env={"DK_NAME": "hydrogen"}, flags={"name": "dkify"})
    assert doc.get("name") == "dkify"
    assert doc.explain("name").layer == "flag"


def test_env_and_flags_reach_a_key_the_file_never_mentioned(project):
    """Otherwise an override only works on keys somebody already wrote down."""
    _write(project, ".dk/demo.yaml", {})
    doc = load(DEMO, project, env={"DK_RETRIES": "4"})
    assert doc.get("retries") == 4
    assert doc.explain("retries").layer == "env"

    doc = load(DEMO, project, env={}, flags={"retries": 9})
    assert doc.explain("retries").layer == "flag"


def test_a_none_flag_is_not_an_override(project):
    """Typer hands every unset option through as `None`.

    Treating that as "the user asked for None" would make the flag layer win
    every single time, on every key, for every command.
    """
    _write(project, ".dk/demo.yaml", {"name": "carbon"})
    doc = load(DEMO, project, env={}, flags={"name": None})
    assert doc.get("name") == "carbon"
    assert doc.explain("name").layer == "file"


# ---------- env values are strings, and the type says what they mean ----------

def test_an_env_string_is_decoded_by_the_declared_type(project):
    doc = load(DEMO, project, env={"DK_VERBOSE": "true", "DK_RETRIES": "7"})
    assert doc.get("verbose") is True
    assert doc.get("retries") == 7


def test_a_malformed_env_value_is_refused_naming_the_variable(project):
    with pytest.raises(FieldError) as caught:
        load(DEMO, project, env={"DK_RETRIES": "loads"})
    assert "retries" in str(caught.value)


# ---------- provenance (US-2) ----------

def test_a_file_value_carries_its_absolute_path_and_line(project):
    path = project / ".dk" / "demo.yaml"
    path.write_text("name: carbon\nretries: 3\n")

    found = resolve(DEMO, "retries", project, env={})
    assert found.value == 3
    assert found.source == str(path)
    assert found.line == 2
    assert found.describe() == f"{path}:2"


def test_provenance_reaches_a_nested_key(project):
    path = project / ".dk" / "demo.yaml"
    path.write_text("name: carbon\ndistributor:\n  gates_path: .dk/mine.yaml\n")

    found = resolve(DEMO, "distributor.gates_path", project, env={})
    assert found.value == ".dk/mine.yaml"
    assert found.line == 3


def test_describe_names_the_env_variable_and_the_flag(project):
    _write(project, ".dk/demo.yaml", {"name": "carbon"})
    assert load(DEMO, project, env={"DK_NAME": "x"}).explain("name").describe() == "$DK_NAME"
    assert load(DEMO, project, env={}, flags={"name": "x"}).explain("name").describe() == "--flag"
    assert load(DEMO, project, env={}).explain("retries").describe() == "packaged default"


def test_line_of_finds_a_list_element(project):
    text = "phases:\n  - command: dk-specify\n  - command: dk-plan\n"
    assert line_of(text, "phases[1].command") == 3


def test_line_of_is_best_effort_and_never_raises():
    """It makes an error findable; it never decides anything."""
    assert line_of("name: carbon\n", "absent") is None
    assert line_of(": : not yaml at all\n", "name") is None
    assert line_of("phases: []\n", "phases[4].command") is None


# ---------- flattening ----------

def test_flatten_treats_a_list_as_a_leaf():
    """`DK_PHASES_0_COMMAND` is not an override anybody would write."""
    assert flatten({"a": {"b": 1}, "c": [1, 2]}) == {"a.b": 1, "c": [1, 2]}


# ---------- scope (009 sequencing plan, Phase 1 addition) ----------

def test_a_machine_entry_ignores_the_project_root(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    entry = ConfigFile(rel=".dk/demo.yaml", owner="tests", scope="machine")
    assert entry.path(project_root=Path("/somewhere/else"), env={}) == tmp_path / ".dk/demo.yaml"


def test_a_path_env_relocates_the_whole_file(tmp_path):
    entry = ConfigFile(
        rel=".dk/demo.yaml", owner="tests", scope="machine", path_env="DK_DEMO"
    )
    moved = tmp_path / "elsewhere.yaml"
    assert entry.path(env={"DK_DEMO": str(moved)}) == moved


def test_a_machine_value_is_labelled_with_its_scope(tmp_path, monkeypatch):
    """`explain` names the scope as well as the file.

    Project beats machine where the two overlap, and a reader deciding whether
    a value is "how this machine is set up" or "how this repo is set up" needs
    the label to tell them apart.
    """
    monkeypatch.setenv("HOME", str(tmp_path))
    entry = ConfigFile(
        rel=".dk/demo.yaml", owner="tests", scope="machine",
        schema=Mapping({"name": Field(Str(), default="unset")}),
    )
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "demo.yaml").write_text("name: machine-wide\n")

    found = load(entry, env={}).explain("name")
    assert found.value == "machine-wide"
    assert (found.layer, found.scope) == ("machine", "machine")


# ---------- the real entries ----------

def test_a_dotted_auto_yaml_loads_through_the_registry_with_a_deprecation(project):
    """The 2026-09-19 file, read by the registry rather than by `auto.py`.

    Phase 2 (T020) moves `load_pipeline` onto this path. Asserting it here
    first means that migration is a deletion, not a discovery.
    """
    _write(project, ".dk/pipelines/auto.yaml", {
        "version": 1,
        "phases": [{"command": "dk.specify", "on_fail": "abort"}],
    })
    doc = load(".dk/pipelines/auto.yaml", project, env={})

    assert doc.data["phases"][0]["command"] == "dk-specify"
    assert [(d.old, d.new) for d in doc.deprecations] == [("dk.specify", "dk-specify")]
    # Declared defaults arrive even though the file names only two keys.
    assert doc.data["phases"][0]["max_retries"] == 0
    assert doc.data["phases"][0]["idempotent"] is True


def test_an_unknown_key_in_auto_yaml_is_refused(project):
    _write(project, ".dk/pipelines/auto.yaml", {
        "phases": [{"command": "dk-specify", "on_fial": "abort"}],
    })
    with pytest.raises(FieldError) as caught:
        load(".dk/pipelines/auto.yaml", project, env={})
    assert caught.value.suggestion == "on_fail"


def test_an_unregistered_path_is_refused(project):
    from dkify.config import UnknownConfigFile

    with pytest.raises(UnknownConfigFile):
        load(".dk/not-declared.yaml", project, env={})


# ---------- write_raw keeps comments; JSON is unchanged (#242) ----------

def test_write_raw_keeps_the_comments_in_a_yaml_file(project):
    from dkify.config import read_raw, write_raw

    template = Path(__file__).resolve().parents[1] / "templates" / "scaffold" / "gates.yaml"
    gates = project / ".dk" / "gates.yaml"
    gates.write_text(template.read_text())
    before = gates.read_text()
    data = read_raw(".dk/gates.yaml", project)
    data["reviewer"]["timeout_s"] = 600

    write_raw(".dk/gates.yaml", project, data)

    assert gates.read_text() == before.replace("  timeout_s: 300", "  timeout_s: 600")


def test_write_raw_still_writes_json_as_indented_json(project):
    import json

    from dkify.config import write_raw

    path = write_raw(".dk/debug-sweep-config.json", project, {"b": 1, "a": [1, 2]})

    assert path.read_text() == json.dumps({"b": 1, "a": [1, 2]}, indent=2) + "\n"
