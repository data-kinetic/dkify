# Quickstart: check the product model by hand

Run from a scratch directory, with this checkout's dkify and a throwaway `DKIFY_HOME`. Every step names what to see. T016 runs this once and pastes the outputs into `research/local-proof.md`.

```bash
WT=<this worktree>
dk() { DKIFY_HOME="$S/home" uv run --frozen --project "$WT" dkify "$@"; }
S=$(mktemp -d) && cd "$S"
git init -q --bare -b main origin.git && git clone -q origin.git p && cd p
F="$WT/tests/fixtures/model-example"
cp -R "$F/config" "$F/scripts" "$F/src" "$F/tests" . && mkdir -p .dk/model .dk/ground .dk/specs
cp "$F/model/jobs.md" .dk/model/ && cp "$F"/ground/*.md .dk/ground/ && cp -R "$F"/specs/* .dk/specs/
dk init && dk config set check.require_tags false   # no tags here: the tags leg would fail every check
git add -A && git commit -qm "fixture" && git push -q -u origin main
sed -i '' "s/@ 0000000/@ $(git rev-parse --short HEAD)/" .dk/model/jobs.md .dk/ground/*.md   # GNU sed: -i without ''
dk model render jobs && git commit -qam "pin the model" && git push -q
```

## 1. A clean model passes (control)

```bash
dk check; echo "exit $?"
```

See `PASS  model    3 node(s) in 1 area(s): 0 finding(s), 0 overlap(s)` and exit 0.

## 2. Code behind a node changes without the node (Done-when 1, US1)

```bash
git switch -qc 003-job-a-weekends
echo '# weekends too' >> src/job_a.py && git commit -qam "job-a runs on weekends"
dk check; echo "exit $?"
```

See `jobs/job-a: src/job_a.py changed since <commit> (check the node against the code, …)`, `FAIL  model …` and exit 1.

Fix it in the order that works: read the node against the code, then cite HEAD and pin.

```bash
sed -i '' "s/^Sources: \`src\/job_a.py\` @ .*/Sources: \`src\/job_a.py\` @ $(git rev-parse --short HEAD)/" .dk/model/jobs.md
dk model render jobs && git commit -qam "jobs/job-a: re-checked" && dk check; echo "exit $?"
```

See exit 0. Then squash-merge, delete the branch, and check a shallow clone:

```bash
git switch -q main && git merge -q --squash 003-job-a-weekends && git commit -qm "job-a on weekends (#3)" && git push -q
git branch -qD 003-job-a-weekends
git clone -q --depth 1 --no-local "file://$S/origin.git" "$S/d1" && (cd "$S/d1" && dk check; echo "exit $?")
```

See `PASS  model` and exit 0: the pinned digest still matches.

## 3. A generated section edited by hand (Done-when 4, US2)

```bash
sed -i '' 's/| job-a | yes |/| job-a | no |/' .dk/model/jobs.md
dk check; echo "exit $?"
```

See ``jobs/inventory: the generated section was edited by hand: `dkify model render jobs` restores it`` and exit 1. Run `dk model render jobs` and see the line restored, then commit. Then change `config/jobs.json` (disable `job-b`), commit, and see `jobs/inventory: config/jobs.json changed since <commit> …` until `dk model render jobs` and a commit.

`dkify check` runs no render command: put `touch rendered-by-check;` in front of the marker's command, commit, run `dk check`, and see that no `rendered-by-check` file appears.

## 4. Two open specs touch one node (Done-when 2, US3)

```bash
git switch -qc topic/sandbox-control main && mkdir -p .dk/specs/004-sandbox-control
printf '# Feature specification: sandbox control\n\n**Product model**: relies on `jobs/job-b`\n' > .dk/specs/004-sandbox-control/spec.md
git add -A && git commit -qm "sandbox control" && git push -q -u origin topic/sandbox-control
git switch -qc 005-job-b-command main && mkdir -p .dk/specs/005-job-b-command
printf '# Feature specification: job-b as a command\n\n**Product model**: changes `jobs/job-b`\n' > .dk/specs/005-job-b-command/spec.md
git add -A && git commit -qm "job-b as command" && git push -q -u origin 005-job-b-command
dk check; echo "exit $?"
```

See one warning, `two open specs touch jobs/job-b: 004-sandbox-control relies on it (topic/sandbox-control) and 005-job-b-command changes it (this checkout)`. The `model` leg still passes: an overlap is never a finding. `005-job-b-command` has no `tasks.md` yet, so the task rule does not apply to it.

## 5. The spec line and the last task (US4)

On `005-job-b-command`, write a `tasks.md` with one done row that declares only `src/job_b.py`, and see:
- `005-job-b-command changes jobs/job-b, but no task declares .dk/model/jobs.md`;
- `jobs/job-b: changed by 005-job-b-command, which is not recorded in it`.

Add the row that declares `.dk/model/jobs.md` and set `Changed by:` to `` `.dk/specs/005-job-b-command/` ``, and both go. Remove the `**Product model**:` line, and see `005-job-b-command: the spec names no product model nodes: …`. Write `**Product model**: no product change`, and see nothing for it.

## 6. What the system does now (Done-when 3, US5)

```bash
dk model show jobs
dk --json model show jobs | python3 -m json.tool | head -30
```

See each node with its state first, `for:`, `changed by: .dk/specs/<feature>/`, `rendered by: python3 scripts/model/jobs.py` for the inventory, and `JOBS-1: tests/jobs.sh:4`-style lines.

## 7. Seeding (US6)

In a fresh copy without `.dk/model/`, follow `/dk-model init` (`dkify path commands/dk-model.md`) as an agent would: read `dk --json ground status`, draft `.dk/model/*.md` from the two notes and the code, `dk model render`, `dk model status`. See the files left uncommitted (`git status`), a review list printed, and `model status` naming only invariants that need tests.
