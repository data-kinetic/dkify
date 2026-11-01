# T017 sign-off pack — the product model on the private repository behind #711

Prepared 2026-10-30 for the owner's sign-off demanded by #857 (T017 of 742). This
file adds no new evidence about the private repository. It assembles the run that
already exists, states which of its claims I could re-derive today and which need
the run's own artifacts, and records the row and specs that carry it.

Naming scheme, as everywhere else in this directory: `job-<letter>`,
`channel-<letter>`, `<feature-n>`. No name, path, commit id or channel id of the
private repository appears here.

## 1. What "the product model" is

A product model is a set of files in the **consumer** project, `.dk/model/<area>/<name>.md`
— one node per user-visible behaviour. dkify only renders, checks and reports it.
From #711 and `.dk/specs/742-product-model/spec.md`:

| What the model promises | Where it ships | Reference |
|---|---|---|
| A node is a file per behaviour, `.dk/model/<area>/<name>.md` | `dkify model` | `src/dkify/ground.py:155` |
| Whatever a config already states is **generated**, by a `command` tag that runs the project's renderer | `enforce = [{ command = ..., must_exit = 0 }]` | `src/dkify/tags/check.py:110` |
| A hand edit of generated lines fails `dkify check` | `tags` leg, `N pass, M fail, K skip` | `src/dkify/check.py:86` |
| A change to a node's cited code without touching the node fails | `model` leg, `<id>: its cited code changed (<source>) but <path> did not` | `src/dkify/ground.py:93` |
| `INDEX.md` is machine-written | `dkify model render` → `rewrote .dk/model/INDEX.md` / `INDEX.md is current` | `src/dkify/ground.py:137-138` |
| Two open specs citing one node are reported, naming both features and branches | warning in the `model` row, `[model: <id>] is cited by … on … and by … on …` | `src/dkify/ground.py:100,107` |
| `dkify model show <area>` names the spec that last changed each node and the code it cites | `id  [last]  spec: … cites: … tests: …`, then `N node(s)` | `src/dkify/ground.py:144-145` |

The sign-off is about whether that mechanism survives contact with a real
repository whose model was kept by hand — not about dkify's own tests, which are
green on this head.

## 2. Which run proves it

