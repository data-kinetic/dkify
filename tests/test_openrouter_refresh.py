"""Identity-bound refresh, offline boundaries and coherent publication. [NOLOG]"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from dkify.config import layered

MARKER = {"schema": "dk.layered.v1", "mode": "sparse", "inherit": "defaults"}


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    import socket

    def deny(*args, **kwargs):
        raise AssertionError("refresh test attempted a real connection")

    monkeypatch.setattr(socket, "create_connection", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect_ex", deny)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-test-key")
    monkeypatch.delenv("DK_NO_REFRESH", raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def project(root, model="vendor/a"):
    (root / ".dk").mkdir(parents=True)
    (root / ".dk/config.yaml").write_text("name: test\n")
    (root / ".dk/models.yaml").write_text(
        yaml.safe_dump(
            {
                "_dk": MARKER,
                "models": {"fast": {"dkd": {"provider": "openrouter", "id": model}}},
            }
        )
    )
    (root / ".dk/prices.yaml").write_text(yaml.safe_dump({"_dk": MARKER}))
    return root


def catalogue():
    return {
        "data": [
            {
                "id": "vendor/a",
                "context_length": 12345,
                "pricing": {"prompt": "0.000002", "completion": "0.000006"},
            },
            {
                "id": "vendor/b",
                "context_length": 999,
                "pricing": {"prompt": "0", "completion": "0.000003"},
            },
        ]
    }


def response(monkeypatch, payload=None, status=200):
    from dkify.config import refresh

    calls = []

    class Response:
        def __init__(self):
            self.headers = {"ETag": '"test"'}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def read(self, *args):
            return json.dumps(payload or catalogue()).encode()

        def getcode(self):
            return status

    def open_(request, timeout):
        calls.append((request, timeout))
        return Response()

    monkeypatch.setattr(refresh.urllib.request, "urlopen", open_)
    return calls


def test_refresh_with_recorded_fixture_updates_cache_and_effective_prices(
    isolated, monkeypatch
):
    from dkify.config import load, refresh

    a = project(isolated / "a")
    b = project(isolated / "b", "vendor/b")
    calls = response(monkeypatch)
    refresh.fetch()
    assert calls[0][1] <= 5
    assert layered.effective("prices", a)["fast"]["prompt_per_mtok"] == 2
    assert layered.effective("prices", b)["fast"]["prompt_per_mtok"] == 0
    doc = load(".dk/prices.yaml", a)
    assert doc.explain("fast.prompt_per_mtok").layer == "cache"
    (a / ".dk/prices.yaml").write_text(
        yaml.safe_dump({"_dk": MARKER, "fast": {"prompt_per_mtok": 17}})
    )
    assert layered.effective("prices", a)["fast"]["prompt_per_mtok"] == 17
    assert layered.effective("models", a)["models"]["fast"]["dkd"]["id"] == "vendor/a"


def test_ttl_skips_a_fresh_cache(isolated, monkeypatch):
    from dkify.config import refresh

    project(isolated / "p")
    monkeypatch.chdir(isolated / "p")
    calls = response(monkeypatch)
    refresh.fetch()
    refresh.maybe(
        SimpleNamespace(
            params={},
            meta={"pin_argv": ("config", "show")},
            invoked_subcommand="config",
            resilient_parsing=False,
        )
    )
    assert len(calls) == 1


@pytest.mark.parametrize(
    "argv",
    [
        ("--version",),
        ("init", "--help"),
        ("doctor",),
        ("check",),
        ("upgrade", "--check"),
        ("mcp", "serve"),
        ("distributor", "status", "--brief"),
        ("namespace", "hook"),
        ("--no-refresh", "config", "show"),
    ],
)
def test_offline_command_gates(isolated, monkeypatch, argv):
    from dkify.config import refresh

    calls = response(monkeypatch)
    refresh.maybe(
        SimpleNamespace(
            params={},
            meta={"pin_argv": argv},
            invoked_subcommand=argv[0],
            resilient_parsing=False,
        )
    )
    assert calls == []
    assert not (Path.home() / ".dk/cache").exists()


@pytest.mark.parametrize("gate", ["key", "env", "config"])
def test_no_key_no_network_no_flag_make_no_call(isolated, monkeypatch, gate):
    from dkify.config import refresh

    root = project(isolated / "p")
    monkeypatch.chdir(root)
    if gate == "key":
        monkeypatch.delenv("OPENROUTER_API_KEY")
    if gate == "env":
        monkeypatch.setenv("DK_NO_REFRESH", "1")
    if gate == "config":
        (root / ".dk/config.yaml").write_text(
            "name: test\nrefresh:\n  enabled: false\n"
        )
    calls = response(monkeypatch)
    refresh.maybe(
        SimpleNamespace(
            params={},
            meta={"pin_argv": ("config", "show")},
            invoked_subcommand="config",
            resilient_parsing=False,
        )
    )
    assert not calls
    assert not (Path.home() / ".dk/cache").exists()


def test_failure_falls_back_to_packaged_with_one_line(isolated, monkeypatch, capsys):
    from dkify.config import refresh

    root = project(isolated / "p")
    monkeypatch.chdir(root)

    def fail(*a, **k):
        raise OSError("SECRET fake-test-key")

    monkeypatch.setattr(refresh.urllib.request, "urlopen", fail)
    refresh.maybe(
        SimpleNamespace(
            params={},
            meta={"pin_argv": ("config", "show")},
            invoked_subcommand="config",
            resilient_parsing=False,
        )
    )
    out = capsys.readouterr()
    assert not out.out and len(out.err.splitlines()) == 1 and "SECRET" not in out.err
    assert (
        layered.effective("prices", root)["fast"]["prompt_per_mtok"]
        == layered.packaged("prices")["fast"]["prompt_per_mtok"]
    )


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-1", "oops"])
def test_invalid_catalogue_preserves_snapshot(isolated, monkeypatch, bad):
    from dkify.config import refresh

    response(monkeypatch)
    refresh.fetch()
    before = refresh.cache_path().read_bytes()
    payload = catalogue()
    payload["data"][1]["pricing"]["prompt"] = bad
    response(monkeypatch, payload)
    with pytest.raises(ValueError):
        refresh.fetch()
    assert refresh.cache_path().read_bytes() == before


def test_304_requires_valid_snapshot(isolated, monkeypatch):
    from dkify.config import refresh

    response(monkeypatch, status=304)
    with pytest.raises(ValueError):
        refresh.fetch()
    response(monkeypatch)
    refresh.fetch()
    before = refresh.shared().read_snapshot()
    calls = response(monkeypatch, status=304)
    refresh.fetch()
    after = refresh.shared().read_snapshot()
    assert calls[0][0].get_header("If-none-match") == '"test"'
    assert after["catalogue"] == before["catalogue"]
    assert after["fetched_at"] > before["fetched_at"]


def test_standalone_parity_custom_path_and_machine_precedence(isolated, monkeypatch):
    from dkify.config import refresh
    from dkify.pipeline.retry_policy import packaged_dkd_module

    root = project(isolated / "p")
    (root / ".dk/config.yaml").write_text(
        "name: test\ndistributor:\n  prices_path: custom.yaml\n"
    )
    (root / "custom.yaml").write_text(yaml.safe_dump({"_dk": MARKER}))
    response(monkeypatch)
    refresh.fetch()
    io = packaged_dkd_module("layered_io")
    native = layered.effective("prices", root)
    standalone = io.read("prices", root / "custom.yaml", project_root=root)
    assert (
        native["fast"]["prompt_per_mtok"] == standalone["fast"]["prompt_per_mtok"] == 2
    )
    machine = Path.home() / ".dk/prices.yaml"
    machine.write_text(yaml.safe_dump({"_dk": MARKER, "fast": {"prompt_per_mtok": 8}}))
    assert layered.effective("prices", root)["fast"]["prompt_per_mtok"] == 8
    assert (
        io.read("prices", root / "custom.yaml", project_root=root)["fast"][
            "prompt_per_mtok"
        ]
        == 8
    )
    assert (
        io.read("models", root / ".dk/models.yaml")["models"]["fast"]["dkd"]["ctx"]
        == 12345
    )


@pytest.mark.parametrize("marker", [None, {**MARKER, "inherit": "none"}])
def test_legacy_and_replacement_do_not_inherit_cache(isolated, monkeypatch, marker):
    from dkify.config import refresh
    from dkify.pipeline.retry_policy import packaged_dkd_module

    root = project(isolated / "p")
    prices = {
        "fast": {
            "prompt_per_mtok": 12,
            "completion_per_mtok": 13,
            "last_verified": "2026-01-01",
        }
    }
    if marker:
        prices["_dk"] = marker
    path = root / ".dk/prices.yaml"
    path.write_text(yaml.safe_dump(prices))
    response(monkeypatch)
    refresh.fetch()
    assert layered.effective("prices", root)["fast"]["prompt_per_mtok"] == 12
    assert (
        packaged_dkd_module("layered_io").read("prices", path)["fast"][
            "prompt_per_mtok"
        ]
        == 12
    )


def test_publication_interruption_preserves_snapshot(isolated, monkeypatch):
    from dkify.config import refresh
    from dkify.telemetry import outbox

    response(monkeypatch)
    refresh.fetch()
    before = refresh.cache_path().read_bytes()

    def fail(*args):
        raise OSError("interrupted")

    monkeypatch.setattr(outbox.os, "replace", fail)
    with pytest.raises(OSError):
        refresh.fetch()
    assert refresh.cache_path().read_bytes() == before
    assert refresh.shared().read_snapshot() is not None


def test_concurrent_refresh_does_not_wait_or_make_second_request(isolated, monkeypatch):
    import fcntl

    from dkify.config import refresh

    calls = response(monkeypatch)
    refresh.cache_path().parent.mkdir(parents=True)
    with (refresh.cache_path().parent / ".refresh.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            refresh.fetch()
    assert not calls


def test_deadline_has_no_late_publication(isolated, monkeypatch):
    import threading

    from dkify.config import refresh

    release = threading.Event()
    ended = threading.Event()
    response(monkeypatch)
    original = refresh._request

    def slow(previous, api_key):
        release.wait(2)
        try:
            return original(previous, api_key)
        finally:
            ended.set()

    monkeypatch.setattr(refresh, "_request", slow)
    monkeypatch.setattr(refresh, "TIMEOUT", 0.02)
    try:
        with pytest.raises(TimeoutError):
            refresh.fetch()
    finally:
        release.set()
    assert ended.wait(2)
    assert not refresh.cache_path().exists()


def test_doctor_dk037_reports_snapshot_age(isolated, monkeypatch):
    import dkify.dkd_runtime as runtime
    from dkify.config import refresh
    from dkify.doctor import CHECKS

    distributor = next(check.run for check in CHECKS if "DK037" in check.codes)

    root = project(isolated / "p")
    monkeypatch.setattr(runtime, "retained", list)
    ctx = SimpleNamespace(project_root=root, config={})
    findings = distributor(ctx)
    finding = next(f for f in findings if f.code == "DK037")
    assert finding.level == "info" and "unavailable" in finding.title
    assert not refresh.cache_path().parent.exists()
    response(monkeypatch)
    refresh.fetch()
    snapshot = json.loads(refresh.cache_path().read_text())
    snapshot["fetched_at"] = "2001-01-01T00:00:00+00:00"
    refresh.cache_path().write_text(json.dumps(snapshot))
    finding = next(f for f in distributor(ctx) if f.code == "DK037")
    assert finding.level == "warn"


def test_sync_probes_and_stamps_independent_of_optional_cache(isolated, monkeypatch):
    from typer.testing import CliRunner

    import dkify.distributor as dist
    from dkify.cli import app
    from dkify.config import refresh

    root = project(isolated / "p")
    monkeypatch.chdir(root)
    events = []
    monkeypatch.setattr(
        dist, "_passthrough", lambda args, **kwargs: events.append(tuple(args)) or 0
    )
    monkeypatch.setattr(
        dist, "stamp_prices_synced", lambda root: events.append("stamp")
    )
    monkeypatch.setattr(refresh, "fetch", lambda **kwargs: events.append("cache"))
    runner = CliRunner()
    result = runner.invoke(
        app, ["--no-refresh", "distributor", "sync-models", "--json"]
    )
    assert result.exit_code == 0, result.output
    assert events == [("route", "--list-models", "--json"), "stamp"]
    events.clear()
    result = runner.invoke(app, ["distributor", "sync-models", "--json"])
    assert result.exit_code == 0, result.output
    assert events == [("route", "--list-models", "--json"), "stamp", "cache"]
    events.clear()
    monkeypatch.setattr(
        dist, "_passthrough", lambda args, **kwargs: events.append("failed-probe") or 7
    )
    result = runner.invoke(app, ["distributor", "sync-models", "--json"])
    assert result.exit_code == 7 and events == ["failed-probe"]


def test_custom_provider_binding_and_missing_id(isolated, monkeypatch):
    from dkify.config import refresh

    root = project(isolated / "p")
    models = yaml.safe_load((root / ".dk/models.yaml").read_text())
    models["models"]["fast"]["dkd"]["provider"] = "my-router"
    (root / ".dk/models.yaml").write_text(yaml.safe_dump(models))
    (root / ".dk/distributor.yaml").write_text(
        "providers:\n  my-router:\n    base_url: https://openrouter.ai/api/v1\n"
    )
    response(monkeypatch)
    refresh.fetch()
    assert layered.effective("prices", root)["fast"]["prompt_per_mtok"] == 2
    models["models"]["fast"]["dkd"]["id"] = "vendor/a:other"
    (root / ".dk/models.yaml").write_text(yaml.safe_dump(models))
    assert (
        layered.effective("prices", root)["fast"]["prompt_per_mtok"]
        == layered.packaged("prices")["fast"]["prompt_per_mtok"]
    )


@pytest.mark.parametrize("ttl", ["-1", "0", ".nan", ".inf", "wrong"])
def test_invalid_ttl_disables_optional_refresh(isolated, monkeypatch, ttl):
    from dkify.config import refresh

    root = project(isolated / "p")
    monkeypatch.chdir(root)
    (root / ".dk/config.yaml").write_text(f"name: test\nrefresh:\n  ttl_hours: {ttl}\n")
    calls = response(monkeypatch)
    refresh.maybe(
        SimpleNamespace(
            params={},
            meta={"pin_argv": ("config", "show")},
            invoked_subcommand="config",
            resilient_parsing=False,
        )
    )
    assert not calls and not refresh.cache_path().parent.exists()


def test_drift_no_refresh_is_still_explicit_network_and_preserves_exit(
    isolated, monkeypatch
):
    from typer.testing import CliRunner

    from dkify.cli import app
    from dkify.config import refresh

    root = project(isolated / "p", "retired/model")
    monkeypatch.chdir(root)
    monkeypatch.setenv("DK_NO_REFRESH", "1")
    calls = response(monkeypatch)
    result = CliRunner().invoke(app, ["--no-refresh", "distributor", "drift", "--json"])
    assert result.exit_code == 1, result.output
    assert any(row["kind"] == "retired" for row in json.loads(result.stdout))
    assert len(calls) == 1 and not refresh.cache_path().parent.exists()


@pytest.mark.parametrize(
    "args",
    [
        ["init", "--help"],
        ["doctor", "--help"],
        ["check", "--help"],
        ["mcp", "--help"],
        ["distributor", "status", "--brief"],
        ["--version"],
    ],
)
def test_actual_cli_offline_gates(isolated, monkeypatch, args):
    from typer.testing import CliRunner

    from dkify.cli import app
    from dkify.config import refresh

    root = project(isolated / "p")
    monkeypatch.chdir(root)
    calls = response(monkeypatch)
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert not calls and not refresh.cache_path().parent.exists()


def test_corrupt_cache_and_partial_catalogue_cannot_gain_freshness(
    isolated, monkeypatch
):
    from dkify.config import refresh

    response(monkeypatch)
    refresh.fetch()
    snapshot = json.loads(refresh.cache_path().read_text())
    del snapshot["catalogue"]["data"][0]["pricing"]["prompt"]
    refresh.cache_path().write_text(json.dumps(snapshot))
    calls = response(monkeypatch, status=304)
    with pytest.raises(ValueError):
        refresh.fetch()
    assert calls[0][0].get_header("If-none-match") is None
    assert refresh.shared().read_snapshot() is None


def test_partial_http_response_preserves_snapshot(isolated, monkeypatch):
    from dkify.config import refresh

    response(monkeypatch)
    refresh.fetch()
    before = refresh.cache_path().read_bytes()
    response(monkeypatch, status=206)
    with pytest.raises(ValueError):
        refresh.fetch()
    assert refresh.cache_path().read_bytes() == before


def test_standalone_projection_cannot_import_dkify(isolated, monkeypatch):
    import os
    import subprocess
    import sys

    from dkify.config import refresh
    from dkify.pipeline.retry_policy import packaged_dkd_path

    root = project(isolated / "p")
    response(monkeypatch)
    refresh.fetch()
    script = """
