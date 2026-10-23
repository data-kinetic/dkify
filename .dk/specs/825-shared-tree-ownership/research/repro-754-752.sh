#!/bin/bash
# #754/#752: task verify commits (green) or rolls back (red) another session's edits made during the task window.
set -u
R=$1; WT=$2
export DKIFY_HOME=$R/dkhome HOME=$R/home
DK=$WT/.venv/bin/dkify
cd $R/repo
git init -q -b main . && git config user.email t@example.com && git config user.name t
mkdir -p src && echo "a=1" > src/a.py && echo "shared v1" > other.txt && echo "third v1" > third.txt && git add . && git commit -qm init
$DK setup >/dev/null 2>&1; $DK init --agents claude >/dev/null 2>&1
cat >> .dk/config.toml <<'T'

[gates]
preset = "none"
extra = [{ name = "probe", run = "test ! -f FAIL", timeout_s = 30 }]
T
git add -A && git commit -qm "dkify init"
$DK feature new demo >/dev/null 2>&1
F=$(ls .dk/specs); mkdir -p .dk/specs/$F
printf '# Tasks\n\n## Phase 1\n\n- [ ] T001 [kind:code] Change a — `src/a.py`\n- [ ] T002 [kind:code] Change a again — `src/a.py`\n' > .dk/specs/$F/tasks.md
echo "# spec" > .dk/specs/$F/spec.md; echo "# plan" > .dk/specs/$F/plan.md
git add -A && git commit -qm "plan"
echo "== GREEN: T001, foreign staged edit (other.txt) + foreign unstaged edit (third.txt) during the window"
$DK task begin T001 2>&1 | tail -1
echo "a=2" > src/a.py                                   # the task's own declared change
echo "shared v2 (other session)" > other.txt && git add other.txt   # another session stages its work (#754)
echo "third v2 (other session)" > third.txt             # another session's unstaged edit (#752)
$DK task verify T001 2>&1 | tail -2
echo "-- files in T001's commit:"; git show --name-only --format= HEAD
echo "-- other.txt/third.txt now:"; cat other.txt third.txt; git status --short
echo
echo "== RED: T002, foreign unstaged edit during the window, gate fails"
git reset -q   # leave the tree as it is; clear index only
echo "third v1" > third.txt; git add third.txt other.txt 2>/dev/null; git commit -qm "settle foreign files" 2>/dev/null
$DK task begin T002 2>&1 | tail -1
echo "a=3" > src/a.py
echo "third v3 (other session, unsaved elsewhere)" > third.txt
touch FAIL   # makes the gate red (untracked file created by the 'task')
$DK task verify T002 2>&1 | tail -4
echo "-- third.txt after red verify (other session's edit):"; cat third.txt
git status --short
