"""The seeded .github/workflows/dk.yml never passes without having checked (dk-os 011, probe B3 `tags-ci`).

dkify is installed from the data-kinetic/dkify commit written into dk.yml (`DKIFY_COMMIT`, which `.github/dkify.pin`
must agree with), hash-checked, never from a branch, and the
"dkify check" step fails unless its tags leg is a PASS (or the project opted out with check.require_tags = false):
a pinned dkify older than this file reports zero active tags as SKIP and exits 0. Each step runs here under
GitHub's `bash -e`, with a PATH that holds no real dkify, as the probe runs it."""

from __future__ import annotations

import re
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

from conftest import REPO, dkify_argv

TEMPLATE = REPO / "src" / "dkify" / "share" / "templates" / "github-ci.yml"
SHA = "0123456789abcdef0123456789abcdef01234567"
TABLE_372_SKIP = "PASS  config   \nSKIP  tags     no active error-severity tags\ndkify check: pass"


def steps() -> list[dict]:
    return yaml.safe_load(TEMPLATE.read_text())["jobs"]["check"]["steps"]


def step(name: str) -> dict:
    return next(s for s in steps() if s.get("name") == name)


def named(name: str) -> dict:
    """A step the old template lacks is an assertion failure, never a StopIteration."""
    assert name in [s.get("name") for s in steps()], f"no step named {name!r}"
    return step(name)


def job_env(path: Path = TEMPLATE) -> dict:
    return yaml.safe_load(path.read_text())["jobs"]["check"].get("env") or {}


def template_commit() -> str:
    env = job_env()
    assert "DKIFY_COMMIT" in env, "the template has no DKIFY_COMMIT"
    return str(env["DKIFY_COMMIT"])


def checkout_ref(path: Path = TEMPLATE) -> str:
    s = next(s for s in yaml.safe_load(path.read_text())["jobs"]["check"]["steps"]
             if (s.get("with") or {}).get("repository") == "data-kinetic/dkify")
    return str(s["with"].get("ref"))


def pinned_commit_is_here(commit: str) -> bool:
    """Whether this checkout's history carries the dkify commit the template pins."""
    r = subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], cwd=REPO, capture_output=True)
    return r.returncode == 0


def require_the_pinned_commit(commit: str) -> None:
    """A test of the pinned commit's tree needs that commit, and this checkout does not always have it.

    data-kinetic/dkify's commits reach this repository only through the dkify subtree import, and a clone that is
    shallow carries this repository's tip alone: the pin resolves in a full clone and not in the clean-clone lane.
    data-kinetic/dkify's CI runs the same assertion against that commit with full history, so the pin's build inputs
    stay enforced; skipping here says which checkout could not see them, rather than passing on a tree no one read."""
    if not pinned_commit_is_here(commit):
        pytest.skip(
            f"this clone's history does not reach the pinned data-kinetic/dkify commit {commit}: the dkify subtree "
            "import is the only route those commits take into this repository, and a shallow clone carries the tip "
            "alone — the mirror's CI (data-kinetic/dkify) runs this test against that commit with full history"
        )


def run(script: str, cwd: Path, tmp: Path, bin_dir: Path | None = None, **env: str) -> subprocess.CompletedProcess:
    tmp.mkdir(parents=True, exist_ok=True)
    path = f"{bin_dir}:/usr/bin:/bin" if bin_dir else "/usr/bin:/bin"
    full = {"PATH": path, "HOME": str(tmp), "RUNNER_TEMP": str(tmp), "GITHUB_OUTPUT": str(tmp / "output"), **env}
    return subprocess.run(["bash", "-e", "-c", script], cwd=cwd, env=full, capture_output=True, text=True)


def stub(bin_dir: Path, body: str) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    (bin_dir / "dkify").write_text("#!/bin/sh\n" + body)
    (bin_dir / "dkify").chmod(0o755)
    return bin_dir



DKIFY_REF = re.compile(r"data-kinetic/dkify(?:\.git)?(?:([@:])(sha256:[0-9a-f]{64}|[A-Za-z0-9._/-]+))?(?![A-Za-z0-9_-])")
IMMUTABLE = re.compile(r"(?:[0-9a-f]{40}|sha256:[0-9a-f]{64})")
HEX40 = re.compile(r"[0-9a-f]{40}")


def uncommented(run_text: str) -> str:
    return "\n".join(l for l in run_text.splitlines() if not l.strip().startswith("#"))


