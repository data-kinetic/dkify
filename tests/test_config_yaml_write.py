"""`dkify.config.yaml_write` — a write keeps what a person wrote in the file (#242).

The property under test is narrow and byte-level: after a write, every line the
edit did not need to change is the same line it was before, comments included.
Each test compares text, not parsed data, because parsed data is exactly the view
in which the old writer looked correct.
"""

from pathlib import Path

import yaml
from typer.testing import CliRunner

import dkify.config.yaml_write as yaml_write
from dkify.config.yaml_write import render_yaml, write_yaml

GATES_TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "scaffold" / "gates.yaml"

#: the five files `dkify init` writes that a `config set`-style edit must never
#: strip comments from, however the value being written is spelled.
_INIT_FILES = (
    ".dk/config.yaml",
    ".dk/gates.yaml",
    ".dk/models.yaml",
    ".dk/tags.yaml",
    ".dk/pipelines/auto.yaml",
)


def _comments(text: str) -> int:
    return sum(1 for line in text.splitlines() if line.lstrip().startswith("#"))


def _changed_lines(before: str, after: str) -> list[tuple[str, str]]:
    """Pairs of (old, new) for lines that differ, for files of equal length."""
    a, b = before.splitlines(), after.splitlines()
    assert len(a) == len(b), f"line count changed: {len(a)} -> {len(b)}"
    return [(x, y) for x, y in zip(a, b) if x != y]


def test_changing_a_scalar_in_the_scaffold_gates_file_changes_one_line():
    original = GATES_TEMPLATE.read_text()
    data = yaml.safe_load(original)
    data["reviewer"]["enabled"] = True

    written = render_yaml(data, original)

    assert _comments(original) > 40, "the scaffold gates.yaml should carry its comments"
    assert _comments(written) == _comments(original)
    assert _changed_lines(original, written) == [("  enabled: false", "  enabled: true")]


def test_a_new_nested_key_is_added_under_its_parent_and_nothing_else_moves():
    original = GATES_TEMPLATE.read_text()
    data = yaml.safe_load(original)
    data["reviewer"]["agent"] = "codex"

    written = render_yaml(data, original)

    assert yaml.safe_load(written) == data
    assert _comments(written) == _comments(original)
    lines = written.splitlines()
    assert lines[:-1] == original.splitlines()  # every original line, in order
    assert lines[-1] == "  agent: codex"


def test_a_new_top_level_block_is_appended_in_block_style():
    original = "# keep me\nname: demo\nmesh:\n  stale_days: 7  # a week\n"
    data = yaml.safe_load(original)
    data["execution"] = {"mode": "interactive"}

    written = render_yaml(data, original)

    assert written == original + "execution:\n  mode: interactive\n"


def test_an_item_inside_a_list_is_edited_in_place_keeping_comments_around_it():
    original = GATES_TEMPLATE.read_text()
    data = yaml.safe_load(original)
    data["gates"][0]["timeout_s"] = 90

    written = render_yaml(data, original)

    assert _comments(written) == _comments(original)
    assert _changed_lines(original, written) == [("    timeout_s: 60", "    timeout_s: 90")]


def test_pyyaml_style_sequences_keep_their_indentation():
    """`config.yaml` is written by PyYAML: `ai:\\n- claude`, the dash at the key's column."""
    original = "name: demo\nai:\n- claude\nmesh:\n  stale_days: 7\n"
    data = yaml.safe_load(original)
    data["mesh"]["stale_days"] = 14

    assert render_yaml(data, original) == "name: demo\nai:\n- claude\nmesh:\n  stale_days: 14\n"


def test_aligned_values_elsewhere_in_the_file_are_left_alone():
    """ruamel cannot reproduce `docs:    {…}` alignment; the splice keeps the original line."""
    original = "version: 1\nrouting:\n  docs:    {max_tier: cheap}\n  code:    {min_tier: mid}\n"
    data = yaml.safe_load(original)
    data["version"] = 2

    assert render_yaml(data, original) == original.replace("version: 1", "version: 2")


def test_quoting_and_inline_comments_on_untouched_lines_survive():
    original = (
        "a: 'single'\n"
        'b: "double"\n'
        "c: [x, y]  # flow list\n"
        "d: 1\n"
    )
    data = yaml.safe_load(original)
    data["d"] = 2

    assert render_yaml(data, original) == original.replace("d: 1", "d: 2")


def test_a_removed_key_takes_only_its_own_line():
    original = "# head\na: 1\nb: 2  # goes\nc: 3\n"
    data = yaml.safe_load(original)
    del data["b"]

    written = render_yaml(data, original)

    assert yaml.safe_load(written) == {"a": 1, "c": 3}
    assert "# head" in written and "a: 1" in written and "c: 3" in written


