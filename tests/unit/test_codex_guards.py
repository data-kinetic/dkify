"""dkify#548: shell writes are gated like edits, Codex's trust and hook approval show up in
doctor, a hooks.json change tells the user to re-approve, and Codex may run dkify's read-only
reports without a prompt."""

from __future__ import annotations

import os
import hashlib
import json
import time
from pathlib import Path

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import doctor, hooks, render, scaffold

# The same table as tests/fixtures/omp/shell_targets.test.ts: Python and the OMP extension agree.
# shell_targets.json (#673's adversarial review) holds what bash itself did with each command.
SHELL_JSON = json.loads((Path(__file__).parents[1] / "fixtures" / "omp" / "shell_targets.json").read_text())
SHELL_CASES = [
    ("echo hi > out.txt", ["out.txt"]), ("cat a >> b.log", ["b.log"]), ("make &> build.log", ["build.log"]),
    ("x >| f.txt", ["f.txt"]), ("cmd 2> err.txt", ["err.txt"]), ("cmd 2>&1 | tee -a run.log", ["run.log"]),
    ("sed -i '' 's/a/b/' src/app.py", ["src/app.py"]), ("perl -pi -e 's/x/y/' lib.pl", ["lib.pl"]),
    ("cp template.py src/new.py && git add .", ["src/new.py"]), ("mv -f old.py new.py", ["new.py"]),
    ("dd if=/dev/zero of=disk.img bs=1", ["disk.img"]), ("ls -la; echo > /dev/null", []), ("grep foo src", []),
    ("cd .dk/specs/003-x && cat > memory/context.md", [".dk/specs/003-x/memory/context.md"]),
    ("(cd sub; cd deeper && echo x > out.txt)", ["sub/deeper/out.txt"]), ("cd /abs && echo > f.txt", ["/abs/f.txt"]),
    ('cd "$DIR" && echo x > rel.txt; echo y > /tmp/abs.txt', ["/tmp/abs.txt"]), ("cd ~ && touch a > b", []),
    # #673: text inside a quote, a heredoc body or a test is not a target; the heredoc command's is
    ("python3 - <<'EOF'\nPython >=3.11\nEOF", []),
    ("cat > src/x.py <<'EOF'\nPython >=3.11\nEOF", ["src/x.py"]),
    ('cat <<EOF > src/y.py\na > b\nEOF\necho hi > after.txt', ["src/y.py", "after.txt", "b"]),  # unquoted: not inert
    ('cat > a.md <<A; cat > b.md <<-"B"\nx > no1\nA\n\tx > no2\n\tB\necho > c.txt', ["a.md", "b.md", "c.txt", "no1"]),
    ('echo "Python >=3.11"', []),
    ("echo 'a > b | tee no' > real.txt", ["real.txt"]),
    ('echo "x" > "src/q.py"', ["src/q.py"]),
    ('cd "sub" && echo > f.txt', ["sub/f.txt"]),
    ('[[ a > b ]] && echo x > w.txt', ["w.txt", "b"]),
    ('(( a > 3 )) && echo > v.txt', ["v.txt", "3"]),
    ('x=$((1<<2)); echo > u.txt', ["u.txt"]),
    ("cat <<< 'x > y' > h.txt", ["h.txt"]),
    ('cat <<EOF\n$(echo x > src/sub.py)\nEOF', ["src/sub.py"]),
    ("cat <<'EOF'\n$(echo x > no.py)\nEOF", []),
    ('echo "$(date > d.txt)"', ["d.txt"]),
    ('cat <<EOF\nnever ends > x\n', ["x"]),
    ("echo 'unterminated > z", ["z"]),
    ('echo \\" > esc.txt', ["esc.txt"]),
    ("git commit -m \"$(cat <<'EOF'\nfix: a > b, it's done\nEOF\n)\"", []),
    ("bash -c 'cd sub && echo > f.txt'; echo > g.txt", ["sub/f.txt", "g.txt"]),
    ('echo "$(cd /tmp)" > f.txt', ["f.txt"]),
    # 027: a gh jq filter or Go template is data for gh, like --body; a redirect after it still writes
    ("gh issue view 1 --jq '.body | capture(\"> (?<q>x)\")'", []), ("gh api x -q '.a > 1 | .b'", []),
    ("gh pr list --template '{{.n}} > y {{.m}}'", []), ("gh api x --jq '.a' > out.json", ["out.json"]),
    ("git log -q 'a > b c'", ["b"]),
    # #919: a `;` inside a quote is not a statement boundary; the sed it belongs to still writes its file
    ("sed -i '' 's/a (x; y)/z/; s/b/c/' notes.txt", ["notes.txt"]),
    ("sed -i '' 's/… (granted: comment and label, no push)/…/; s/…/…/' $M", []),
] + [(row["command"], row["targets"]) for row in SHELL_JSON]


