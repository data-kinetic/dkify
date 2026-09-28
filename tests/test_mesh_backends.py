"""The mesh's storage layer: records, three backends, and the credential.

The filesystem mesh had no storage abstraction at all — twelve module-level functions
each built a path AND did the I/O, and every Typer command called them directly. These
tests pin the behaviour that replaces it, and each one names the defect it exists for.
"""

import json
import os
import subprocess
import threading
from datetime import UTC, date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from dkify import auth
from dkify.mesh.backends import (
    GitBackend,
    HttpBackend,
    LocalBackend,
    MeshConflict,
    MeshForbidden,
    MeshNotFound,
    MeshReadOnly,
    MeshUnavailable,
    MeshUnsupported,
    normalize_mode,
    resolve_backend,
)
from dkify.mesh.records import (
    MeshDecision,
    MeshHandoff,
    MeshProject,
    MeshResponse,
    MeshStatus,
    decision_slug,
    is_stale,
)

NOW = datetime(2026, 8, 30, tzinfo=UTC)


def ago(days: int) -> datetime:
    return NOW - timedelta(days=days)


# ---------- records ----------

def test_expiry_is_derived_from_activity_not_stamped():
    """Stamping expiry needs a writer, and the only candidate is whoever reads it next —
    which makes a reader a writer of somebody else's path."""
    handoff = MeshHandoff(id="h", frm="a", to="b", topic="t", opened_at=ago(40))
    assert handoff.is_expired(30, NOW)
    replied = handoff.with_response(MeshResponse(at=ago(2), author="u", message="m"))
    assert not replied.is_expired(30, NOW)


def test_a_closed_handoff_is_never_expired():
    from dataclasses import replace

    handoff = replace(
        MeshHandoff(id="h", frm="a", to="b", topic="t", opened_at=ago(90)), state="closed"
    )
    assert not handoff.is_expired(30, NOW)


def test_staleness_prefers_the_freshest_evidence():
    """Read off record CONTENT, not file mtime — git does not preserve mtimes across a
    clone, so an mtime answer says everything went stale the moment somebody cloned."""
    project = MeshProject(name="p", enrolled_at=ago(90), last_seen_at=ago(90))
    assert is_stale(project, None, 7, NOW)
    assert not is_stale(project, MeshStatus(project="p", updated_at=ago(1)), 7, NOW)


def test_the_decision_slug_is_a_derived_natural_key():
    """Derived, so a retry recognises the same decision without an idempotency header."""
    assert decision_slug(date(2026, 8, 30), "Use Postgres, not SQLite!") == \
        "2026-08-30-use-postgres-not-sqlite"


def test_records_round_trip():
    handoff = MeshHandoff(id="h", frm="a", to="b", topic="t", opened_by="u").with_response(
        MeshResponse(at=NOW, author="me", message="on it")
    )
    assert MeshHandoff.from_dict(handoff.to_dict()).responses[0].message == "on it"


def test_records_read_the_api_s_camelCase_too():
    """One record type, two wire shapes: the filesystem's snake_case and Carbon's
    camelCase. A second set of dataclasses per backend is how they drift."""
    handoff = MeshHandoff.from_dict(
        {"id": "h", "fromProject": "a", "toProject": "b", "topic": "t", "openedBy": "u"}
    )
    assert (handoff.frm, handoff.to, handoff.opened_by) == ("a", "b", "u")


# ---------- local backend ----------

@pytest.fixture
def local(tmp_path):
    backend = LocalBackend(tmp_path / "mesh")
    backend.ensure()
    return backend


def test_a_record_is_written_atomically(local):
    """`path.write_text` truncates then writes; a crash mid-write left half a record and
    the reader had no way to tell."""
    local.enroll(MeshProject(name="p"))
    local.put_status(MeshStatus(project="p", notes="hello", updated_by="u"))
    path = local._projects_dir("default") / "p.md"
    assert path.read_text().startswith("---\n")
    assert not list(path.parent.glob("*.tmp")), "a temp file was left behind"