import sys, socket
class Ban:
    def find_spec(self, fullname, *args):
        if fullname == "dkify" or fullname.startswith("dkify."):
            raise AssertionError("standalone imported dkify")
sys.meta_path.insert(0, Ban())
def deny(*args, **kwargs): raise AssertionError("network attempted")
socket.create_connection = deny
socket.socket.connect = deny
from dkd.layered_io import read
from pathlib import Path
root = Path(sys.argv[1])
assert read("prices", root / ".dk/prices.yaml")["fast"]["prompt_per_mtok"] == 2
assert read("models", root / ".dk/models.yaml")["models"]["fast"]["dkd"]["id"] == "vendor/a"
"""
    env = {**os.environ, "PYTHONPATH": str(packaged_dkd_path("lanes").parent.parent)}
    result = subprocess.run(
        [sys.executable, "-c", script, str(root)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_redirect_cannot_forward_provider_credential(isolated, monkeypatch):
    import urllib.request

    from dkify.config import refresh

    calls = response(monkeypatch)
    refresh.fetch()
    request = calls[0][0]
    assert request.get_header("Authorization") == "Bearer fake-test-key"
    redirected = urllib.request.HTTPRedirectHandler().redirect_request(
        request, None, 302, "Found", {}, "https://other.example/models"
    )
    assert redirected.get_header("Authorization") is None


def test_store_id_discovery_shares_bounded_client_without_requiring_prices(
    isolated, monkeypatch
):
    from dkify.config import refresh
    from dkify.store.models_review import fetch_openrouter_ids

    calls = response(monkeypatch, {"data": [{"id": "b"}, {"id": "a"}, {"id": "b"}]})
    assert fetch_openrouter_ids("explicit-fake-key") == ["a", "b"]
    assert len(calls) == 1 and calls[0][1] <= 5
    assert calls[0][0].get_header("Authorization") == "Bearer explicit-fake-key"
    assert not refresh.cache_path().parent.exists()


def test_store_id_discovery_no_key_and_failure_remain_empty(isolated, monkeypatch):
    from dkify.config import refresh
    from dkify.store.models_review import fetch_openrouter_ids

    calls = response(monkeypatch)
    assert fetch_openrouter_ids(None) == [] and not calls

    def fail(*args, **kwargs):
        raise TimeoutError("secret-value")

    monkeypatch.setattr(refresh.urllib.request, "urlopen", fail)
    assert fetch_openrouter_ids("fake") == []
    assert not refresh.cache_path().parent.exists()


@pytest.mark.parametrize("override", ["env", "flag"])
def test_cache_binds_final_typed_model_identity(isolated, monkeypatch, override):
    import os

    from dkify.config import load, refresh

    root = project(isolated / "p")
    response(monkeypatch)
    refresh.fetch()
    env = dict(os.environ)
    flags = {}
    if override == "env":
        env["DK_MODELS_FAST_DKD_ID"] = "vendor/b"
    else:
        flags["models.fast.dkd.id"] = "vendor/b"
    models = load(".dk/models.yaml", root, env=env, flags=flags)
    prices = load(".dk/prices.yaml", root, env=env, flags=flags)
    assert models.data["models"]["fast"]["dkd"]["id"] == "vendor/b"
    assert models.data["models"]["fast"]["dkd"]["ctx"] == 999
    assert models.explain("models.fast.dkd.ctx").layer == "cache"
    assert prices.data["fast"]["prompt_per_mtok"] == 0
    assert prices.data["fast"]["completion_per_mtok"] == 3


@pytest.mark.parametrize("override", ["env", "flag"])
def test_cache_respects_final_provider_override(isolated, monkeypatch, override):
    import os

    from dkify.config import load, refresh

    root = project(isolated / "p")
    response(monkeypatch)
    refresh.fetch()
    env = dict(os.environ)
    flags = {}
    if override == "env":
        env["DK_MODELS_FAST_DKD_PROVIDER"] = "elsewhere"
    else:
        flags["models.fast.dkd.provider"] = "elsewhere"
    models = load(".dk/models.yaml", root, env=env, flags=flags).data
    prices = load(".dk/prices.yaml", root, env=env, flags=flags).data
    assert models["models"]["fast"]["dkd"]["provider"] == "elsewhere"
    assert models["models"]["fast"]["dkd"]["ctx"] != 12345
    assert (
        prices["fast"]["prompt_per_mtok"]
        == layered.packaged("prices")["fast"]["prompt_per_mtok"]
    )


@pytest.mark.parametrize("override", ["env", "flag"])
def test_cache_respects_selected_distributor_and_provider_settings(
    isolated, monkeypatch, override
):
    import os

    from dkify.config import load, refresh

    root = project(isolated / "p")
    response(monkeypatch)
    refresh.fetch()
    selected = root / "selected.yaml"
    selected.write_text(
        "providers:\n  selected:\n    base_url: https://other.example/v1\nmodels:\n  extra:\n    provider: selected\n    id: vendor/b\n"
    )
    env = dict(os.environ)
    flags = {}
    if override == "env":
        env.update(
            DK_DISTRIBUTOR_CONFIG_PATH="selected.yaml",
            DK_PROVIDERS_SELECTED_BASE_URL="https://openrouter.ai/api/v1",
            DK_MODELS_FAST_DKD_PROVIDER="selected",
        )
    else:
        flags.update(
            {
                "distributor.config_path": "selected.yaml",
                "providers.selected.base_url": "https://openrouter.ai/api/v1",
                "models.fast.dkd.provider": "selected",
            }
        )
    models = load(".dk/models.yaml", root, env=env, flags=flags).data
    prices = load(".dk/prices.yaml", root, env=env, flags=flags).data
    assert models["models"]["fast"]["dkd"]["ctx"] == 12345
    assert prices["fast"]["prompt_per_mtok"] == 2
    assert prices["extra"]["completion_per_mtok"] == 3


def test_cache_binding_flags_win_env_and_field_overrides_win_cache(
    isolated, monkeypatch
):
    import os

    from dkify.config import load, refresh

    root = project(isolated / "p")
    response(monkeypatch)
    refresh.fetch()
    env = {**os.environ, "DK_MODELS_FAST_DKD_ID": "vendor/a"}
    flags = {
        "models.fast.dkd.id": "vendor/b",
        "models.fast.dkd.ctx": 314,
        "fast.prompt_per_mtok": 45,
    }
    models = load(".dk/models.yaml", root, env=env, flags=flags)
    prices = load(".dk/prices.yaml", root, env=env, flags=flags)
    assert models.data["models"]["fast"]["dkd"]["id"] == "vendor/b"
    assert models.data["models"]["fast"]["dkd"]["ctx"] == 314
    assert models.explain("models.fast.dkd.ctx").layer == "flag"
    assert prices.data["fast"]["prompt_per_mtok"] == 45
    assert prices.data["fast"]["completion_per_mtok"] == 3
    assert prices.explain("fast.completion_per_mtok").layer == "cache"


def test_candidate_raw_model_identity_is_used_without_recursive_cache(
    isolated, monkeypatch
):
    import os

    from dkify.config import refresh

    root = project(isolated / "p")
    response(monkeypatch)
    refresh.fetch()
    path = root / ".dk/models.yaml"
    raw = yaml.safe_load(path.read_text())
    raw["models"]["fast"]["dkd"]["id"] = "vendor/b"
    merged, origins = layered.inputs("models", path, raw, dict(os.environ), root)
    assert merged["models"]["fast"]["dkd"]["ctx"] == 999
    assert origins["models.fast.dkd.ctx"][0] == "cache"
    assert yaml.safe_load(path.read_text())["models"]["fast"]["dkd"]["id"] == "vendor/a"


def test_standalone_retains_its_own_override_contract(isolated, monkeypatch):
    from dkify.config import refresh
    from dkify.pipeline.retry_policy import packaged_dkd_module

    root = project(isolated / "p")
    response(monkeypatch)
    refresh.fetch()
    monkeypatch.setenv("DK_MODELS_FAST_DKD_ID", "vendor/b")
    assert layered.effective("models", root)["models"]["fast"]["dkd"]["ctx"] == 999
    assert layered.effective("prices", root)["fast"]["prompt_per_mtok"] == 0
    # Standalone dkd has never interpreted the typed resolver's DK_MODELS_* keys.
    # Bind its cache to the ID its actual file loader selects, not native-only env.
    io = packaged_dkd_module("layered_io")
    model = io.read("models", root / ".dk/models.yaml")["models"]["fast"]["dkd"]
    assert model["id"] == "vendor/a" and model["ctx"] == 12345
    assert io.read("prices", root / ".dk/prices.yaml")["fast"]["prompt_per_mtok"] == 2
