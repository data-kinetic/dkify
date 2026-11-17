"""tags.py: load refusal, grep absent/present, dk:allow, manual SKIP, exit codes, scope, github."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from dkify import tags


def _cfg(**tagdefs) -> dict:
    return {"tags": tagdefs}


def _tag(**kw) -> dict:
    base = {"title": "t", "severity": "error", "enforce": [{"grep": "SECRET", "must": "absent"}]}
    base.update(kw)
    return base


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\nprint(SECRET)\n")
    (tmp_path / "src" / "b.py").write_text("y = 2\n")
    return tmp_path


def test_tag_without_enforce_is_refused():
    with pytest.raises(tags.TagError, match="no enforce"):
        tags.load(_cfg(NOLOG={"title": "t"}))
    loaded, problems = tags.load(_cfg(NOLOG={"title": "t"}, OK=_tag()), strict=False)
    assert [t["id"] for t in loaded] == ["OK"] and len(problems) == 1


@pytest.mark.parametrize("bad", [
    {"enforce": [{"grep": "("}]},                       # bad regex
    {"enforce": [{"grep": "x", "command": "y"}]},       # two kinds
    {"enforce": [{"nothing": 1}]},
    {"severity": "fatal"},
])
def test_invalid_tags_are_refused(bad):
    with pytest.raises(tags.TagError):
        tags.load(_cfg(NOLOG=_tag(**bad)))


def test_grep_absent_reports_line(root):
    violations = tags.check(root, _cfg(NOLOG=_tag()))
    assert violations == [{"tag": "NOLOG", "path": "src/a.py", "line": 2, "message": "matches /SECRET/",
                           "severity": "error", "fix": tags.DEFAULT_FIX}]


def test_grep_present(root):
    cfg = _cfg(HDR=_tag(enforce=[{"grep": "^y = ", "must": "present"}]))
    assert tags.check(root, cfg) == []
    cfg = _cfg(HDR=_tag(enforce=[{"grep": "^z = ", "must": "present", "message": "need z"}]))
    assert [v["message"] for v in tags.check(root, cfg)] == ["need z"]


def test_dk_allow_needs_the_id_and_a_reason(root):
    (root / "src" / "a.py").write_text("print(SECRET)  # dk:allow NOLOG stdout is the contract\n")
    assert tags.check(root, _cfg(NOLOG=_tag())) == []
    (root / "src" / "a.py").write_text("print(SECRET)  # dk:allow NOLOG\n")       # no reason
    assert len(tags.check(root, _cfg(NOLOG=_tag()))) == 1
    (root / "src" / "a.py").write_text("print(SECRET)  # dk:allow OTHER reason\n")  # another tag
    assert len(tags.check(root, _cfg(NOLOG=_tag()))) == 1


def test_manual_is_skip_never_pass(root):
    results = tags.run(root, _cfg(DEBT=_tag(enforce=[{"manual": "no check yet"}])))
    assert [r["status"] for r in results] == ["SKIP"]
    assert tags.exit_code(results) == 3


def test_exit_codes(root):
    assert tags.exit_code(tags.run(root, _cfg(NOLOG=_tag()))) == 1
    (root / "src" / "a.py").write_text("ok\n")
    assert tags.exit_code(tags.run(root, _cfg(NOLOG=_tag()))) == 0
    assert tags.exit_code(tags.run(root, _cfg())) == 3
    assert tags.exit_code(tags.run(root, _cfg(NOLOG=_tag(active=False)))) == 3


def test_scope_globs(root):
    (root / "tests").mkdir()
    (root / "tests" / "t.py").write_text("SECRET\n")
    cfg = _cfg(NOLOG=_tag(scope={"include": ["src/**/*.py"], "exclude": ["src/a.py"]}))
    assert tags.check(root, cfg) == []
    assert tags.glob_re("src/**/*.py").match("src/a.py")
    assert tags.glob_re("src/**/*.py").match("src/x/y/a.py")
    assert not tags.glob_re("src/*.py").match("src/x/a.py")


def test_files_scope_and_absolute_paths(root):
    cfg = _cfg(NOLOG=_tag())
    assert tags.check(root, cfg, files=[str(root / "src" / "b.py")]) == []
    assert len(tags.check(root, cfg, files=[str(root / "src" / "a.py")])) == 1
    assert tags.check(root, cfg, files=["/elsewhere/x.py"]) == []
    results = tags.run(root, cfg, files=["src/b.py"])
    assert [r["status"] for r in results] == ["PASS"]
    results = tags.run(root, _cfg(NOLOG=_tag(scope={"include": ["lib/**"]})), files=["src/a.py"])
    assert [r["status"] for r in results] == ["SKIP"]


def test_a_present_rule_with_no_in_scope_file_skips(root):
    """#994: IDMPT/ZVAL could not be switched on before the first handler or route existed."""
    cfg = _cfg(IDMPT=_tag(scope={"include": ["app/**/*.ts"]},
                          enforce=[{"grep": "idempotencyKey", "must": "present"}]))
    assert [r["status"] for r in tags.run(root, cfg)] == ["SKIP"]
    (root / "app").mkdir()
    (root / "app" / "h.ts").write_text("handler()\n")
    assert [r["status"] for r in tags.run(root, cfg)] == ["FAIL"]  # the first real file makes the rule real