def test_status_is_parsed_from_front_matter_not_regexes(local):
    local.enroll(MeshProject(name="p"))
    local.put_status(
        MeshStatus(project="p", branch="main", stage="Stage 2",
                   blocking_on=("dk-web",), notes="notes here", updated_by="u")
    )
    status = local.get_status("p")
    assert status.branch == "main"
    assert status.stage == "Stage 2"
    # Rendered but never populated in the predecessor — no CLI flag ever set them.
    assert status.blocking_on == ("dk-web",)
    assert "notes here" in status.notes


def test_a_second_writer_is_refused_rather_than_losing_the_write(local):
    """Two machines publishing for one project simply lost one, and told nobody."""
    local.enroll(MeshProject(name="p"))
    first = local.put_status(MeshStatus(project="p", notes="a", updated_by="u"))
    with pytest.raises(MeshConflict) as exc:
        local.put_status(MeshStatus(project="p", notes="b"), if_match=first.revision - 1)
    assert exc.value.current_revision == first.revision


def test_the_registry_survives_concurrent_enrolment(local):
    """A read-modify-write on a file every project shares. It had no lock, so two
    `enroll`s on one machine raced and one was lost."""
    def enroll(i):
        LocalBackend(local.root).enroll(MeshProject(name=f"p{i}"))

    threads = [threading.Thread(target=enroll, args=(i,)) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(local.list_projects()) == 12


def test_handoffs_are_filtered_on_parsed_fields(local):
    """The predecessor scanned each file's raw TEXT for `**From**: <name>`, which also
    matched a project merely mentioned in a body."""
    local.open_handoff(MeshHandoff(id="", frm="a", to="b", topic="one",
                                   body="this mentions c in passing"))
    local.open_handoff(MeshHandoff(id="", frm="c", to="a", topic="two"))
    assert [h.topic for h in local.list_handoffs(project="c", role="from")] == ["two"]
    assert [h.topic for h in local.list_handoffs(project="c")] == ["two"]


def test_closing_moves_the_record_rather_than_copying_it(local):
    handoff = local.open_handoff(MeshHandoff(id="", frm="a", to="b", topic="t"))
    local.close_handoff(handoff.id, closed_by="u", reason="done")
    assert not (local._handoffs_dir("default", "open") / f"{handoff.id}.md").exists()
    assert local.get_handoff(handoff.id).state == "closed"
    assert len(local.list_handoffs()) == 1, "the handoff was counted twice"


def test_responses_are_append_only(local):
    handoff = local.open_handoff(MeshHandoff(id="", frm="a", to="b", topic="t"))
    local.respond(handoff.id, "one", "first")
    updated = local.respond(handoff.id, "two", "second")
    assert [r.author for r in updated.responses] == ["one", "two"]


def test_recreating_a_decision_returns_the_existing_one(local):
    """The predecessor raised FileExistsError, making a caller handle an exception for a
    retry that changed nothing."""
    decision = MeshDecision(slug="", title="Use Postgres", decided_on=date(2026, 8, 30))
    first, created = local.create_decision(decision)
    assert created
    again, created_again = local.create_decision(decision)
    assert not created_again
    assert again.slug == first.slug


def test_a_read_only_mesh_refuses_writes_and_allows_reads(tmp_path):
    backend = LocalBackend(tmp_path / "mesh")
    backend.ensure()
    backend.enroll(MeshProject(name="p"))
    ro = LocalBackend(tmp_path / "mesh", writable=False)
    assert [p.name for p in ro.list_projects()] == ["p"]
    with pytest.raises(MeshReadOnly):
        ro.enroll(MeshProject(name="q"))


def test_a_legacy_bold_key_record_is_still_readable(local):
    """An existing `~/.dk-mesh` must keep working. Legacy files are read; only new
    writes use front matter."""
    (local._projects_dir("default")).mkdir(parents=True, exist_ok=True)
    (local._projects_dir("default") / "old.md").write_text(
        "# old — Mesh Status\n"
        "**Updated**: 2026-08-01T00:00:00Z\n"
        "**Branch**: legacy-branch\n"
        "**Active spec**: none\n\n"
        "## Notes\n\nsomething a human wrote\n"
    )
    status = local.get_status("old")
    assert status.branch == "legacy-branch"
    assert status.active_spec is None
    assert "something a human wrote" in status.notes


def test_the_digest_is_one_call(local):
    local.enroll(MeshProject(name="me"))
    local.open_handoff(MeshHandoff(id="", frm="other", to="me", topic="t"))
    digest = local.digest(project="me")
    assert digest.projects == 1
    assert digest.open_handoffs == 1
    assert digest.handoffs_to_me == 1


# ---------- git backend ----------

@pytest.fixture
def git_pair(tmp_path):
    """A bare remote and two clones — the shape a real mesh has."""
    subprocess.run(["git", "init", "-q", "--bare", str(tmp_path / "remote.git")], check=True)

    def clone(name):
        subprocess.run(
            ["git", "clone", "-q", str(tmp_path / "remote.git"), str(tmp_path / name)],
            check=True, capture_output=True,
        )
        for key, value in (("user.email", "t@e.com"), ("user.name", "T")):
            subprocess.run(["git", "config", key, value], cwd=tmp_path / name, check=True)
        return GitBackend(tmp_path / name, project=name)

    return clone


def test_a_first_sync_against_an_empty_remote_is_not_a_conflict(git_pair):
    """`pull --rebase` fails on a remote with no branch yet. Treating that as a conflict
    would make the first sync of every new mesh look broken."""
    a = git_pair("a")
    a.ensure()
    a.enroll(MeshProject(name="a"))
    report = a.sync()
    assert report.ok and report.pushed


def test_two_projects_see_each_other_through_the_remote(git_pair):
    """The ordinary case: the second machine clones a mesh that already exists, which is
    what `dkify mesh init --mode on-git` does."""
    a = git_pair("a")
    a.ensure()
    a.enroll(MeshProject(name="a"))
    a.sync()

    b = git_pair("b")          # cloned AFTER a pushed, so it starts from a's registry
    b.enroll(MeshProject(name="b"))
    b.sync()
    a.sync()
    assert {p.name for p in a.list_projects()} == {"a", "b"}


def test_two_independently_created_registries_conflict_loudly(git_pair):
    """The awkward case: both machines cloned an EMPTY remote and each created its own
    registry, so the histories genuinely diverge.

    Reported and aborted, not merged. A union would usually be right — the registry is a
    set of projects keyed by name — but "usually" is not a basis for silently rewriting
    somebody's coordination state, and the predecessor's answer to this was to leave the
    tree mid-rebase and say nothing.
    """
    a, b = git_pair("a"), git_pair("b")     # both cloned while the remote was empty
    a.ensure()
    a.enroll(MeshProject(name="a"))
    a.sync()

    b.ensure()
    b.enroll(MeshProject(name="b"))
    with pytest.raises(MeshConflict, match="aborted"):
        b.sync()

    # And the tree is left usable, not mid-rebase.
    assert not (b.root / ".git" / "rebase-merge").exists()
    assert not (b.root / ".git" / "rebase-apply").exists()


def test_a_sync_with_nothing_to_push_says_so(git_pair):
    a = git_pair("a")
    a.ensure()
    a.enroll(MeshProject(name="a"))
    a.sync()
    report = a.sync()
    assert report.ok and not report.pushed


def _last_author(backend) -> str:
    return subprocess.run(["git", "log", "-1", "--format=%an <%ae>"], cwd=backend.root,
                          check=True, capture_output=True, text=True).stdout.strip()


def test_mesh_commits_are_authored_by_the_projects_attribution(git_pair, tmp_path):
    """#342: the mesh backend was the one committer still hard-coding the packaged
    identity; a project whose attribution.md names another Author now gets it."""
    from dkify import attribution

    project = tmp_path / "proj"
    (project / ".dk" / "memory").mkdir(parents=True)
    (project / ".dk" / "memory" / "attribution.md").write_text(
        "# Attribution\n\n- **Author identity** — `Acme Bot <bot@acme.test>`\n"
        "- **Trailer block** — exactly:\n\n  ```\n  Ride on.\n\n"
        "  Co-Authored-By: Acme <bot@acme.test>\n  ```\n")
    assert attribution.identity(project) == "Acme Bot <bot@acme.test>"

    a = git_pair("a")
    backend = resolve_backend({"mesh": {"mode": "on-git"}}, mesh_root=a.root,
                              project="proj", project_root=project)
    backend.ensure()
    backend.enroll(MeshProject(name="proj"))
    assert backend.sync().ok
    assert _last_author(backend) == "Acme Bot <bot@acme.test>"


def test_mesh_commits_without_a_project_keep_the_packaged_identity(git_pair):
    from dkify import attribution

    a = git_pair("a")
    a.ensure()
    a.enroll(MeshProject(name="a"))
    a.sync()
    assert _last_author(a) == attribution.DEFAULT_IDENTITY


def test_sync_refuses_a_directory_that_is_not_a_clone(tmp_path):
    backend = GitBackend(tmp_path / "plain")
    backend.ensure()
    with pytest.raises(Exception, match="not a git clone"):
        backend.sync()


# ---------- http backend ----------

class _Handler(BaseHTTPRequestHandler):
    routes: dict = {}
    seen: list = []

    def log_message(self, *args):  # noqa: A002 — silence the test server
        pass

    def _respond(self):
        key = (self.command, self.path.split("?")[0])
        # The Message, not a dict: header names are case-insensitive, and urllib sends
        # `X-dkos-org` for `X-DKOS-Org`.
        self.__class__.seen.append((self.command, self.path, self.headers))
        status, payload = self.__class__.routes.get(key, (404, {"error": "not_found"}))
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_PUT = do_POST = do_DELETE = _respond


@pytest.fixture
def api():
    _Handler.routes = {}
    _Handler.seen = []
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, _Handler
    server.shutdown()


def _go_offline(server):
    """Stop the API AND close its socket. `shutdown()` alone leaves the port listening, so
    the client's connect succeeds and it sits out the full read timeout (10s a test) before
    failing — the same failure path, reached by refusal instead of by waiting."""
    server.shutdown()
    server.server_close()


def _backend(server, tmp_path, **kwargs):
    host, port = server.server_address
    return HttpBackend(
        api_base=f"http://{host}:{port}",
        org_id="org_1",
        org_slug="acme",
        token="tok",
        cache_dir=tmp_path / "cache",
        queue_dir=tmp_path / "queue",
        **kwargs,
    )


def test_the_http_backend_calls_the_dkos_routes(api, tmp_path):
    """DK-OS (#372): `/v1/mesh/*`, the org as `X-DKOS-Org: <slug>`, never in the path."""
    server, handler = api
    handler.routes[("GET", "/v1/mesh/projects")] = (200, [{"name": "p", "agents": []}])
    backend = _backend(server, tmp_path)
    assert [p.name for p in backend.list_projects()] == ["p"]
    assert handler.seen[0][1].startswith("/v1/mesh/projects?tag=default")
    assert "org_1" not in handler.seen[0][1]
    assert handler.seen[0][2]["X-DKOS-Org"] == "acme"
    assert handler.seen[0][2]["Authorization"] == "Bearer tok"
    assert handler.seen[0][2]["User-Agent"].startswith("dkify/")


def test_a_backend_without_an_org_slug_refuses_to_exist(tmp_path):
    with pytest.raises(ValueError, match="mesh init --mode on-http"):
        HttpBackend(api_base="https://api.example.test", org_slug="", token="t", org_id="org_1")


def test_the_handoff_state_filter_is_the_lowercase_dkos_enum(api, tmp_path):
    server, handler = api
    handler.routes[("GET", "/v1/mesh/handoffs")] = (200, [])
    _backend(server, tmp_path).list_handoffs(state="OPEN", project="p", role="to")
    assert "state=open" in handler.seen[-1][1]


@pytest.mark.parametrize("call", [
    lambda b: b.remove_project("p"),
    lambda b: b.import_record("project", {"tag": "dk", "sourceId": "p"}),
    lambda b: b.read_import("decision", {"sourceId": "d"}, "dk"),
    lambda b: b._request("GET", "decisions/00000000-0000-4000-8000-000000000001/reconciliation"),
])
def test_routes_dkos_does_not_expose_are_refused_before_the_wire(api, tmp_path, call):
    """Sending them would 404 — read as "no such record", or queued forever."""
    server, handler = api
    backend = _backend(server, tmp_path)
    with pytest.raises(MeshUnsupported, match="not available on this control plane"):
        call(backend)
    assert handler.seen == [] and backend.pending() == 0


def test_a_409_carries_the_revision_to_rebase_on(api, tmp_path):
    server, handler = api
    handler.routes[("PUT", "/v1/mesh/projects/p/status")] = (
        409, {"error": "conflict", "reason": "stale_revision", "currentRevision": 7}
    )
    backend = _backend(server, tmp_path)
    with pytest.raises(MeshConflict) as exc:
        backend.put_status(MeshStatus(project="p"), if_match=5)
    assert exc.value.current_revision == 7
    assert handler.seen[-1][2]["If-Match"] == "5"


def test_a_401_names_the_fix(api, tmp_path):
    """A rejected credential is one finding, and its fix is a new one — not a diagnostic.

    This used to answer 401 and 403 with the same sentence, offering "expired, or may not
    be scoped to {org}" as a guess and pointing at `dkify auth status`. Two of those three
    were wrong on any given failure, and the third sends you to re-run the command that
    just told you. A 401 means the token was not accepted at all; no scope will fix it.
    """
    server, handler = api
    handler.routes[("GET", "/v1/mesh/projects")] = (401, {"error": "unauthorized"})
    with pytest.raises(MeshForbidden, match="dkify auth login"):
        _backend(server, tmp_path).list_projects()


def test_a_403_is_reported_as_scope_not_as_a_dead_token(api, tmp_path):
    """403 proves authorization refusal; it does not prove which scope or organization is wrong."""
    server, handler = api
    handler.routes[("GET", "/v1/mesh/projects")] = (403, {"error": "forbidden", "scope": "dkos:mesh:read"})
    with pytest.raises(MeshForbidden, match="authorization refused"):
        _backend(server, tmp_path).list_projects()


def test_a_404_is_not_found_rather_than_unavailable(api, tmp_path):
    server, handler = api
    with pytest.raises(MeshNotFound):
        _backend(server, tmp_path).get_handoff("nope")


def test_every_write_carries_an_idempotency_key(api, tmp_path):
    """A client that times out reading the response cannot know whether the write
    landed. Without a key, its retry opens a second handoff."""
    server, handler = api
    handler.routes[("POST", "/v1/mesh/handoffs")] = (200, {"id": "h1"})
    _backend(server, tmp_path).open_handoff(MeshHandoff(id="", frm="a", to="b", topic="t"))
    assert "Idempotency-Key" in handler.seen[-1][2]


def test_a_read_falls_back_to_cache_and_says_it_is_stale(api, tmp_path):
    server, handler = api
    handler.routes[("GET", "/v1/mesh/digest")] = (200, {"projects": 3, "openHandoffs": 1})
    backend = _backend(server, tmp_path)
    assert backend.digest().projects == 3

    _go_offline(server)
    offline = backend.digest()
    assert offline.projects == 3
    # Said out loud. A brief that silently serves a week-old cache is worse than one
    # that admits it could not reach the mesh.
    assert offline.stale_read and "network request failed" in offline.stale_read


def test_a_read_with_no_cache_raises_rather_than_inventing_an_answer(api, tmp_path):
    server, _handler = api
    backend = _backend(server, tmp_path)
    _go_offline(server)
    with pytest.raises(MeshUnavailable):
        backend.list_projects()


def test_an_offline_write_is_queued_and_the_command_still_succeeds(api, tmp_path):
    """Failing `mesh publish` because a laptop is on a train teaches people to stop
    publishing."""
    server, handler = api
    backend = _backend(server, tmp_path)
    _go_offline(server)
    backend.put_status(MeshStatus(project="p", notes="offline note"))
    assert backend.pending() == 1


def test_the_queue_replays_with_the_key_it_first_minted(api, tmp_path):
    """A replay of a write that actually landed must be a no-op, not a duplicate — which
    means carrying the FIRST attempt's key, not a fresh one."""
    server, handler = api
    backend = _backend(server, tmp_path)
    handler.routes[("POST", "/v1/mesh/handoffs")] = (200, {"id": "h1"})

    key = backend._enqueue("request", method="POST", path="handoffs", if_match=None,
                           body={"fromProject": "a", "toProject": "b", "topic": "t"})

    report = backend.sync()
    assert report.pushed
    assert handler.seen[-1][2]["Idempotency-Key"] == key
    assert backend.pending() == 0


def test_offline_fail_mode_raises_instead_of_queueing(api, tmp_path):
    server, _handler = api
    backend = _backend(server, tmp_path, offline="fail")
    _go_offline(server)
    with pytest.raises(MeshUnavailable):
        backend.put_status(MeshStatus(project="p"))


# ---------- resolution ----------

def test_the_old_mode_names_still_resolve():
    assert normalize_mode("on-gh-default") == "on-git"
    assert normalize_mode("on-gh-custom") == "on-git"


def test_mode_off_refuses_rather_than_returning_a_null_backend(tmp_path):
    """A command that runs against a disabled mesh and silently does nothing is worse
    than one that says it is disabled."""
    with pytest.raises(MeshReadOnly, match="off"):
        resolve_backend({"mesh": {"mode": "off"}}, mesh_root=tmp_path)


@pytest.mark.parametrize(
    "mode,expected", [("on-local", "local"), ("on-git", "git"), ("on-gh-default", "git")]
)
def test_each_mode_resolves_to_its_backend(tmp_path, mode, expected):
    backend = resolve_backend({"mesh": {"mode": mode}}, mesh_root=tmp_path)
    assert backend.kind == expected


def test_http_mode_without_a_credential_names_the_fix(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "none.json"))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    with pytest.raises(MeshForbidden, match="dkify auth login"):
        resolve_backend({"mesh": {"mode": "on-http"}}, mesh_root=tmp_path)


