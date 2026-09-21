"""011 Phase 1 — `.dk/memory/attribution.md` becomes readable. [NOLOG]

The file promises "edit freely — changes take effect immediately; no regeneration needed".
It was parsed by nothing, so the promise was false and the identity it documents lived in
seventeen literals across eight modules. These tests are the promise, stated as assertions.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from dkify import attribution
from dkify.attribution import (
    DEFAULT_IDENTITY, DEFAULT_TRAILER, banned_phrases, identity, load, trailer,
)

REPO = Path(__file__).resolve().parents[1]

RULE = """\
# Attribution

## TL;DR

- **Author identity** — `Acme Bot <bot@acme.test>`
- **Trailer block** — exactly these three lines at the bottom, nothing else:

  ```
  Ride the ticket. Buy the take.

  Co-Authored-By: Acme <bot@acme.test>
  ```

## Rules

### 3. Banned phrases

- `Co-Authored-By: Claude ...`
- `Written by <any agent>`
"""


def write(root: Path, text: str) -> Path:
    d = root / ".dk" / "memory"
    d.mkdir(parents=True, exist_ok=True)
    (d / "attribution.md").write_text(text)
    return root


# ---------- T204: the file is load-bearing ----------


def test_editing_the_file_changes_identity_with_no_regeneration(tmp_path):
    """US-1. No `upgrade`, no scaffold step, no cache — just the next call."""
    write(tmp_path, RULE)
    assert identity(tmp_path) == "Acme Bot <bot@acme.test>"
    assert trailer(tmp_path) == "Ride the ticket. Buy the take.\n\nCo-Authored-By: Acme <bot@acme.test>"

    write(tmp_path, RULE.replace("Acme Bot <bot@acme.test>", "Other <other@acme.test>"))
    assert identity(tmp_path) == "Other <other@acme.test>", "the second read was cached"


# ---------- T203: absent and malformed are different ----------


def test_an_absent_file_is_silently_the_default(tmp_path):
    a = load(tmp_path)
    assert (a.identity, a.trailer) == (DEFAULT_IDENTITY, DEFAULT_TRAILER)
    assert a.source == "default" and a.error is None, "absent is normal, not a finding"


@pytest.mark.parametrize(
    "text,missing",
    [("# Attribution\n\nnothing useful here\n", "Author identity"),
     ("# Attribution\n\n- **Author identity** — `X <x@y>`\n", "trailer")],
)
def test_a_malformed_file_falls_back_AND_reports(tmp_path, text, missing):
    """FR-208. The fallback is the same; the silence is what changes.

    A rule nobody can read failing quietly is how the original defect happened, so the
    parse error travels with the answer instead of being swallowed.
    """
    write(tmp_path, text)
    a = load(tmp_path)
    assert (a.identity, a.trailer) == (DEFAULT_IDENTITY, DEFAULT_TRAILER)
    assert a.error and missing.split()[-1].lower() in a.error.lower()
    assert "attribution.md" in a.error, "the finding must name the file"


def test_an_unreadable_file_is_not_a_crash(tmp_path):
    d = tmp_path / ".dk" / "memory"
    d.mkdir(parents=True)
    (d / "attribution.md").write_bytes(b"\xff\xfe\x00 not utf-8")
    assert load(tmp_path).identity == DEFAULT_IDENTITY


# ---------- T202: the default reproduces what it replaces ----------


def test_the_packaged_default_matches_what_shipped_before_the_collapse():
    """Byte-for-byte against GIT HISTORY, not against itself.

    Phase 1 checked the default against the literals still in the tree. Phase 2 deleted
    them, so that check would now pass vacuously — the default would only be agreeing
    with itself, which is exactly the shape of test that lets a constant drift.

    `df08de4` is the last commit before the collapse. Reading the literal out of it keeps
    the comparison honest for good: if the default ever changes, every project without an
    `attribution.md` silently re-attributes on upgrade, and this is what says so.
    """
    import subprocess

    before = subprocess.run(
        ["git", "show", "df08de4:src/dkify/pipeline/implement.py"],
        cwd=REPO, capture_output=True, text=True,
    )
    if before.returncode != 0:
        pytest.skip("shallow clone: the pre-collapse commit is not present")

    assert f'COMMIT_AUTHOR = "{DEFAULT_IDENTITY}"' in before.stdout, (
        "the packaged identity no longer matches what shipped before 011 Phase 2"
    )

    local_before = subprocess.run(
        ["git", "show", "df08de4:src/dkify/mesh/backends/local.py"],
        cwd=REPO, capture_output=True, text=True, check=True,
    ).stdout
    assert DEFAULT_TRAILER.replace("\n", "\\n") in local_before


def test_this_repos_own_file_parses_to_the_default():
    """dkify's `.dk/memory/attribution.md` says exactly what the default says.

    If it did not, this repo would be the first place the feature changed behaviour —
    which is not what "make the file true" is supposed to mean.
    """
    a = load(REPO)
    assert a.source.endswith("attribution.md")
    assert (a.identity, a.trailer) == (DEFAULT_IDENTITY, DEFAULT_TRAILER)
    assert a.error is None


# ---------- the ban must match what is really written ----------


def test_the_ban_catches_the_case_github_actually_writes():
    """V4, and the reason `banned_phrases()` returns patterns rather than strings.

    `attribution.md` bans `Co-Authored-By: Claude …`. GitHub writes `Co-authored-by:` when
    it synthesises a co-author during a squash merge, which is the string that actually
    reaches `main` — verified on commit 1a46420, where a case-sensitive grep for the
    banned form returns zero while the line is plainly there.
    """
    landed = "Co-authored-by: Claude <noreply@anthropic.com>"
    assert not re.search(re.escape("Co-Authored-By: Claude"), landed), "premise changed"
    assert any(p.search(landed) for p in banned_phrases(REPO))


@pytest.mark.parametrize(
    "line",
    ["Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>",
     "co-authored-by: gpt-4 <x@y>",
     "🤖 Generated with [Claude Code](https://claude.com/claude-code)",
     "Written by some agent"],
)
def test_real_banned_lines_are_caught(line):
    assert any(p.search(line) for p in banned_phrases(REPO)), line


@pytest.mark.parametrize(
    "line",
    ["Co-Authored-By: Dkify <dkify@datakinetic.com>",
     "Buy the ticket. Take the ride.",
     "fix(fleet): a squash-merged branch is a merged branch",
     "This commit was authored carefully."],
)
def test_legitimate_lines_are_not_caught(line):
    """A ban that also eats the required trailer would be worse than no ban."""
    assert not any(p.search(line) for p in banned_phrases(REPO)), line


def test_a_placeholder_does_not_leak_into_a_wildcard(tmp_path):
    """`.` and `(` inside a banned phrase are literals, not regex metacharacters."""
    write(tmp_path, RULE.replace("`Written by <any agent>`", "`exactly.this(thing)`"))
    pats = banned_phrases(tmp_path)
    assert any(p.search("exactly.this(thing)") for p in pats)
    assert not any(p.search("exactlyXthis thing") for p in pats)


# ---------- T217: the literals stay collapsed ----------


def test_no_attribution_literal_survives_outside_the_packaged_default():
    """Seventeen copies, eight modules, three git mechanisms — collapsed to one resolver.

    A grep test rather than a behavioural one because the failure it guards is a NEW copy
    being added, which no behavioural test would notice: the new literal would agree with
    the default on the day it was written and drift silently afterwards. That already
    happened once — `pipeline/auto.py` wrote `BUY THE TICKET. TAKE THE RIDE.` in caps
    while the other five copies used sentence case, and nothing said so for as long as it
    took someone to grep.
    """
    offenders: list[str] = []
    for path in (REPO / "src" / "dkify").rglob("*.py"):
        if path.name == "attribution.py":
            continue
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if "Dkify by Data Kinetic" in line or "Co-Authored-By: Dkify" in line:
                offenders.append(f"{path.relative_to(REPO)}:{n}")
            if "uy the ticket" in line.lower():
                offenders.append(f"{path.relative_to(REPO)}:{n}")
    assert not offenders, (
        f"attribution literals outside the packaged default: {offenders}. "
        f"Use dkify.attribution.identity()/trailer() — see 011 D303."
    )


def test_the_three_git_mechanisms_all_read_the_same_source():
    """D302. `--author=`, `GIT_AUTHOR_*` and `git config user.*` cannot disagree.

    They did: three mechanisms, each with its own copy of the string. The env and config
    forms survive only where a detached checkout needs a committer identity, and this
    asserts they take their value from `attribution`, not from a literal.
    """
    import inspect

    import dkify.execution.worker
    from dkify import local_worker, project_cli

    for module, needle in (
        (project_cli, "attribution.name_email"),
        (local_worker, "attribution.name_email"),
        (dkify.execution.worker, "attribution.name_email"),
    ):
        assert needle in inspect.getsource(module), f"{module.__name__} kept its own copy"


def test_editing_the_file_reaches_a_real_commit(tmp_path, monkeypatch):
    """US-1 end to end: the payoff Phase 2 exists for.

    Phase 1 made the file readable; this proves the reading reaches the thing that
    actually commits. `gitops.commit` is the shared path for the pipeline's four call
    sites, so driving it with a project whose `attribution.md` names someone else is the
    honest check — not asserting that a constant was replaced.
    """
    import subprocess

    from dkify.pipeline import gitops

    root = tmp_path / "proj"
    (root / ".dk" / "memory").mkdir(parents=True)
    (root / ".dk" / "memory" / "attribution.md").write_text(RULE)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.email", "t@t.test"], check=True)
    subprocess.run(["git", "-C", str(root), "config", "user.name", "T"], check=True)
    (root / "f.txt").write_text("x\n")

    from dkify import attribution as attr

    gitops.commit(root, "test: a commit\n", author=attr.identity(root), paths=["f.txt"])

    got = subprocess.run(
        ["git", "-C", str(root), "log", "-1", "--format=%an <%ae>"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert got == "Acme Bot <bot@acme.test>", got


# ---------- Phase 3: the rule reaches every agent (D304, T220-T222) ----------


def test_the_generated_context_block_carries_the_authorship_rule():
    """T221. The block every agent receives names the identity, the trailer and the ban.

    Inline rather than a pointer, for the reason `active_tags` gives about tags: this is a
    constraint applied while writing each commit, not background to look up. A pointer is
    what it had, and a pointer is what failed.
    """
    from dkify.scaffold.context import _attribution_lines

    block = "\n".join(_attribution_lines(REPO))
    assert "## Attribution" in block
    assert DEFAULT_IDENTITY in block, "the identity must be shown, not just referenced"
    for line in DEFAULT_TRAILER.splitlines():
        if line:
            assert line in block, f"trailer line missing: {line}"
    assert "Co-Authored-By: Claude ..." in block, "the ban list must be shown"
    assert ".dk/memory/attribution.md" in block, "and the authoritative file named"


def test_the_block_says_it_is_a_copy_and_which_side_wins():
    """`attribution.md` is read at COMMIT time; the block is generated at refresh time.

    So an un-refreshed context can lag what dkify actually does. That is tolerable only
    because the block says which one is authoritative — otherwise a stale copy reads
    exactly like the rule.
    """
    from dkify.scaffold.context import _attribution_lines

    block = "\n".join(_attribution_lines(REPO)).lower()
    assert "the file wins" in block and "read at commit time" in block


def test_a_malformed_rule_is_visible_in_the_block_not_silently_defaulted(tmp_path):
    """FR-208 reaches the agent too, not only `doctor`."""
    from dkify.scaffold.context import _attribution_lines

    write(tmp_path, "# Attribution\n\nnothing parseable\n")
    block = "\n".join(_attribution_lines(tmp_path))
    assert DEFAULT_IDENTITY in block, "the default is still shown"
    assert "could not be parsed" in block, "and the agent is told it is a fallback"


def test_the_block_follows_the_project_not_the_package(tmp_path):
    """An agent in a project with its own rule is told THAT rule."""
    from dkify.scaffold.context import _attribution_lines

    write(tmp_path, RULE)
    block = "\n".join(_attribution_lines(tmp_path))
    assert "Acme Bot <bot@acme.test>" in block
    assert DEFAULT_IDENTITY not in block, "the packaged default leaked into a project block"


def test_every_agent_adapter_surfaces_the_rule():
    """T220/D304. Not just `opencode`.

    Two adapters carry an explicit "read these files" surface of their own — opencode's
    `instructions` list and cursor's rules file — and both must name it. Everyone else
    receives it through the generated block, which is asserted above; this test fails if a
    new adapter adds such a surface and forgets.
    """
    agents = REPO / "src" / "dkify" / "agents"
    for name in ("opencode.py", "cursor.py"):
        text = (agents / name).read_text()
        assert "attribution.md" in text, f"{name} does not name the authorship rule"


@pytest.mark.parametrize("agent", ["claude", "codex", "gemini", "qwen", "goose", "opencode", "cursor"])
def test_the_rule_is_in_the_one_block_every_agent_file_is_rendered_from(agent, tmp_path):
    """T222/US-2, at the seam that actually feeds the files.

    `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `QWEN.md` and `.goosehints` are all written by
    `render_generated_block` — "dkify context refresh rewrites all of them from one
    function, so they cannot drift". Asserting here covers all five without scaffolding
    seven projects, and a verified scaffold of `claude,codex,gemini,goose,opencode,qwen`
    confirmed the rendered files carry it.
    """
    from dkify.scaffold.context import render_generated_block

    write(tmp_path, RULE)
    block = render_generated_block(
        "demo", [agent], (), config={"profile": "dev"}, project_root=tmp_path
    )
    assert "## Attribution" in block, f"{agent} block has no authorship rule"
    assert "Acme Bot <bot@acme.test>" in block, f"{agent} block ignored the project's rule"
    assert "Co-Authored-By: Claude ..." in block, f"{agent} block omits the ban list"
