"""Plain shell reads, counted; everything else refused (DKOSPLAT-87). [NOLOG]

Headless Claude runs read files through `Bash` as much as through `Read`: in one
project's 248 runs, 196 used `cat`, `sed` or `head` on files. These commands are the
shapes those runs used, with the paths made up. A command that is refused reads
nothing and is unclassified, which keeps the run's score a lower bound.
"""

import pytest

from dkify.agents.shell_reads import ShellReads, shell_reads

W = "/repo/wt/T001"


def _r(*reads, partial=(), classified=True):
    return ShellReads(tuple(reads), tuple(partial), classified)


# (command, what it read)
ACCEPTED = [
    # the whole file
    ("cat src/app/page.tsx", _r((f"{W}/src/app/page.tsx", None))),
    ("cat -n package.json", _r((f"{W}/package.json", None))),
    ("cat /etc/hosts.example", _r(("/etc/hosts.example", None))),
    ('cat "docs/a b.md"', _r((f"{W}/docs/a b.md", None))),
    ("nl -ba src/lib/x.ts", _r((f"{W}/src/lib/x.ts", None))),
    ("cat src/a.ts 2>/dev/null", _r((f"{W}/src/a.ts", None))),
    ("cat a.md b.md", _r((f"{W}/a.md", None), (f"{W}/b.md", None))),
    ("sed -n '1,$p' a.ts", _r((f"{W}/a.ts", None))),
    # a line range anyone can name
    ("sed -n '1,120p' src/components/Header.tsx", _r((f"{W}/src/components/Header.tsx", (1, 120)))),
    ("sed -n 30,200p src/a.ts", _r((f"{W}/src/a.ts", (30, 200)))),
    ("sed -n '42p' src/a.ts", _r((f"{W}/src/a.ts", (42, 42)))),
    ("sed -n '100,$p' src/a.ts", _r((f"{W}/src/a.ts", (100, None)))),
    ("sed -n -e '5,9p' src/a.ts", _r((f"{W}/src/a.ts", (5, 9)))),
    ("head -n 50 src/a.ts", _r((f"{W}/src/a.ts", (1, 50)))),
    ("head -50 src/a.ts", _r((f"{W}/src/a.ts", (1, 50)))),
    ("head src/a.ts", _r((f"{W}/src/a.ts", (1, 10)))),
    ("tail -n 20 server.log", _r((f"{W}/server.log", (-20, None)))),
    ("tail -n +30 src/a.ts", _r((f"{W}/src/a.ts", (30, None)))),
    # through pipes that keep a range
    ("cat src/app/page.tsx | head -100", _r((f"{W}/src/app/page.tsx", (1, 100)))),
    ("cat -n src/a.ts | sed -n '10,20p'", _r((f"{W}/src/a.ts", (10, 20)))),
    ("nl -ba tests/e2e/a.spec.ts | sed -n '30,80p'", _r((f"{W}/tests/e2e/a.spec.ts", (30, 80)))),
    ("sed -n '1,100p' src/a.ts | tail -20", _r((f"{W}/src/a.ts", (81, 100)))),
    ("cat src/a.ts | head -n 20 | tail -n 5", _r((f"{W}/src/a.ts", (16, 20)))),
    ("tail -n 50 server.log | tail -n 10", _r((f"{W}/server.log", (-10, None)))),
    # through pipes that keep an unnameable part: a file read, never a re-read
    ("cat src/a.ts | grep -n useState", _r(partial=[f"{W}/src/a.ts"])),
    ("tail -n 20 server.log | head -5", _r(partial=[f"{W}/server.log"])),
    ("cat a.md b.md | head -40", _r(partial=[f"{W}/a.md", f"{W}/b.md"])),
    # several commands, a `cd`, separators
    ("cd /repo/other && cat package.json", _r(("/repo/other/package.json", None))),
    ("cd src; cat a.ts; cd ..; cat README.md",
     _r((f"{W}/src/a.ts", None), (f"{W}/README.md", None))),
    ("cd src\ncat a.ts\ncat a.ts", _r((f"{W}/src/a.ts", None), (f"{W}/src/a.ts", None))),
    ("echo ----; cat a.md; echo ======; cat b.md", _r((f"{W}/a.md", None), (f"{W}/b.md", None))),
    ('cat src/x.ts 2>/dev/null || echo "missing"', _r((f"{W}/src/x.ts", None))),
    ('grep -n "a\\|b" src/a.ts | head; cat src/b.ts', _r((f"{W}/src/b.ts", None))),
    ("cat src/a.ts # look at the $props here", _r((f"{W}/src/a.ts", None))),
    ("LC_ALL=C sed -n '3,4p' a.ts", _r((f"{W}/a.ts", (3, 4)))),
]

