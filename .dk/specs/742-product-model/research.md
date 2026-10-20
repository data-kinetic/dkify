# Research: 742-product-model

Re-scoped on 2026-10-20 against v3.9.0 (origin/main 36690320). The first plan's research (R1–R12, on base 07e8476b) is in this file's history at 041fb22f. R8 says which of its findings v3.9 superseded and which still hold.

## R1 — What v3.9 already does for #711

**Question**: which of #711's asks and Done-when bullets does v3.9.0 meet, and where?

v3.9's model is 005's T015 (`4d7415b4`, "Implement commit-anchored grounding notes … and the product model"), merged in `c9ff7d3d` (#746). 005's FR-029 scopes it: "`.dk/model/` nodes cite code paths; `dkify model init|render|show` manage them, and `dkify check` reports a node whose cited code changed without the node, and two open branches that change the same node (`#711`)". `CHANGELOG.md:11` calls it "first step", and `capabilities.toml:946` says "the rest of both is follow-up work". #711 is still open.

| #711 | v3.9 code | Test |
|---|---|---|
| Ask 1, generated from sources | `INDEX.md` from the nodes (`ground.py:79-85`, `:133-140`); nothing generated from project configuration | `test_ground_model.py:87-101` |
| Ask 2, small nodes, stable ids | `.dk/model/<area>/<name>.md`, id `<area>/<name>` (`:8-12`, `:73-76`) | `:147-154` |
| Ask 2, invariants cite tests, checked | `**Tests**:` read (`:75`), shown (`:143-144`), never checked | none |
| Ask 3, specs cite nodes | `[model: <area>/<name>]` (`:10`, `:102`) | `:127-144` |
| Ask 3, check fails a PR changing a node's code without it | drift since the merge-base with the default branch, or in the working tree (`:95-99`, `tags.py:245-256`) | `:108-124` |
| Ask 4, two open specs on any branch | local and remote-tracking refs whose last part is `NNN-*`, against the active feature's spec, offline (`:100-109`) | `:127-144` |
| Ask 5, seeding by an agent pass | `model init` writes a README, an example node and `INDEX.md` (`:118-129`) | `:87-91` |
| Done-when 3, show with the spec | the last commit's `%h %s` (`:141-145`) | `:147-154` |

**Gaps found by reading, then probed** (R2):
1. `**Tests**:` is never checked.
2. In CI, `actions/checkout` checks out a detached merge ref. `features.active` returns None there (`features.py:33-46`: no branch, and `.dk/runs/active-feature` is gitignored), so `ids` is empty and the overlap scan never runs.
3. `\[model:\s*([\w./-]+)\]` also matches `[model:mid]`, a tasks.md lane marker (`tasks.py:28`). Two specs that quote lane markers warn about each other over a node named `mid`.
4. `show` names a commit, not a spec.
5. Configuration-generated sections, and the agent seeding pass, do not exist.

Not gaps, by design: v3.9's drift rule needs no commit anchor, so the first plan's squash-merge and shallow-clone handling (its R2) has nothing to protect. The overlap warning fires for any shared citation, which includes the first plan's "changes" and "relies on".

Noted for Nick, not changed here: in a clone that lacks the default branch, `tags.changed_files` falls back to the working tree (`tags.py:248-255`), so the drift rule passes with nothing compared. dkify's CI template fetches full history (`templates/github-ci.yml:32`), so its own path is safe. The `tags` leg shares this behaviour.

## R2 — The prototype of T020, and its probes

**Question**: what is the smallest change to v3.9 that closes gaps 1–4, and what does it cost?

**Prototype** (a scratch copy of `src/dkify`, run with `PYTHONPATH` ahead of the editable install; not committed):

```diff
@@ -25 +25,2 @@
 START, END = "<!-- dk:generated:start -->", "<!-- dk:generated:end -->"
+CITE = re.compile(r"\[model:\s*([\w.-]+/[\w./-]+)\]")  # a node id has a slash: `[model:mid]` is a task lane
@@ findings, after the drift finding (:99)
+        fails += [f"{nid}: **Tests** names {t}, which is not there" for t in n["tests"]
+                  if not (f := project / t.split("::")[0]).is_file() or t.partition("::")[2] not in f.read_text(errors="replace")]
-    mine = features.active(project)
-    spec = project / ".dk" / "specs" / str(mine) / "spec.md"
-    ids = set(re.findall(r"\[model:\s*([\w./-]+)\]", spec.read_text(errors="replace"))) if mine and spec.is_file() else set()
+    # the active feature, and every feature whose spec this change touches (CI checks out a detached merge ref)
+    mine = {features.active(project)} | {c.split("/")[2] for c in changed if re.match(r"\.dk/specs/[^/]+/", c)}
+    ids = {i: f for f in sorted(filter(None, mine)) if (s := project / ".dk" / "specs" / f / "spec.md").is_file()
+           for i in CITE.findall(s.read_text(errors="replace"))}
@@ the ref loop
-        if sym or not re.fullmatch(r"\d{3}-[\w.-]+", feat := ref.rsplit("/", 1)[-1]) or feat == mine:
+        if sym or not re.fullmatch(r"\d{3}-[\w.-]+", feat := ref.rsplit("/", 1)[-1]) or feat in mine:
-        theirs = set(re.findall(r"\[model:\s*([\w./-]+)\]", paths.git(project, "show", f"{ref}:.dk/specs/{feat}/spec.md") or ""))
-        warns += [f"[model: {i}] is cited by {mine} on {paths.current_branch(project) or 'HEAD'} and by {feat} on {ref}"
-                  for i in sorted(ids & theirs)]
+        theirs = set(CITE.findall(paths.git(project, "show", f"{ref}:.dk/specs/{feat}/spec.md") or ""))
+        warns += [f"[model: {i}] is cited by {ids[i]} on {paths.current_branch(project) or 'HEAD'} and by {feat} on {ref}"
+                  for i in sorted(ids.keys() & theirs)]
@@ cmd_model, show (:141-145)
-    rows = [{"id": i, **n, "last": (paths.git(project, "log", "-1", "--format=%h %s", "--", n["path"]) or "").strip() or "uncommitted"}
-            for i, n in nodes(project, args.area).items()]
+    rows = [{"id": i, **n, "last": log[0].strip() or "uncommitted",  # the last commit's files name the spec that made it
+             "spec": next((m[1] for p in log[1:] if (m := re.match(r"\.dk/specs/(\d{3}-[^/]+)/", p))), None)}
+            for i, n in nodes(project, args.area).items()
+            for log in [(paths.git(project, "log", "-1", "--format=%h %s", "--name-only", "--full-diff", "--", n["path"]) or "\n").split("\n")]]
     (and the human line gains `spec: {r['spec'] or 'not recorded'}` after the commit)
```

**Measured**: `ground.py` goes from 137 to 143 non-blank lines (+6). `ruff check` passes. `tests/unit/test_ground_model.py` passes unchanged (5 tests).

**Probes** (a scratch test file, three tests on temporary repositories):
- `**Tests**:` naming a missing file, then a file without the test, then the real test → v3.9: no finding (red); prototype: one finding, one finding, none.
- two `NNN-*` branches whose specs cite `[model: jobs/digest]` and quote `[model:mid]`, checked from a detached checkout of one → v3.9: no warning (red); prototype: exactly one warning, naming `jobs/digest`, `HEAD` and the other branch, and none about `mid`.
- a node committed together with `.dk/specs/004-digest/tasks.md`, another committed alone → v3.9: `KeyError: 'spec'` (red); prototype: `004-digest` and null.

**Why `--full-diff`**: with a pathspec, `--name-only` lists only the matching paths; `--full-diff` lists every file of the commits the pathspec selected, in the same one call. A `dkify task verify` commit includes its row's tick in `.dk/specs/<feature>/tasks.md` (as in `4d7415b4`'s own stat), and a squash merge of a feature's PR includes its spec folder. So the commit that last changed a node names the feature that changed it, with no extra call.