def test_every_dkify_reference_before_the_check_is_immutable():
    """dk-os probe B3 `pinned-install`, read statically (research/repro_825.py), and stricter: no earlier run mentions dkify at all."""
    assert "DKIFY_COMMIT" in job_env()
    ss = steps()
    gate = next(i for i, s in enumerate(ss) if "dkify check" in (s.get("run") or ""))
    moving = []
    for s in ss[:gate]:
        w = s.get("with") or {}
        if str(s.get("uses", "")).startswith("actions/checkout@") and w.get("repository") == "data-kinetic/dkify":
            if not IMMUTABLE.fullmatch(str(w.get("ref", ""))):
                moving.append(f"checkout ref {w.get('ref')!r}")
            continue
        text = uncommented(str(s.get("run") or ""))
        assert "data-kinetic/dkify" not in text and "dkify check" not in text, (s.get("name"), text)
        for m in DKIFY_REF.finditer(re.sub(r"\$\{\{.*?\}\}", "", f"{s.get('uses') or ''}\n{text}")):
            if not (m.group(2) and IMMUTABLE.fullmatch(m.group(2))):
                moving.append(m.group(0))
    assert not moving, moving


def test_every_action_is_pinned_to_a_commit():
    assert "DKIFY_COMMIT" in job_env()
    lines = [l for l in TEMPLATE.read_text().splitlines() if re.match(r"\s*-?\s*uses:", l)]
    assert lines
    for l in lines:
        m = re.match(r"\s*-?\s*uses:\s*([\w.-]+/[\w.-]+)@([0-9a-f]{40})\s+#\s*(\S+)", l)
        assert m, f"not pinned to a commit with a tag comment: {l!r}"


def test_nothing_is_installed_without_a_hash():
    assert "DKIFY_COMMIT" in job_env()
    text = TEMPLATE.read_text()
    code = uncommented(text)
    assert "uv tool install" not in code
    pips = re.findall(r"pip\"? +install[^\n]*", code)  # `pip install` and the template's `"$venv/bin/pip" install`
    assert pips
    for line in pips:
        assert "--require-hashes" in line or "--no-index" in line, line
    assert "uv build" in code
    # from `uv build` to the next `&&`: the flags may continue on the next lines of the same command
    cmd = code[code.index("uv build"):].split("&&")[0]
    assert "--build-constraint containers/dkify/build-constraints.txt" in cmd and "--require-hashes" in cmd, cmd
    install = named("Install dkify (pinned, hash-checked)")
    assert (install.get("env") or {}).get("UV_PYTHON_DOWNLOADS") == "never"


def test_the_template_installs_the_repositorys_uv():
    assert "DKIFY_COMMIT" in job_env()
    uv = next(s for s in steps() if str(s.get("uses", "")).startswith("astral-sh/setup-uv@"))
    required = tomllib.loads((REPO / ".github" / "uv-version.toml").read_text())["required-version"]
    w = uv["with"]
    assert str(w.get("version")) == required.removeprefix("==")
    assert re.fullmatch(r"[0-9a-f]{64}", str(w.get("checksum")))
    assert w.get("enable-cache") is False


PIN_CASES = [
    ("no pin file", SHA, None, 0, []),
    ("moving ref", "main", None, 1, ["DKIFY_COMMIT"]),
    ("agreeing pin", SHA, f"# a comment\n{SHA}\n", 0, []),
    ("other commit", SHA, "# a comment\n" + "f" * 40 + "\n", 1, [SHA, "f" * 40]),
    ("non-hex pin", SHA, "main\n", 1, [SHA, "no 40-hex commit"]),
]


@pytest.mark.parametrize("case, commit, pin, code, said", PIN_CASES, ids=[c[0] for c in PIN_CASES])
def test_the_pin_step_refuses_a_disagreement(tmp_path, case, commit, pin, code, said):
    assert "DKIFY_COMMIT" in job_env()
    script = named("dkify pin")["run"]
    (tmp_path / ".github").mkdir()
    if pin is not None:
        (tmp_path / ".github" / "dkify.pin").write_text(pin)
    r = run(script, tmp_path, tmp_path / "runner", DKIFY_COMMIT=commit)
    assert r.returncode == code, (r.stdout, r.stderr)
    if code:
        assert r.stdout.count("::error") == 1, r.stdout
        for s in said:
            assert s in r.stdout, (s, r.stdout)