def test_a_failing_command_keeps_its_output_when_a_message_is_set(root):
    """#985: RAWKEY's receipt could not name the child failure because the configured message replaced it."""
    cfg = _cfg(RAWKEY=_tag(enforce=[{"command": "echo 'docker: no daemon' >&2; exit 1",
                                     "message": "the docker control check failed"}]))
    [violation] = tags.check(root, cfg)
    assert violation["message"].startswith("the docker control check failed")
    assert "docker: no daemon" in violation["message"]


def test_severity_filter(root):
    cfg = _cfg(NOLOG=_tag(severity="warn"))
    assert tags.check(root, cfg, severity="error") == []
    assert len(tags.check(root, cfg, severity="warn")) == 1
    assert len(tags.check(root, cfg, severity=None)) == 1


def test_command_and_file_exists(root):
    cfg = _cfg(CMD=_tag(enforce=[{"command": "exit 3", "must_exit": 3}, {"command": "exit 1"},
                                 {"file_exists": "src/a.py", "must": True},
                                 {"file_exists": "nope.md", "must": True}]))
    statuses = [r["status"] for r in tags.run(root, cfg)]
    assert statuses == ["PASS", "FAIL", "PASS", "FAIL"]


def test_command_timeout(root):
    cfg = _cfg(SLOW=_tag(enforce=[{"command": "sleep 5", "timeout_s": 1}]))
    [result] = tags.run(root, cfg)
    assert result["status"] == "FAIL" and "timed out" in result["detail"]


def test_command_runs_at_root(root):
    cfg = _cfg(CWD=_tag(enforce=[{"command": "test -f src/a.py"}]))
    assert [r["status"] for r in tags.run(root, cfg)] == ["PASS"]


def test_github_format():
    lines = tags.github_lines([{"tag": "NOLOG", "path": "src/a.py", "line": 2, "message": "bad",
                                "severity": "error", "fix": "redact"},
                               {"tag": "DOC", "path": "", "line": None, "message": "m", "severity": "warn"}])
    assert lines[0] == "::error file=src/a.py,line=2,title=[NOLOG]::bad — fix: redact"
    assert lines[1].startswith("::warning title=[DOC]::m — fix: ")


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"})