def test_a_new_null_is_spelled_null_like_pyyaml_spells_it():
    original = "mesh:\n  remote: null\n"
    data = yaml.safe_load(original)
    data["mesh"]["default_remote"] = None

    assert render_yaml(data, original) == "mesh:\n  remote: null\n  default_remote: null\n"


def test_a_string_that_pyyaml_would_read_as_a_bool_is_quoted():
    """ruamel speaks YAML 1.2, PyYAML 1.1; `yes` is a bool to every dkify reader.

    Both new keys have no already-quoted value to inherit a style from, which is
    exactly the case the plain-dump fallback used to swallow: `k`'s comment must
    survive even though `s` and `o` need quoting that ruamel would not add on its
    own.
    """
    original = "k: v  # keep me\n"
    data = {"k": "v", "s": "yes", "o": "on"}

    written = render_yaml(data, original)

    assert yaml.safe_load(written) == data
    assert "# keep me" in written


def test_pyyaml_ambiguous_strings_are_quoted_without_losing_the_fallback(monkeypatch):
    """Every PyYAML 1.1 ambiguity ruamel's YAML 1.2 resolver would leave bare,
    rendered through the comment-preserving path (never the plain-dump fallback).
    """
    calls = []
    monkeypatch.setattr(yaml_write, "_plain_dump", lambda data: calls.append(data) or yaml.dump(data))

    original = "k: v  # keep me\n"
    for ambiguous in ("yes", "no", "on", "off", "Off", "NO", "12:30", "2026-01-01", "plain", "y"):
        data = {"k": "v", "s": ambiguous}
        written = render_yaml(data, original)
        assert yaml.safe_load(written) == data, ambiguous
        assert "# keep me" in written, ambiguous
    assert calls == []


def test_config_set_style_edits_on_init_files_never_fall_back_to_plain_dump(tmp_path, monkeypatch):
    """The #242 regression, generalised: adding a `config set`-style value that
    PyYAML would read back as a bool/int/timestamp must go through the
    comment-preserving writer for every file `dkify init` produces, never the
    plain-dump fallback that deletes comments.
    """
    from dkify.cli import app

    runner = CliRunner()
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["init", "demo", "--ai", "claude", "--no-git", "--profile", "full"])
    assert result.exit_code == 0, result.output

    calls = []
    monkeypatch.setattr(yaml_write, "_plain_dump", lambda data: calls.append(data) or yaml.dump(data))

    ambiguous_values = ["yes", "no", "on", "off", "12:30", "2026-01-01"]
    for rel in _INIT_FILES:
        path = tmp_path / rel
        original = path.read_text()
        data = yaml.safe_load(original)
        assert isinstance(data, dict), rel
        for i, value in enumerate(ambiguous_values):
            data[f"_probe_{i}"] = value
        written = render_yaml(data, original)
        assert yaml.safe_load(written) == data, rel
        assert _comments(written) == _comments(original), rel

    assert calls == [], f"_plain_dump fired for: {calls}"


def test_bool_and_int_are_different_values():
    original = "flag: 1\n"
    written = render_yaml({"flag": True}, original)
    assert yaml.safe_load(written) == {"flag": True}


def test_a_file_with_only_comments_keeps_them_and_gains_the_data():
    original = "# nothing set yet\n# see docs\n"
    written = render_yaml({"a": 1}, original)
    assert written == "# nothing set yet\n# see docs\na: 1\n"


def test_an_explicit_document_start_is_kept():
    original = "---\n# head\na: 1\nb: 2\n"
    data = yaml.safe_load(original)
    data["b"] = 3
    assert render_yaml(data, original) == "---\n# head\na: 1\nb: 3\n"


def test_comments_above_an_explicit_document_start_survive():
    """A leading comment block before `---` used to vanish silently: the read-back
    gate compares parsed DATA, and a license header carries none, so the old
    plain-dump fallback (which also drops it) was never caught.
    """
    original = "# Copyright ACME\n# SPDX: MIT\n---\n# gates\na: 1\n"
    data = yaml.safe_load(original)
    data["a"] = 9

    written = render_yaml(data, original)

    assert written == "# Copyright ACME\n# SPDX: MIT\n---\n# gates\na: 9\n"


def test_a_yaml_directive_above_an_explicit_document_start_survives():
    original = "%YAML 1.2\n---\n# gates\na: 1\n"
    data = yaml.safe_load(original)
    data["a"] = 9

    written = render_yaml(data, original)

    assert written == "%YAML 1.2\n---\n# gates\na: 9\n"


