"""DKOSPLAT-61 (3.5 port): the attribution rule is read right, and ONE finalizer applies it.

The finalizer is share/hooks/commit-msg.sh: git runs it on every commit once `dkify sync`
installs it (dkify's own commits included), and CI runs it over the PR's commits and body.
dkify's own messages are fixed templates plus the rule's trailer, so nothing banned can
enter them at construction; the hook is where agent text arrives."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from dkify import paths, taskrun

HOOK = paths.PACKAGE_SHARE / "hooks" / "commit-msg.sh"
TEMPLATE = paths.PACKAGE_SHARE / "templates" / "attribution.md"
TRAILER = "Buy the ticket. Take the ride.\n\nCo-Authored-By: Dkify <dkify@datakinetic.com>"
RULE_3X = """# Attribution

## TL;DR

- **Author identity** — `Dkify by Data Kinetic <dkify@datakinetic.com>`
- **Trailer block** — exactly these three lines at the bottom, nothing else:

  ```
  Buy the ticket. Take the ride.

  Co-Authored-By: Dkify <dkify@datakinetic.com>
  ```

## Rules

```bash
git commit --author="Someone Else <else@example.com>" -m x
```

### 3. Banned phrases

- `Co-Authored-By: Claude ...`
- `🤖 Generated with <any tool>`
"""


def test_reads_the_3x_rule_file_that_adopt_keeps():
    """Planted violation: on 3eb8210 this file parsed to author=None (commits went out as the git user)."""
    rule = taskrun.parse_attribution(RULE_3X)
    assert (rule.author, rule.trailer) == ("Dkify by Data Kinetic <dkify@datakinetic.com>", TRAILER)
    rule = taskrun.parse_attribution(TEMPLATE.read_text())
    assert (rule.author, rule.trailer) == ("Dkify by Data Kinetic <dkify@datakinetic.com>", TRAILER)


def test_several_identities_are_an_error_not_a_first_pick():
    """Planted violation: on 3eb8210 the first of two Author lines was taken silently."""
    with pytest.raises(taskrun.TaskError, match="2 author identities"):
        taskrun.parse_attribution("Author: A <a@x.io>\nAuthor: B <b@x.io>\n")
    assert taskrun.parse_attribution("Author: A <a@x.io>\nAuthor: A <a@x.io>\n").author == "A <a@x.io>"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=tmp_path, check=True)
    (tmp_path / ".dk" / "memory").mkdir(parents=True)
    (tmp_path / ".dk" / "memory" / "attribution.md").write_text(RULE_3X)
    return tmp_path


def finalize(repo: Path, message: str) -> tuple[str, str]:
    (repo / "MSG").write_text(message)
    out = subprocess.run(["sh", str(HOOK), "MSG"], cwd=repo, capture_output=True, text=True)
    assert out.returncode == 0
    return (repo / "MSG").read_text(), out.stderr


def test_banned_trailers_go_body_prose_stays_trailer_once(repo):
    msg = ("fix(x): y\n\nBody prose that quotes Co-Authored-By: Claude for context.\n\n" + TRAILER
           + "\nCo-authored-by: Claude Opus 5 <noreply@anthropic.com>\nSigned-off-by: Me <me@x.io>\n")
    out, err = finalize(repo, msg)
    assert out == ("fix(x): y\n\nBody prose that quotes Co-Authored-By: Claude for context.\n\n"
                   "Buy the ticket. Take the ride.\n\nSigned-off-by: Me <me@x.io>\nCo-Authored-By: Dkify <dkify@datakinetic.com>\n")
    assert "removed `Co-authored-by: Claude Opus 5" in err and "body quotes a banned phrase" in err


def test_a_squash_of_six_trailers_keeps_one(repo):
    out, _ = finalize(repo, "squash\n\n" + "".join(f"* part {i}\n\n{TRAILER}\n\n" for i in range(6)))
    assert out.count("Co-Authored-By: Dkify") == 1 and out.count("Buy the ticket") == 1
    assert all(f"* part {i}" in out for i in range(6)) and out.endswith(TRAILER + "\n")


def test_dkify_task_messages_pass_unchanged(repo):
    rule = taskrun.parse_attribution(RULE_3X)
    msg = taskrun.commit_message("T001", "Do it", "R1", rule)
    assert finalize(repo, msg) == (msg, "")


def test_a_message_that_already_ends_with_the_trailer_stays_byte_for_byte(repo):
    """dk-web-v3 (3.7.2 adoption, defect 2): dkify 3.0 wrote its Run-Id in a paragraph of its own above the
    trailer. Such a message already ends with the rule's block and holds nothing banned, so it is final as it is."""
    for msg in (f"T008: x\n\nRun-Id: r\n\n{TRAILER}\n", f"fix: y\n\nSigned-off-by: Me <me@x.io>\n\n{TRAILER}"):
        assert finalize(repo, msg) == (msg, "")
    out, err = finalize(repo, f"T008: x\n\nRun-Id: r\n\n{TRAILER}\n\n{TRAILER}\n")  # a duplicate still goes
    assert out == f"T008: x\n\nBuy the ticket. Take the ride.\n\nRun-Id: r\nCo-Authored-By: Dkify <dkify@datakinetic.com>\n"
    out, err = finalize(repo, f"T008: x\n\nRun-Id: r\nCo-authored-by: Claude <c@a>\n\n{TRAILER}\n")  # so does a ban
    assert "Claude" not in out and "removed `Co-authored-by: Claude" in err


