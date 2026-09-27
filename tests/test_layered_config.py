"""Explicit layered config, legacy compatibility and provenance [NOLOG]."""

import pytest
import yaml

from dkify.config import ConfigError, layered, load

MARKER = {"schema": "dk.layered.v1", "mode": "sparse", "inherit": "defaults"}


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home/.dk").mkdir(parents=True)
    (tmp_path / "project/.dk").mkdir(parents=True)
    return tmp_path / "project"


def write(root, name, data):
    (root / ".dk" / f"{name}.yaml").write_text(yaml.safe_dump(data, sort_keys=False))


def test_marked_models_field_merge_and_provenance(root):
    write(root.parent / "home", "models", {"models": {"mid": {"claude": "home"}}})
    write(root, "models", {"_dk": MARKER, "models": {"mid": {"codex": "project"}}})
    doc = load(".dk/models.yaml", root)
    assert doc.data["models"]["mid"]["claude"] == "home"
    assert doc.data["models"]["mid"]["codex"] == "project"
    assert doc.explain("models.mid.claude").layer == "machine"
    assert doc.explain("models.mid.codex").layer == "file"
    assert doc.explain("models.mid.goose.model").layer == "default"
    assert doc.explain("models.mid.claude").line == 3


def test_legacy_partial_stays_full(root):
    write(root, "models", {"models": {"mid": {"claude": "mine"}}})
    assert layered.effective("models", root) == {
        "models": {"mid": {"tier": None, "claude": "mine"}}
    }


@pytest.mark.parametrize(
    "body", [None, "", "gates: []\n", "reviewer: {enabled: false}\n"]
)
def test_no_legacy_gates_inherit(root, body):
    if body is not None:
        (root / ".dk/gates.yaml").write_text(body)
    assert layered.effective("gates", root)["gates"] == []


def test_tombstones_and_replacement(root):
    write(
        root,
        "gates",
        {
            "_dk": MARKER,
            "gates": [
                {"name": "pytest", "enabled": False},
                {"name": "mine", "command": "make mine"},
            ],
            "reviewer": None,
        },
    )
    doc = load(".dk/gates.yaml", root)
    assert "pytest" not in [g["name"] for g in doc.data["gates"]]
    assert doc.data["gates"][-1]["name"] == "mine"
    assert doc.data["reviewer"] is None
    assert doc.explain("gates.mine.command").layer == "file"
    assert doc.explain("gates.pytest.enabled").value is False
    write(root, "gates", {"_dk": dict(MARKER, inherit="none"), "gates": []})
    assert layered.effective("gates", root)["gates"] == []


@pytest.mark.parametrize(
    "marker", [{}, dict(MARKER, schema="future"), dict(MARKER, inherit="magic")]
)
def test_unsupported_marker_refuses(root, marker):
    write(root, "models", {"_dk": marker})
    with pytest.raises(ConfigError):
        layered.effective("models", root)


def test_duplicate_gates_refuse_before_merge(root):
    write(
        root,
        "gates",
        {
            "_dk": MARKER,
            "gates": [
                {"name": "pytest", "enabled": False},
                {"name": "pytest", "command": "x"},
            ],
        },
    )
    with pytest.raises(ConfigError):
        layered.effective("gates", root)


def test_prices_merge_and_diff(root):
    write(root, "prices", {"_dk": MARKER, "mid": {"prompt_per_mtok": 9.99}})
    result = layered.effective("prices", root)
    assert result["mid"]["prompt_per_mtok"] == 9.99
    assert (
        result["mid"]["completion_per_mtok"]
        == layered.packaged("prices")["mid"]["completion_per_mtok"]
    )
    assert layered.diff_from_packaged("prices", root) == {
        "mid": {"prompt_per_mtok": 9.99}
    }


def test_custom_prices_and_standalone_parity(root):
    from dkify.distributor import prices_stamp
    from dkify.pipeline.retry_policy import packaged_dkd_module

    write(root, "config", {"distributor": {"prices_path": "custom.yaml"}})
    (root / "custom.yaml").write_text(
        yaml.safe_dump({"_dk": MARKER, "mid": {"prompt_per_mtok": 7}})
    )
    effective = layered.effective("prices", root)
    report = packaged_dkd_module("telemetry.report")
    score = packaged_dkd_module("score")
    assert report.load_prices(effective) == score.load_default_prices(root)
    assert score.load_default_prices(root)["mid"].prompt == 7
    assert load(".dk/prices.yaml", root).path == root / "custom.yaml"
    assert prices_stamp(root).path == root / "custom.yaml"