## R3 — Lines generated from configuration: dkify or the project?

**Question**: how does a node hold lines rendered from configuration (Ask 1), with a hand edit reported (Done-when 4)?

**Options**:
- **A. dkify renders.** A section `<!-- dk:render <command> -->` … `<!-- dk:render:end <digest> -->`. `dkify model render` runs each command (`proc.run`, 120 s) and writes the output and its digest. The leg reports a body that does not match its digest, and runs no command. Prototyped: `hashlib` import, the pattern, the digest, an `edited` flag in `nodes`, the finding, a `_render` helper and the render branch came to **+24** lines before trimming. The trimmed estimate is **about 17**.
- **B. The project renders; a tag checks** (chosen). The renderer is the project's own script, and it rewrites the lines between its own markers. Its `--check` mode exits 1 on a difference. The node cites the configuration and the renderer. A `command` tag runs the check. **0 core lines.**

**Proof of B** on the reduced fixture with the R2 prototype, through `python -m dkify check`:
- clean copy: `PASS tags`, `PASS model`;
- a commit to `src/job_a.py`: `FAIL model  jobs/job-a: its cited code changed (src/job_a.py) but .dk/model/jobs/job-a.md did not`;
- one inventory cell edited by hand: `FAIL tags  0 pass, 1 fail`;
- `config/jobs.json` changed and committed, not rendered: `FAIL tags` and `FAIL model  jobs/inventory: its cited code changed (config/jobs.json) …`; after the renderer and a commit, both pass;
- two branches whose specs cite `jobs/job-b` and quote `[model:mid]`: one warning naming both, from the branch and from a detached checkout; nothing about `mid`;
- `dkify model show jobs`: `spec: 001-job-inventory` for the nodes that the first feature's commit holds, and `spec: not recorded` after a render commit that touched no spec folder.

