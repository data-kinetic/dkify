# Quickstart: check grounding notes by hand

Run from this checkout's dkify (`uv run --frozen dkify`, aliased `dk` below) in a scratch repository under the session scratchpad, never in a real project. `DKIFY_HOME` points at a scratch directory.

## 1. A fact goes stale when its file changes

```bash
export DKIFY_HOME="$PWD/dkhome"; dk() { uv run --frozen --project <this checkout> dkify "$@"; }
git init -q -b main demo && cd demo && git commit -q --allow-empty -m init
dk setup && dk init --agents claude
mkdir -p src && echo 'def update(): return "merge"' > src/jobs.py && git add -A && git commit -qm code
mkdir -p .dk/ground && cat > .dk/ground/scheduler.md <<EOF
# Ground: scheduler

## jobs-update-merges: jobs.update merges delivery
Sources: \`src/jobs.py#update\` @ $(git rev-parse --short HEAD)
EOF
dk ground status            # FRESH  scheduler/jobs-update-merges …, exit 0
echo 'def update(): return "replace"' > src/jobs.py
dk ground status            # STALE … src/jobs.py has uncommitted changes, exit 1
git commit -qam change
dk ground status            # STALE … src/jobs.py changed since <commit>, exit 1
dk --json ground status | tail -1   # "state": "stale", the reason
```

## 2. A pinned fact survives a squash merge

```bash
git checkout -q -b feat && mkdir -p tests/fx && echo '{"ok": true}' > tests/fx/rpc.json && git add -A && git commit -qm fixture
cat >> .dk/ground/scheduler.md <<EOF

## rpc-works: the comment RPC works
Proof: \`tests/fx/rpc.json\` @ $(git rev-parse --short HEAD) — probe: scratch card
EOF
dk ground pin               # pinned 1 source line(s) …
git add -A && git commit -qm notes
git checkout -q main && git merge -q --squash feat && git commit -qm "feat (#1)" && git branch -q -D feat
git reflog expire --expire=now --all && git gc -q --prune=now   # the branch commit is gone
dk ground status scheduler  # rpc-works: FRESH (by its digest)
```

Without the `pin` step, the same status shows `UNKNOWN … commit <c> is not in this clone`.

## 3. The grounding cost of a planning run

In a scratch clone, start a planning run in Claude Code (`/dk-specify <brief>`, or `/dk-auto <brief>`), then from that project:

```bash
uv run --project <this checkout> python <this checkout>/scripts/run_usage ground --feature <NNN-name>
# <feature> grounding: 412k input (38k uncached), 9k output, 41 messages, 6 min before the first spec write
```

T014 runs this for three runs on Sonnet (first brief without notes through `/dk-specify` and `/dk-plan`, second brief without notes, second brief with the first's notes, both through `/dk-specify` only) and records the numbers in `research/grounding-cost-proof.md`.
