# Quickstart: check the grounding guidance by hand

Run from this checkout (`uv run --frozen dkify`, aliased `dk` below) in a scratch repository under the session scratchpad, never in a real project. `DKIFY_HOME` points at a scratch directory.

## 1. v3.9's report, as the bodies use it

```bash
export DKIFY_HOME="$PWD/dkhome"; dk() { uv run --frozen --project <this checkout> dkify "$@"; }
git init -q -b main demo && cd demo && git commit -q --allow-empty -m init
dk setup && dk init --agents claude
mkdir -p src && echo 'def update(): return "merge"' > src/jobs.py && git add -A && git commit -qm code
dk ground status                  # exit 3: no notes yet, so a planning run starts the note
mkdir -p .dk/ground
printf '# scheduler\n\n- jobs.update merges the delivery settings [src: src/jobs.py::update @ %s]\n' \
  "$(git rev-parse --short HEAD)" > .dk/ground/scheduler.md
dk ground status                  # 1 fact, 0 stale: the fact is fresh, exit 0
echo 'def update(): return "replace"' > src/jobs.py && git commit -qam change
dk ground status                  # STALE … scheduler.md:3 jobs.update merges …, exit 1
```

## 2. The citing rule survives a squash merge

```bash
git checkout -q -b 002-feat
base=$(git merge-base HEAD main)
git diff --quiet "$base" HEAD -- src/jobs.py && echo "unchanged on the branch: cite $base"
printf '# scheduler\n\n- jobs.update replaces the delivery settings [src: src/jobs.py::update @ %s]\n' \
  "$(git rev-parse --short "$base")" > .dk/ground/scheduler.md
git add -A && git commit -qm notes && git checkout -q main && git merge -q --squash 002-feat && git commit -qm squash
git branch -D 002-feat >/dev/null && git gc -q --prune=now
dk ground status                  # the fact is fresh: the commit it cites is on main
```

## 3. The bodies and the commit step

```bash
dk sync && grep -n "ground status" .claude/skills/dk-specify/SKILL.md .claude/skills/dk-plan/SKILL.md
grep -n "git add .dk/specs" .claude/skills/dk-auto/SKILL.md     # names .dk/memory/decisions.md and .dk/ground/
cat "$(dk path templates/ground.md)"
```

## 4. The measurement on the fixture

```bash
cd <scratch dkify project> && CLAUDE_CONFIG_DIR=<this checkout>/tests/fixtures/ground-usage \
  uv run --frozen --project <this checkout> python <this checkout>/scripts/ground_cost.py \
  --session <the fixture's session id> --feature <the fixture's feature> --json
tail -1 .dk/runs/events.jsonl     # one ground.usage line, tokens as in expected.json
```
