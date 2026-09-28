"""DK-OS org selection: the slug is looked up, confirmed, stored — never guessed (#372). [NOLOG]"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import yaml
from typer.testing import CliRunner

from dkify import auth, dkos

TOKEN = "test-bearer-value"
KEY = "dkos_test_notasecret"


def _org(slug, clerk):
    return {"id": "00000000-0000-4000-8000-00000000000" + str(len(slug) % 10), "clerk_org_id": clerk,
            "slug": slug, "status": "active"}


MEMBERSHIPS = [{"org": _org("acme", "org_acme"), "role": "member"},
               {"org": _org("globex", "org_globex"), "role": "admin"}]


class _Session(BaseHTTPRequestHandler):
    seen: list = []
    status = 200
    #: DK-OS always selects the org named by the header; this simulates a deployment that
    #: also selects one without it (the membership test must then use `selected_org`).
    default_org = None

    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802
        self.__class__.seen.append((self.path, self.headers))
        slug = self.headers.get("X-DKOS-Org")
        selected = next((m["org"] for m in MEMBERSHIPS if m["org"]["slug"] == slug), None)
        if self.path != "/v1/session":
            status, body = 404, {"error": "not_found"}
        elif self.__class__.status != 200:
            status, body = self.__class__.status, {"error": "unauthorized"}
        elif self.headers.get("Authorization") == f"Bearer {KEY}" and not slug:
            # DK-OS main: an org API key is verified only inside its own org.
            status, body = 401, {"error": "unauthorized"}
        elif slug and selected is None:
            status, body = 403, {"error": "forbidden"}
        else:
            status, body = 200, {"principal": {"subject": "user_1", "kind": "oauth", "audience": "a"},
                                 "memberships": MEMBERSHIPS,
                                 "selected_org": selected or self.__class__.default_org, "scopes": []}
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def api():
    _Session.seen, _Session.status, _Session.default_org = [], 200, None
    server = HTTPServer(("127.0.0.1", 0), _Session)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_the_slug_is_the_membership_that_matches_the_clerk_org(api):
    assert dkos.resolve_org_slug(api, TOKEN, clerk_org_id="org_globex") == "globex"
    path, headers = _Session.seen[-1]
    # Discovery is the one call allowed to go without the org header.
    assert path == "/v1/session" and "X-DKOS-Org" not in headers
    assert headers["Authorization"] == f"Bearer {TOKEN}" and headers["User-Agent"].startswith("dkify/")


@pytest.mark.parametrize("clerk", ["org_unknown", ""])
def test_no_matching_membership_is_refused_with_one_remedy_never_guessed(api, clerk):
    with pytest.raises(dkos.OrgSlugError, match="--org-slug <slug> or set DK_ORG_SLUG") as exc:
        dkos.resolve_org_slug(api, TOKEN, clerk_org_id=clerk)
    assert "\n" not in str(exc.value) and TOKEN not in str(exc.value)


def test_an_explicit_slug_is_confirmed_against_the_session(api):
    assert dkos.resolve_org_slug(api, TOKEN, clerk_org_id="org_acme", explicit="acme") == "acme"
    assert _Session.seen[-1][1]["X-DKOS-Org"] == "acme"
    with pytest.raises(dkos.OrgSlugError, match="not the credential's organization"):
        dkos.resolve_org_slug(api, TOKEN, clerk_org_id="org_acme", explicit="globex")
    with pytest.raises(dkos.OrgSlugError, match="did not accept"):
        dkos.resolve_org_slug(api, TOKEN, clerk_org_id="org_acme", explicit="initech")
    with pytest.raises(dkos.OrgSlugError, match="invalid"):
        dkos.resolve_org_slug(api, TOKEN, clerk_org_id="org_acme", explicit="bad slug\r\nX: y")


def test_an_unreachable_control_plane_confirms_nothing():
    """Fail closed: a slug DK-OS did not confirm is never returned, explicit or not."""
    for explicit in ("acme", None):
        with pytest.raises(dkos.OrgSlugError, match="retry when DK-OS is reachable"):
            dkos.resolve_org_slug("http://127.0.0.1:9", TOKEN, clerk_org_id="org_acme", explicit=explicit)


def test_a_positive_confirmation_is_remembered_for_the_process(api):
    dkos._CONFIRMED.clear()
    for _ in range(3):
        assert dkos.resolve_org_slug(api, TOKEN, clerk_org_id="org_acme", explicit="acme") == "acme"
    assert len(_Session.seen) == 1
    assert all(TOKEN not in "".join(memo) for memo in dkos._CONFIRMED)  # [NOLOG]
    with pytest.raises(dkos.OrgSlugError):  # a refusal is never remembered as a pass
        dkos.resolve_org_slug(api, TOKEN, clerk_org_id="org_acme", explicit="globex")


def test_a_confirmation_expires_so_long_lived_processes_confirm_again(api, monkeypatch):
    dkos._CONFIRMED.clear()
    now = [1000.0]
    monkeypatch.setattr(dkos, "_clock", lambda: now[0])
    dkos.resolve_org_slug(api, TOKEN, clerk_org_id="org_acme", explicit="acme")
    now[0] += dkos.CONFIRMATION_TTL_S - 1
    dkos.resolve_org_slug(api, TOKEN, clerk_org_id="org_acme", explicit="acme")
    assert len(_Session.seen) == 1
    now[0] += 2  # past 15 minutes: DK-OS is asked again
    dkos.resolve_org_slug(api, TOKEN, clerk_org_id="org_acme", explicit="acme")
    assert len(_Session.seen) == 2
    # And a slug DK-OS stopped confirming is refused, not served from a stale cache.
    now[0] += dkos.CONFIRMATION_TTL_S + 1
    MEMBERSHIPS[0]["org"]["slug"] = "acme-renamed"
    try:
        with pytest.raises(dkos.OrgSlugError):
            dkos.resolve_org_slug(api, TOKEN, clerk_org_id="org_acme", explicit="acme")
    finally:
        MEMBERSHIPS[0]["org"]["slug"] = "acme"


def test_a_selected_org_wins_over_the_membership_match(api):
    _Session.default_org = _org("globex", "org_globex")
    assert dkos.resolve_org_slug(api, TOKEN, clerk_org_id="org_globex") == "globex"
    with pytest.raises(dkos.OrgSlugError, match="not the credential's organization"):
        dkos.resolve_org_slug(api, TOKEN, clerk_org_id="org_acme")


def test_an_org_api_key_without_a_slug_is_told_to_name_it_not_that_it_was_rejected(api, monkeypatch):
    monkeypatch.delenv("DK_ORG_SLUG", raising=False)
    health = dkos.credential_health(api, KEY, api_key=True)
    assert "DK_ORG_SLUG" in health and "--org-slug" in health and "rejected" not in health
    assert KEY not in health
    with pytest.raises(dkos.OrgSlugError, match="DK_ORG_SLUG"):
        dkos.resolve_org_slug(api, KEY, clerk_org_id="org_acme", api_key=True)
    # A Clerk token's 401 is still a rejected credential.
    _Session.status = 401
    assert "credential rejected" in dkos.credential_health(api, TOKEN)


def test_an_org_api_key_verifies_with_its_slug_as_the_header(api, monkeypatch):
    monkeypatch.setenv("DK_ORG_SLUG", "acme")
    assert dkos.credential_health(api, KEY, api_key=True) == "ok"
    assert _Session.seen[-1][1]["X-DKOS-Org"] == "acme"
    monkeypatch.delenv("DK_ORG_SLUG")
    assert dkos.credential_health(api, KEY, org_slug="acme", api_key=True) == "ok"
    assert dkos.resolve_org_slug(api, KEY, clerk_org_id="org_acme", explicit="acme", api_key=True) == "acme"


def test_credential_health_reads_the_session(api):
    assert dkos.credential_health(api, TOKEN) == "ok"
    _Session.status = 401
    health = dkos.credential_health(api, TOKEN)
    assert health.startswith("auth:") and "dkify auth login" in health and TOKEN not in health
    assert dkos.credential_health("http://127.0.0.1:9", TOKEN).startswith("unreachable:")


# ---------- mesh init --mode on-http ----------


@pytest.fixture
def project(tmp_path, monkeypatch, api):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "config.yaml").write_text(
        "name: demo\n# the hosted mesh\nmesh:\n  mode: 'off'  # set by mesh init\n  tag: dk\n")
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "credentials.json"))
    for name in ("DK_API_TOKEN", "DK_ORG_ID", "DK_API_BASE", "DK_PROFILE", "DK_ORG_SLUG"):
        monkeypatch.delenv(name, raising=False)
    auth.save(auth.Credential(org_id="org_acme", token=TOKEN, api_base=api))
    monkeypatch.setattr("dkify.mesh.backends.http.HttpBackend.health", lambda self: "ok")
    return tmp_path


def _init(*args):
    from dkify.mesh.cli import mesh_app
    return CliRunner().invoke(mesh_app, ["init", "--mode", "on-http", *args])


def test_mesh_init_stores_the_looked_up_slug_and_keeps_comments(project):
    result = _init()
    assert result.exit_code == 0, result.output
    text = (project / ".dk" / "config.yaml").read_text()
    assert yaml.safe_load(text)["mesh"]["org_slug"] == "acme"
    assert yaml.safe_load(text)["mesh"]["org_id"] == "org_acme"  # the pair, stored together
    assert "# the hosted mesh" in text and "# set by mesh init" in text
    assert TOKEN not in result.output


def test_mesh_init_takes_an_explicit_slug_from_the_flag_or_the_environment(project, monkeypatch):
    MEMBERSHIPS.append({"org": _org("acme-eu", "org_acme"), "role": "member"})
    try:
        assert _init().exit_code == 1  # two memberships for one Clerk org: never pick one
        assert yaml.safe_load((project / ".dk" / "config.yaml").read_text())["mesh"]["mode"] == "off"
        assert _init("--org-slug", "acme-eu").exit_code == 0
        assert yaml.safe_load((project / ".dk" / "config.yaml").read_text())["mesh"]["org_slug"] == "acme-eu"
        monkeypatch.setenv("DK_ORG_SLUG", "acme")
        assert _init().exit_code == 0
        assert yaml.safe_load((project / ".dk" / "config.yaml").read_text())["mesh"]["org_slug"] == "acme"
    finally:
        MEMBERSHIPS.pop()


def test_mesh_init_with_an_org_api_key_needs_and_uses_the_slug(project, monkeypatch):
    base = auth.load().api_base
    auth.save(auth.Credential(org_id="org_acme", token=KEY, api_base=base, source="api-key"))
    result = _init()
    assert result.exit_code == 1 and "DK_ORG_SLUG" in result.output and KEY not in result.output
    assert "org_slug" not in yaml.safe_load((project / ".dk" / "config.yaml").read_text())["mesh"]
    monkeypatch.setenv("DK_ORG_SLUG", "acme")
    assert _init().exit_code == 0
    assert yaml.safe_load((project / ".dk" / "config.yaml").read_text())["mesh"]["org_slug"] == "acme"
    assert _Session.seen[-1][1]["X-DKOS-Org"] == "acme"


def test_mesh_init_without_a_resolvable_slug_writes_nothing(project):
    auth.save(auth.Credential(org_id="org_unknown", token=TOKEN, api_base=auth.load().api_base))
    result = _init()
    assert result.exit_code == 1 and "--org-slug" in result.output
    assert "org_slug" not in yaml.safe_load((project / ".dk" / "config.yaml").read_text())["mesh"]


def test_doctor_names_mesh_init_for_a_carbon_era_config(project):
    from dkify.doctor_checks.mesh import mesh
    from types import SimpleNamespace

    config = {"name": "demo", "mesh": {"mode": "on-http", "tag": "dk", "org_id": "org_acme"}}
    (project / ".dk" / "config.yaml").write_text(yaml.safe_dump(config))
    ctx = SimpleNamespace(config=config, project_root=project, project_name="demo")
    findings = [f for f in mesh(ctx) if f.code == "DK040"]
    assert findings and findings[0].remedy == "dkify mesh init --mode on-http --tag dk"


def _mesh(project):
    return yaml.safe_load((project / ".dk" / "config.yaml").read_text())["mesh"]


def test_mesh_init_rebinds_to_the_credentials_new_org_not_the_stored_one(project):
    """Review blocker: after `auth login --org <other>`, `mesh init` is the remedy — so it
    must resolve for the credential's org, not re-confirm the stale stored pair."""
    assert _init().exit_code == 0 and _mesh(project)["org_slug"] == "acme"
    auth.save(auth.Credential(org_id="org_globex", token=TOKEN, api_base=auth.load().api_base))
    from dkify.mesh.backends import MeshForbidden, resolve_backend
    with pytest.raises(MeshForbidden, match="mesh init --mode on-http"):
        resolve_backend(yaml.safe_load((project / ".dk" / "config.yaml").read_text()), mesh_root=project)
    assert _init().exit_code == 0
    assert (_mesh(project)["org_slug"], _mesh(project)["org_id"]) == ("globex", "org_globex")


