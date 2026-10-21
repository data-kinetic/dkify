# Quickstart: rename a feature by hand

Use this checkout's dkify (`uv run --frozen dkify`), in a scratch directory, never the `dkify` on PATH and never `~/.dk` (set `DKIFY_HOME` to a temp dir). Names are the neutral example's.

```bash
export DKIFY_HOME=$(mktemp -d) DK="uv run --frozen --project $PWD dkify"
cd "$(mktemp -d)" && git init -q -b main && $DK init --agents claude >/dev/null && git add -A && git commit -qm init
$DK feature new team-reports                 # 001-team-reports, on its branch
F=.dk/specs/001-team-reports
printf '# Feature specification: reports\n\n**Feature**: `001-team-reports`   **Branch**: `001-team-reports`\n' > $F/spec.md
printf '# Tasks: 001-team-reports\n\n## Phase 1 — Core\n\n- [ ] T001 One — `a.py`\n- [ ] T002 Two — `b.py`\n- [ ] T003 Three — `c.py`\n' > $F/tasks.md
printf '# Changelog: 001-team-reports\n\n- the script made the branch `feature/001-team-reports`.\n' > $F/memory/changelog.md
printf 'Run it:\n\n```bash\nboard card create --title "probe: board comment (feature 001)"\n```\n' > $F/quickstart.md
mkdir -p tests/fixtures/reports docs && printf '{"title": "probe: board comment (feature 001)", "spec": ".dk/specs/001-team-reports/"}\n' > tests/fixtures/reports/board-comment-rpc.json
echo 'See `.dk/specs/001-team-reports/plan.md`.' > docs/notes.md
git add -A && git commit -qm "feature 001"
$DK task begin T001 && echo 'x = 1' > a.py && $DK task verify T001
# attempt 1 of T002 failed its gate, and T003 is blocked, planted as the attempt log records them
printf '{"schema":"dk.task-attempt.v1","ts":"2026-10-20T10:00:00+0000","feature":"001-team-reports","task":"T002","attempt":1,"run_id":"p2","outcome":"gate_failed","commit":null}\n' >> .dk/runs/tasks.jsonl
printf '{"schema":"dk.task-attempt.v1","ts":"2026-10-20T10:00:00+0000","feature":"001-team-reports","task":"T003","attempt":1,"run_id":"p3","outcome":"blocked","commit":null,"blockers":["no access"]}\n' >> .dk/runs/tasks.jsonl
```

Renumber it, and check:

```bash
$DK feature rename 001 002                   # -> 002-team-reports; prints the matches and three commands
git status --short                           # the staged move and the rewritten headers
git diff --cached --name-only -- tests docs  # empty: nothing outside the folder changed
head -3 .dk/specs/002-team-reports/spec.md   # **Feature**: `002-team-reports`   **Branch**: `001-team-reports`
git commit -m "docs(002-team-reports): rename feature 001-team-reports to 002-team-reports" -- .dk/specs/001-team-reports .dk/specs/002-team-reports
git branch --show-current                    # still 001-team-reports
```

Expected output of the rename:
- the fixture is listed under `fixtures`;
- the changelog line, the quickstart command and `docs/notes.md` are listed under `docs`;
- the branch line, then the commit, `git switch -c 002-team-reports` and `git push -u origin 002-team-reports`.

Continue under the new name, with no other step:

```bash
$DK tasks                                    # 002-team-reports: T001 landed, T002 runnable, T003 held
$DK task begin T002 && echo 'y = 2' > b.py && $DK task verify T002
tail -1 .dk/runs/tasks.jsonl                 # "feature": "002-team-reports", "attempt": 2
grep -c '"renamed_from"' .dk/runs/tasks.jsonl   # 3: T001, T002 and T003 carried once each
```

See the refusal (exit 1, nothing changed):

```bash
git switch -q -c topic/x main && mkdir -p .dk/specs/003-elsewhere && echo '# Spec' > .dk/specs/003-elsewhere/spec.md
git add -A && git commit -qm elsewhere && git switch -q 001-team-reports
$DK feature rename 002 003; echo "exit $?"   # 1: number 003 is taken …; the next free number is 004
```