def _env_credential(monkeypatch, tmp_path):
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "none.json"))
    monkeypatch.setenv("DK_API_TOKEN", "test-token")
    monkeypatch.setenv("DK_ORG_ID", "org_1")
    monkeypatch.setenv("DK_API_BASE", "https://api.example.test")
    monkeypatch.delenv("DK_PROFILE", raising=False)
    monkeypatch.delenv("DK_ORG_SLUG", raising=False)


def test_a_carbon_era_config_with_only_an_org_id_names_mesh_init(tmp_path, monkeypatch):
    """#372: DK-OS selects the org by slug; a project that stored only `org_id` is told
    the one command that resolves and stores it — never a guessed slug."""
    _env_credential(monkeypatch, tmp_path)
    with pytest.raises(MeshForbidden, match=r"dkify mesh init --mode on-http.*DK_ORG_SLUG"):
        resolve_backend({"mesh": {"mode": "on-http", "org_id": "org_1"}}, mesh_root=tmp_path)


def _confirm(monkeypatch, answer=None):
    """Stand in for `GET /v1/session`: record each confirmation, answer or refuse it."""
    from dkify import dkos

    calls = []

    def confirm(api_base, token, *, clerk_org_id, explicit=None, api_key=False):
        calls.append((clerk_org_id, explicit))
        if answer is not None:
            raise dkos.OrgSlugError(answer)
        return explicit

    monkeypatch.setattr(dkos, "resolve_org_slug", confirm)
    return calls


