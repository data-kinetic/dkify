"""Regression tests for v3.26 security, worktree, cross-agent, and feedback fixes."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from dkify import check, cli, features, intent, intent_sweep, onboard, paths, render, scaffold, tags, taskrun, tenant_db, tenants


def _git(cwd: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }
    res = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env)
    assert res.returncode == 0, f"git {' '.join(args)} failed: {res.stderr}"
    return res.stdout.strip()


def _sample_intent(num: str, title: str, *, appetite: str = "one PR", status: str = "draft") -> str:
    return f"""---
id: "{num}"
title: "{title}"
kind: "ops"
status: "{status}"
owner: "Operator / Example"
created: "2026-12-12"
updated: "2026-12-12"
version: "1.0.0"
appetite: "{appetite}"
features: []
---

# Intent: {title}

## Outcome

{title} is live.

## Users and situation

Operator runs the workflow.

## Current state (verified)

- Checked (`true`, 2026-12-12)

## Workstreams

### W1. Apply change (P1)

- **Problem:** Needs update
- **Do:** Apply config
- **Don't:** Break existing services
- **Done when:** `pytest -q` exits 0
- **Risk:** low

## Constraints

- Zero downtime

## Out of scope

- Unrelated apps

## Known answers

- Default applies

## Decisions only a person makes

| Decision | Who | When |

## Verification

- `pytest -q` exits 0

## Open questions

1. Window? Default: immediate.

## Log (kind: ops)