@pytest.mark.parametrize("command, targets", SHELL_CASES)
def test_shell_targets_match_the_omp_extension(command, targets):
    assert hooks.shell_targets(command) == targets


@pytest.mark.parametrize("row", SHELL_JSON, ids=lambda row: row["command"][:40])
def test_every_write_bash_made_is_a_target(row):
    """#673: every file `bash -c` (3.2) or `zsh -c` wrote is a target, but for the documented gaps (CI is their backstop)."""
    targets = hooks.shell_targets(row["command"])
    wrote = row["bash_wrote"] + row.get("zsh_wrote", [])  # zsh_wrote: only where zsh differs (`case` inside `$(…)`)
    missed = [f for f in wrote if not any(t == f or t.endswith("/" + f) for t in targets)]
    assert not missed or row.get("gap"), missed


ADVERSARIAL = {"digits": "echo " + "1" * 240_000, "cd chain": "cd a && " * 30_000, "[[ $(( \"$(<<E '": "[[ $(( \"$(<<E '" * 16_000,
               "`\"$(": "`\"$(" * 60_000, "[[ ": "[[ " * 80_000, "$((": "$((" * 80_000, "[[ a;": "[[ a;" * 48_000,
               "unterminated": "cat <<A\n" * 30_000, "docs": "".join(f"cat <<D{k}\nx\nD{k}\n" for k in range(20_000)),
               "plain": "echo hello && ls; " * 13_000, "find": "find . -exec " * 18_000, "| sh": "echo 'x' | sh;" * 17_000,
               "quoted": "\"${" * 80_000, "-c pieces": "bash -c " + "'a'\\''" * 34_000, "body": "cat <<'EOF' > f\n" + "l > x\n" * 40_000 + "EOF\n",
               "nested -c": "".join(f"echo \"$(bash -c 'x{k} > \"$(cat <<E\n)\"')\" | sh; " for k in range(6000)),
               "nested `": "".join(f"echo \"`bash -c 'x{k} > \"`cat <<E\n`\"'`\" | sh; " for k in range(6000)),
               "pipe on": "cat <<E |\nx\nE\nsh\n" * 20_000, "sudo": "sudo -u x bash -c 'a > b'; " * 10_000, "functions": "f() { cp a b; }; " * 16_000,
               "doc in $(": "echo \"$(cat <<'E'\nit's (x\nE\n)\"; " * 8_000, "nested doc": "echo \"$(" * 30_000 + "cat <<'E'\n(\nE\n",
               "\"$((": "\"$((" * 80_000, "case in $(": "x=$(case a in a) :;; esac); " * 9_000, "<<- docs": "cat <<-'E'\n\tE \n" * 20_000}


@pytest.mark.timing
@pytest.mark.parametrize("name", ADVERSARIAL)
def test_shell_targets_stay_linear(name):
    """#673: one pass, whatever the input: no rescan per `[[`, newline, nested `$((` or digit, at up to 240 KB."""
    slack = float(os.environ.get("DKIFY_BUDGET_SLACK") or 1.0)  # CI's shared runners: 2.0
    took = []
    for size in (30_000, 60_000, 120_000, 240_000):
        runs = []
        for _ in range(3):  # best of 3: one GC pause or a busy neighbour is no regression
            started = time.perf_counter()
            hooks.shell_targets(ADVERSARIAL[name][:size])
            runs.append((time.perf_counter() - started) * 1000)
        took.append(min(runs))
        assert took[-1] < 1000 * slack, (name, size, round(took[-1]))  # a 240 KB pathological command, far under the 30 s hook timeout
    assert took[-1] <= 16 * max(took[0], 5), (name, [round(t) for t in took])  # 8x the input, at most 16x the time