def test_the_org_slug_comes_from_config_and_an_override_is_confirmed_first(tmp_path, monkeypatch):
    _env_credential(monkeypatch, tmp_path)
    calls = _confirm(monkeypatch)
    config = {"mesh": {"mode": "on-http", "org_slug": "acme", "org_id": "org_1"}}
    assert resolve_backend(config, mesh_root=tmp_path).org_slug == "acme"
    monkeypatch.setenv("DK_ORG_SLUG", "acme")
    assert resolve_backend(config, mesh_root=tmp_path).org_slug == "acme"
    assert calls == []  # the stored pair was resolved for this org at `mesh init`
    monkeypatch.setenv("DK_ORG_SLUG", "other")
    assert resolve_backend(config, mesh_root=tmp_path).org_slug == "other"
    assert calls == [("org_1", "other")]
    # With nothing stored, an override is still confirmed against the credential's org.
    assert resolve_backend({"mesh": {"mode": "on-http"}}, mesh_root=tmp_path).org_slug == "other"
    assert calls[-1] == ("org_1", "other")


def test_an_override_for_another_org_is_refused(tmp_path, monkeypatch):
    _env_credential(monkeypatch, tmp_path)
    _confirm(monkeypatch, answer="org slug 'other' is not the credential's organization")
    monkeypatch.setenv("DK_ORG_SLUG", "other")
    with pytest.raises(MeshForbidden, match="DK_ORG_SLUG: org slug 'other' is not the credential's"):
        resolve_backend({"mesh": {"mode": "on-http"}}, mesh_root=tmp_path)