def test_a_file_with_no_document_start_is_unaffected_by_the_prefix_split():
    original = "# gates\na: 1\n"
    data = yaml.safe_load(original)
    data["a"] = 9

    assert render_yaml(data, original) == "# gates\na: 9\n"


def test_a_forced_exception_in_the_ruamel_block_falls_back_and_warns_on_stderr(
    monkeypatch, capsys
):
    """Only `RuamelError` used to be caught; any other exception in the comment
    surgery must still fall back to the plain dump rather than crash `config set` —
    and, because the original had comments, the fallback must not be silent.
    """
    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(yaml_write, "_apply", boom)

    original = "# note\na: 1\n"
    data = {"a": 2}

    written = render_yaml(data, original)

    assert yaml.safe_load(written) == data
    err = capsys.readouterr().err
    assert err.strip() != ""
    assert "boom" in err or "comment" in err.lower()


def test_a_forced_exception_does_not_warn_when_there_was_nothing_to_preserve(
    monkeypatch, capsys
):
    """No comments in the original: the fallback is not a loss, so stay silent."""
    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(yaml_write, "_apply", boom)

    original = "a: 1\n"
    data = {"a": 2}

    written = render_yaml(data, original)

    assert yaml.safe_load(written) == data
    assert capsys.readouterr().err == ""


def test_no_original_writes_exactly_what_the_old_writer_wrote():
    data = {"name": "demo", "ai": ["claude"], "mesh": {"remote": None}}
    expected = yaml.dump(data, default_flow_style=False, sort_keys=False)
    assert render_yaml(data, None) == expected
    assert render_yaml(data, "") == expected


def test_an_original_that_does_not_parse_falls_back_to_the_old_writer():
    data = {"a": 1}
    assert render_yaml(data, "a: [unclosed\n") == yaml.dump(data, default_flow_style=False, sort_keys=False)


def test_write_yaml_writes_the_rendered_text(tmp_path):
    path = tmp_path / "gates.yaml"
    original = GATES_TEMPLATE.read_text()
    path.write_text(original)
    data = yaml.safe_load(original)
    data["reviewer"]["timeout_s"] = 600

    assert write_yaml(path, data, original=original) == path
    assert path.read_text() == original.replace("  timeout_s: 300", "  timeout_s: 600")


def test_a_multi_line_flow_list_elsewhere_is_reflowed_but_comments_survive():
    """Line counts differ, so there is no line-for-line splice; ruamel's dump is used whole."""
    original = "# keep\nl: [a,\n    b]\nk: 1  # also keep\n"
    data = yaml.safe_load(original)
    data["k"] = 2

    written = render_yaml(data, original)

    assert yaml.safe_load(written) == data
    assert "# keep" in written and "# also keep" in written


def test_a_nested_bool_and_int_change_is_not_dropped():
    """`{"x": 1} == {"x": True}` in Python; the writer must not treat that as unchanged."""
    original = "reviewer:\n  enabled: 1  # on\n"
    data = {"reviewer": {"enabled": True}}

    written = render_yaml(data, original)
    loaded = yaml.safe_load(written)

    assert loaded == data
    assert type(loaded["reviewer"]["enabled"]) is bool


def test_a_list_item_bool_and_int_change_is_not_dropped():
    original = "l:\n- 0\n"
    data = {"l": [False]}

    written = render_yaml(data, original)
    loaded = yaml.safe_load(written)

    assert loaded == data
    assert type(loaded["l"][0]) is bool


def test_an_int_to_float_change_is_not_dropped():
    original = "t: 1\n"
    data = {"t": 1.0}

    written = render_yaml(data, original)
    loaded = yaml.safe_load(written)

    assert loaded == data
    assert type(loaded["t"]) is float


def test_removing_a_key_keeps_the_standalone_comment_that_followed_it():
    """ruamel attaches a comment on its own line to the PRECEDING key; a naive
    pop drops it along with the key it happened to be attached to."""
    original = "a: 1\nb: 2\n# about c\nc: 3\n"
    data = yaml.safe_load(original)
    del data["b"]

    assert render_yaml(data, original) == "a: 1\n# about c\nc: 3\n"


def test_removing_a_nested_key_keeps_the_standalone_comment_that_followed_it():
    original = "m:\n  x: 1\n  y: 2\n# section two\nn: 3\n"
    data = yaml.safe_load(original)
    del data["m"]["y"]

    assert render_yaml(data, original) == "m:\n  x: 1\n# section two\nn: 3\n"