def bash(cwd: Path, command: str) -> dict:
    return {"cwd": str(cwd), "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}


def test_a_shell_write_to_code_is_gated_like_an_edit(project, capsys):
    git(project, "add", "-A")
    git(project, "commit", "-qm", "init")  # a default branch to judge fix/foo against
    git(project, "switch", "-qc", "fix/foo")
    assert hooks.plan_gate(project, bash(project, "echo 'x = 1' > src/x.py")) == hooks.BLOCK
    assert "no plan for this branch" in capsys.readouterr().err
    assert hooks.plan_gate(project, bash(project, "echo note > .dk/plans/2026-10-06-foo.md")) == 0  # planning is exempt


def test_a_shell_write_after_cd_is_judged_where_it_lands(project):
    """dk-harnesses 003: /dk-specify writes feature memory from inside the feature dir, before any plan."""
    git(project, "add", "-A")
    git(project, "commit", "-qm", "init")
    git(project, "switch", "-qc", "003-x")
    (project / ".dk" / "specs" / "003-x").mkdir(parents=True)
    assert hooks.plan_gate(project, bash(project, "cd .dk/specs/003-x && cat > memory/context.md <<'E'\nx\nE")) == 0
    assert hooks.plan_gate(project, bash(project, "cd .dk/specs/003-x && echo x > ../../../src/x.py")) == hooks.BLOCK


def test_a_shell_call_that_writes_nothing_costs_nothing(project, monkeypatch):
    from dkify import config, tags

    monkeypatch.setattr(config, "load", lambda *a, **k: pytest.fail("plan-gate read config for a read-only command"))
    assert hooks.plan_gate(project, bash(project, "git status && ls -la")) == 0
    monkeypatch.undo()
    monkeypatch.setattr(tags, "check", lambda *a, **k: pytest.fail("tag-gate checked the whole tree for `ls`"))
    assert hooks.tag_gate(project, bash(project, "ls -la")) == 0


def test_edits_and_patches_still_read_as_before(project):
    patch = "*** Begin Patch\n*** Update File: src/a.py\n@@\n-x\n+y\n*** End Patch\n"
    assert hooks.edited_paths({"tool_name": "apply_patch", "tool_input": {"command": patch}}) == ["src/a.py"]
    assert hooks.edited_paths({"tool_name": "Edit", "tool_input": {"file_path": "src/b.py"}}) == ["src/b.py"]


def test_rendered_matchers_include_bash(project):
    for rel in (".claude/settings.local.json", ".codex/hooks.json"):
        pre = json.loads((project / rel).read_text())["hooks"]["PreToolUse"][0]["matcher"]
        assert "Bash" in pre.split("|"), (rel, pre)


def test_codex_gets_the_read_only_allow_rules(project):
    rules = (project / ".codex" / "rules" / "dkify.rules").read_text()
    assert 'pattern = ["dkify", "tasks"]' in rules and 'decision = "allow"' in rules
    for reads in ('"--json", "tasks"', '"task", "wait"', '"--json", "gates", "list"', '"config", "get"', '"graph", "check"'):
        assert f'["dkify", {reads}]' in rules, reads  # #765: --json is global, before the command
    for writes in ('"task", "verify"', '"task", "begin"', '"plugin"', '"sync"', '"stage", "close"', '"swarm", "merge"',
                   '"swarm", "prepare"', '"config", "set"', '"config"]'):
        assert writes not in rules, writes
    assert ".codex/rules/dkify.rules" in render.owned_globs({"agents": ["codex"]})
    assert ".codex/rules/dkify.rules" not in render.owned_globs({"agents": ["claude"]})


def test_codex_allows_ground_status(project):
    rules = (project / ".codex" / "rules" / "dkify.rules").read_text()
    assert '["dkify", "ground", "status"]' in rules and '["dkify", "--json", "ground", "status"]' in rules
    assert '"model", "init"' not in rules and '"model", "render"' not in rules

def test_codex_allows_model_show_but_not_render(project):
    """FR-013: `model show` only reads, so Codex may run it unprompted; `init` and `render` write and keep the prompt."""
    rules = (project / ".codex" / "rules" / "dkify.rules").read_text()
    assert '["dkify", "model", "show"]' in rules and '["dkify", "--json", "model", "show"]' in rules
    assert '"model", "render"' not in rules and '"model", "init"' not in rules


def test_sync_says_to_reapprove_when_codex_hooks_change(project, capsys):
    hooks_json = project / ".codex" / "hooks.json"
    hooks_json.write_text(hooks_json.read_text().replace("--agent codex", ""))  # what pre-#571 dkify wrote
    capsys.readouterr()
    assert scaffold.sync(project) == 0
    out = capsys.readouterr()
    assert "approve them again" in out.out + out.err and "/hooks" in out.out + out.err
    assert "--agent codex" in hooks_json.read_text()
    assert scaffold.sync(project) == 0  # nothing changed this time: no warning
    out = capsys.readouterr()
    assert "approve them again" not in out.out + out.err


@pytest.fixture
def codex_home(tmp_path, monkeypatch):
    home = tmp_path / "codex-home"
    home.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(home))
    return home