def test_a_slug_stored_for_another_org_is_refused_not_sent_with_this_token(tmp_path, monkeypatch):
    """Review blocker: init under org A, then `auth login --org org_B`. B's token with A's
    slug would write into A under a binding, queue and cache that all say B."""
    _env_credential(monkeypatch, tmp_path)  # the credential is org_1 now
    _confirm(monkeypatch)
    with pytest.raises(MeshForbidden, match="mesh init --mode on-http"):
        resolve_backend({"mesh": {"mode": "on-http", "org_slug": "a", "org_id": "org_A"}}, mesh_root=tmp_path)
    # A slug stored before its org was recorded cannot be vouched for either.
    with pytest.raises(MeshForbidden, match=r"no recorded organization.*mesh init --mode on-http"):
        resolve_backend({"mesh": {"mode": "on-http", "org_slug": "a"}}, mesh_root=tmp_path)


def test_a_carbon_queued_import_is_set_aside_once_and_reported(api, tmp_path, monkeypatch):
    from dkify.mesh.backends import http

    server, handler = api
    backend = _backend(server, tmp_path)
    monkeypatch.setattr(http, "DKOS_ROUTES", http.DKOS_ROUTES + (("POST", "import"),))
    key = backend._enqueue("import", body={"schema": "dk.mesh.import.v1"})
    monkeypatch.undo()
    assert backend.pending() == 1
    report = backend.sync()
    assert report.ok and "moved to" in report.message and "mesh import" in report.message
    assert backend.pending() == 0 and handler.seen == []
    assert (backend.queue_dir / http.UNSUPPORTED_REL / f"{key}.json").is_file()
    assert "moved to" not in backend.sync().message  # reported by the sync that moved it