# Understood, and nothing read into the context: the shell side of Grep, Glob and LS.
QUIET = [
    "grep -rn useState src | head -20",
    "rg -n 'export default' src",
    "ls -la src/app",
    "find src -name page.tsx",
    "wc -l src/a.ts",
    "cat src/a.ts | wc -l",
    "pwd",
    "cd /repo/other && ls",
    "echo done",
]

# Refused: no read counted from any part of the line.
REFUSED = [
    "cat > src/a.ts <<'EOF'\nexport const a = 1\nEOF",   # a write, with a heredoc
    "cat >> notes.md <<'EOF'\ncat secret.md\nEOF",         # the body is not a command
    "cat src/a.ts > /tmp/copy.ts",
    "cat < src/a.ts",
    "cat src/a.ts | tee b.ts",
    "cat src/a.ts | xargs echo",
    "cat src/a.ts | python3 -c 'import sys'",
    "sed -i '' 's/a/b/' src/a.ts",
    "sed -i.bak 's/a/b/' src/a.ts",
    "sed 's/a/b/' src/a.ts",                     # no -n: prints every line, transformed
    "sed -n '/start/,/end/p' src/a.ts",          # a pattern range has no line numbers
    "sed -n '1,20p;40,60p' src/a.ts",
    "sed -n '1,20p' a.ts b.ts",                  # lines numbered across the two files
    "sed -n -f script.sed src/a.ts",
    "cat $FILE",
    'cat "$FILE"',
    "cat $(git ls-files | head -1)",
    "head -3 `ls`",
    "cat src/*.ts",
    "cat src/{a,b}.ts",
    "cat ~/.zshrc",
    "(cd src && cat a.ts)",
    "cat src/a.ts &",
    "cat src/a.ts |& head",
    'cat "unterminated',
    "head -c 200 a.bin",
    "head -n -5 src/a.ts",
    "tail -f server.log",
    "cat /dev/null",
    "cat -",
    "source .env && cat a.ts",
    "for f in a b; do cat $f; done",
    "ls src/*.ts; cat a.ts",                     # one glob refuses the whole line
    "cd - && cat a.ts",
]

# Reads that count, in a line that also ran something the parser cannot account for.
UNCLASSIFIED_WITH_READS = [
    ("cat package.json && npm test", _r((f"{W}/package.json", None), classified=False)),
    ("npm run build 2>&1 | tail -30; cat out.md", _r((f"{W}/out.md", None), classified=False)),
]


@pytest.mark.parametrize("command, expected", ACCEPTED, ids=[c for c, _ in ACCEPTED])
def test_a_plain_read_is_counted_with_its_range(command, expected):
    assert shell_reads(command, cwd=W) == expected


@pytest.mark.parametrize("command", QUIET)
def test_a_command_that_prints_no_file_is_classified_and_reads_nothing(command):
    assert shell_reads(command, cwd=W) == _r()


@pytest.mark.parametrize("command", REFUSED)
def test_a_refused_command_reads_nothing_and_stays_unclassified(command):
    assert shell_reads(command, cwd=W) == ShellReads()


@pytest.mark.parametrize("command, expected", UNCLASSIFIED_WITH_READS)
def test_reads_beside_an_unknown_command_count_but_keep_the_lower_bound(command, expected):
    assert shell_reads(command, cwd=W) == expected


@pytest.mark.parametrize("command", ["npm test", "git diff", "npx playwright test",
                                     "python3 scripts/check.py", "node -e 1"])
def test_an_unknown_command_is_unclassified(command):
    assert shell_reads(command, cwd=W) == ShellReads()


def test_without_a_cwd_relative_paths_stay_relative():
    """dkd's `run_bash` runs from the repo root, where `read_file` paths are relative."""
    assert shell_reads("cat src/a.py | head -5") == _r(("src/a.py", (1, 5)))
    assert shell_reads("cd src && cat ../b.py") == _r(("b.py", None))


def test_only_names_paths_and_integers_leave():
    """Patterns, scripts, comments and flags are parsed past and dropped. [PRIVY]"""
    secret = "FILE-CONTENT-NEVER-LEAVES"
    found = shell_reads(f"cat src/a.ts | grep -n '{secret}' # {secret}\n"
                        f"sed -n '1,9p' src/b.ts | grep {secret}", cwd=W)
    assert secret not in repr(found)
    assert found == _r(partial=[f"{W}/src/a.ts", f"{W}/src/b.ts"])
