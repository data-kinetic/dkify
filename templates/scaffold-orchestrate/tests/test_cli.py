"""CLI — arg parsing, config mapping, doctor envelope without creds."""

import io
import json
from contextlib import redirect_stdout

from plane import cli


def test_parser_defaults_and_api_key_env():
    args = cli._build_parser().parse_args(
        ["doctor", "--workspace", "dkc", "--api-key-env", "BLAI_PLANE_API_KEY"])
    cfg = cli._config_from_args(args)
    assert cfg.workspace_slug == "dkc"
    assert cfg.api_key_env == "BLAI_PLANE_API_KEY"
    assert cfg.base_url.endswith("plane.so/")


def test_doctor_without_creds_returns_ok_envelope(monkeypatch):
    # ensure the chosen env var is absent so resolve_secret fails gracefully
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = cli.main(["doctor", "--workspace", "dkc",
                       "--api-key-env", "DOES_NOT_EXIST"])
    out = json.loads(buf.getvalue())
    assert rc == 0
    assert out["ok"] is True
    assert out["verb"] == "doctor"
    assert out["result"]["creds_present"] is False


def _doctor(*extra):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = cli.main(["doctor", "--workspace", "dkc", "--api-key-env", "DOES_NOT_EXIST",
                       *extra])
    return rc, json.loads(buf.getvalue())


def test_doctor_reports_stage_maps_to_cycle_as_unsupported(monkeypatch):
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)
    rc, out = _doctor("--stage-maps-to", "cycle")
    assert rc == 3  # EXIT_CONFIG
    finding, = out["result"]["findings"]
    assert finding["severity"] == "error"
    assert finding["code"] == "stage_maps_to_cycle"
    assert "dkify upgrade" in finding["remedy"]
    assert out["result"]["creds_present"] is False  # the rest of doctor still reported


def test_doctor_accepts_stage_maps_to_work_item(monkeypatch):
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)
    rc, out = _doctor("--stage-maps-to", "work_item")
    assert rc == 0
    assert out["result"]["findings"] == []


def test_doctor_rejects_unknown_stage_maps_to(monkeypatch):
    monkeypatch.delenv("DOES_NOT_EXIST", raising=False)
    rc, out = _doctor("--stage-maps-to", "module")
    assert rc == 3
    assert out["result"]["findings"][0]["code"] == "stage_maps_to_unknown"


def test_no_verb_prints_help_returns_ok():
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = cli.main([])
    assert rc == 0


def test_status_requires_feature(monkeypatch):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = cli.main(["status"])   # no --feature
    out = json.loads(buf.getvalue())
    assert out["ok"] is False
    assert out["error"]["kind"] == "bad_args"
    assert rc == 2


def test_hydrate_is_project_level_verb():
    args = cli._build_parser().parse_args(
        ["hydrate", "--entity", "data-kinetic", "--domain", "product"])
    assert args.verb == "hydrate"
    assert args.entity == "data-kinetic"
    assert args.domain == "product"


def test_link_and_ref_take_positional_targets():
    args = cli._build_parser().parse_args(["link", "stage:demo/2", "DKOSPLAT-61"])
    assert (args.verb, args.targets) == ("link", ["stage:demo/2", "DKOSPLAT-61"])
    args = cli._build_parser().parse_args(["ref", "w61", "--subject", "fix: x"])
    assert (args.verb, args.targets, args.subject) == ("ref", ["w61"], "fix: x")


def test_reconcile_merged_is_repeatable_with_the_in_flight_default():
    args = cli._build_parser().parse_args(
        ["reconcile", "--merged", "DKOSPLAT-61", "--merged", "w62"])
    assert args.merged == ["DKOSPLAT-61", "w62"]
    assert args.in_flight_label == "dk:in-flight"
    assert cli._build_parser().parse_args(["reconcile"]).merged == []


def test_parse_ref_splits_project_identifier_and_sequence_id():
    from plane.client import parse_ref
    assert parse_ref("DKOSPLAT-61") == ("DKOSPLAT", "61")
    assert parse_ref("dkosplat-61") == ("DKOSPLAT", "61")
    assert parse_ref("61") is None and parse_ref("stage:demo/2") is None