def test_a_set_aside_that_fails_leaves_it_pending_and_the_drain_goes_on(api, tmp_path, monkeypatch):
    from dkify.mesh.backends import http

    server, handler = api
    backend = _backend(server, tmp_path)
    handler.routes[("POST", "/v1/mesh/handoffs")] = (200, {"id": "h1"})
    monkeypatch.setattr(http, "DKOS_ROUTES", http.DKOS_ROUTES + (("POST", "import"),))
    stuck = backend._enqueue("import", body={"schema": "dk.mesh.import.v1"})
    monkeypatch.undo()
    backend._enqueue("request", method="POST", path="handoffs", if_match=None,
                     body={"fromProject": "a", "toProject": "b", "topic": "t"})

    def refuse(path):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(backend, "_set_aside", refuse)
    report = backend.sync()
    assert report.pushed  # the other entry still drained
    assert f"{stuck}.json (Permission denied)" in report.message and "stay pending" in report.message
    assert backend.pending() == 1 and (backend.queue_dir / f"{stuck}.json").is_file()


def test_setting_aside_never_overwrites_different_evidence(api, tmp_path):
    from dkify.mesh.backends import http

    server, _handler = api
    backend = _backend(server, tmp_path)
    backend.queue_dir.mkdir(parents=True)
    aside = backend.queue_dir / http.UNSUPPORTED_REL
    aside.mkdir()
    (aside / "k.json").write_text('{"first": 1}')
    for body in ('{"second": 2}', '{"third": 3}', '{"first": 1}'):
        entry = backend.queue_dir / "k.json"
        entry.write_text(body)
        backend._set_aside(entry)
        assert not entry.exists()
    assert {p.name: p.read_text() for p in aside.iterdir()} == {
        "k.json": '{"first": 1}', "k.1.json": '{"second": 2}', "k.2.json": '{"third": 3}'}