def test_changed_files_vs_merge_base_and_worktree(root):
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    _git(root, "switch", "-qc", "feature")
    (root / "src" / "c.py").write_text("committed on branch\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "branch work")
    (root / "src" / "b.py").write_text("edited\n")
    (root / "new.py").write_text("untracked\n")
    assert tags.changed_files(root) == ["new.py", "src/b.py", "src/c.py"]


def test_per_edit_skips_repo_wide_commands_but_check_still_runs_them(root: Path) -> None:
    """dk-harnesses: 15 unscoped command rules ran on every edit (4 s, budget 80 ms)."""
    marker = root / "ran.txt"
    cfg = _cfg(WIDE=_tag(enforce=[{"command": f"echo x >> {marker}; exit 1"}]),
               NARROW=_tag(scope={"include": ["src/**/*.py"]}, enforce=[{"command": f"echo y >> {marker}"}]))
    (root / "src").mkdir(exist_ok=True)
    (root / "src" / "a.py").write_text("x = 1\n")
    edited = [str(root / "src" / "a.py")]
    assert tags.check(root, cfg, files=edited, per_edit=True) == []  # WIDE skipped, NARROW passed
    assert marker.read_text() == "y\n"
    marker.unlink()
    assert [v["tag"] for v in tags.check(root, cfg)] == ["WIDE"]  # whole tree: every command still runs
    assert marker.read_text().count("x") == 1


SHARE = Path(tags.__file__).parent / "share"


def test_the_constitution_example_tag_validates():
    """/dk-constitution showed 3.x's `{ kind = "grep", pattern = … }`, which validate refuses."""
    import tomllib

    body = (SHARE / "commands" / "dk-constitution.md").read_text()
    blocks = re.findall(r"```toml\n(.*?)```", body, re.S)
    assert blocks
    for block in blocks:
        doc = tomllib.loads("\n".join(line.removeprefix("   ") for line in block.splitlines()))
        for tag_id, raw in doc["tags"].items():
            assert tags.validate(tag_id, raw)[1] == []


def test_no_shipped_text_shows_the_3x_rule_shape():
    from dkify import config

    shipped = [p for p in SHARE.rglob("*") if p.is_file() and p.suffix in (".md", ".toml", ".j2", ".yml", ".txt")]
    root = SHARE.parents[2]
    shipped += [p for p in (root / "README.md", root / "UPGRADING.md") if p.is_file()]
    assert [str(p) for p in shipped if re.search(r"\{\s*kind\s*=", p.read_text())] == []
    doc = config.explanations()["tags"]
    assert all(f"{k} =" in doc for k in ("grep", "command", "file_exists", "manual")) and "kind" not in doc


@pytest.mark.parametrize("command, hinted", [
    ("pnpm -s eslint .", "eslint"), ("pnpm --silent tsc --noEmit", "tsc"), ("cd web && pnpm -s vitest run", "vitest"),
    ("pnpm -s exec eslint .", None), ("pnpm -s run lint", None), ("pnpm -s test", None), ("pnpm -s -r lint", None),
    ("pnpm exec eslint -s", None), ("npm -s eslint", None), ("pnpm -s r lint", None), ("pnpm -s x cowsay", None),
    ("pnpm -s ln ../lib", None), ("pnpm -s rb", None), ("pnpm -s dedupe --check", None), ("pnpm -s licenses ls", None),
    ("pnpm -s self-update", None), ("pnpm -s upgrade", None), ("pnpm -s doctor", None), ("pnpm -s cache list", None),
])
def test_pnpm_silent_before_a_binary_gets_a_hint(command, hinted):
    """#386: pnpm 12 forwards `-s` to the binary in `pnpm -s <bin>`; a pnpm command or alias is no binary."""
    hint = tags.pnpm_hint(command)
    assert (hint is None) if hinted is None else (f"`pnpm -s exec {hinted}` or `pnpm -s run {hinted}`" in hint)
    tag, problems = tags.validate("LINT", _tag(enforce=[{"grep": "x"}, {"command": command}]))
    assert problems == [] and tag["hints"] == ([] if hinted is None else [f"[LINT] enforce[1] {hint}"])


def test_a_package_json_script_after_pnpm_silent_is_told_to_use_run(tmp_path):
    assert tags.package_scripts(tmp_path) is None
    (tmp_path / "package.json").write_text('{"scripts": {"lint": "eslint ."}}')
    scripts = tags.package_scripts(tmp_path)
    assert scripts == {"lint"}
    assert tags.pnpm_hint("pnpm -s lint", scripts).endswith("lint is a package.json script: use `pnpm -s run lint`")
    assert "`pnpm -s exec eslint` or `pnpm -s run eslint`" in tags.pnpm_hint("pnpm -s eslint .", scripts)
    (tmp_path / "package.json").write_text("not json")
    assert tags.package_scripts(tmp_path) is None


# ----------------------------------------------------------------------------- line kinds (674-memory-hygiene)

def _run(root: Path, *rules: dict, scope: dict | None = None, files: list[str] | None = None) -> list[dict]:
    tag = {"title": "t", "severity": "error", "enforce": list(rules)}
    if scope:
        tag["scope"] = scope
    return tags.run(root, _cfg(MEM=tag), files=files)


def _tree(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    return root


@pytest.mark.parametrize("lines, status", [(149, "PASS"), (150, "PASS"), (151, "FAIL")])
def test_max_lines_boundary_counts_blank_lines(tmp_path, lines, status):  # 005 FR-021: the 674 check kinds
    _tree(tmp_path, {"a.md": "\n" * lines})
    [r] = _run(tmp_path, {"max_lines": 150, "message": "too long"})
    assert r["status"] == status
    if status == "FAIL":
        [v] = r["violations"]
        assert (v["path"], v["line"]) == ("a.md", None)
        assert v["message"] == "151 lines, over max_lines = 150: too long"


def test_unique_names_the_repeat_and_the_first_line(tmp_path):
    _tree(tmp_path, {"a.md": "# A\n## Notes\ntext\n## Notes\n", "b.md": "## Notes\n"})
    [r] = _run(tmp_path, {"unique": r"^(#{1,2}\s+.+?)\s*$"})
    assert [(v["path"], v["line"], v["message"]) for v in r["violations"]] == [("a.md", 4, "`## Notes` repeats line 2")]


def test_unique_distinguishes_heading_levels_and_uses_whole_match_without_a_group(tmp_path):
    _tree(tmp_path, {"a.md": "# Notes\n## Notes\n", "b.md": "id-1\nid-1\n"})
    [r] = _run(tmp_path, {"unique": r"^(#{1,2}\s+.+?)\s*$"}, {"unique": r"^id-\d"}, scope={"include": ["*.md"]})[:1]
    assert r["status"] == "PASS"
    second = _run(tmp_path, {"unique": r"^id-\d"})[0]
    assert [(v["path"], v["line"]) for v in second["violations"]] == [("b.md", 2)]


def test_paths_exist_reports_only_missing_paths(tmp_path):
    _tree(tmp_path, {"docs/real.md": "x\n", "a.md": "`docs/real.md` and `docs/gone.md:12` and `docs/real.md#top`\n"})
    [r] = _run(tmp_path, {"paths_exist": r"`([^`\s]+)`"}, scope={"include": ["a.md"]})
    assert [(v["path"], v["line"], v["message"]) for v in r["violations"]] == [("a.md", 1, "`docs/gone.md` does not exist")]


@pytest.mark.parametrize("token", [
    "src", "<dir>/x.md", "docs/*.md", "docs/{a,b}.md", "docs/NNN-x.md", "https://example.com/a", "~/notes/x.md",
    "/etc/hosts", "../other/x.md", "repo:docs/x.md", "docs/", "origin/main", "docs/$HOME/x", "a|b/c", "docs/…",
])
def test_paths_exist_does_not_treat_these_as_paths(tmp_path, token):
    _tree(tmp_path, {"docs/real.md": "x\n", "a.md": f"`{token}`\n"})
    [r] = _run(tmp_path, {"paths_exist": r"`([^`\s]+)`"}, scope={"include": ["a.md"]})
    assert r["status"] == "PASS", r


def test_paths_exist_drops_pytest_node_and_trailing_punctuation(tmp_path):
    _tree(tmp_path, {"tests/t.py": "", "a.md": "`tests/t.py::test_x`, `tests/t.py:3-9`.\n`tests/t.py`.\n"})
    assert _run(tmp_path, {"paths_exist": r"`([^`\s]+)`"}, scope={"include": ["a.md"]})[0]["status"] == "PASS"


def test_paths_exist_exempts_git_ignored_paths(tmp_path):
    _tree(tmp_path, {".gitignore": "docs/generated/\n", "docs/real.md": "", "a.md": "`docs/generated/x.md` `docs/gone.md`\n"})
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    [r] = _run(tmp_path, {"paths_exist": r"`([^`\s]+)`"}, scope={"include": ["a.md"]})
    assert [v["message"] for v in r["violations"]] == ["`docs/gone.md` does not exist"]


def test_paths_exist_without_git_reports_the_path(tmp_path, monkeypatch):
    _tree(tmp_path, {"docs/real.md": "", "a.md": "`docs/generated/x.md`\n"})
    monkeypatch.setattr(tags.paths, "git", lambda *a, **k: None)
    [r] = _run(tmp_path, {"paths_exist": r"`([^`\s]+)`"}, scope={"include": ["a.md"]})
    assert r["status"] == "FAIL"


@pytest.mark.parametrize("kind, text, pattern", [
    ("unique", "```\n## Notes\n## Notes\n```\n", r"^(#{1,2}\s+.+?)\s*$"),
    ("unique", "~~~\n## Notes\n## Notes\n~~~\n", r"^(#{1,2}\s+.+?)\s*$"),
    ("unique", "## Notes\n## Notes  dk:allow MEM a reason\n", r"^(#{1,2}\s+.+?)\s*(?:dk:allow.*)?$"),
    ("paths_exist", "```\n`docs/gone.md`\n```\n", r"`([^`\s]+)`"),
    ("paths_exist", "`docs/gone.md` dk:allow MEM history\n", r"`([^`\s]+)`"),
])
def test_fenced_code_and_dk_allow_are_not_read(tmp_path, kind, text, pattern):
    _tree(tmp_path, {"docs/real.md": "", "a.md": text})
    [r] = _run(tmp_path, {kind: pattern}, scope={"include": ["a.md"]})
    assert r["status"] == "PASS", r


def test_dk_allow_needs_a_reason_and_this_tags_id(tmp_path):
    _tree(tmp_path, {"docs/real.md": "", "a.md": "`docs/gone.md` dk:allow MEM\n`docs/also.md` dk:allow OTHER why\n"})
    [r] = _run(tmp_path, {"paths_exist": r"`([^`\s]+)`"}, scope={"include": ["a.md"]})
    assert len(r["violations"]) == 2


@pytest.mark.parametrize("narrowed", [False, True])
@pytest.mark.parametrize("rule", [{"max_lines": 5}, {"unique": "x"}, {"paths_exist": "x"}])
def test_new_kinds_skip_when_no_file_is_in_scope(tmp_path, rule, narrowed):
    _tree(tmp_path, {"a.py": "x\n"})
    results = _run(tmp_path, rule, scope={"include": ["*.md"]}, files=["a.py"] if narrowed else None)
    assert [(r["status"], r["detail"]) for r in results] == [("SKIP", "no in-scope files")]
    assert tags.exit_code(results) == 3


def test_grep_keeps_its_vacuous_pass(tmp_path):
    _tree(tmp_path, {"a.py": "x\n"})
    assert _run(tmp_path, {"grep": "SECRET"}, scope={"include": ["*.md"]})[0]["status"] == "PASS"


def test_rule_scope_narrows_the_tag_scope_for_every_kind(tmp_path):
    _tree(tmp_path, {"a.md": "SECRET\n" * 3, "b.md": "SECRET\n" * 3})
    results = _run(tmp_path, {"max_lines": 1, "scope": {"include": ["a.md"]}},
                   {"grep": "SECRET", "scope": {"exclude": ["a.md"]}}, scope={"include": ["*.md"]})
    assert [{v["path"] for v in r["violations"]} for r in results] == [{"a.md"}, {"b.md"}]


@pytest.mark.parametrize("bad, text", [
    ({"max_lines": "150"}, "max_lines must be a positive integer"),
    ({"max_lines": 0}, "max_lines must be a positive integer"),
    ({"max_lines": -1}, "max_lines must be a positive integer"),
    ({"max_lines": True}, "max_lines must be a positive integer"),
    ({"unique": "("}, "bad pattern:"),
    ({"paths_exist": "("}, "bad pattern:"),
    ({"max_lines": 5, "unique": "x"}, "needs exactly one of grep, command, file_exists, manual, max_lines, unique, paths_exist"),
    ({"max_lines": 5, "scope": "x"}, "scope is { include = [globs], exclude = [globs] }"),
    ({"max_lines": 5, "scope": {"include": "x"}}, "scope is { include = [globs], exclude = [globs] }"),
    ({"nothing": 1}, "needs exactly one of grep, command, file_exists, manual, max_lines, unique, paths_exist"),
])
def test_line_kind_refusals_use_the_contract_texts(bad, text):
    with pytest.raises(tags.TagError) as exc:
        tags.load(_cfg(MEM={"title": "t", "enforce": [bad]}))
    assert text in str(exc.value) and "[MEM] enforce[0]" in str(exc.value)


def test_files_over_the_size_cap_and_binary_files_are_skipped(tmp_path):
    _tree(tmp_path, {"big.md": "x\n" * 10, "bin.md": "\0" + "x\n" * 10})
    tags.MAX_FILE_BYTES, saved = 5, tags.MAX_FILE_BYTES
    try:
        assert _run(tmp_path, {"max_lines": 1}, scope={"include": ["big.md"]})[0]["status"] == "PASS"
    finally:
        tags.MAX_FILE_BYTES = saved
    assert _run(tmp_path, {"max_lines": 1}, scope={"include": ["bin.md"]})[0]["status"] == "PASS"


def test_every_shipped_tag_validates():  # 005 FR-021: the packaged catalog, MEMHY included
    shipped = tags.catalog()
    assert "MEMHY" in shipped
    for tag_id, body in shipped.items():
        tag, problems = tags.validate(tag_id, body)
        assert problems == [] and tag["enforce"], tag_id
    assert [tags._kind(r) for r in shipped["MEMHY"]["enforce"]] == ["max_lines", "max_lines", "grep", "unique", "paths_exist"]


def test_config_explain_tags_names_every_check_and_the_rule_scope():
    from dkify import config

    doc = config.explanations()["tags"]
    assert all(f"{k} =" in doc for k in ("grep", "command", "file_exists", "manual", "max_lines", "unique", "paths_exist"))
    assert "scope = { include, exclude }" in doc and "dkify tag add MEMHY" in doc and "tag check --root" in doc
