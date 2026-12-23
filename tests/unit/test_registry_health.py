"""Offline Argo observations have no write authority and cannot silently lose a tenant."""

import copy
import json
from datetime import UTC, datetime

import pytest
from _entries import write_tree
from dkify import registry_health as health

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SHA = "1" * 40


def application():
    return {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Application",
        "metadata": {"namespace": "argocd", "name": "tenant-one"},
        "spec": {
            "project": "example",
            "source": {
                "repoURL": "https://example.invalid/hub.git",
                "targetRevision": "main",
                "path": "infra/generated/tenants/one",
            },
            "destination": {
                "namespace": "dk-one",
                "server": "https://kubernetes.default.svc",
            },
            "syncPolicy": {"automated": {"selfHeal": True}},
        },
        "status": {
            "sync": {"status": "Synced", "revision": SHA},
            "health": {"status": "Healthy"},
            "reconciledAt": "2025-12-31T23:55:00Z",
        },
    }


def evaluate(*apps):
    return health.report(
        {"tenant-one": (application()["spec"], "example/one")},
        {"items": list(apps)},
        SHA,
        NOW,
        300,
    )


def test_coverage_and_tenant_identity():
    app = application()
    result = evaluate(app)
    assert result["ok"] and result["applications"][0]["tenant_repo"] == "example/one"
    assert evaluate()["applications"][0]["problems"] == ["missing"]
    extra = copy.deepcopy(app)
    extra["metadata"]["name"] = "unexpected-private-name"
    result = evaluate(extra, app)
    assert (
        not result["ok"]
        and result["unexpected"] == 1
        and "private-name" not in json.dumps(result)
    )
    with pytest.raises(ValueError):
        evaluate(app, app)


@pytest.mark.parametrize(
    ("path", "value", "cause"),
    [
        ("spec.project", "default", "spec_drift"),
        ("spec.source.path", "other", "spec_drift"),
        ("spec.destination.namespace", "other", "spec_drift"),
        ("spec.sources", [{"repoURL": "other"}], "spec_drift"),
        ("spec.syncPolicy", {}, "spec_drift"),
        ("status.health.status", "Degraded", "not_healthy"),
        ("status.sync.status", "OutOfSync", "not_synced"),
        ("status.sync.comparedTo", {"source": {}}, "comparison_drift"),
        ("status.sync.revision", "2" * 40, "revision_mismatch"),
        ("status.reconciledAt", "2025-12-31T23:54:59Z", "stale_or_future"),
        ("status.reconciledAt", "2026-01-01T00:00:01Z", "stale_or_future"),
        ("status.reconciledAt", "2026-01-01T00:00:00", "unknown_age"),
        ("status.reconciledAt", None, "unknown_age"),
        ("status.conditions", [{"message": "never echo me"}], "conditions"),
        ("status.operationState", {"phase": "Failed"}, "operation_unsettled"),
        ("metadata.deletionTimestamp", "2025-12-31T23:59:59Z", "transition"),
    ],
)
def test_refuse_drift(path, value, cause):
    app = application()
    parent = app
    *keys, field = path.split(".")
    for key in keys:
        parent = parent[key]
    parent[field] = value
    result = evaluate(app)
    assert not result["ok"] and result["applications"][0]["problems"] == [cause]
    assert "never echo me" not in json.dumps(result)


@pytest.mark.parametrize("revisions", [None, [], [SHA]])
def test_consistent_single_source_comparison(revisions):
    app = application()
    sync = app["status"]["sync"]
    sync["comparedTo"] = {
        "source": app["spec"]["source"],
        "destination": app["spec"]["destination"],
        "sources": [],
        "ignoreDifferences": [],
    }
    sync["revisions"] = revisions
    assert evaluate(app)["ok"]


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("sources", [{"path": "private"}], "comparison_drift"),
        ("ignoreDifferences", [{"group": "private"}], "comparison_drift"),
        ("revisions", ["2" * 40], "revision_mismatch"),
        ("revisions", [SHA, "2" * 40], "revision_mismatch"),
        ("revisions", SHA, "revision_mismatch"),
    ],
)
def test_matching_singular_fields_do_not_mask_conflicts(field, value, reason):
    app = application()
    sync = app["status"]["sync"]
    sync["comparedTo"] = {
        "source": app["spec"]["source"],
        "destination": app["spec"]["destination"],
    }
    target = sync if field == "revisions" else sync["comparedTo"]
    target[field] = value
    result = evaluate(app)
    assert not result["ok"] and result["applications"][0]["problems"] == [reason]
    assert "private" not in json.dumps(result)


@pytest.mark.parametrize(
    "metadata",
    [
        {"remainingItemCount": 1},
        {"continue": "", "remainingItemCount": 2},
        {"continue": "cursor", "remainingItemCount": 0},
        {"remainingItemCount": -1},
        {"remainingItemCount": False},
        {"remainingItemCount": 0.0},
        {"remainingItemCount": "0"},
        {"continue": False},
        [],
    ],
)
def test_invalid_page_cannot_hide_behind_all_expected_apps(metadata):
    wanted = {"tenant-one": (application()["spec"], "example/one")}
    with pytest.raises(ValueError):
        health.report(
            wanted, {"metadata": metadata, "items": [application()]}, SHA, NOW, 300
        )


