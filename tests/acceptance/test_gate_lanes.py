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
