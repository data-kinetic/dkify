#!/bin/bash
# #756: swarm prepare stashes another session's uncommitted work in the shared tree.
set -u
R=$1; WT=$2
export DKIFY_HOME=$R/dkhome HOME=$R/home
DK=$WT/.venv/bin/dkify
cd $R/repo
git init -q -b main . && git config user.email t@example.com && git config user.name t
mkdir -p src && echo "a=1" > src/a.py && echo "b=1" > src/b.py && echo "notes v1" > notes.md && git add . && git commit -qm init
$DK setup >/dev/null 2>&1; $DK init --agents claude >/dev/null 2>&1
printf '\n[gates]\npreset = "none"\nextra = [{ name = "probe", run = "true", timeout_s = 30 }]\n' >> .dk/config.toml
git add -A && git commit -qm "dkify init"
$DK feature new demo >/dev/null 2>&1
F=$(ls .dk/specs)
printf '# Tasks\n\n## Phase 1\n\n- [ ] T001 [P] [kind:code] Change a — `src/a.py`\n- [ ] T002 [P] [kind:code] Change b — `src/b.py`\n' > .dk/specs/$F/tasks.md
echo "# spec" > .dk/specs/$F/spec.md; echo "# plan" > .dk/specs/$F/plan.md
git add -A && git commit -qm "plan"
echo "== another session is mid-edit on the same branch (tracked notes.md, new untracked draft.md)"
echo "notes v2 (session B, unsaved elsewhere)" > notes.md; echo "draft by session B" > draft.md
git status --short
echo "== session A: swarm prepare"
$DK swarm prepare 2>&1 | grep -i -E "stash|wave|refus" | head -5
echo "-- tree as session B now sees it:"; git status --short; echo "notes.md: $(cat notes.md)"; ls draft.md 2>&1
echo "== session B keeps working: writes notes.md again and re-creates draft.md"
echo "notes v3 (session B continued)" > notes.md; echo "draft by session B, v2" > draft.md
RUN=$(ls -t .dk/runs | grep -E '^[0-9]{8}T' | head -1)
echo "== session A: swarm abort --run $RUN"
$DK swarm abort --run $RUN --force 2>&1 | tail -4
echo "-- after abort:"; git status --short; echo "notes.md: $(cat notes.md)"; cat draft.md; echo "-- stash list:"; git stash list