One run, on 2026-10-27, recorded in
`.dk/specs/742-product-model/research/real-repo-proof.md` (114 lines, added by PR
**#928**, branch `742-t017-real-repo-proof`):

| Fact | Value |
|---|---|
| Subject | a scratch clone of the private repository behind #711's example, outside dkify and outside its real checkout |
| dkify | branch base `aac4d8c5` (= `origin/main`, 2026-10-26 21:27 -0500), version string `dkify 3.10.1`, `uv run --frozen` |
| Isolation | `DKIFY_HOME` pointed at an empty scratch directory; the clone's push URL set to a dead value; nothing pushed, no branch, no fetch |
| Output | counts, exit codes and dkify's printed strings only; 390-name grep run over the note before saving |
| Sign-off quote | "Yes, names removed", recorded in the PR #928 description ("I signed it off on 27 Oct with 'Yes, names removed'"), not in a review |
| CI on the PR head | attribution, build, test 3.12, 3.13, 3.14, 3.15 — all `pass` (run 40507672744) |
| Where it is | open, `MERGEABLE`, `reviewDecision: REVIEW_REQUIRED`, `mergeStateStatus: BLOCKED`; **not on `main`** |

So the evidence exists. It is one PR away from the tree, and it is the only
artifact; `git ls-tree origin/main .dk/specs/742-product-model/research/` does not
list it.

## 3. The run's commands and output

Transcribed from the note (that is the record; I did not re-run these — see §5 for
what I did re-run):

### 3.1 Setup on a 3.x project

| Command | Exit | Printed |
|---|---|---|
| `dkify init --agents claude` (clone as it stands) | 2 | `has a dkify 3.x install (.dk/manifest.json): migrate it first, see UPGRADING.md (…)` |
| same, after `git rm .dk/manifest.json` | 0 | `dkify 3.10.1: <project> ready for claude — 29 files, 0.22s` |
| `dkify check` after init | 1 | `FAIL sync renders drifted: run dkify sync: AGENTS.md` |
| `dkify sync` | 0 | `1 file(s) changed; 1 kept (see warnings)` |
| `dkify check` | 0 | every leg passes |

### 3.2 The renderer and the `command` tag

`scripts/model/jobs.py` (~40 lines), tag written into `.dk/config.toml`:

```toml
[tags.MODELGEN]
severity = "error"
enforce = [{ command = "python3 scripts/model/jobs.py --check", must_exit = 0 }]
```

| Command | Exit | Result |
|---|---|---|
| `python3 scripts/model/jobs.py` | 0 | 22 rows written: 19 `yes`, 3 `no`, 15 `command`, 7 `agent`, 5 with a channel (all `#channel-a`) |
| `python3 scripts/model/jobs.py --check` | 0 | nothing printed |
| `dkify model render` | 0 | `rewrote .dk/model/INDEX.md`, then `INDEX.md is current` |
| `dkify check` | 0 | `PASS` on config, sync, tags (`1 pass, 0 fail, 0 skip`), graph (`4 feature(s)`), harness, model |

### 3.3 Generated inventory vs the hand-kept one

| Comparison | Count |
|---|---|
| job names in both | 22 |
| only in the hand-kept table / only in the generated table | 0 / 0 |
| enabled (or held) match | 22 of 22 |
| schedule match (`every 4h` ↔ `every 240 min`) | 22 of 22 |
| delivery match | 22 of 22 |
| timeout match | 22 of 22 |
| match on all four | 22 of 22 |

### 3.4 Drift, hand edit, contradiction

| Case | Exit | Printed |
|---|---|---|
| committed hand edit of one inventory cell | 1 | `FAIL tags 0 pass, 1 fail, 0 skip`; `dkify check: FAIL — tags`; renderer `--check` exit 1, then 0 after re-render |
| committed config change, node untouched | 1 | `FAIL model jobs/inventory: its cited code changed (<scheduler config>) but .dk/model/jobs/inventory.md did not` |
| same, after the renderer | 0 | `dkify check: pass` |
| commit to code `jobs/job-c` cites | 1 | `FAIL model jobs/job-c: its cited code changed (<job-c script>) but .dk/model/jobs/job-c.md did not` |
| commit to code no node cites | 0 | `dkify check: pass` |
| two branches citing one node | 0 | `PASS model [model: jobs/job-c] is cited by <feature-2> on <feature-2> and by <feature-1> on <feature-1>`, `dkify check: pass`; `--json` carries 2 `warnings`, `ok: true` |
| same, from a detached checkout / remote-tracking ref | 0 | the same two warnings, `on HEAD` and `on origin/<feature-1>` respectively |
| a spec that cites nothing | 0 | `PASS model`, no warning |

`dkify model show` after `<feature-3>` changed a node:
`jobs/job-c  [<commit>  <subject>]  spec: <feature-3>  cites: <job-c script>  tests: -`,
`jobs/inventory … spec: not recorded`, exit 0, `2 node(s)`.

### 3.5 What the run records as **not run**

- `/dk-model init` seeding: the project has no `.dk/ground/`;
  `dkify ground status` → `no .dk/ground/: nothing to check`, exit 3. T017 makes it
  conditional ("if it has any"), so this is compliant, not missing.
- `**Tests**:` resolution (SC-006): neither node declares an invariant test, so
  that leg of SC-006 is not exercised by this run.

## 4. The row and the spec that record it

| Artifact | On `main` (aac4d8c5) | In PR #928 |
|---|---|---|
| `.dk/specs/742-product-model/tasks.md` | line 69, `- [ ] ⏸ T017 (deferred — operator-sign-off …)` | `- [x] T017 (signed off by Philipp 2026-10-27: "Yes, names removed"; run on a scratch clone, nothing pushed to the private repo)` |
| `.dk/specs/742-product-model/research/real-repo-proof.md` | absent | added, 114 lines |
| `.dk/specs/742-product-model/spec.md:180-185` | SC-001 … SC-006, unchanged | — |

Every acceptance condition in #857 maps onto that note:

| #857 condition | Note |
|---|---|
| counts, exit codes and printed strings, renderer with a `command` tag | §3.2 above, note "The renderer and the `command` tag" |
| 22 of 22 on enabled, schedule, delivery, timeout | note "The generated inventory against the hand-kept one" |
| hand edit and config change without its node → exit 1, pass after re-render | note "Hand edit and drift (SC-001, SC-004)" |
| two feature branches citing one node → warning naming both | note "Two open specs citing the same node (SC-002)" |
| no name/path/job/channel/feature/person/commit id; 390-name grep, 0 matches | note "Names grep (SC-002, SC-005)" |
| `dkify model show` names each node's spec and cited code | note "`dkify model show` (SC-003)" |
| only the note and the T017 row change; dkify gates green on the merged head | PR #928 `--stat`: 114 + 1/-1, no `src/dkify` change; CI all `pass` |

## 5. What I re-ran today (2026-10-30), and its output

Every claim below was re-derived from two read-only sources: the private
repository's `origin/main` (read-only clone; nothing pushed, no branch created) and
`dkify` at `aac4d8c5`. Commands and outputs are as run.

### 5.1 The run's "project before the run" table

```
$ git show origin/main:<scheduler config> | python3 -c '…'
jobs: 22
retired: 6
enabled: Counter({True: 19, False: 3})
payload kinds: Counter({'command': 15, 'agentTurn': 7})
schedule kinds: Counter({'cron': 20, 'every': 2})
delivery modes: Counter({'none': 17, 'announce': 5})
jobs with stagger/grace in schedule: 1
```

```
distinct announce targets: 1  all same: True
none delivery key shapes: Counter({('channel','mode'): 12, ('mode',): 5})
channels in config: 2
retired entries: 6   named in the hand-kept document: 6
```

```
hand-kept inventory table rows: 22
.dk/specs/ feature dirs on origin/main: 4   specs citing [model: …]: 0
.dk/config.yaml present, .dk/config.toml absent, .dk/ground/ absent
.dk/manifest.json: {'dkify_version': '2.0.0', 'entries': 118, 'schema': 1, 'tombstones': 0}
```

Every figure in the note's "project before the run" table reproduces exactly.

### 5.2 The 22-of-22 inventory comparison

The renderer itself is not committed anywhere (it lived in the scratch clone), so
the note's own generated table cannot be regenerated from the repo. The comparison
it makes can be, because both inputs are in the repository — the hand-kept table in
the docs and the scheduler config. Parsing the hand table's four columns
(`Enabled`, `Schedule`, `Delivery`, `Timeout (s)`) and comparing them to
the scheduler config gives:

```
table rows: 22   parsed names: 22   names in both: 22
only hand: 0     only gen: 0
enabled 22/22  schedule 22/22  delivery 22/22  timeout 22/22  all 22/22
```

(`everyMs` 14400000 → `every 4h`, 3600000 → `every 1h`; a delivery cell of
`announce (never silent)` counts as `announce`.) This is the same result the note
reports, reached from the two source artifacts instead of from the renderer, so the
central SC-005 comparison holds even though the renderer is not part of the
evidence. The whole script, so it can be re-run exactly (no name is printed):

```python
# run inside the read-only clone; <hand-kept inventory> is that document's path
import json, re, subprocess
git = lambda p: subprocess.run(["git", "show", p], capture_output=True, text=True).stdout
doc = git("origin/main:docs/<hand-kept inventory>.md")
cfg = json.loads(git("origin/main:<scheduler config>"))
jobs = {j["name"]: j for j in cfg["jobs"]}
rows = [l for l in doc.splitlines() if l.startswith("|")][2:]
counts = [0, 0, 0, 0]  # enabled, schedule, delivery, timeout
for r in rows:
    c = [x.strip() for x in r.strip("|").split("|")]
    j = jobs[c[0].strip("`")]
    s = j["schedule"]
    if s["kind"] == "cron":
        ok_s = c[2].strip("`") == s["expr"]
    else:
        n, unit = re.match(r"every\s+(\d+)\s*([hm])", c[2].strip("`")).groups()
        ok_s = s["everyMs"] // 60000 == int(n) * (60 if unit == "h" else 1)
    ok = [(c[1] == "yes") == bool(j["enabled"]), ok_s,
          ("announce" in c[3]) == (j["delivery"]["mode"] == "announce"),
          str(j["payload"]["timeoutSeconds"]) == c[4]]
    counts = [a + b for a, b in zip(counts, ok)]
print(len(rows), counts)
```

```
$ python3 t017-compare.py
22 [22, 22, 22, 22]
```

### 5.3 The name grep (SC-002, SC-005)

The note's 390-name list was kept outside the repository and is not in the PR, so I
rebuilt an equivalent list from the private repository's `origin/main` at run time:
all 22 job names, the 6 retired names, channel keys, ids and names, the three
people records (name, chat id, code-host login), the 4 feature directory names,
remote branch names, file stems under `.dk/specs/`, `docs/` and `config/`, the
repository's name, and 300 commit ids — 408 tokens, trimmed to 404 after removing
`spec`, `README`, `origin` and `main`, which occur in every document.

```
$ grep -F -i -f <list> .dk/specs/742-product-model/research/real-repo-proof.md | wc -l
0
```

Four further literals, checked because they would be the likeliest leak:
`<repository name>` 0, `<scheduler config file name>` 0, the hand-kept document's
name 0, `<a job name>` 0. `channel-` occurs 4 times, all of them the alias
`channel-a`/`channel-b`; the single `/home` occurrence is the note's own sentence
saying it contains none.

Conclusion: the note carries no name of the private repository. The SC-002/SC-005
redaction requirement is met, verified independently of the note's own claim.

### 5.4 Every printed string in the note exists in the shipped code

Each distinct string is a format string at `aac4d8c5`, so the quoted output is
consistent with the binary that ran:

```
$ git grep -n "is cited by" origin/main -- src/dkify
origin/main:src/dkify/ground.py:100:    warns += [f"[model: {i}] is cited by {f} on {paths.current_branch(project) or 'HEAD'} and by {other} on {paths.current_branch(project) or 'HEAD'}"
origin/main:src/dkify/ground.py:107:        warns += [f"[model: {i}] is cited by {f} on {paths.current_branch(project) or 'HEAD'} and by {feat} on {ref}"]

$ git grep -n "its cited code changed" origin/main -- src/dkify
origin/main:src/dkify/ground.py:93:            fails.append(f"{nid}: its cited code changed ({', '.join(hit)}) but {n['path']} did not")

$ git grep -n "is current" origin/main -- src/dkify
origin/main:src/dkify/ground.py:138:        emit.result({"stale": new != old, "check": args.check}, "INDEX.md " + ("is stale or hand-edited" if new != old else "is current"))

$ git grep -n "rewrote" origin/main -- src/dkify
origin/main:src/dkify/ground.py:137:            emit.event("model_render", "rewrote .dk/model/INDEX.md", path=str(model / "INDEX.md"))

$ git grep -n "spec: " origin/main -- src/dkify
origin/main:src/dkify/ground.py:144:    emit.result({"nodes": rows}, "\n".join([*(f"{r['id']}  [{r['last']}]  spec: {r['spec'] or 'not recorded'}  cites: {', '.join(r['cites']) or '-'}  tests: " …

$ git grep -n "node(s)" origin/main -- src/dkify
origin/main:src/dkify/ground.py:145:  … f"{len(rows)} node(s)"]))
```

with `f"{counts['PASS']} pass, {counts['FAIL']} fail, {counts['SKIP']} skip"`
(`src/dkify/check.py:86`), `f"{len(names)} feature(s)"` (`check.py:129`) and
`"dkify check: " + ("FAIL — …" | "pass")` (`check.py:259`). The `3.x` refusal and
the `ready for` success line are at `src/dkify/paths.py:75` and
`src/dkify/scaffold.py:427`.

## 6. What the sign-off is attesting to

Signing off says: *the product model works on the private repository, and this note
is an honest, name-free record of the run.* Per #857's acceptance list:

| #857 acceptance | Verdict |
|---|---|
| merged tree contains the note and the ticked T017 row, no `src/dkify` change | **not yet** — on `main` the note is absent and the row is unchecked; PR #928 has both, no code change |
| counts, exit codes and printed strings for renderer+`command` tag, 22/22, drift exit 1, two-branch warning | **met by the note**; the 22/22 and the "before the run" counts re-derived today (§5.1, §5.2) |
| no name/path/job/channel/feature/person/commit id; 390-name grep, 0 matches | **met**; independently re-grepped with a 404-token list, 0 hits (§5.3) |
| `dkify model show` names each node's spec and cited code | **met by the note**; format confirmed in code (§5.4) |
| the only changes are the note and the T017 row; gates green on the merged head | **met** on PR #928 (2 files, CI all `pass`); not on `main` |

Two of those are met only by the note's own word (§3.2–§3.4 need the private
clone). Everything arithmetic in it reproduces from the repository, and the
redaction claim — the one that cannot be taken on trust — was re-checked
independently in §5.3. The one thing that no artifact carries is a signature given
*after* the evidence existed; see §7.1.

## 7. What is still missing before a signature means what it says

1. **The existing sign-off is authorisation to run, not acceptance of the result.**
   The commit order says it plainly: `2da3519e` at 2026-10-27 09:35 +0100 is titled
   "T017 signed off; run it on a scratch clone" and unblocks the row, and the
   evidence lands in `03fe0701` at 13:43 +0100 the same day. So "Yes, names removed"
   was permission to start, given before any result existed. #857 asks the owner to
   sign off *the evidence*; nothing in the repository or the PR records that
   second signature. It is the one thing this pack cannot produce.
2. **There is no review.** `reviewDecision: REVIEW_REQUIRED`, `mergeStateStatus:
   BLOCKED`; the quote lives in the PR description written by the PR's own author.
   A signature a reader can rely on belongs in a review on #928 (or in #857), not in
   the author's prose — and a self-approval would not unblock the merge either.
3. **The run is not reproducible from the PR.** `scripts/model/jobs.py` (the
   renderer) and the 390-name list live only in the scratch clone; neither is in
   #928. A reviewer cannot re-run §3.2–§3.4, only §5.1/§5.2, which is what this pack
   does. Committing the ~40-line renderer beside the note would close this and leak
   nothing — the fixture's `research/model-fixture/scripts/model/jobs.py` is a
   41-line renderer for the identical table (job, enabled, schedule, runs as, posts
   to, timeout) and names no job.
4. **SC-006 is not covered by T017, and the note files it under "What did not
   run".** That is honest but easy to misread as a gap in the run. #857 makes
   `**Tests**:` resolution a non-goal for this ticket, so the note should say
   "out of T017's scope", and the row's tick should not be read as SC-006 evidence.
   `/dk-model init` seeding is different: T017 says "if it has any", the project has
   no `.dk/ground/`, and `dkify ground status` exit 3 is the recorded proof — that
   one is fully satisfied.
5. **The `dkify init` workaround needs an answer with the signature.** Refusing a
   3.x project (exit 2) is the honest failure; the run got past it with
   `git rm .dk/manifest.json`, which is a migration shortcut, and the PR's
   "Findings for review" raises it without a decision. Either the shortcut is
   acceptable for a scratch clone (it changes nothing in the private repository, so
   it probably is) or the run must be re-made with `dkify upgrade`. That is a
   one-line decision and it belongs in the same sign-off.

## 8. If the run is to be redone, exactly this run produces it

For a fresh sign-off — or to replace the missing renderer — with nothing written to
the private repository:

```bash
# 0. shorthand: dkify pinned at the recorded base, run from anywhere
DK="uv run --frozen --project /path/to/dkify-checkout dkify"
(cd /path/to/dkify-checkout && git switch --detach aac4d8c5)   # dkify 3.10.1
export DKIFY_HOME=$(mktemp -d)                                  # nothing on the machine changes

# 1. scratch clone outside dkify, with nothing to push to
gh repo clone <private repo> /tmp/t017-clone && cd /tmp/t017-clone
git remote set-url --push origin /nonexistent
git switch -c t017 origin/HEAD                                  # never the default branch itself

# 2. the migration step the recorded run used (see §7.5 — the one decision to make)
git rm .dk/manifest.json && git commit -m "scratch: drop the 3.x install record"
$DK init --agents claude      # expect exit 0, "dkify 3.10.1: … ready for claude — 29 files"
$DK sync                      # expect "1 file(s) changed; 1 kept"
$DK check                     # expect exit 0

# 3. the renderer: the fixture's, pointed at this project's two configs
mkdir -p scripts/model && cp <fixture>/scripts/model/jobs.py scripts/model/jobs.py
#    edit its two config paths and the inventory node's markers; add the tag block from §3.2
python3 scripts/model/jobs.py                                 # exit 0, 22 rows written
python3 scripts/model/jobs.py --check                         # exit 0, nothing printed
$DK model render                                              # "rewrote .dk/model/INDEX.md", then "is current"
$DK check                                                     # exit 0; tags "1 pass, 0 fail, 0 skip"

# 4. the comparison — no private access needed beyond the clone, counts only
python3 /tmp/t017-compare.py     # §5.2's script: enabled/schedule/delivery/timeout, "all 22/22"

# 5. the contradiction: two local branches with a spec each, both citing one node
$DK check                        # exit 0 with two "[model: …] is cited by … and by …" warnings
$DK --json check | python3 -c 'import json,sys; d=json.load(sys.stdin); print(len(d["warnings"]), d["ok"])'

# 6. before saving the note: the name grep
grep -F -i -f /tmp/t017-names.txt <note> | wc -l               # expect 0
```

If step 3 is answered "migrate, do not delete the install record", the run's
workaround is replaced by `dkify upgrade` and the note must be re-made; that answer
is the owner's, and it is the only open question in T017's execution.