def test_a_trailer_glued_to_the_text_above_it_is_still_set_apart(repo):
    """Final means the trailer is a paragraph of its own. Glued to the body, or to a Run-Id line, the message ends
    with the same lines and is not final: the trailer gets its blank line, as it did before defect 2's fix."""
    assert finalize(repo, f"fix: y\nbody line\n{TRAILER}\n")[0] == f"fix: y\nbody line\n\n{TRAILER}\n"
    assert finalize(repo, f"T008: x\n\nRun-Id: r\n{TRAILER}\n")[0] == (
        "T008: x\n\nBuy the ticket. Take the ride.\n\nRun-Id: r\nCo-Authored-By: Dkify <dkify@datakinetic.com>\n")


def test_default_bans_and_no_rule_means_untouched(repo, tmp_path):
    (repo / ".dk" / "memory" / "attribution.md").write_text(TEMPLATE.read_text())  # no ban list: the defaults
    out, _ = finalize(repo, "x\n\nCo-authored-by: GPT-4 <g@x>\n")
    assert "GPT-4" not in out and out.endswith(TRAILER + "\n")
    (repo / ".dk" / "memory" / "attribution.md").unlink()
    assert finalize(repo, "x\n\nCo-authored-by: GPT-4 <g@x>\n")[0] == "x\n\nCo-authored-by: GPT-4 <g@x>\n"


EVASIONS = json.loads((Path(__file__).parents[1] / "fixtures" / "attribution" / "evasions.json").read_text())["cases"]


def ci_check(repo: Path, line: str, rule: Path) -> subprocess.CompletedProcess:
    """The CI path (`--range … --body`) over one line, under `rule`."""
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base"],
                   cwd=repo, check=True)  # HEAD..HEAD: an empty range, so only the body is checked
    body = repo / "body.md"
    body.write_text(line + "\n")
    return subprocess.run(["sh", str(HOOK), "--range", "HEAD..HEAD", "--body", str(body)], cwd=repo,
                          capture_output=True, text=True, env={**os.environ, "DKIFY_ATTRIBUTION_RULE": str(rule)})


@pytest.mark.parametrize("case", EVASIONS, ids=[c["name"] for c in EVASIONS])
def test_ci_check_bans_ai_credit_however_it_is_spelled(repo, case):
    """#522: dk-os#57's evasion corpus, run through the CI path (`--range … --body`). Look-alike and
    invisible characters are folded first; "written by hand" and human co-authors pass."""
    out = ci_check(repo, case["line"], TEMPLATE)
    assert out.returncode == (1 if case["banned"] else 0), (case, out.stdout, out.stderr)


#: (line, banned) with markup, "the" or "the help of" between a credit's verb and the name (#656 review). Both the
#: always-on rule and a placeholder phrase see through it; the same shape around a human or a tool still passes.
MARKUP = [
    ("Generated with [Claude Code](https://claude.com/claude-code)", True),
    ("Generated with `claude`", True),
    ("written by **Claude**", True),
    ("Written by the Claude agent", True),
    ("Written by \"Claude\"", True),
    ("Co-authored with \"Claude\"", True),
    ("Drafted with _ChatGPT_", True),
    ("made with the help of 'Copilot'", True),
    ("Generated with [make](https://www.gnu.org/software/make/)", False),
    ("Generated with `make`", False),
    ("written by **hand**", False),
    ("Written by the release team", False),
    ("generated with the help of `sed`", False),
    ("Co-authored with \"Jane Doe\"", False),
    ("Built with [openapi-ts](https://openapi-ts.dev)", False),
]


