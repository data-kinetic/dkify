# Quickstart: check the product model by hand

Re-scoped on 2026-10-20 against v3.9.0. Run each section in a scratch directory with this checkout's dkify (`uv run --frozen --project <checkout> dkify …`, shortened to `dkify` below) and `DKIFY_HOME` pointed at a temporary folder. Sections 1 to 3, and section 4 from a branch, work on v3.9 as it is. Section 4 from a detached checkout, and sections 5 and 6, need T020. Section 7 needs T012. All of 1 to 6 were run on 2026-10-20 against v3.9 plus the prototype of T020 (research.md R2), with the output shown here.

## 0. Lay out the fixture

```sh
F=<checkout>/tests/fixtures/model-example        # or .dk/specs/742-product-model/research/model-fixture before T003
mkdir -p proj/.dk/model proj/.dk/ground proj/.dk/specs && cd proj
cp -R $F/config $F/scripts $F/src $F/tests . && cp -R $F/model/jobs .dk/model/ && cp $F/ground/*.md .dk/ground/
cp $F/dk-config.toml .dk/config.toml
git init -q -b main && git add config scripts src tests .dk/config.toml .dk/ground && git commit -qm base
cp -R $F/specs/001-job-inventory .dk/specs/ && git add .dk/model/jobs/inventory.md .dk/model/jobs/job-a.md .dk/specs/001-job-inventory && git commit -qm "T002: render the inventory"
cp -R $F/specs/002-job-b-quiet-days .dk/specs/ && git add .dk/model/jobs/job-b.md .dk/specs/002-job-b-quiet-days && git commit -qm "T003: update jobs/job-b"
h=$(git rev-parse --short HEAD); sed -i.bak "s/@ 0000000/@ $h/" .dk/ground/*.md && rm .dk/ground/*.bak
dkify model render && git add -A && git commit -qm "pin and index"
```

## 1. A clean model passes (control)

```sh
dkify check | grep -E '^(PASS|FAIL|SKIP) +(model|tags)'
```

Expected: `PASS  tags` and `PASS  model`.

## 2. Code behind a node changes without the node (Done-when 1)

```sh
git switch -qc 003-job-a-change && echo 'X = 1' >> src/job_a.py && git commit -qam "job-a changes"
dkify check | grep model
```

Expected: `FAIL  model  jobs/job-a: its cited code changed (src/job_a.py) but .dk/model/jobs/job-a.md did not`. Edit `.dk/model/jobs/job-a.md` against the new code, commit, and the leg passes. Then `git switch -q main`.

## 3. A generated section edited by hand (Done-when 4)

```sh
sed -i.bak 's/| job-c | yes |/| job-c | no |/' .dk/model/jobs/inventory.md && rm .dk/model/jobs/inventory.md.bak
dkify check | grep -E 'tags|MODELGEN'
python3 scripts/model/jobs.py && dkify check | grep tags
```

Expected: `FAIL  tags  0 pass, 1 fail, 0 skip` (the `MODELGEN` check), then `PASS  tags` after the renderer runs. Editing `.dk/model/INDEX.md` by hand fails the `model` row instead (v3.9).

## 4. Two open specs cite one node (Done-when 2)

```sh
base=$(git rev-parse HEAD)
for f in 005-job-b-control 006-job-b-command; do
  git switch -qc $f $base && mkdir -p .dk/specs/$f
  printf '# %s\n\nRelies on [model: jobs/job-b]. Lanes: [model:mid].\n' $f > .dk/specs/$f/spec.md
  git add -A && git commit -qm "$f spec"
done
dkify check 2>&1 | grep 'cited by'
git switch -q --detach 006-job-b-command && dkify check 2>&1 | grep 'cited by'
```

Expected: one warning naming `jobs/job-b`, `006-job-b-command` and `005-job-b-control`, from the branch and (after T020) from the detached checkout, where it says `on HEAD`. Nothing names `mid` (after T020). The `model` row passes.

## 5. What the system does now (Done-when 3)

```sh
git switch -q main && dkify model show jobs && dkify --json model show jobs
```

Expected after T020: `jobs/job-a` shows `spec: 001-job-inventory`, `jobs/job-b` shows `spec: 002-job-b-quiet-days`, and the JSON carries `"spec"` for each.

## 6. Tests that are not there

```sh
sed -i.bak 's/JOBS-3/JOBS-9/' .dk/model/jobs/job-b.md && rm .dk/model/jobs/job-b.md.bak && dkify check | grep model
```

Expected after T020: `FAIL  model  …; jobs/job-b: **Tests** names tests/jobs.sh::JOBS-9, which is not there`, after v3.9's `.dk/model/INDEX.md is stale or hand-edited` (the index lists each node's tests). Put `JOBS-3` back and the leg passes.

## 7. Seeding (US6)

Remove `.dk/model/`, keep `.dk/ground/`, and follow `/dk-model init` as its body says (T014 records a full run). Expected: node files under `.dk/model/jobs/`, uncommitted, and a review list.