def test_standalone_model_reader_and_runtime_marker_refusal(root):
    from dkify.agents.models import ensure_model_aliases, load_models
    from dkify.pipeline.retry_policy import packaged_dkd_module

    write(root, "models", {"_dk": MARKER, "models": {"mid": {"dkd": {"id": "my/id"}}}})
    standalone = packaged_dkd_module("config").load_lanes(root / ".dk/models.yaml")
    assert standalone == load_models(root)
    before = (root / ".dk/models.yaml").read_bytes()
    assert ensure_model_aliases(root) == []
    assert (root / ".dk/models.yaml").read_bytes() == before
    write(root, "models", {"_dk": dict(MARKER, schema="future")})
    with pytest.raises(ConfigError):
        load_models(root)
    with pytest.raises(ValueError):
        packaged_dkd_module("config").load_lanes(root / ".dk/models.yaml")


def test_reviewer_edit_preserves_sparse_gates_and_comments(root):
    from dkify.config.batch import apply

    write(
        root, "gates", {"_dk": MARKER, "gates": [{"name": "pytest", "enabled": False}]}
    )
    path = root / ".dk/gates.yaml"
    path.write_text("# owned comment\n" + path.read_text())
    apply(root, [("gates.reviewer.enabled", "false")])
    raw = yaml.safe_load(path.read_text())
    assert raw["gates"] == [{"name": "pytest", "enabled": False}]
    assert "# owned comment" in path.read_text()


def test_layered_reviewer_env_reaches_runtime_data(root):
    write(
        root,
        "gates",
        {"_dk": dict(MARKER, inherit="none"), "reviewer": {"enabled": False}},
    )
    document = load(".dk/gates.yaml", root, env={"DK_REVIEWER_ENABLED": "true"})
    assert document.data["reviewer"]["enabled"] is True
    assert document.explain("reviewer.enabled").layer == "env"


def test_gate_preset_edit_uses_tombstones(root):
    from dkify.config.qualified import current_preset, set_preset

    write(root, "gates", {"_dk": MARKER})
    path = root / ".dk/gates.yaml"
    path.write_text("# keep header\n" + path.read_text())
    set_preset(root, "none", force=True)
    raw = yaml.safe_load(path.read_text())
    assert "# keep header" in path.read_text()
    assert current_preset(root) == "none"
    assert all("command" not in r for r in raw["gates"])
    assert any(r.get("enabled") is False for r in raw["gates"])


def test_price_validation_and_collecting_legacy_rows(root):
    write(
        root,
        "prices",
        {
            "mid": {"prompt_per_mtok": "bad"},
            "valid": {
                "prompt_per_mtok": 1,
                "completion_per_mtok": 2,
                "last_verified": "2026-09-01",
            },
        },
    )
    with pytest.raises(ConfigError):
        load(".dk/prices.yaml", root)
    doc = load(".dk/prices.yaml", root, collect=True)
    assert set(doc.data) == {"valid"}
    assert doc.problems


def test_mixed_price_freshness_is_oldest_effective_row(root):
    from datetime import date

    from dkify.distributor import prices_stamp

    write(
        root,
        "prices",
        {
            "_dk": MARKER,
            "mid": {"last_verified": "2020-01-01"},
            "_meta": {"last_synced": "2026-09-27"},
        },
    )
    assert prices_stamp(root).when == date(2020, 1, 1)


def test_gate_diff_records_removal_and_order_escape(root):
    write(
        root, "gates", {"_dk": MARKER, "gates": [{"name": "pytest", "enabled": False}]}
    )
    assert layered.diff_from_packaged("gates", root) == {
        "gates": [{"name": "pytest", "enabled": False}]
    }
    write(
        root,
        "gates",
        {
            "_dk": dict(MARKER, inherit="none"),
            "gates": [
                {"name": "jev", "command": "j"},
                {"name": "ruff", "command": "r"},
            ],
        },
    )
    assert layered.diff_from_packaged("gates", root)["_dk"]["inherit"] == "none"


def test_packaged_price_resource_matches_scaffold():
    from dkify.scaffold.init import _find_templates_dir

    expected = yaml.safe_load(
        (_find_templates_dir() / "scaffold/prices.yaml").read_text()
    )
    assert layered.packaged("prices") == expected


@pytest.mark.parametrize("marked", [False, True])
def test_replacement_project_choice_survives_machine_changes(root, marked):
    payload = {"models": {"mid": {"claude": "sonnet"}}}
    if marked:
        payload["_dk"] = dict(MARKER, inherit="none")
    write(root, "models", payload)
    for model in ("home-first", "home-later"):
        write(
            root.parent / "home",
            "models",
            {"models": {"mid": {"claude": model}, "extra": {"claude": "extra"}}},
        )
        assert layered.effective("models", root)["models"] == {
            "mid": {"tier": None, "claude": "sonnet"}
        }


def test_missing_selected_custom_prices_never_selects_inactive_default(root):
    from dkify.pipeline.retry_policy import packaged_dkd_module

    write(root, "config", {"distributor": {"prices_path": "missing.yaml"}})
    write(root, "prices", {"_dk": MARKER})
    assert layered.effective("prices", root) == {}
    assert packaged_dkd_module("score").load_default_prices(root) == {}


