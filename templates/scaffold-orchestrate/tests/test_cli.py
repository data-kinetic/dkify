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
