import json
from pathlib import Path

import pytest

from dkify.command_names import from_v1_command, normalize_command, to_v1_command


FIXTURES = json.loads(
    (Path(__file__).resolve().parents[1] / "schemas/command-normalization.fixtures.json").read_text()
)


@pytest.mark.parametrize("fixture", FIXTURES)
def test_golden_command_normalization(fixture):
    assert normalize_command(fixture["input"]) == fixture["canonical"]
    assert to_v1_command(fixture["input"]) == fixture["v1"]


def test_v1_translation_is_explicit_and_reversible():
    assert to_v1_command("dk-plan") == "dk.plan"
    assert from_v1_command("dk.plan") == "dk-plan"


@pytest.mark.parametrize("value", ["", "dk_foo", "../plan", "dk-plan!"])
def test_invalid_commands_fail_closed(value):
    with pytest.raises(ValueError):
        normalize_command(value)
