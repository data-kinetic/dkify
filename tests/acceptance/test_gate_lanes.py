"""`changed_only = "affected"` (a lane's `<gate>:affected`) through the dkify binary (#759 C2)."""

from __future__ import annotations

from conftest import git


def test_an_affected_gate_is_listed_and_runs_the_tests_of_a_source_change(dk, make_repo):
    repo = make_repo("python")
    dk.init(repo, agents="claude")
    for rel in ("src/app/foo.py", "tests/test_foo.py"):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text("x = 1\n")
    config = repo / ".dk" / "config.toml"
    config.write_text(config.read_text() + '\n[gates]\npreset = "none"\n\n[[gates.extra]]\nname = "t"\n'
                      'run = "echo ran"\nchanged_only = "affected"\n')
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    assert "t            echo ran  (timeout 180s)  [affected tests]" in dk.ok("gates", "list", cwd=repo).stdout
    (repo / "src/app/foo.py").write_text("x = 2\n")
    res = dk.ok("--json", "gates", "run", cwd=repo)
    [gate] = [r for r in res.result()["gates"] if r["name"] == "t"]
    assert gate["command"] == "echo ran tests/test_foo.py", gate


def test_gates_list_names_the_uncapped_timeout_when_the_cap_bites(dk, make_repo):
    """#780: past the shell cap, the advertised `verify_timeout_ms` is not what the gates need — say both."""
    repo = make_repo("python")
    dk.init(repo, agents="claude")
    config = repo / ".dk" / "config.toml"
    config.write_text(config.read_text() + '\n[gates]\npreset = "none"\n\n[[gates.extra]]\nname = "slow-a"\n'
                      'run = "true"\ntimeout_s = 400\n\n[[gates.extra]]\nname = "slow-b"\nrun = "true"\n'
                      'timeout_s = 400\n')
    res = dk("--json", "gates", "list", cwd=repo)
    assert res.returncode == 0, res.stderr
    doc = res.result()
    assert doc["verify_timeout_ms"] == 600_000 < doc["verify_timeout_required_ms"], doc
    assert "one shell call waits" in (res.stderr + res.stdout)
