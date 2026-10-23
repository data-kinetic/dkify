#!/bin/bash
# #757: an operator-sign-off stage whose verification note holds a dated re-check, and a
# build-plan.md that predates tasks.md. Does `dkify stage status` say either?
# Usage: repro-757.sh <empty scratch dir> <dkify checkout with .venv>
set -u
R=$1; WT=$2
mkdir -p "$R/dkhome" "$R/home" "$R/repo"
export DKIFY_HOME=$R/dkhome HOME=$R/home
DK=$WT/.venv/bin/dkify
cd "$R/repo"
git init -q -b main . && git config user.email t@example.com && git config user.name t
echo "# t" > README.md && git add . && git commit -qm init
$DK setup >/dev/null 2>&1
$DK init --agents claude >/dev/null 2>&1
git add -A && git commit -qm "dkify init"
$DK feature new demo >/dev/null 2>&1
F=$(ls -d .dk/specs/*-demo)
cat > "$F/tasks.md" <<'T'
# Tasks: demo

## Phase 1 — Setup

- [x] T001 [kind:setup] Write the config loader — `src/config.py`
- [ ] ⏸ T002 (deferred — operator-sign-off: production smoke after deploy) [kind:test] [intent:verify] Re-check the production log 24 h after deploy — `.dk/specs/001-demo/verification/T002.md`
T
sed -i.bak "s#001-demo#$(basename "$F")#" "$F/tasks.md" && rm "$F/tasks.md.bak"
cat > "$F/stage-status.md" <<S
# Feature demo — Stage Status (as of 2026-10-19)

**Pipeline state**: in-progress
**Current stage pointer**: Stage 1
**Last updated by**: /dk-build at 2026-10-19T05:40Z

## Stage 1 — Setup ⏳

**Exit gate type**: code-only-safe
**Task range**: T001-T002

- ✅ T001 — Write the config loader
- ⏸ T002 — operator-sign-off: production smoke after deploy — natural reschedule: 24 h after deploy — preconditions doc: verification/T002.md

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|

**Next action**: Wait for the operator to sign off T002, then close Stage 1.
S
mkdir -p "$F/verification"
cat > "$F/verification/T002.md" <<V
# T002 — production smoke

Deployed 2026-10-19T05:40Z. 24 h re-check due 2026-10-20T05:40Z: read the production log for refusals.

**Signed-off-by**:
V
printf '# Build plan\n\nStage 1: T001 (fast), T002 held.\n' > "$F/build-plan.md"
git add -A && GIT_COMMITTER_DATE=2026-10-19T06:00:00Z git commit -qm "plan" --date=2026-10-19T06:00:00Z
touch -t 202610190600 "$F/build-plan.md"
# A review row lands in tasks.md after the build plan was written.
printf -- '- [ ] T003 [needs:T001] [kind:code] Fix the review finding on the loader — `src/config.py`\n' >> "$F/tasks.md"
git add -A && GIT_COMMITTER_DATE=2026-10-20T09:00:00Z git commit -qm "review row" --date=2026-10-20T09:00:00Z
echo "== now: $(date -u +%FT%TZ); re-check was due 2026-10-20T05:40Z"
echo "== git: tasks.md last commit $(git log -1 --format=%cI -- "$F/tasks.md"), build-plan.md last commit $(git log -1 --format=%cI -- "$F/build-plan.md")"
echo "== dkify stage status"; $DK stage status --feature demo 2>&1; echo "exit=${PIPESTATUS[0]}"
echo "== dkify --json stage status (keys)"; $DK --json stage status --feature demo 2>/dev/null | python3 -c 'import json,sys
for line in sys.stdin:
    try: d=json.loads(line)
    except ValueError: continue
    if d.get("event")=="result" or "next_action" in d or "next_action" in d.get("data",{}):
        data=d.get("data",d); print(sorted(data)); print("next_action:", data.get("next_action"))'
echo "== dkify stage next"; $DK stage next --feature demo 2>&1
echo "== grep for due/stale/build-plan in all three outputs"
{ $DK stage status --feature demo; $DK --json stage status --feature demo; $DK stage next --feature demo; } 2>&1 | grep -i -E "due|overdue|stale|build-plan|2026-10-20" || echo "(none of them mention the due re-check or the stale build plan)"
