"""dkify release submits and reads the DK API release ledger without carrying cluster credentials."""

from __future__ import annotations

import argparse

from dkify import release


class FakeClient:
    def __init__(self):
        self.posts = []
        self.gets = []

    def post(self, path, body=None, idempotency_key=None):
        self.posts.append((path, body, idempotency_key))
        return {"id": "r1", "status": "proposed", "environment": body.get("environment", "stg"),
                "cluster": body.get("cluster", "cluster-a"), "sourceSha": "a" * 40,
                "imageDigest": "img@sha256:" + "b" * 64}

    def get(self, path):
        self.gets.append(path)
        if path == "v1/releases":
            return {"releases": [{"id": "r1", "environment": "stg", "cluster": "cluster-a",
                                  "status": "approved", "sourceSha": "a" * 40, "imageDigest": "img@sha256:" + "b" * 64}]}
        return {"id": path.split("/")[-1], "environment": "stg", "cluster": "cluster-a",
                "status": "healthy", "sourceSha": "a" * 40, "imageDigest": "img@sha256:" + "b" * 64}


def propose_args(**overrides):
    values = dict(repo="data-kinetic/dk", environment="stg", cluster="cluster-a", source_sha="a" * 40,
                  image_digest="ghcr.io/data-kinetic/os-api@sha256:" + "b" * 64, bundle_sha256="c" * 64,
                  evidence=["artifact:1", "evidence:2"], url="https://api.example")
    values.update(overrides)
    return argparse.Namespace(**values)


def test_release_verb_is_registered():
    from dkify import cli
    parser = cli.build_parser()
    sub = next(action for action in parser._actions if getattr(action, "choices", None))
    assert "release" in sub.choices


def test_propose_posts_validated_release(monkeypatch, capsys):
    client = FakeClient()
    monkeypatch.setattr(release.api, "client", lambda url=None: client)
    assert release.run_propose(propose_args()) == 0
    path, body, key = client.posts[0]
    assert path == "v1/releases"
    assert body["sourceSha"] == "a" * 40 and body["evidence"] == ["artifact:1", "evidence:2"]
    assert key and len(key) == 64
    assert "r1" in capsys.readouterr().out


def test_propose_refuses_bad_inputs(monkeypatch, capsys):
    called = []
    monkeypatch.setattr(release.api, "client", lambda url=None: called.append(url))
    assert release.run_propose(propose_args(environment="prod")) == 2
    assert release.run_propose(propose_args(source_sha="main")) == 2
    assert release.run_propose(propose_args(image_digest="latest")) == 2
    assert called == []
    assert "environment must be" in capsys.readouterr().err


def test_preflight_validates_locally(monkeypatch, capsys):
    called = []
    monkeypatch.setattr(release.api, "client", lambda url=None: called.append(url))
    assert release.run_preflight(propose_args()) == 0
    assert "preflight ok" in capsys.readouterr().out
    assert release.run_preflight(propose_args(bundle_sha256="short")) == 2
    assert called == []


def test_status_and_record_use_release_routes(monkeypatch, capsys):
    client = FakeClient()
    monkeypatch.setattr(release.api, "client", lambda url=None: client)
    assert release.run_status(argparse.Namespace(id=None, url=None)) == 0
    assert "stg/cluster-a" in capsys.readouterr().out
    args = argparse.Namespace(id="r1", state="synced", evidence=["http:200"], note="argocd synced", url=None)
    assert release.run_record(args) == 0
    path, body, _ = client.posts[0]
    assert path == "v1/releases/r1/record"
    assert body["state"] == "synced" and body["evidence"] == ["http:200"]