def test_write_yaml_writes_utf8(tmp_path):
    """Non-ASCII text is written as UTF-8, not whatever the platform default is."""
    path = tmp_path / "gates.yaml"
    original = "name: café\n"
    path.write_text(original, encoding="utf-8")
    data = {"name": "café", "owner": "François"}

    write_yaml(path, data, original=original)

    assert path.read_bytes().decode("utf-8") == path.read_text(encoding="utf-8")
    assert yaml.safe_load(path.read_text(encoding="utf-8")) == data


def test_duplicate_keys_fall_back_to_a_plain_dump_that_reads_back_correctly():
    """PyYAML takes the last duplicate; whatever is written must mean the same thing."""
    original = "a: 1\na: 2\nb: 1\n"
    data = yaml.safe_load(original)
    data["b"] = 2

    assert yaml.safe_load(render_yaml(data, original)) == {"a": 2, "b": 2}


def test_reading_config_does_not_import_ruamel():
    """ruamel is for writes only; every dkify command imports `dkify.config`."""
    import subprocess
    import sys

    probe = "import sys, dkify.config, dkify.config.yaml_write; print('ruamel.yaml' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"


# ---------- the other writer: config.yaml through write_config / update_config ----------

def test_write_config_keeps_comments_in_config_yaml(tmp_path):
    """`dkify profile set` goes through write_config; a comment beside a key survives."""
    from dkify.config import read_config, write_config

    config = tmp_path / ".dk" / "config.yaml"
    config.parent.mkdir()
    config.write_text("# team note\nname: demo\nprofile: dev  # chosen on purpose\n")
    data = read_config(tmp_path)
    data["profile"] = "full"

    write_config(tmp_path, data)

    # ruamel keeps an inline comment at its column, so the longer value eats a space.
    assert config.read_text() == "# team note\nname: demo\nprofile: full # chosen on purpose\n"


def test_update_config_adds_a_block_without_touching_the_rest(tmp_path):
    """`dkify telemetry enable` goes through update_config."""
    from dkify.config import update_config

    config = tmp_path / ".dk" / "config.yaml"
    config.parent.mkdir()
    original = "# team note\nname: demo\n"
    config.write_text(original)

    update_config(tmp_path, telemetry={"enabled": True, "org_id": None})

    assert config.read_text() == original + "telemetry:\n  enabled: true\n  org_id: null\n"


def test_write_config_on_a_fresh_project_writes_what_it_always_wrote(tmp_path):
    from dkify.config import write_config

    data = {"name": "demo", "ai": ["claude"]}
    path = write_config(tmp_path, data)

    assert path.read_text() == yaml.dump(data, default_flow_style=False, sort_keys=False)


# ---------- a list that changes length is edited in place, not replaced ----------

def test_removing_list_items_keeps_the_comments_around_the_ones_that_stay():
    """`config set gates.preset none`: the Python gates go, the stubs and Jev stay."""
    before = GATES_TEMPLATE.read_text()
    data = yaml.safe_load(before)
    data["gates"] = [g for g in data["gates"] if g["name"] == "jev"]

    after = render_yaml(data, before)

    assert yaml.safe_load(after) == data
    removed = before.count("\n") - after.count("\n")
    assert removed == 17  # the three python rows and nothing else
    assert "# --- TypeScript / Node" in after
    assert "# --- Jev (TypeSafe semantic gate)" in after
    assert after.endswith(before[before.index("  - name: jev"):])


def test_appending_and_inserting_list_items_keeps_every_comment():
    before = "items:\n  # first\n  - a\n  # second\n  - b\n# tail\nother: 1\n"
    data = {"items": ["z", "a", "b", "c"], "other": 1}

    after = render_yaml(data, before)

    assert yaml.safe_load(after) == data
    assert _comments(after) == _comments(before)


def test_deleting_a_run_of_items_drops_the_comments_between_them_only():
    """Lines between two deleted items are about them; lines after the run are not."""
    before = (
        "items:\n"
        "  - name: keep\n"
        "    n: 1\n"
        "  - name: a\n"
        "    n: 2\n"
        "  # about b only\n"
        "  - name: b\n"
        "    n: 3\n"
        "  # about what follows\n"
        "  - name: last\n"
        "    n: 4\n"
    )
    data = yaml.safe_load(before)
    data["items"] = [data["items"][0], data["items"][3]]

    after = render_yaml(data, before)

    assert yaml.safe_load(after) == data
    assert "about b only" not in after
    assert "  # about what follows\n  - name: last\n" in after
