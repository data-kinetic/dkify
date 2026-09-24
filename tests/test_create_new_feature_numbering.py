"""create-new-feature.sh numbers features in base 10, whatever the zero padding.

THE BUG: bash reads a leading-zero number as octal, so `[[ 008 -gt 0 ]]` is an error
("value too great for base"). Inside an `if` that error is just "false" and `set -e` does not
fire, so a project with 008 or 009 silently got its next feature numbered 001.
"""

import json
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "templates" / "scripts" / "create-new-feature.sh"


def _next_number(tmp_path: Path, existing: list[str]) -> str:
    for name in existing:
        (tmp_path / ".dk" / "specs" / name).mkdir(parents=True)
    result = subprocess.run(
        ["bash", str(SCRIPT), "--json", "--short-name", "x", "brief"],
        cwd=tmp_path, capture_output=True, text=True, check=True,
    )
    assert "value too great for base" not in result.stderr
    return json.loads(result.stdout[result.stdout.index("{"):])["FEATURE_NUM"]


@pytest.mark.parametrize(
    ("existing", "expected"),
    [
        (["008-a"], "009"),
        (["008-a", "009-b"], "010"),
        (["007-a", "010-b", "009-c"], "011"),
        (["099-a"], "100"),
    ],
)
def test_zero_padded_numbers_are_read_in_base_10(tmp_path, existing, expected):
    assert _next_number(tmp_path, existing) == expected


def test_an_empty_specs_dir_starts_at_001(tmp_path):
    assert _next_number(tmp_path, []) == "001"