def test_mesh_init_keeps_read_only_unless_told(project):
    """Review: `mesh init` is the printed remedy; it must not turn a read-only project into
    a publisher because `--read-only` was not repeated."""
    assert _init("--read-only").exit_code == 0 and _mesh(project)["read_only"] is True
    assert _init().exit_code == 0 and _mesh(project)["read_only"] is True
    assert _init("--no-read-only").exit_code == 0 and _mesh(project)["read_only"] is False
    assert _init().exit_code == 0 and _mesh(project)["read_only"] is False


def test_auth_login_verifies_an_org_api_key_with_its_org_slug_flag(tmp_path, monkeypatch, api):
    from dkify.auth_cli import auth_app

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "credentials.json"))
    for name in ("DK_API_TOKEN", "DK_ORG_ID", "DK_API_BASE", "DK_PROFILE", "DK_ORG_SLUG"):
        monkeypatch.delenv(name, raising=False)
    args = ["login", "--token", KEY, "--org", "org_acme", "--api-base", api]
    refused = CliRunner().invoke(auth_app, args)
    assert refused.exit_code == 1 and "DK_ORG_SLUG" in refused.output and auth.load() is None
    saved = CliRunner().invoke(auth_app, [*args, "--org-slug", "acme"])
    assert saved.exit_code == 0, saved.output
    assert _Session.seen[-1][1]["X-DKOS-Org"] == "acme" and auth.load().token == KEY
    assert "Carbon" not in saved.output and KEY not in saved.output