def test_a_failed_checkout_names_the_token(tmp_path):
    assert "DKIFY_COMMIT" in job_env()
    s = named("dkify could not be checked out")
    assert s["if"] == "failure() && steps.dkify-src.outcome == 'failure'"
    which = s["env"]["WHICH"]
    assert "DKIFY_TOKEN" in which and "GITHUB_TOKEN" in which
    for value in ("the DKIFY_TOKEN secret, which cannot read it", "the default GITHUB_TOKEN, because no DKIFY_TOKEN secret is available to this run"):
        r = run(s["run"], tmp_path, tmp_path / "runner", DKIFY_COMMIT=SHA, WHICH=value)
        assert r.returncode == 1, (r.stdout, r.stderr)
        assert r.stdout.count("::error") == 1, r.stdout
        assert "DKIFY_TOKEN" in r.stdout and "Contents: read" in r.stdout and value in r.stdout, r.stdout


def test_the_install_refuses_an_unbuildable_commit(tmp_path):
    assert "DKIFY_COMMIT" in job_env()
    script = named("Install dkify (pinned, hash-checked)")["run"]
    work = tmp_path / "work"
    src = work / ".dkify-src"
    src.mkdir(parents=True)
    ident = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    genv = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), **ident}
    for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "x"]):
        subprocess.run(["git", *args], cwd=src, env=genv, check=True, capture_output=True)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=src, env=genv, check=True, capture_output=True, text=True).stdout.strip()
    calls = tmp_path / "uv-calls"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "uv").write_text(f'#!/bin/sh\necho "$@" >> {calls}\n')
    (bin_dir / "uv").chmod(0o755)
    r = run(script, work, tmp_path / "runner1", bin_dir, DKIFY_COMMIT="e" * 40)
    assert r.returncode == 1 and "not the pinned commit" in r.stdout, (r.stdout, r.stderr)
    r = run(script, work, tmp_path / "runner2", bin_dir, DKIFY_COMMIT=head)
    assert r.returncode == 1 and "cannot be built with every download hash-checked" in r.stdout, (r.stdout, r.stderr)
    assert not calls.exists(), calls.read_text()


def test_the_template_commit_has_build_inputs():
    commit = template_commit()
    require_the_pinned_commit(commit)
    for path in ("containers/dkify/build-constraints.txt", "uv.lock"):
        r = subprocess.run(["git", "cat-file", "-e", f"{commit}:{path}"], cwd=REPO, capture_output=True, text=True)
        assert r.returncode == 0, (commit, path, r.stderr)


def test_dkify_comes_from_the_pinned_commit():
    commit = template_commit()
    checkout = named("Check out dkify at the pinned commit")
    assert checkout["id"] == "dkify-src" and checkout["with"]["repository"] == "data-kinetic/dkify"
    assert checkout["with"]["ref"] == commit and HEX40.fullmatch(commit) and HEX40.fullmatch(job_env()["DKIFY_COMMIT"])
    names = [s.get("name") for s in steps()]
    order = ["dkify pin", "Check out dkify at the pinned commit", "dkify could not be checked out",
             "Install dkify (pinned, hash-checked)", "dkify check"]
    for n in order:
        assert n in names, n
    assert [names.index(n) for n in order] == sorted(names.index(n) for n in order)
    assert "install.sh" not in TEMPLATE.read_text()  # it installs main's tip, a moving ref


CHECKERS = [
    ("passing", "printf 'PASS  config   \\nPASS  tags     1 pass, 0 fail, 0 skip\\ndkify check: pass\\n'\n", True),
    ("violation", "printf 'FAIL  tags     0 pass, 1 fail, 0 skip\\ndkify check: FAIL — tags\\n'\nexit 1\n", False),
    ("skipped by dkify 3.7.2", f"printf '{TABLE_372_SKIP}\\n'\n", False),
    ("absent", None, False),
]


@pytest.mark.parametrize("scenario, body, passes", CHECKERS, ids=[c[0] for c in CHECKERS])
def test_the_check_step_fails_closed(tmp_path, scenario, body, passes):
    bin_dir = stub(tmp_path / "bin", body) if body is not None else None
    r = run(step("dkify check")["run"], tmp_path, tmp_path / "runner", bin_dir)
    assert (r.returncode == 0) is passes, (scenario, r.returncode, r.stdout, r.stderr)
    if scenario.startswith("skipped"):
        assert "::error" in r.stdout


