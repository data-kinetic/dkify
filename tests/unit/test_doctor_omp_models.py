"""#742: an omp lane pin without a provider is resolved by the agent's own account — the `gpt-5.5` Codex refusal."""

from __future__ import annotations

from pathlib import Path


def test_a_bare_omp_lane_model_is_a_doctor_finding(tmp_path: Path) -> None:
    from dkify import doctor

    project = tmp_path / "p"
    (project / ".dk").mkdir(parents=True)
    (project / ".dk" / "config.toml").write_text('agents = ["omp"]\n\n[lanes.fast]\nomp = "gpt-5.5"\n')
    codes = {f.code for f in doctor.collect(project)}
    assert "doctor.omp-model-shape" in codes


def test_a_provider_qualified_omp_lane_model_is_quiet(tmp_path: Path) -> None:
    from dkify import doctor

    project = tmp_path / "p"
    (project / ".dk").mkdir(parents=True)
    (project / ".dk" / "config.toml").write_text('agents = ["omp"]\n\n[lanes.fast]\nomp = "openrouter/a/b"\n')
    assert "doctor.omp-model-shape" not in {f.code for f in doctor.collect(project)}