@pytest.mark.parametrize(
    "metadata",
    [
        {},
        {"continue": ""},
        {"remainingItemCount": 0},
        {"continue": "", "remainingItemCount": 0},
    ],
)
def test_complete_page_preserves_result(metadata):
    wanted = {"tenant-one": (application()["spec"], "example/one")}
    snapshot = {"metadata": metadata, "items": [application()]}
    assert health.report(wanted, snapshot, SHA, NOW, 300) == evaluate(application())


def test_refuse_truncated_lists_or_invalid_targets():
    wanted = {"tenant-one": (application()["spec"], "example/one")}
    for metadata, sha, age in [
        ({"continue": "cursor"}, SHA, 300),
        ({}, "main", 300),
        ({}, SHA, 0),
    ]:
        with pytest.raises(ValueError):
            health.report(
                wanted, {"metadata": metadata, "items": [application()]}, sha, NOW, age
            )


@pytest.fixture
def project(tmp_path):
    write_tree(tmp_path, {".dk/config.toml": ""})
    return tmp_path


def test_inventory_requires_a_render_for_every_source_and_checks_placement(
    project, monkeypatch
):
    from types import SimpleNamespace

    row = SimpleNamespace(id="one", namespace="dk-one", repo="example/one")
    monkeypatch.setattr(health.tenants, "rows", lambda *args: ([row], []))
    source = {
        "path": "infra/generated/tenants/one",
        "namespace": "dk-one",
        "project": "example",
    }
    write_tree(
        project,
        {
            "infra/platform/render/values.yaml": json.dumps({"apps": [source]}),
            "infra/generated/argocd/tenant-one.yaml": json.dumps(application()),
        },
    )
    assert health.inventory(project)["tenant-one"][1] == row.repo
    row.namespace = "other"
    with pytest.raises(ValueError):
        health.inventory(project)
    row.namespace = "dk-one"
    (project / "infra/generated/argocd/tenant-one.yaml").unlink()
    with pytest.raises(ValueError):
        health.inventory(project)


@pytest.mark.parametrize("conflict", [False, True])
def test_cli_and_digest_report_comparison_evidence(
    project, monkeypatch, capsys, conflict
):
    from dkify import cli, routine

    monkeypatch.chdir(project)
    monkeypatch.setenv("DKIFY_HOME", str(project / "home"))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    monkeypatch.setattr(routine, "_head", lambda root: SHA)
    app = application()
    spec = app["spec"]
    monkeypatch.setattr(
        health, "inventory", lambda root: {"tenant-one": (spec, "example/one")}
    )
    stamp = datetime.now(UTC).isoformat()
    app["status"]["reconciledAt"] = stamp
    checks = {
        "event": "result",
        "schema": "dk.registry-checks.v1",
        "ts": stamp,
        "ok": True,
        "tenants": [
            {
                "tenant": "one",
                "repo": "example/one",
                "sha": "2" * 40,
                "passed": 1,
                "pending": 0,
                "attention": [],
                "problems": [],
            }
        ],
    }
    (project / "registry-checks.json").write_text(json.dumps(checks))
    if conflict:
        app["status"]["sync"].update(
            revisions=["2" * 40],
            comparedTo={
                "source": spec["source"],
                "destination": spec["destination"],
                "sources": [{"path": "never-echo-this"}],
            },
        )
    (project / "apps.json").write_text(json.dumps({"items": [app]}))
    health_args = [
        "--json",
        "registry",
        "health",
        "--applications",
        "apps.json",
        "--revision",
        SHA,
    ]
    digest_args = [
        "--json",
        "routine",
        "digest",
        "--repo",
        "org/hub",
        "--from",
        str(project),
    ]
    expected = 1 if conflict else 0
    assert cli.main(health_args) == expected
    output = capsys.readouterr().out
    assert "never-echo-this" not in output
    (project / "registry-health.json").write_text(output.splitlines()[-1])
    assert cli.main(digest_args) == expected
    result = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert not result["actions"] and len(result["findings"]) == expected
    if conflict:
        assert "comparison_drift" in result["message"]
        assert "revision_mismatch" in result["message"]


def test_invalid_json_never_echoes_live_data(project, monkeypatch, capsys):
    import argparse
    import io

    monkeypatch.chdir(project)
    monkeypatch.setattr(
        health,
        "inventory",
        lambda root: {"tenant-one": (application()["spec"], "example/one")},
    )
    args = argparse.Namespace(applications="-", revision=SHA, max_age=300)
    for raw in (
        '{"items": [], "items": [], "detail": "private note"}',
        "private note",
        '{"items": [], "metadata": {"remainingItemCount": 1, "resourceVersion": "private note"}}',
    ):
        monkeypatch.setattr("sys.stdin", io.StringIO(raw))
        assert health.run(args) == 2
        out, err = capsys.readouterr()
        assert "private note" not in out + err
    monkeypatch.setattr("sys.stdin", io.StringIO('{"items": []}'))
    assert health.run(args) == 1