def test_the_check_step_runs_the_real_check(dk, make_repo, tmp_path):
    """The step's guard reads the table this dkify prints: no tag fails, an opt-out or a passing tag passes."""
    repo = make_repo("python")
    dk.init(repo, agents="claude")
    bin_dir = stub(tmp_path / "bin", f'exec {" ".join(dkify_argv())} "$@"\n')
    check = step("dkify check")["run"]
    env = {k: v for k, v in dk.env.items() if k != "PATH"}
    r = run(check, repo, tmp_path / "none", bin_dir, **env)
    assert r.returncode == 1 and "FAIL  tags" in r.stdout, r.stdout + r.stderr
    config = repo / ".dk" / "config.toml"
    config.write_text(config.read_text() + "\n[check]\nrequire_tags = false\n")
    r = run(check, repo, tmp_path / "optout", bin_dir, **env)
    assert r.returncode == 0 and "SKIP  tags" in r.stdout, r.stdout + r.stderr
    config.write_text(config.read_text().replace("require_tags = false", "require_tags = true")
                      + '\n[tags.NOTODO]\ntitle = "x"\nscope = { include = ["**/*.py"] }\nenforce = [{ grep = "TODO-NEVER", must = "absent" }]\n')
    r = run(check, repo, tmp_path / "tag", bin_dir, **env)
    assert r.returncode == 0 and "PASS  tags" in r.stdout, r.stdout + r.stderr


def init_repo(tmp_path, monkeypatch, sha):
    from dkify import scaffold

    monkeypatch.setenv("DKIFY_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DKIFY_NO_EVENTS", "1")
    monkeypatch.setattr(scaffold, "build_sha", lambda: sha)
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    return scaffold, repo


def test_init_writes_the_pin_or_says_why_not(dk, make_repo):
    commit = template_commit()
    repo = make_repo("empty")
    res = dk.ok("init", "--ci", "--agents", "claude", cwd=repo)  # this dkify runs from a checkout: no build commit
    assert (repo / ".github" / "workflows" / "dk.yml").read_text() == TEMPLATE.read_text()
    assert (repo / ".github" / "dkify.pin").is_file(), "no .github/dkify.pin written"
    assert (repo / ".github" / "dkify.pin").read_text().splitlines()[-1] == commit
    assert commit[:12] in res.stderr


def test_init_pins_ci_to_its_own_commit(tmp_path, monkeypatch):
    """An installed dkify (install.sh stamps its commit) writes that commit into dk.yml and the pin file."""
    commit = template_commit()
    scaffold, repo = init_repo(tmp_path, monkeypatch, SHA)
    assert scaffold.init(repo, ["claude"], ci=True) == 0
    dk_yml = repo / ".github" / "workflows" / "dk.yml"
    assert job_env(dk_yml)["DKIFY_COMMIT"] == SHA and checkout_ref(dk_yml) == SHA
    assert commit not in dk_yml.read_text()
    assert (repo / ".github" / "dkify.pin").read_text().splitlines()[-1] == SHA
    assert subprocess.run(["git", "check-ignore", "-q", ".github/dkify.pin"], cwd=repo).returncode == 1
    script = next(s for s in yaml.safe_load(dk_yml.read_text())["jobs"]["check"]["steps"] if s.get("name") == "dkify pin")["run"]
    r = run(script, repo, tmp_path / "runner", DKIFY_COMMIT=job_env(dk_yml)["DKIFY_COMMIT"])
    assert r.returncode == 0, (r.stdout, r.stderr)


def test_init_warns_when_the_pin_disagrees(tmp_path, monkeypatch, capfd):
    template_commit()
    other = "f" * 40
    scaffold, repo = init_repo(tmp_path, monkeypatch, SHA)
    (repo / ".github").mkdir()
    (repo / ".github" / "dkify.pin").write_text(f"# mine\n{other}\n")
    assert scaffold.init(repo, ["claude"], ci=True) == 0
    err = capfd.readouterr().err
    assert (repo / ".github" / "dkify.pin").read_text() == f"# mine\n{other}\n"
    assert SHA[:12] in err and other[:12] in err, err


def test_init_says_ci_needs_the_token(tmp_path, monkeypatch, capfd):
    template_commit()
    scaffold, repo = init_repo(tmp_path, monkeypatch, SHA)
    assert scaffold.init(repo, ["claude"], ci=True) == 0
    err = capfd.readouterr().err
    assert "DKIFY_TOKEN" in err and "Contents: read" in err, err
    assert "public repository needs no token" in err, err
    assert scaffold.init(repo, ["claude"], force=True, ci=True) == 0  # dk.yml exists: untouched, silent about it
    assert "DKIFY_TOKEN" not in capfd.readouterr().err


def test_doctor_reads_the_rendered_commit(tmp_path, monkeypatch):
    from dkify import doctor

    template_commit()
    scaffold, repo = init_repo(tmp_path, monkeypatch, SHA)
    assert scaffold.init(repo, ["claude"], ci=True) == 0
    (repo / ".github" / "dkify.pin").unlink()
    monkeypatch.setattr(doctor, "build_sha", lambda: "a" * 40)
    found = doctor.ci_findings(repo)
    assert [f.code for f in found] == ["doctor.ci-pin-mismatch"], found
    assert SHA[:12] in found[0][1]
