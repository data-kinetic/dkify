"""Unit tests for lazy CLI loading, `dkify preflight`, `intent.budget` section hints,
`intent sweep --write-board --exit-zero`, and ops/evidence graph lint."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path

import pytest

from dkify import cli, graph, intent, preflight, tasks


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
    out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env)
    assert out.returncode == 0, f"git {' '.join(args)} failed: {out.stderr}"
    return out.stdout.strip()


VALID_INTENT = """---
id: "001"
title: "Configure gateway WAN2"
kind: "ops"
status: "draft"
owner: "Operator / Example"
created: "2026-12-12"
updated: "2026-12-12"
version: "1.0.0"
appetite: "one PR"
features: []
---

# Intent: Configure gateway WAN2

## Outcome

WAN2 is live and verified.

## Users and situation

Operator configures edge gateway.

## Current state (verified)

- Interface is down (`ip addr`, 2026-12-12)

## Workstreams

### W1. Apply WAN2 config (P1)

- **Problem:** WAN2 is unconfigured
- **Do:** Configure WAN2 glue IPs
- **Don't:** Touch WAN1
- **Done when:** `ping -c 1 198.51.100.1` exits 0
- **Risk:** low

## Constraints

- Zero downtime on WAN1

## Out of scope

- LAN VLAN changes

## Known answers

- Glue is 198.51.100.0/30

## Decisions only a person makes

| Decision | Who | When |

## Verification

- `ping -c 1 198.51.100.1` exits 0

## Open questions

1. Cutover window? Default: immediate.

## Log (kind: ops)

- 2026-12-12: created
"""


def test_command_map_matches_full_parser_verbs() -> None:
    """Lazy parser map stays in exact sync with every registered top-level command."""
    parser = cli.build_parser()
    sub_action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    registered = set(sub_action.choices.keys())
    mapped = set(cli.BUILTIN_COMMANDS) | set(cli.COMMAND_MODULES_BY_VERB.keys())
    assert mapped == registered


def test_build_parser_lazy_loads_only_requested_module() -> None:
    p = cli.build_parser(only="preflight")
    sub_action = next(a for a in p._actions if isinstance(a, argparse._SubParsersAction))
    assert "preflight" in sub_action.choices
    assert "swarm" not in sub_action.choices


def test_budget_violation_reports_heaviest_sections_and_fitting_appetite(tmp_path: Path) -> None:
    padding = " ".join(f"word{i}" for i in range(650))
    text = VALID_INTENT.replace("WAN2 is live and verified.", f"WAN2 is live and verified.\n\n{padding}")
    path = tmp_path / "001-big.md"
    path.write_text(text)
    v = intent.first_violation(intent.Document(path))
    assert v is not None and v.code == "intent.budget"
    assert "heaviest:" in v.message
    assert "Outcome (" in v.message
    assert 'appetite: "one stage"' in v.fix
    assert "1,500 words" in v.fix


def test_ops_and_docs_evidence_tasks_do_not_trigger_no_test_lint() -> None:
    tf = tasks.parse_text(
        "## Phase 1 — Apply\n"
        "- [ ] T001 [kind:ops] Apply WAN2 config — `scripts/apply.py`\n"
        "- [ ] T002 Record live evidence — `docs/evidence/wan2-post.json`\n"
        "- [ ] T003 Add parser — `src/parser.py`\n"
    )
    diags = [d for d in graph.Graph(tf).check() if d.code == "TASK-NO-TEST"]
    assert [d.message.split()[0] for d in diags] == ["T003"]


def _make_project(tmp_path: Path, *, require_tags: bool = False) -> Path:
    root = tmp_path / "proj"
    (root / ".dk" / "intents").mkdir(parents=True)
    cfg = 'agents = ["claude"]\n'
    if not require_tags:
        cfg += "\n[check]\nrequire_tags = false\n"
    (root / ".dk" / "config.toml").write_text(cfg)
    (root / ".dk" / "intents" / "001-wan2.md").write_text(VALID_INTENT)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "init")
    return root


def test_preflight_write_sweeps_writes_board_and_exits_zero(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    root = _make_project(tmp_path, require_tags=False)
    monkeypatch.chdir(root)

    code = cli.main(["--json", "preflight", "--write"])
    assert code == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.strip().splitlines()]
    result = lines[-1]
    assert result["ok"] is True
    assert result["intents"]["passed"] == 1
    assert result["sweep"]["changed"][0]["to"] == "ready"
    assert result["board"]["changed"] is True
    assert (root / ".dk" / "intents" / "STATUS.md").is_file()
    assert intent.Document(root / ".dk" / "intents" / "001-wan2.md").meta["status"] == "ready"


def test_preflight_exits_one_when_check_leg_fails(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    root = _make_project(tmp_path, require_tags=True)
    monkeypatch.chdir(root)

    assert cli.main(["--json", "preflight"]) == 1
    capsys.readouterr()
    assert cli.main(["--json", "preflight", "--no-check"]) == 0


def test_intent_sweep_write_board_and_exit_zero(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    root = _make_project(tmp_path, require_tags=False)
    monkeypatch.chdir(root)

    code = cli.main(["--json", "intent", "sweep", "--write-board", "--exit-zero"])
    assert code == 0
    out = capsys.readouterr().out.strip().splitlines()
    payload = json.loads(out[-1])
    assert payload["board"]["changed"] is True
    assert (root / ".dk" / "intents" / "STATUS.md").is_file()