@pytest.mark.parametrize("line,banned", MARKUP, ids=[line for line, _ in MARKUP])
def test_the_always_on_rule_sees_through_markup_and_the(repo, line, banned):
    """No ban list (the packaged template): "Generated with [Claude Code](…)", "written by **Claude**" and
    "Written by the Claude agent" are AI credit as much as "Written by Claude"; "written by **hand**" is not."""
    out = ci_check(repo, line, TEMPLATE)
    assert out.returncode == (1 if banned else 0), (line, out.stdout, out.stderr)


#: The ban list dk-alchemy and dk-web-v3 carry, as 3.x wrote it, with phrases that end in a <placeholder>.
RULE_LISTED = RULE_3X + "".join(f"- `{phrase}`\n" for phrase in (
    "Co-Authored-By: GPT ...", "Co-Authored-By: Gemini ...", "Co-Authored-By: Qwen ...", "Co-Authored-By: Codex ...",
    "Co-Authored-By: Copilot ...", "Written by <any agent>", "Generated with <any tool>"))
#: (line, banned) under that list, beyond the corpus. The first two are sentences CI rejected on 2026-10-08.
PLACEHOLDER = [
    ("The fixture was written by hand.", False),
    ("fix(sync): a file written by `dkify sync` never carries this machine's path", False),
    ("The runbook was written by Aiden, then rewritten by the team.", False),
    ("Written by Claude", True),
    ("written by an AI agent", True),
    ("Co-Authored-By: Claude Opus 5 <noreply@anthropic.com>", True),
    ("First written by hand, then written by Claude.", True),  # every occurrence is looked at, not only the first
    ("Written by AI.", True),
    ("Written by: Claude Code", True),
    ("Written by GitHub Copilot", True),
    *MARKUP,
]
LISTED = [(c["line"], c["banned"]) for c in EVASIONS] + PLACEHOLDER


@pytest.mark.parametrize("line,banned", LISTED, ids=[c["name"] for c in EVASIONS] + [line for line, _ in PLACEHOLDER])
def test_a_placeholder_phrase_bans_its_prefix_only_where_an_ai_name_follows(repo, line, banned):
    """`Written by <any agent>` was read as the bare prefix "written by", anywhere in a line, so "written by hand"
    and "a file written by `dkify sync`" failed CI in the projects that list it. It now means what it says: the
    prefix, then an AI or agent name. Every verdict of the corpus is the same under this list as without one."""
    (repo / ".dk" / "memory" / "attribution.md").write_text(RULE_LISTED)
    out = ci_check(repo, line, repo / ".dk" / "memory" / "attribution.md")
    assert out.returncode == (1 if banned else 0), (line, out.stdout, out.stderr)


def test_the_hook_treats_a_placeholder_phrase_the_same_way(repo):
    """git's own hook: no warning about prose the phrase never meant, and in the trailer block a key such as
    `Reviewed-by: <any agent>` removes the agent's line and keeps the person's."""
    (repo / ".dk" / "memory" / "attribution.md").write_text(RULE_LISTED + "- `Reviewed-by: <any agent>`\n")
    msg = f"fix: x\n\nThe table was written by hand.\n\n{TRAILER}\n"
    assert finalize(repo, msg) == (msg, "")
    assert "the body quotes a banned phrase: Written by Claude" in finalize(repo, f"fix: x\n\nWritten by Claude\n\n{TRAILER}\n")[1]
    out, err = finalize(repo, "fix: x\n\nReviewed-by: Jane Doe <jane@x.io>\nReviewed-by: Claude <c@a>\n")
    assert "Reviewed-by: Jane Doe <jane@x.io>" in out and "Claude" not in out and "removed `Reviewed-by: Claude <c@a>`" in err


def test_a_bracket_that_is_no_placeholder_still_ends_a_plain_prefix(repo):
    """`<noreply@example.com>` is an address, not a placeholder: such a phrase stays the plain prefix it was."""
    (repo / ".dk" / "memory" / "attribution.md").write_text(RULE_3X + "- `Reviewed-by: Bot <bot@example.com>`\n")
    assert ci_check(repo, "Reviewed-by: Bot <bot@example.com>", repo / ".dk" / "memory" / "attribution.md").returncode == 1
    assert ci_check(repo, "Reviewed-by: Jane Doe <jane@x.io>", repo / ".dk" / "memory" / "attribution.md").returncode == 0