def test_read_only_is_a_flag_not_a_mode(tmp_path):
    """Folding it into the mode enum would double it and break every
    `mode == "on-local"` comparison in the codebase."""
    backend = resolve_backend(
        {"mesh": {"mode": "on-local", "read_only": True}}, mesh_root=tmp_path
    )
    assert backend.kind == "local" and not backend.writable


# ---------- credentials ----------

def test_a_credential_is_written_user_only(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "creds.json"))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    path = auth.save(auth.Credential(org_id="org_1", token="dk_" + "a" * 30))
    assert oct(path.stat().st_mode & 0o777) == "0o600"


def test_the_credential_never_prints_itself(tmp_path, monkeypatch):
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "creds.json"))
    monkeypatch.delenv("DK_API_TOKEN", raising=False)
    auth.save(auth.Credential(org_id="org_1", token="dk_secret_value_aaaaaaaaaaaaaaaaaaaa"))
    printed = str(auth.load().redacted())
    assert "secret_value" not in printed


def test_the_environment_beats_the_stored_profile(tmp_path, monkeypatch):
    """A CI job should not have to disturb the developer's own login."""
    monkeypatch.setenv("DK_CREDENTIALS", str(tmp_path / "creds.json"))
    auth.save(auth.Credential(org_id="org_file", token="file-token"))
    monkeypatch.setenv("DK_API_TOKEN", "env-token")
    monkeypatch.setenv("DK_ORG_ID", "org_env")
    credential = auth.load()
    assert credential.org_id == "org_env" and credential.source == "env"


def test_the_credential_is_never_inside_the_repo(tmp_path, monkeypatch):
    """Everything under `.dk/` is designed to be committed; a token there is one
    `git add -A` from being published."""
    monkeypatch.delenv("DK_CREDENTIALS", raising=False)
    assert auth.credentials_path().is_relative_to(Path.home())


@pytest.mark.parametrize(
    "text,expected",
    [("sk-ant-" + "a" * 30, True), ("dk_" + "b" * 30, True),
     ("account 1234567890123456", False), ("just some prose", False)],
)
def test_the_token_shape_check_does_not_cry_wolf(text, expected):
    """A broad pattern over a repo carrying finance templates matches account numbers
    constantly, and a check that cries wolf is one people learn to skip."""
    assert auth.token_shaped(text) is expected
