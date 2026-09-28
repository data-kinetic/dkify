"""Finding order and check ownership for the doctor table. [NOLOG]"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

import pytest

import dkify.doctor as doctor

GOLDEN_DIR = Path(__file__).parent / "golden" / "doctor"


@pytest.fixture(autouse=True)
def stable_machine(monkeypatch, tmp_path, editable_install):
    base = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
    monkeypatch.setenv(f"GIT_CONFIG_KEY_{base}", "commit.gpgsign")
    monkeypatch.setenv(f"GIT_CONFIG_VALUE_{base}", "false")
    monkeypatch.setenv("GIT_CONFIG_COUNT", str(base + 1))
    original_which = shutil.which
    monkeypatch.setattr(
        shutil, "which", lambda name: original_which(name) if name == "git" else None
    )
    monkeypatch.setattr("dkify.services.read_state", lambda: {})
    # A central runtime bootstrapped under the real ~/.dk would drop DK034 from the golden.
    # (Retained generations are pinned for every test in conftest.)
    monkeypatch.setattr("dkify.dkd_runtime.ready", lambda: None)
    monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path / "uv-tools"))
    for key in ("NVIDIA_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(key, raising=False)


@pytest.mark.parametrize("fixture_name", ["rc1_project", "fresh_full", "scaffold_251"])
def test_doctor_findings_match_golden(request, fixture_name, scaffold_factory):
    root = (
        scaffold_factory(
            profile="full", agents=("claude", "codex", "goose"), distributor="on"
        )
        if fixture_name == "fresh_full"
        else request.getfixturevalue(fixture_name)
    )
    findings = doctor.collect(root)
    assert not any(f.title == "could not compare against the templates" for f in findings)
    actual = [[f.code, f.level, f.title] for f in findings]
    path = GOLDEN_DIR / f"{fixture_name}.json"
    if os.environ.get("DKIFY_CAPTURE_GOLDEN") == "1":
        path = Path(os.environ.get("DKIFY_GOLDEN_DIR", str(GOLDEN_DIR))) / path.name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(actual, indent=2) + "\n")
    assert actual == json.loads(path.read_text())


def test_every_documented_code_has_exactly_one_check():
    ranges = doctor.__doc__.split("CODE RANGES.", 1)[1]
    codes = set()
    for first, last in re.findall(r"DK(\d{3})(?:[–-]DK(\d{3}))?", ranges):
        codes.update(f"DK{n:03d}" for n in range(int(first), int(last or first) + 1))
    owned = [
        code
        for check in (*doctor.CHECKS, *doctor.SESSION_CHECKS)
        for code in check.codes
    ]
    assert set(owned) | {"DK055"} == codes
    assert len(owned) == len(set(owned))
    assert [check.codes for check in doctor.CHECKS[:2]] == [("DK047",), ("DK001",)]


def test_each_check_declares_the_codes_it_emits(scaffold_251):
    from dkify.config import read_config
    from dkify.scaffold import manifest as mf

    for layout in ("released", "linked"):
        if layout == "linked":
            agents_md = scaffold_251 / "AGENTS.md"
            agents_md.unlink()
            agents_md.symlink_to("CLAUDE.md")
        ctx = doctor.DoctorCtx(
            scaffold_251, read_config(scaffold_251), mf.load(scaffold_251), None, None
        )
        for check in doctor.CHECKS:
            emitted = {finding.code for finding in check.run(ctx)}
            assert emitted <= set(check.codes), (
                layout,
                check.run.__name__,
                emitted,
                check.codes,
            )


def test_a_check_that_raises_becomes_one_finding(monkeypatch, tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / ".dk").mkdir()
    original = doctor.CHECKS

    class Broken:
        codes = ("DK999",)

        def run(self, ctx):
            raise RuntimeError("sensitive payload")

    reached = []

    class AfterBroken:
        codes = ("DK998",)

        def run(self, ctx):
            reached.append(True)
            return [doctor.Finding("info", "DK998", "continued", "", "")]

    monkeypatch.setattr(doctor, "CHECKS", (original[0], Broken(), AfterBroken(), *original[1:]))
    findings = doctor.collect(root)
    crashes = [f for f in findings if f.code == "DK055"]
    assert len(crashes) == 1
    assert crashes[0].level == "error"
    assert "DK999" in crashes[0].title
    assert "sensitive payload" not in str(crashes[0])
    assert "--verbose" not in crashes[0].remedy
    assert "inspect the named check" in crashes[0].remedy
    assert reached and any(f.code == "DK998" for f in findings)
