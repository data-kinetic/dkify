# Quickstart: rename a feature by hand

Use this checkout's dkify (`uv run --frozen dkify`), in a scratch directory, never the `dkify` on PATH and never `~/.dk` (set `DKIFY_HOME` to a temp dir).

```bash
export DKIFY_HOME=$(mktemp -d) DK="uv run --frozen --project $PWD dkify"
cd "$(mktemp -d)" && git init -q -b main && $DK init --agents claude >/dev/null && git add -A && git commit -qm init
$DK feature new engineering-channel-reports         # 001-engineering-channel-reports, on its branch
F=.dk/specs/001-engineering-channel-reports
printf '# Feature specification: reports\n\n**Feature**: `001-engineering-channel-reports`   **Branch**: `001-engineering-channel-reports`\n' > $F/spec.md
printf '# Tasks: 001-engineering-channel-reports\n\n## Phase 1 — Core\n\n- [ ] T001 One — `a.py`\n- [ ] T002 Two — `b.py`\n' > $F/tasks.md
printf '# Changelog: 001-engineering-channel-reports\n\n- create-new-feature.sh made the branch `feature/001-engineering-channel-reports`.\n' > $F/memory/changelog.md
printf 'Run it:\n\n```bash\nopenclaw workboard card create --title "probe: comment RPC (feature 001)"\n```\n' > $F/quickstart.md
mkdir -p tests/fixtures docs && printf '{"title": "probe: comment RPC (feature 001)", "spec": ".dk/specs/001-engineering-channel-reports/"}\n' > tests/fixtures/rpc.json
echo 'See `.dk/specs/001-engineering-channel-reports/plan.md`.' > docs/notes.md
git add -A && git commit -qm "feature 001"
$DK task begin T001 && echo 'x = 1' > a.py && $DK task verify T001
```

Rename it to the next free number, and check:

```bash
$DK feature rename 001                     # -> 002-engineering-channel-reports, one commit
git log -1 --stat                          # the move, spec.md, tasks.md, changelog.md's title, docs/notes.md
git status --short                         # clean
git diff HEAD~1 -- tests/fixtures/rpc.json # empty: the fixture is untouched
git branch --show-current                  # still 001-engineering-channel-reports
```

Expected:
- `spec.md` says ``**Feature**: `002-…`   **Branch**: `001-…` ``;
- the changelog body still records `feature/001-…`;
- the quickstart's command is unchanged;
- the output lists the fixture under `fixtures`, and the changelog and quickstart lines under `docs`.

Continue under the new name, with no other step, and see the refusals on the way (each exits 2 and changes nothing):

```bash
$DK tasks                                  # 002-engineering-channel-reports; T001 landed
echo dirt >> a.py; $DK feature rename 002 003; echo "exit $?"; git checkout -- a.py   # 2: uncommitted changes
$DK task begin T002
$DK feature rename 002 003; echo "exit $?" # 2: T002 is open in this checkout
echo 'y = 2' > b.py && $DK task verify T002
grep -c '"renamed_from"' .dk/runs/tasks.jsonl   # 1: T001's attempt; T002's, recorded after the rename, has none
```