def write_codex_config(home: Path, project: Path, *, trusted=True, events=doctor.CODEX_EVENTS) -> None:
    lines = [f'[projects."{project}"]', f'trust_level = "{"trusted" if trusted else "untrusted"}"', "", "[hooks.state]"]
    for event in events:
        lines += [f'[hooks.state."{project}/.codex/hooks.json:{event}:0:0"]', 'trusted_hash = "sha256:00"', ""]
    (home / "config.toml").write_text("\n".join(lines) + "\n")


def test_doctor_reports_an_untrusted_project(project, codex_home):
    write_codex_config(codex_home, project, trusted=False)
    [(level, what, fix)] = doctor.codex_findings(project)
    assert "does not trust this project" in what and "trust it" in fix


def test_doctor_reports_hooks_never_approved(project, codex_home):
    write_codex_config(codex_home, project, events=("pre_tool_use", "post_tool_use"))
    [(_, what, fix)] = doctor.codex_findings(project)
    assert "session_start, stop" in what and "/hooks" in fix


def test_doctor_tells_running_from_changed(project, codex_home, monkeypatch):
    write_codex_config(codex_home, project)
    assert "unconfirmed" in doctor.codex_findings(project)[0][1]  # approved, but never seen running
    monkeypatch.setattr(hooks, "AGENT", "codex")
    hooks.brief(project, {"cwd": str(project)})  # a Codex session starts: the marker records hooks.json
    assert doctor.codex_findings(project) == []
    hooks_json = project / ".codex" / "hooks.json"
    hooks_json.write_text(hooks_json.read_text() + " ")  # dkify sync changed it since
    [(_, what, _fix)] = doctor.codex_findings(project)
    assert "changed since a Codex session last ran them" in what
    seen = json.loads((project / hooks.CODEX_SEEN).read_text())["hooks_sha256"]
    assert seen != hashlib.sha256(hooks_json.read_bytes()).hexdigest()


def test_no_codex_config_means_untrusted_not_a_crash(project, codex_home):
    assert "does not trust" in doctor.codex_findings(project)[0][1]


def test_doctor_names_each_unpinned_lane_including_docs_and_judge(project, capsys):
    """#550: a lane pinned for codex on fast/mid/premium only still leaves docs and judge on the session model."""
    from dkify import config

    cfg = project / ".dk" / "config.toml"
    for lane in ("fast", "mid", "premium"):
        config.set_value(cfg, f"lanes.{lane}.codex", "gpt-6.1-sol")
    for lane in ("docs", "judge"):  # codex ships a pin on every lane now: blank is unpinned
        config.set_value(cfg, f"lanes.{lane}.codex", "")
    capsys.readouterr()
    doctor.run(project)
    out = capsys.readouterr().out
    assert "no model pinned for codex on lane(s) docs, judge" in out and "escalation changes nothing" not in out


def test_doctor_says_when_every_codex_lane_runs_one_model(project, capsys):
    """#763: every codex lane pinned to gpt-6.1-sol (a machine config did) and doctor was silent."""
    from dkify import config

    cfg = project / ".dk" / "config.toml"
    capsys.readouterr()
    doctor.run(project)
    assert "escalation changes nothing (#763)" not in capsys.readouterr().out  # the shipped lanes differ
    for lane in ("fast", "docs", "mid", "premium", "judge"):
        config.set_value(cfg, f"lanes.{lane}.codex", "gpt-6.1-sol")
        config.set_value(cfg, f"lanes.{lane}.codex_effort", "high")
    doctor.run(project)
    assert "every codex lane (fast, mid, premium) runs gpt-6.1-sol high: escalation changes nothing (#763; set in project)" in capsys.readouterr().out
    config.set_value(cfg, "lanes.premium.codex_effort", "xhigh")  # the same model thinking harder is a rung
    doctor.run(project)
    assert "#763" not in capsys.readouterr().out