**Rationale**: the tag mechanism exists, runs in `dkify check`, and fails closed (`tags.py:1-25`). The core budget has 25 lines for five features and #792 (plan.md, Core budget). B meets Done-when 4 and Ask 1's intent: configuration is the source, a command regenerates, and a hand edit fails the check. What it gives up is the name `dkify model render` as the regenerating command, and a renderer the project writes once per kind of configuration.

**If the budget gets room**: A is the alternative on file. It would add `dk:render` handling to `ground.py` and keep the fixture's renderer as the command it runs.

## R4 — The lane-marker citation

**Question**: is `[model:mid]` in a spec a real risk?

`tasks.py:28` defines `MODEL = re.compile(r"\[model:(?P<v>[A-Za-z0-9_.\-]+)\]")`, the lane marker. v3.9's citation pattern `\[model:\s*([\w./-]+)\]` matches the same text. A spec that quotes a lane (dkify's own specs do: this one, 005's) cites a node named `mid`. In a project with a model, two such specs on two branches warn about each other. Requiring a slash costs nothing: node ids are `<area>/<name>` by construction (`ground.py:74`).

## R5 — `/dk-model` is a command body, not core

Carried from the first plan's R8, adjusted to v3.9's commands. Decision D-20261020-dk-model-command-body.
- A new body, `share/commands/dk-model.md`, carries `init` and `update`. Core gives it v3.9's `dkify model init|render|show`, `dkify --json ground status` and `dkify --json check`.
- `init`: `dkify model init` when `.dk/model/` is missing; read `dkify --json ground status`; re-check each stale or unverifiable fact against the code; draft one node per user-visible behaviour with `**Cites**:` and `**Tests**:`; `dkify model render`; `dkify --json check`; commit nothing; print the review list. It adds only areas that have no folder.
- `update <area>/<name>…`: after the code is committed, read the node against it; edit it; `dkify model render`; commit the node.
- It also teaches the generated-lines pattern of R3.
- The AGENTS block gains one line. It is about 5.2 KB here against `AGENTS_BLOCK_BYTES = 8 * 1024` (`tests/acceptance/test_budgets.py:26`).
- `dk-model` joins `validate.CORE_COMMANDS` (`validate.py:465-469`) on an existing line, so no core line is added, and `test_bodies_exist` (`tests/unit/test_skill_lint.py:63-70`).
- The skill lint's `CLI` map gains `"model": {"init", "render", "show"}` and `"ground": {"status"}` (`test_skill_lint.py:19-41`); `KNOWN_DK_PREFIXES` gains `.dk/model/` and `.dk/ground/` (`:51`). 741 may add `"ground"` too: keep both.
- Codex allows `dkify model show` with and without `--json` (it only reads). `init` and `render` write, so they keep the prompt.