def test_gate_provenance_keeps_original_machine_index(root):
    write(
        root.parent / "home",
        "gates",
        {
            "gates": [
                {"name": "mine", "command": "make mine"},
                {"name": "pytest", "command": "machine-test"},
            ]
        },
    )
    write(root, "gates", {"_dk": MARKER, "gates": [{"name": "ruff", "enabled": False}]})
    doc = load(".dk/gates.yaml", root)
    origin = doc.explain("gates.pytest.command")
    assert origin.layer == "machine"
    assert origin.line == 5
    assert origin.source.endswith("home/.dk/gates.yaml")
    assert doc.explain("gates.mypy.command").source.endswith("scaffold/gates.yaml")


def test_diff_uses_replacement_for_unrepresentable_model_omissions(root):
    write(root, "models", {"models": {"mid": {"claude": "sonnet"}}})
    result = layered.diff_from_packaged("models", root)
    assert result["_dk"]["inherit"] == "none"
    assert result["models"] == {"mid": {"tier": None, "claude": "sonnet"}}


def test_preset_edit_retains_future_gate_tombstone(root):
    from dkify.config.qualified import set_preset

    write(
        root,
        "gates",
        {"_dk": MARKER, "gates": [{"name": "future-gate", "enabled": False}]},
    )
    set_preset(root, "none", force=True)
    raw = yaml.safe_load((root / ".dk/gates.yaml").read_text())
    assert {"name": "future-gate", "enabled": False} in raw["gates"]


def test_reintroduced_gate_does_not_report_removed_origin(root):
    write(
        root.parent / "home", "gates", {"gates": [{"name": "pytest", "enabled": False}]}
    )
    write(
        root,
        "gates",
        {"_dk": MARKER, "gates": [{"name": "pytest", "command": "new-test"}]},
    )
    doc = load(".dk/gates.yaml", root)
    assert doc.explain("gates.pytest.enabled") is None
    assert doc.explain("gates.pytest.command").value == "new-test"


def test_effective_none_means_cwd_and_packaged_is_hermetic(root, monkeypatch):
    monkeypatch.chdir(root)
    write(root, "models", {"models": {"mid": {"claude": "project-choice"}}})
    write(
        root.parent / "home",
        "models",
        {"models": {"mid": {"claude": "machine-choice"}}},
    )
    assert layered.effective("models") == layered.effective("models", root)
    assert layered.effective("models")["models"]["mid"]["claude"] == "project-choice"
    assert layered.packaged("models")["models"]["mid"]["claude"] == "sonnet"


def test_malformed_legacy_prices_freshness_is_missing(root):
    from dkify.distributor import prices_stamp

    path = root / ".dk/prices.yaml"
    path.write_text("mid: [")
    stamp = prices_stamp(root)
    assert stamp.path == path
    assert stamp.source == "missing"
    assert stamp.when is None


@pytest.mark.parametrize("brief", [False, True])
def test_malformed_legacy_prices_status_still_reports(root, monkeypatch, brief):
    from typer.testing import CliRunner

    from dkify.distributor import distributor_app

    monkeypatch.chdir(root)
    write(root, "config", {"distributor": {"mode": "on"}})
    (root / ".dk/prices.yaml").write_text("mid: [")
    result = CliRunner().invoke(
        distributor_app, ["status", *(["--brief"] if brief else [])]
    )
    assert result.exit_code == 0, result.exception
    if brief:
        assert "distributor: on" in result.output
        assert "prices" not in result.output
    else:
        assert "Prices" in result.output
        assert "never synced" in result.output


def test_unsupported_price_marker_still_refuses_freshness_and_status(root, monkeypatch):
    from typer.testing import CliRunner

    from dkify.distributor import distributor_app, prices_stamp

    monkeypatch.chdir(root)
    write(root, "config", {"distributor": {"mode": "on"}})
    write(root, "prices", {"_dk": dict(MARKER, schema="dk.layered.future")})
    with pytest.raises(layered.LayeredConfigError, match="unsupported"):
        prices_stamp(root)
    for args in (["status"], ["status", "--brief"]):
        result = CliRunner().invoke(distributor_app, args)
        assert result.exit_code != 0
        assert isinstance(result.exception, layered.LayeredConfigError)


@pytest.mark.parametrize("replacement", [None, "mid: ["])
def test_prices_freshness_handles_file_change_before_metadata_read(
    root, monkeypatch, replacement
):
    from dkify.distributor import prices_stamp

    write(root, "prices", {})
    path = root / ".dk/prices.yaml"
    original = layered.effective

    def change_after_effective(*args, **kwargs):
        result = original(*args, **kwargs)
        if replacement is None:
            path.unlink()
        else:
            path.write_text(replacement)
        return result

    monkeypatch.setattr(layered, "effective", change_after_effective)
    stamp = prices_stamp(root)
    assert stamp.path == path
    assert stamp.source == "missing"
    assert stamp.when is None
