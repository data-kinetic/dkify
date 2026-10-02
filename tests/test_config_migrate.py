"""`normalize_command_ids` rewrites only what the command registry resolves (spec 015).

A core spelling (`dk.plan`) or a registered pack's legacy alias is rewritten; an app ID,
or any ID the registry does not know, is left exactly as written. [NOLOG]
"""
from __future__ import annotations

from dkify.config import migrate
from dkify.config.types import Context
from tests.app_harness_fixtures import make_harness

AUTO = ".dk/pipelines/auto.yaml"


def _pipeline(root, *commands):
    path = root / AUTO
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("phases:\n" + "".join(f"  - command: {c}\n" for c in commands))
    return path


def test_an_app_id_is_not_rewritten_even_with_no_known_commands(tmp_path, monkeypatch):
    """The empty-catalog case once rewrote every syntactic dk spelling, app IDs included."""
    monkeypatch.setattr(Context, "known_commands", lambda self: ())
    make_harness(tmp_path, "dataset")
    path = _pipeline(tmp_path, "dataset-onboard", "dk.plan")
    rewrites = migrate.normalize_command_ids(tmp_path)
    assert [(r.old, r.new) for r in rewrites] == [("dk.plan", "dk-plan")]
    assert "command: dataset-onboard\n" in path.read_text()


def test_an_unregistered_dashed_id_is_left_as_written(tmp_path):
    path = _pipeline(tmp_path, "dataset-onboard")
    assert migrate.normalize_command_ids(tmp_path) == []
    assert path.read_text() == "phases:\n  - command: dataset-onboard\n"


def test_a_check_writes_nothing(tmp_path):
    path = _pipeline(tmp_path, "dk.specify")
    before = path.read_text()
    assert [(r.old, r.new) for r in migrate.normalize_command_ids(tmp_path, apply=False)] == [
        ("dk.specify", "dk-specify")]
    assert path.read_text() == before


def _with_cap(root):
    """`cap` installed: the wheel ships it dashed, so `cap.setup` is its legacy alias."""
    import yaml

    config = root / ".dk/config.yaml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(yaml.safe_dump({"name": "demo", "packs": ["cap"]}))


def test_a_dotted_pack_id_is_rewritten_to_its_dashed_id(tmp_path):
    """Spec 015 FR-034: a typed `CommandId` field naming `cap.setup` becomes `cap-setup`,
    by a line edit that keeps the rest of the file, and each rewrite is reported."""
    _with_cap(tmp_path)
    path = _pipeline(tmp_path, "cap.setup", "dk.plan", "cap-run")
    path.write_text("# my pipeline\n" + path.read_text())
    rewrites = migrate.normalize_command_ids(tmp_path)
    assert [(r.old, r.new) for r in rewrites] == [("cap.setup", "cap-setup"),
                                                   ("dk.plan", "dk-plan")]
    assert path.read_text() == ("# my pipeline\nphases:\n  - command: cap-setup\n"
                                "  - command: dk-plan\n  - command: cap-run\n")
    assert "'cap.setup' -> 'cap-setup'" in rewrites[0].describe()


def test_a_dotted_pack_id_is_left_when_the_pack_is_not_installed(tmp_path):
    path = _pipeline(tmp_path, "cap.setup")
    assert migrate.normalize_command_ids(tmp_path) == []
    assert path.read_text() == "phases:\n  - command: cap.setup\n"


def test_a_pack_rewrite_under_check_writes_nothing(tmp_path):
    _with_cap(tmp_path)
    path = _pipeline(tmp_path, "cap.setup")
    rewrites = migrate.normalize_command_ids(tmp_path, apply=False)
    assert [(r.old, r.new) for r in rewrites] == [("cap.setup", "cap-setup")]
    assert path.read_text() == "phases:\n  - command: cap.setup\n"