**Rationale**: dkify's rule is that the agent does the work and dkify reports and verifies. A pass that runs once per project and needs judgement is a body, not core.

## R6 — The guidance bodies and their sizes

Byte sizes on origin/main against `MAX_BYTES = 9 * 1024` (`test_skill_lint.py:16`): `dk-specify` 2,741, `dk-plan` 3,809, `dk-tasks` 4,114, `dk-analyze` 5,719, `dk-stage` 5,928. Each edit is one to three sentences, under 500 bytes, and starts with "With `.dk/model/`":
- `dk-specify`, step 4 (`dk-specify.md:20`): cite each node the feature changes or relies on as `[model: <area>/<name>]`, or write "no product change"; run `dkify --json check` and reconcile each `model` warning by reading the other spec, and say what was reconciled under Assumptions.
- `dk-plan`, step 3 (`dk-plan.md:15`): read `dkify model show <area>` for the cited nodes as the current behaviour.
- `dk-tasks`, step 6 (`dk-tasks.md:31`): a feature that changes nodes ends with a `[kind:docs]` row that runs `/dk-model update` for them, after the code rows, declaring each node file and `.dk/model/INDEX.md`.
- `dk-stage`, init step 2 (`dk-stage.md:25`): a stage whose code changes a node's cited code also takes that node's update row, because its exit runs `dkify check`.
- `dk-analyze`, step 2 or 4 (`dk-analyze.md:14`, `:24`): the `model` leg of `dkify --json check` (each failure a high, each warning a medium) and each cited id that `dkify --json model show` does not list (a medium), with `"source": "model"`.
- `templates/spec.md`, under the header (`:3-4`): `<!-- With .dk/model/: cite each node this feature changes or relies on as [model: <area>/<name>], or write "no product change". -->`. The placeholder is not a citation: `<area>` does not match the pattern.

A lint test holds each mention, with a planted body that lacks it.

## R7 — The reduced fixture

Carried from the first plan's R10, re-shaped on 2026-10-20 to v3.9's node format (`research/model-fixture/README.md`). It keeps the example's counts: 22 jobs, 19 enabled, 6 removed, 20 cron and 2 interval with one jittered, 15 command and 7 agent, reports 5 post, 5 off and 12 off with a default target, 2 channels. Every name is neutral. What changed:
- three node files under `model/jobs/` replace the area file;
- the grounding notes use v3.9's grammar (`- <fact> [src: <paths> @ <sha>]`, `ground.py:3-6`);
- the renderer writes the inventory's lines in place and has `--check`;
- `dk-config.toml` holds the `MODELGEN` tag;
- the two finished specs cite nodes in the text.

Checked on 2026-10-20: `python3 scripts/model/jobs.py --check` exits 0 on the fixture, `sh tests/jobs.sh` passes, and the R3 proof ran on it.

## R8 — What the first plan found that v3.9 superseded

| First plan | Status |
|---|---|
| R1 node format: area files, `## <id>: <claim>`, 741's grammar | superseded: v3.9's file per node (`ground.py:8-12`) |
| R2 staleness after a squash merge and in a shallow clone (digests, `ground.pin`) | superseded: v3.9's rule has no commit anchor (`ground.py:95-99`) |
| R3 render in the start marker, digest in the end marker | replaced by R3 option B; option A is kept on file |
| R4 invariant ids traced by 740's `check.trace` | replaced by `**Tests**:` resolution (R2) |
| R5 the `**Product model**:` spec line and its rules | superseded by v3.9's citation; the rules are cut (spec FR-008) |
| R6 the scan of every branch tip through `features.spec_trees` | superseded by v3.9's ref loop (`ground.py:103-109`); branches not named like a feature are cut (spec FR-010) |
| R7 `check.model` levels | cut (spec FR-011) |
| R8 `/dk-model` as a body | kept, as R5 |
| R9 body sizes | kept, as R6 |
| R10 the fixture | kept, re-shaped, as R7 |
| R11 fit with 739, 740, 741, 678 and 743 | moot: not stacked; keep-both merges only |
| R12 core lines, about +220 | replaced by R2: +6 |