def test_doctor_budgets_the_whole_agents_md_for_codex_and_names_other_blocks(project, capsys):
    """#761: only the dkify block was budgeted, yet Codex reads AGENTS.md whole, up to project_doc_max_bytes (32 KiB),
    and turbo appends its own block whenever it runs under an agent."""
    agents_md = project / "AGENTS.md"
    capsys.readouterr()
    doctor.run(project)
    assert "project_doc_max_bytes" not in capsys.readouterr().out
    agents_md.write_text(agents_md.read_text() + "<!-- BEGIN:turborepo-agent-rules -->\n" + "x" * 33000
                         + "\n<!-- END:turborepo-agent-rules -->\n<!-- agent-terminal -->\ny\n<!-- /agent-terminal -->\n")
    doctor.run(project)
    out = capsys.readouterr().out
    assert "past Codex's project_doc_max_bytes (32768); other tools' blocks in it: agent-terminal, turborepo-agent-rules" in out


def test_doctor_takes_any_workflow_running_dkify_check_and_compares_its_pin(project, capsys, monkeypatch):
    """#764: dk-os's ci.yml runs `dkify check` from .github/dkify-tools.json's pin, and doctor still said there was no
    dk.yml; it never compared the CI's dkify with the installed one either."""
    capsys.readouterr()
    doctor.run(project)
    assert "no workflow runs `dkify check`" in capsys.readouterr().out
    (project / ".github" / "workflows").mkdir(parents=True)
    (project / ".github" / "workflows" / "ci.yml").write_text("jobs:\n  t:\n    steps:\n      - run: dkify check --format github\n")
    (project / ".github" / "dkify-tools.json").write_text(json.dumps({"dkify": {"repo": "data-kinetic/dkify", "sha": "a" * 40}}))
    monkeypatch.setattr(doctor, "build_sha", lambda: "b" * 40)
    doctor.run(project)
    out = capsys.readouterr().out
    assert "no workflow runs" not in out and f"CI pins dkify {'a' * 12}, this machine runs {'b' * 12}" in out
    monkeypatch.setattr(doctor, "build_sha", lambda: "a" * 12)  # an install stamps a short sha
    doctor.run(project)
    assert "CI pins dkify" not in capsys.readouterr().out


def test_an_action_pinned_by_sha_is_no_dkify_pin(project, capsys, monkeypatch):
    """dk-os pins its actions by sha (`uses: actions/checkout@<sha>`): doctor listed six "dkify pins" where only
    dkify-tools.json's is one (2026-10-20)."""
    wf = project / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text(f"jobs:\n  t:\n    steps:\n      - uses: actions/checkout@{'c' * 40}\n"
                               f"      - run: dkify check  # data-kinetic/dkify\n      - uses: astral-sh/setup-uv@{'d' * 40}\n")
    (project / ".github" / "dkify-tools.json").write_text(json.dumps(
        {"dkify": {"repo": "data-kinetic/dkify", "sha": "a" * 40}, "other": {"repo": "x/y", "sha": "e" * 40}}))
    monkeypatch.setattr(doctor, "build_sha", lambda: "a" * 40)
    capsys.readouterr()
    doctor.run(project)
    assert "CI pins dkify" not in capsys.readouterr().out
    monkeypatch.setattr(doctor, "build_sha", lambda: "b" * 40)
    doctor.run(project)
    assert f"CI pins dkify {'a' * 12}, this machine runs" in capsys.readouterr().out


def test_the_block_budget_leaves_out_the_principle_tag_table(project, capsys):
    """dk-os's 30 active tags made the block 9267 B: the table grows with the project, the budget is dkify's prose."""
    agents_md = project / "AGENTS.md"
    text = agents_md.read_text()
    table = "".join(f"| T{i:02d} | a tag rule that is reasonably long to read |\n" for i in range(300))
    agents_md.write_text(text.replace("### Principle tags\n", "### Principle tags\n\n" + table, 1))
    capsys.readouterr()
    doctor.run(project)
    assert "AGENTS.md dkify block" not in capsys.readouterr().out
    agents_md.write_text(text.replace("<!-- dk:generated:end -->", "x" * 9000 + "\n<!-- dk:generated:end -->", 1))
    doctor.run(project)
    assert "bytes without its principle-tag table (budget 8192)" in capsys.readouterr().out


def test_doctor_flags_a_hook_shim_running_another_build(project, capsys):
    """#550: hooks run ~/.dk/bin/dkify; doctor says when that is not this dkify."""
    import os

    from dkify import paths

    shim = paths.dk_home() / "bin" / "dkify"
    shim.parent.mkdir(parents=True, exist_ok=True)
    shim.write_text("#!/bin/sh\necho 'dkify 3.0.0rc3'\n")
    os.chmod(shim, 0o755)
    capsys.readouterr()
    doctor.run(project)
    assert "agent hooks run dkify 3.0.0rc3 (~/.dk/bin/dkify)" in capsys.readouterr().out