# ---------- answers that are not a confirmation ----------


class _Bad(BaseHTTPRequestHandler):
    mode = "timeout"

    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802
        import time
        if self.__class__.mode == "timeout":
            time.sleep(1.5)
            return
        if self.__class__.mode == "reset":
            import socket
            import struct
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            self.connection.close()
            return
        payload = b"ok, you are in"  # a 200 that is not a session
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def bad(monkeypatch):
    monkeypatch.setattr(dkos, "TIMEOUT_S", 0.5)
    dkos._CONFIRMED.clear()
    server = HTTPServer(("127.0.0.1", 0), _Bad)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("mode", ["timeout", "reset", "not-json"])
def test_an_override_dk_os_cannot_confirm_is_refused_before_any_write(bad, mode, tmp_path, monkeypatch):
    """Re-review blocker: a timeout, a reset or a non-JSON 200 is "could not confirm",
    never "confirmed" — the backend refuses rather than write under the override."""
    from dkify.mesh.backends import MeshForbidden, resolve_backend

    _Bad.mode = mode
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "none.json"))
    monkeypatch.setenv("DK_API_TOKEN", TOKEN)
    monkeypatch.setenv("DK_ORG_ID", "org_acme")
    monkeypatch.setenv("DK_API_BASE", bad)
    monkeypatch.setenv("DK_ORG_SLUG", "acme")
    monkeypatch.delenv("DK_PROFILE", raising=False)
    with pytest.raises(MeshForbidden, match="could not confirm org slug 'acme'.*retry") as exc:
        resolve_backend({"mesh": {"mode": "on-http"}}, mesh_root=tmp_path)
    assert TOKEN not in str(exc.value)
    assert not dkos._CONFIRMED


def test_mesh_init_writes_nothing_when_dk_os_cannot_confirm(project, bad):
    """Re-review blocker: an unconfirmed slug stored at init would be trusted forever."""
    _Bad.mode = "not-json"
    before = (project / ".dk" / "config.yaml").read_bytes()
    auth.save(auth.Credential(org_id="org_acme", token=TOKEN, api_base=bad))
    for args in ((), ("--org-slug", "acme")):
        result = _init(*args)
        assert result.exit_code == 1 and "retry when DK-OS is reachable" in " ".join(result.output.split())
        assert (project / ".dk" / "config.yaml").read_bytes() == before