- 2026-12-12: created
"""


# ----------------------------------------------------------------------------- dk#1334: shared DB & role isolation


def _row(tenant_id: str, cluster: str = "dk-platform/shared-pg") -> tenants.Row:
    return tenants.Row(
        id=tenant_id,
        repo=f"example/{tenant_id}",
        doppler_project=tenant_id,
        namespace=tenant_id,
        target="stage",
        verdict_policy="strict",
        domain=f"{tenant_id}.example.com",
        cluster=cluster,
        store=f"doppler-{tenant_id}",
    )


def _decl(db_name: str, owner: str, runtime: str) -> dict:
    return {
        "database": {
            "needs": [{
                "name": db_name,
                "role_identifiers": {"owner": owner, "runtime": runtime},
                "extensions": [],
            }]
        }
    }


def test_tenant_db_refuses_reserved_and_colliding_names_and_roles() -> None:
    rows = [_row("alpha"), _row("beta")]
    # Reserved DB & role names
    decls_reserved = {
        "alpha": _decl("postgres", "postgres", "alpha_rt"),
        "beta": _decl("app", "beta_owner", "streaming_replica"),
    }
    findings = tenant_db.refusals(rows, decls_reserved, {"image": "pg", "provides": set()})
    reasons = {(f.tenant, f.rule, f.pointer) for f in findings}
    assert ("alpha", "database.name", "/database/needs/0/name") in reasons
    assert ("alpha", "database.role", "/database/needs/0/role_identifiers/owner") in reasons
    assert ("beta", "database.name", "/database/needs/0/name") in reasons
    assert ("beta", "database.role", "/database/needs/0/role_identifiers/runtime") in reasons

    # Cross-tenant DB and role collisions on the same cluster
    decls_collision = {
        "alpha": _decl("shared_db", "shared_owner", "alpha_rt"),
        "beta": _decl("shared_db", "shared_owner", "beta_rt"),
    }
    col = tenant_db.refusals(rows, decls_collision, {"image": "pg", "provides": set()})
    col_rules = {(f.tenant, f.rule) for f in col}
    assert ("beta", "database.name") in col_rules
    assert ("beta", "database.role") in col_rules
    with pytest.raises(ValueError, match="duplicate role identifier"):
        tenant_db.aggregate(rows, decls_collision, {"registry": {"clusters": "infra/generated/clusters"}})


# ----------------------------------------------------------------------------- Worktree intent sweep & symlinks


def test_write_through_preserves_symlink_target(tmp_path: Path) -> None:
    real = tmp_path / "real.md"
    real.write_text("before\n", encoding="utf-8")
    link = tmp_path / "link.md"
    link.symlink_to(real)
    intent_sweep._write_through(link, "after\n")
    assert link.is_symlink(), "symlink must not be replaced by a regular file"
    assert real.read_text(encoding="utf-8") == "after\n"


def test_linked_worktree_intent_sweep_auto_scopes_and_supports_only_and_all(tmp_path: Path) -> None:
    main_repo = tmp_path / "main"
    (main_repo / ".dk" / "intents").mkdir(parents=True)
    (main_repo / ".dk" / "config.toml").write_text('agents = ["claude"]\n[check]\nrequire_tags = false\n')
    (main_repo / ".dk" / "intents" / "001-first.md").write_text(_sample_intent("001", "First"))
    (main_repo / ".dk" / "intents" / "002-second.md").write_text(_sample_intent("002", "Second"))
    _git(main_repo, "init", "-q", "-b", "main")
    _git(main_repo, "add", "-A")
    _git(main_repo, "commit", "-qm", "init")

    wt = tmp_path / "wt-001"
    _git(main_repo, "worktree", "add", "-q", "-b", "001-first", str(wt))
    assert intent_sweep.is_linked_worktree(wt) is True
    assert intent_sweep.is_linked_worktree(main_repo) is False

    # Default sweep inside a linked worktree only writes intent 001 (branch 001-first), leaving 002 untouched on disk
    rep = intent_sweep.sweep(wt, dry_run=False)
    assert intent.Document(wt / ".dk/intents/001-first.md").meta["status"] == "ready"
    assert intent.Document(wt / ".dk/intents/002-second.md").meta["status"] == "draft"
    assert "001" in [c.id for c in rep.changes]

    # Explicit --all sweeps the remaining intent too
    rep_all = intent_sweep.sweep(wt, dry_run=False, allow_all=True)
    assert "002" in [c.id for c in rep_all.changes]
    assert intent.Document(wt / ".dk/intents/002-second.md").meta["status"] == "ready"


# ----------------------------------------------------------------------------- Tier 2 feedback & DX fixes


def test_tag_gate_skips_must_present_grep_on_single_file_edit(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n")
    (tmp_path / "b.py").write_text("IDEMPOTENCY_KEY = True\n")
    cfg = {
        "tags": {
            "IDMPT": {
                "title": "Idempotency",
                "scope": {"include": ["**/*.py"], "exclude": []},
                "enforce": [{"grep": "IDEMPOTENCY_KEY", "must": "present"}],
            }
        }
    }
    # Full repo check passes because b.py matches
    full = tags.run(tmp_path, cfg, files=None)
    assert [r["status"] for r in full] == ["PASS"]
    # Per-edit check on a.py alone must NOT false-positive (status SKIP)
    per_edit = tags.run(tmp_path, cfg, files=["a.py"], per_edit=True)
    assert [r["status"] for r in per_edit] == ["SKIP"]


def test_leg_harness_reports_check_detail(tmp_path: Path, monkeypatch) -> None:
    from dkify import harness

    monkeypatch.setattr(
        harness,
        "verify",
        lambda project: [{"harness": "demo", "checks": [{"status": "fail", "id": "H-01", "message": "missing smoke script"}]}],
    )
    leg = check.leg_harness(tmp_path, {})
    assert leg["status"] == "FAIL"
    assert "H-01" in leg["detail"] and "missing smoke script" in leg["detail"]


def test_github_ci_template_triggers_on_merge_group() -> None:
    import yaml

    text = (paths.PACKAGE_SHARE / "templates" / "github-ci.yml").read_text(encoding="utf-8")
    doc = yaml.safe_load(text)
    on = doc.get("on") or doc.get(True)
    assert "merge_group" in on


def test_feature_new_reuses_matching_existing_branch_with_brief(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    root = tmp_path / "repo"
    (root / ".dk" / "intents").mkdir(parents=True)
    (root / ".dk" / "config.toml").write_text('agents = ["claude"]\n')
    brief = root / ".dk" / "intents" / "007-reuse.md"
    brief.write_text(_sample_intent("007", "Reuse branch"))
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "init")
    _git(root, "checkout", "-q", "-b", "007-reuse")

    info = features.create(root, "reuse", branch=True, brief=brief)
    assert info["feature"] == "007-reuse"
    assert info["branch"] == "007-reuse"
    assert (root / ".dk" / "specs" / "007-reuse").is_dir()


def test_intent_needs_split_flags_out_of_range_appetite(tmp_path: Path) -> None:
    p = tmp_path / "001-huge.md"
    p.write_text(_sample_intent("001", "Too big", appetite="four stages"))
    reason = intent.needs_split(intent.Document(p))
    assert reason is not None and "four stages" in reason, reason


def test_companion_lockfile_included_when_manifest_modified(tmp_path: Path) -> None:
    assert taskrun._companion_lockfiles(["pyproject.toml"], {"pyproject.toml", "uv.lock", "other.txt"}) == ["uv.lock"]
    assert taskrun._companion_lockfiles(["apps/web/package.json"], {"apps/web/package.json", "pnpm-lock.yaml"}) == ["pnpm-lock.yaml"]
    assert taskrun._companion_lockfiles(["src/app.py"], {"src/app.py", "uv.lock"}) == []


def test_onboard_reread_includes_org_header() -> None:
    cmd = onboard.re_read("repo-123")
    assert '-H "X-DK-Org: $DK_ORG_ID"' in cmd
    assert "/v1/repositories/repo-123/profile" in cmd


def test_cli_auth_prints_api_hint(capsys) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["auth", "login"])
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert "dkify api connect|status|clear" in err


def test_seed_ci_refuses_local_build_stamp_sha(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    local_sha = "b" * 40
    monkeypatch.setattr(scaffold, "build_sha", lambda: local_sha)
    monkeypatch.setattr(scaffold, "build_receipt", lambda: {"sha": local_sha, "ref": "local", "repository": "data-kinetic/dk"})
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    assert scaffold.init(repo, ["claude"], ci=True) == 0
    dk_yml = (repo / ".github" / "workflows" / "dk.yml").read_text()
    assert local_sha not in dk_yml
    err = capsys.readouterr().err
    assert "not data-kinetic/dkify" in err


def test_cross_agent_surfaces_carry_v326_updates() -> None:
    codex_rules = (paths.PACKAGE_SHARE / "hooks" / "codex-dkify.rules").read_text()
    assert '["dkify", "intent", "check"]' in codex_rules
    assert '["dkify", "--json", "intent", "budget"]' in codex_rules
    assert 'pattern = ["dkify", "preflight"]' not in codex_rules  # has --write

    agy_rules = (paths.PACKAGE_SHARE / "hooks" / "agy-dkify.rules.md").read_text()
    assert "preflight" in agy_rules

    agents_block = (paths.PACKAGE_SHARE / "templates" / "agents-block.md").read_text()
    assert "dkify --json preflight" in agents_block

    dk_tasks = (paths.PACKAGE_SHARE / "commands" / "dk-tasks.md").read_text()
    assert "refactor|ops" in dk_tasks

    for name in ("dk-auto.md", "dk-build.md", "dk-intents.md"):
        body = (paths.PACKAGE_SHARE / "commands" / name).read_text()
        assert "intent sweep --write-board --exit-zero" in body, name
