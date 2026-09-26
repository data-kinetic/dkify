"""`dkify init` into a repository that already has its own CI and authorship policy.

#433: a repo with ANY GitHub workflow gets no second, generic `ci.yml` unless it asks for
one with `--github-ci`; `upgrade` never adds one either.

#434: attribution is a project setting (`attribution: dkify | none`). Init defaults to
`none` when the repo already prohibits co-author/tool trailers, says where it found that,
and `--attribution` overrides the detection either way. Upgrade never flips the setting.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from dkify import attribution
from dkify.attribution_policy import detect_conflict
from dkify.cli import app

runner = CliRunner()

CI = Path(".github") / "workflows" / "ci.yml"
FIXTURES = Path(__file__).parent / "fixtures" / "principles-attribution"
POINTER = "Authorship: follow `.dk/memory/attribution.md`"
DKIFY_TRAILER = "Co-Authored-By: Dkify <dkify@datakinetic.com>"
OWN_POLICY = "follow this repository's own authorship policy"


def _init(root: Path, monkeypatch, *extra: str, expect: int = 0):
    monkeypatch.chdir(root)
    result = runner.invoke(
        app, ["init", "demo", "--ai", "claude", "--no-git", "--no-runtime",
              "--no-interactive", *extra],
    )
    assert result.exit_code == expect, result.output
    return result


def _flat(output: str) -> str:
    return " ".join(output.split())


def _config(root: Path) -> dict:
    return yaml.safe_load((root / ".dk" / "config.yaml").read_text())


def _workflow(root: Path, name: str, body: str = "on: push\njobs: {}\n") -> Path:
    path = root / ".github" / "workflows" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    return path


# ---------- #433: an existing workflow means no second CI workflow ----------


@pytest.mark.parametrize("name", ["cicd.yml", "build.yaml"])
def test_an_existing_workflow_means_init_adds_no_ci_yml(tmp_path, monkeypatch, name):
    theirs = _workflow(tmp_path, name)
    before = theirs.read_text()

    result = _init(tmp_path, monkeypatch)

    assert not (tmp_path / CI).exists()
    assert theirs.read_text() == before
    out = _flat(result.output)
    assert name in out and "--github-ci" in out


def test_github_ci_opts_in_beside_an_existing_workflow(tmp_path, monkeypatch):
    _workflow(tmp_path, "cicd.yml")
    _init(tmp_path, monkeypatch, "--github-ci")
    assert (tmp_path / CI).is_file()
    assert (tmp_path / ".github" / "workflows" / "cicd.yml").is_file()


def test_a_fresh_repo_still_gets_ci_yml(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch)
    assert (tmp_path / CI).is_file()


def test_upgrade_never_adds_ci_yml_beside_another_workflow(tmp_path, monkeypatch):
    _workflow(tmp_path, "cicd.yml")
    _init(tmp_path, monkeypatch)
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert not (tmp_path / CI).exists()


def test_existing_workflows_lists_only_workflow_files(tmp_path):
    from dkify.configure_steps import existing_workflows

    assert existing_workflows(tmp_path) == []
    _workflow(tmp_path, "b.yaml")
    _workflow(tmp_path, "a.yml")
    (tmp_path / ".github" / "workflows" / "README.md").write_text("notes\n")
    assert existing_workflows(tmp_path) == ["a.yml", "b.yaml"]


# ---------- #434: attribution follows the repo's own policy ----------


@pytest.mark.parametrize(
    "rel,text",
    [
        ("AGENTS.md", "# Rules\n\n- Never add Co-Authored-By trailers for AI tools.\n"),
        ("CLAUDE.md", "Do not include AI attribution trailers in commits.\n"),
        ("CONTRIBUTING.md", "Commits must not carry a co-author line for a bot.\n"),
        (".github/CONTRIBUTING.md", "No `Generated with` lines, no co-authored-by trailers.\n"),
        ("commitlint.config.js",
         "module.exports = { rules: { 'trailer-exists': [2, 'never', 'Co-authored-by:'] } };\n"),
        (".github/workflows/policy.yml", (
            "on: pull_request\njobs:\n  authorship:\n    runs-on: ubuntu-latest\n    steps:\n"
            "      - run: \"! git log --format=%B origin/main.. | grep -i '^co-authored-by:'\"\n"
        )),
    ],
)
def test_a_conflicting_policy_defaults_attribution_to_none(tmp_path, monkeypatch, rel, text):
    src = tmp_path / rel
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text(text)

    result = _init(tmp_path, monkeypatch)

    assert _config(tmp_path)["attribution"] == "none"
    out = _flat(result.output)
    assert rel in out and "--attribution dkify" in out

    agents_md = (tmp_path / "AGENTS.md").read_text()
    assert DKIFY_TRAILER not in agents_md
    assert OWN_POLICY in agents_md
    for memory in ("attribution.md", "principles.md"):
        assert DKIFY_TRAILER not in (tmp_path / ".dk" / "memory" / memory).read_text()
    assert attribution.trailer(tmp_path) == ""


def test_the_repos_own_text_survives(tmp_path, monkeypatch):
    text = "# Rules\n\n- Never add Co-Authored-By trailers.\n"
    (tmp_path / "AGENTS.md").write_text(text)
    _init(tmp_path, monkeypatch)
    assert text.strip() in (tmp_path / "AGENTS.md").read_text()


def test_attribution_dkify_overrides_detection(tmp_path, monkeypatch):
    (tmp_path / "AGENTS.md").write_text("Never add Co-Authored-By trailers.\n")
    _init(tmp_path, monkeypatch, "--attribution", "dkify")
    assert _config(tmp_path)["attribution"] == "dkify"
    assert DKIFY_TRAILER in (tmp_path / "AGENTS.md").read_text()


def test_attribution_none_on_a_fresh_repo(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch, "--attribution", "none")
    assert _config(tmp_path)["attribution"] == "none"
    assert OWN_POLICY in (tmp_path / "AGENTS.md").read_text()


def test_an_unknown_attribution_value_is_refused(tmp_path, monkeypatch):
    result = _init(tmp_path, monkeypatch, "--attribution", "maybe", expect=1)
    assert "dkify" in result.output and "none" in result.output


def test_a_fresh_repo_keeps_dkify_attribution(tmp_path, monkeypatch):
    result = _init(tmp_path, monkeypatch)
    assert _config(tmp_path)["attribution"] == "dkify"
    assert DKIFY_TRAILER in (tmp_path / "AGENTS.md").read_text()
    assert DKIFY_TRAILER in (tmp_path / ".dk" / "memory" / "attribution.md").read_text()
    assert "attribution: none" not in result.output


@pytest.mark.parametrize(
    "text",
    [
        "End every commit with a Co-Authored-By trailer for your pair.\n",
        "We credit co-authors in the changelog.\n",
    ],
)
def test_permissive_mentions_are_not_a_conflict(tmp_path, text):
    (tmp_path / "CONTRIBUTING.md").write_text(text)
    assert detect_conflict(tmp_path) is None


def test_dkifys_own_generated_block_is_not_a_conflict(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch)
    assert "Never write these" in (tmp_path / "AGENTS.md").read_text()
    assert detect_conflict(tmp_path) is None


def test_upgrade_never_flips_attribution_none(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch, "--attribution", "none")
    assert runner.invoke(app, ["upgrade"]).exit_code == 0
    assert _config(tmp_path)["attribution"] == "none"
    assert OWN_POLICY in (tmp_path / "AGENTS.md").read_text()
    assert DKIFY_TRAILER not in (tmp_path / ".dk" / "memory" / "attribution.md").read_text()


def test_upgrade_backfills_dkify_and_keeps_comments(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch)
    cfg = tmp_path / ".dk" / "config.yaml"
    lines = [ln for ln in cfg.read_text().splitlines() if not ln.startswith("attribution:")]
    cfg.write_text("# my note about this project\n" + "\n".join(lines) + "\n")
    # Even with a policy in the repo: upgrade never flips an existing project to none.
    (tmp_path / "CONTRIBUTING.md").write_text("Never add Co-Authored-By trailers.\n")

    assert runner.invoke(app, ["upgrade"]).exit_code == 0

    text = cfg.read_text()
    assert "# my note about this project" in text
    assert yaml.safe_load(text)["attribution"] == "dkify"
    assert DKIFY_TRAILER in (tmp_path / "AGENTS.md").read_text()


def test_a_project_without_the_key_behaves_as_dkify(tmp_path):
    assert attribution.mode(tmp_path) == "dkify"
    assert attribution.trailer(tmp_path) == attribution.DEFAULT_TRAILER


# ---------- round 2: detection is precise (#434 review) ----------


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.mark.parametrize(
    "rel,text",
    [
        # Heading or lead-in plus a list: the prohibition and the term are one statement.
        ("AGENTS.md", ("The following are not allowed in commits:\n- Co-authored-by trailers\n"
                       "- tool signatures\n")),
        ("AGENTS.md", "## Banned trailers\n\n- Co-authored-by\n"),
        ("AGENTS.md", "AI co-authorship is not permitted in this repo.\n"),
        ("docs/contributing.md", "Never add Co-authored-by trailers.\n"),
        ("CONTRIBUTING.rst", "Never add Co-authored-by trailers.\n"),
        (".github/pull_request_template.md", "- [ ] No Co-authored-by trailers\n"),
        ("CONTRIBUTING.md", "Do not add Co-Authored-By trailers for AI tools or bots.\n"),
        ("CONTRIBUTING.md", "Commits must never carry a\nCo-authored-by trailer.\n"),
        ("AGENTS.md", "Never append a `🤖 Generated with` line to a PR.\n"),
        ("package.json",
         '{"commitlint":{"rules":{"trailer-exists":[2,"never","Co-authored-by:"]}}}\n'),
        (".husky/commit-msg", "grep -qi 'co-authored-by' \"$1\" && exit 1\n"),
        ("lefthook.yml", ("commit-msg:\n  commands:\n    trailers:\n"
                          "      run: \"! grep -qi co-authored-by {1}\"\n")),
        (".github/workflows/x.yaml", "if git log | grep -i co-authored-by; then exit 1; fi\n"),
    ],
)
def test_real_policies_are_detected(tmp_path, rel, text):
    _write(tmp_path, rel, text)
    assert detect_conflict(tmp_path) is not None


@pytest.mark.parametrize(
    "rel,text",
    [
        # Every false positive the #436 review found.
        ("AGENTS.md", "Never edit files generated with protoc; run make gen.\n"),
        ("CONTRIBUTING.md", "Credit your pair with a Co-authored-by trailer, no exceptions.\n"),
        ("CONTRIBUTING.md", "Use Co-authored-by for pairing. No force-pushes to main.\n"),
        (".github/workflows/fmt.yml",
         "run: git commit -m 'fmt' -m 'Co-authored-by: bot <b@x>'\n"),
        # A ban on one named tool's trailer agrees with dkify, which bans those too.
        ("CLAUDE.md", "Never add Co-Authored-By: Claude to commits.\n"),
        ("AGENTS.md", "Do not write `Co-Authored-By: Claude/GPT/Copilot` lines.\n"),
        ("AGENTS.md", "Never add a 🤖 Generated with Claude Code footer.\n"),
        # A rule that REQUIRES the trailer is not a ban.
        ("commitlint.config.js",
         "module.exports = { rules: { 'trailer-exists': [2, 'always', 'Co-authored-by:'] } };\n"),
        # Known limit: a workflow that only calls a script is not followed into it.
        (".github/workflows/policy.yml", ("jobs:\n  t:\n    steps:\n"
                                          "      - run: ./scripts/check-coauthors.sh\n")),
        # GitHub never runs a nested workflow.
        (".github/workflows/sub/x.yml", "grep -i co-authored-by && exit 1\n"),
    ],
)
def test_near_misses_are_not_a_conflict(tmp_path, rel, text):
    _write(tmp_path, rel, text)
    assert detect_conflict(tmp_path) is None


def test_the_line_number_counts_dkifys_block(tmp_path):
    (tmp_path / "AGENTS.md").write_text(
        "# T\n<!-- dk:generated:begin x -->\na\nb\nc\n<!-- dk:generated:end -->\n"
        "Never add Co-authored-by trailers.\n"
    )
    assert detect_conflict(tmp_path) == "AGENTS.md:7"


# ---------- round 2: init --force and dkify's own ci.yml ----------


def test_init_force_keeps_an_explicit_attribution(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch, "--attribution", "dkify")
    (tmp_path / "CONTRIBUTING.md").write_text("Never add Co-authored-by trailers.\n")
    result = _init(tmp_path, monkeypatch, "--force")
    assert _config(tmp_path)["attribution"] == "dkify"
    assert "attribution: none" not in _flat(result.output)


def test_init_force_does_not_report_dkifys_own_ci(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch)
    assert (tmp_path / CI).is_file()
    result = _init(tmp_path, monkeypatch, "--force")
    assert "--github-ci" not in _flat(result.output)


# ---------- round 2: identity under `none` ----------


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def _isolated_git(monkeypatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for var in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME",
                "GIT_COMMITTER_EMAIL", "EMAIL"):
        monkeypatch.delenv(var, raising=False)


def _none_project(root: Path) -> None:
    (root / ".dk").mkdir()
    (root / ".dk" / "config.yaml").write_text("name: demo\nattribution: none\n")


def test_none_commits_as_the_repos_own_git_identity(tmp_path, monkeypatch):
    _isolated_git(monkeypatch)
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.name", "Ada Repo")
    _git(tmp_path, "config", "user.email", "ada@repo.test")
    _none_project(tmp_path)

    assert attribution.identity(tmp_path) == "Ada Repo <ada@repo.test>"
    assert attribution.name_email(tmp_path) == ("Ada Repo", "ada@repo.test")
    assert attribution.trailer(tmp_path) == ""


def test_none_falls_back_to_dkify_only_without_a_git_identity(tmp_path, monkeypatch):
    _isolated_git(monkeypatch)
    _git(tmp_path, "init", "-q")
    _none_project(tmp_path)
    assert attribution.identity(tmp_path) == attribution.DEFAULT_IDENTITY


def test_dkify_mode_ignores_the_git_identity(tmp_path, monkeypatch):
    _isolated_git(monkeypatch)
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.name", "Ada Repo")
    _git(tmp_path, "config", "user.email", "ada@repo.test")
    assert attribution.identity(tmp_path) == attribution.DEFAULT_IDENTITY


# ---------- round 2: principles §6 follows a switch in either direction ----------


def _principles(root: Path) -> Path:
    return root / ".dk" / "memory" / "principles.md"


def _upgrade_clean(root: Path) -> str:
    result = runner.invoke(app, ["upgrade"])
    assert result.exit_code == 0, result.output
    check = runner.invoke(app, ["upgrade", "--check"])
    assert check.exit_code == 0, check.output
    return result.output


def test_a_new_project_gets_the_pointer(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch)
    assert POINTER in _principles(tmp_path).read_text()


def test_switching_dkify_to_none_leaves_no_dkify_rule(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch)
    # A project scaffolded before this change: §6 restates the Dkify rule.
    _principles(tmp_path).write_text((FIXTURES / "principles-dkify-rule.md").read_text())
    assert runner.invoke(app, ["config", "set", "attribution", "none"]).exit_code == 0

    _upgrade_clean(tmp_path)

    for rel in ("AGENTS.md", ".dk/memory/attribution.md", ".dk/memory/principles.md"):
        text = (tmp_path / rel).read_text()
        assert DKIFY_TRAILER not in text, rel
        assert "dkify@datakinetic.com" not in text, rel
    assert POINTER in _principles(tmp_path).read_text()
    assert OWN_POLICY in (tmp_path / "AGENTS.md").read_text()


def test_switching_none_to_dkify_leaves_no_none_text(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch, "--attribution", "none")
    # A project scaffolded by #436 before review: §6 restates `none`.
    _principles(tmp_path).write_text((FIXTURES / "principles-none-rule.md").read_text())
    assert runner.invoke(app, ["config", "set", "attribution", "dkify"]).exit_code == 0

    _upgrade_clean(tmp_path)

    for rel in ("AGENTS.md", ".dk/memory/attribution.md", ".dk/memory/principles.md"):
        assert "attribution: none" not in (tmp_path / rel).read_text(), rel
    assert DKIFY_TRAILER in (tmp_path / ".dk" / "memory" / "attribution.md").read_text()
    assert DKIFY_TRAILER in (tmp_path / "AGENTS.md").read_text()
    assert POINTER in _principles(tmp_path).read_text()


def test_an_edited_principles_section_is_left_and_named(tmp_path, monkeypatch):
    _init(tmp_path, monkeypatch)
    edited = (FIXTURES / "principles-dkify-rule.md").read_text().replace(
        "Commits and PRs produced by agents MUST:", "Our bots MUST, when they commit:")
    _principles(tmp_path).write_text(edited)

    out = _flat(_upgrade_clean(tmp_path))

    assert _principles(tmp_path).read_text() == edited
    assert ".dk/memory/principles.md" in out and "edited" in out


def test_every_shipped_principles_section_is_known():
    """MAINTENANCE: a §6 dkify ever wrote must stay in the list, or upgrade strands it."""
    shipped = [
        (FIXTURES / "principles-dkify-rule.md").read_text(),
        (FIXTURES / "principles-none-rule.md").read_text(),
        (Path(__file__).resolve().parents[1] / "templates" / "scaffold" / "principles.md")
        .read_text(),
    ]
    for text in shipped:
        section = attribution.principles_section(text)
        assert section is not None
        assert attribution._section_hash(section) in attribution.KNOWN_PRINCIPLES_SECTIONS


# ---------- round 3: a check that REQUIRES the trailer is not a ban (#436 Bugbot) ----------


def _wf(step: str) -> str:
    return f"on: pull_request\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n{step}"


REQUIRES_TRAILER = [
    (".github/workflows/trailer.yml",
     _wf("      - run: git log -1 --format=%B | grep -qi '^co-authored-by:' || exit 1\n")),
    (".github/workflows/trailer.yml",
     _wf("      - run: \"! git log -1 --format=%B | grep -qi co-authored-by && exit 1\"\n")),
    (".github/workflows/trailer.yml",
     _wf("      - run: |\n          if ! git log -1 --format=%B | grep -qi co-authored-by; then\n"
         "            echo 'every commit must include a Co-authored-by trailer'\n"
         "            exit 1\n          fi\n")),
    (".husky/commit-msg",
     "grep -qi 'co-authored-by' \"$1\" || { echo 'Co-authored-by trailer missing'; exit 1; }\n"),
    (".husky/commit-msg", "if ! grep -qi '^co-authored-by:' \"$1\"; then exit 1; fi\n"),
]

REJECTS_TRAILER = [
    (".github/workflows/trailer.yml",
     _wf("      - run: git log -1 --format=%B | grep -qi '^co-authored-by:' && exit 1\n")),
    (".github/workflows/trailer.yml",
     _wf("      - run: if git log -1 --format=%B | grep -qi co-authored-by; then exit 1; fi\n")),
    (".husky/commit-msg", "grep -qi 'co-authored-by' \"$1\" && exit 1\n"),
    # Bugbot on 58cb1c8: a LATER step's `required` / `|| exit 1` must not flip this line.
    (".github/workflows/trailer.yml",
     _wf("      - run: if git log -1 --format=%B | grep -qi co-authored-by; then exit 1; fi\n"
         "      - run: test -n \"$TOKEN\" || exit 1  # token required\n")),
    (".husky/commit-msg", "! grep -qi '^co-authored-by:' \"$1\"\n"),
    (".husky/commit-msg",
     "grep -qi co-authored-by \"$1\" && echo 'Co-authored-by is not allowed' >&2\n"),
]


@pytest.mark.parametrize("rel,text", REQUIRES_TRAILER)
def test_a_check_that_requires_the_trailer_keeps_dkify(tmp_path, monkeypatch, rel, text):
    _write(tmp_path, rel, text)
    assert detect_conflict(tmp_path) is None
    _init(tmp_path, monkeypatch)
    assert _config(tmp_path)["attribution"] == "dkify"


@pytest.mark.parametrize("rel,text", REJECTS_TRAILER)
def test_a_check_that_rejects_the_trailer_gives_none(tmp_path, monkeypatch, rel, text):
    _write(tmp_path, rel, text)
    assert detect_conflict(tmp_path) is not None
    _init(tmp_path, monkeypatch)
    assert _config(tmp_path)["attribution"] == "none"


#: Multi-line `if` blocks are a known limit: the line with the trailer does not say what
#: happens, so it is not counted either way — whatever the later lines hold.
MULTI_LINE_BLOCKS = [
    (".github/workflows/trailer.yml",
     _wf("      - run: |\n          if git log -1 --format=%B | grep -qi co-authored-by; then\n"
         "            exit 1\n          fi\n")),
    (".husky/commit-msg",
     "if grep -qi co-authored-by \"$1\"; then\n  echo ok\nelse\n  exit 1\nfi\n"),
]


@pytest.mark.parametrize("rel,text", MULTI_LINE_BLOCKS)
def test_a_multi_line_if_block_is_not_counted(tmp_path, rel, text):
    _write(tmp_path, rel, text)
    assert detect_conflict(tmp_path) is None
