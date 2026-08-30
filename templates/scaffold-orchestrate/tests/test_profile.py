"""cli._resolve_profile + _config_from_args — named profiles resolve base_url /
workspace / api_key_env from the bindings registry; explicit flags still win."""

import argparse
import textwrap

from plane import cli
from plane.config import DEFAULT_BASE_URL


def _bindings(tmp_path):
    p = tmp_path / "plane-bindings.yaml"
    p.write_text(textwrap.dedent("""\
        defaults:
          base_url: https://api.plane.so/
        entities:
          - name: data-kinetic
            workspace_slug: dkc
            api_key_env: PLANE_API_KEY
          - name: moon-knight
            workspace_slug: moon-knight
            base_url: https://plane.example.internal
            api_key_env: MOON_KNIGHT_PLANE_API_KEY
            domains:
              sandbox:
                project_id: proj-123
    """), encoding="utf-8")
    return str(p)


def test_resolve_profile_self_host(tmp_path):
    prof = cli._resolve_profile("plane-moon-knight", _bindings(tmp_path))
    assert prof["base_url"] == "https://plane.example.internal"
    assert prof["workspace_slug"] == "moon-knight"
    assert prof["api_key_env"] == "MOON_KNIGHT_PLANE_API_KEY"
    assert prof["project_id"] == "proj-123"


def test_resolve_profile_cloud_uses_default_base(tmp_path):
    prof = cli._resolve_profile("plane-cloud-dkc", _bindings(tmp_path))
    assert prof["base_url"] == "https://api.plane.so/"      # no per-entity override
    assert prof["api_key_env"] == "PLANE_API_KEY"


def test_resolve_profile_unknown_returns_empty(tmp_path):
    assert cli._resolve_profile("plane-nope", _bindings(tmp_path)) == {}


def _args(**kw):
    base = dict(profile=None, binding=".dk/plane-bindings.yaml", base_url=None,
                workspace=None, project=None, feature=None, map=".x", auth="api_key",
                api_key_env="PLANE_API_KEY", per_page=100, rate_limit=60, dry_run=False)
    base.update(kw)
    return argparse.Namespace(**base)


def test_config_from_args_applies_profile_then_flags(tmp_path):
    b = _bindings(tmp_path)
    cfg = cli._config_from_args(_args(profile="plane-moon-knight", binding=b))
    assert cfg.base_url == "https://plane.example.internal"
    assert cfg.workspace_slug == "moon-knight"
    assert cfg.api_key_env == "MOON_KNIGHT_PLANE_API_KEY"
    # explicit flag overrides the profile
    cfg2 = cli._config_from_args(_args(profile="plane-moon-knight", binding=b,
                                       workspace="other"))
    assert cfg2.workspace_slug == "other"


def test_config_from_args_no_profile_is_unchanged():
    cfg = cli._config_from_args(_args())
    assert cfg.base_url == DEFAULT_BASE_URL and cfg.api_key_env == "PLANE_API_KEY"
