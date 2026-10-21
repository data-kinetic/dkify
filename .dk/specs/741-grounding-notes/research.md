# Research: 741-grounding-notes

R1–R10 were written at `07e8476b` (PR #750's head), and their line numbers are at that commit. R11 re-scopes the feature against dkify 3.9.0 (`origin/main` 36690320) and says which of R1–R10 still hold. Spikes ran in throwaway repositories under the session scratchpad on 2026-10-20 with git 2.51.0; nothing in this repository was changed by them.

## R1 — The fact format

**Decision**: one markdown file per area, `.dk/ground/<area>.md`. A fact is a level-2 heading `## <id>: <claim>`, optional prose, then one or more one-line source lines:

```
Sources: `src/scheduler/jobs.py#update`, `config/jobs.json` @ 5e1f0c2 (digest 1a2b3c4d5e6f) — read on feature 004
Proof: `tests/fixtures/tracker/comment-rpc.json` @ 9b7d3a1 — probe: a comment on a scratch card (T004)
```

The grammar was in the first `contracts/note-format.md` (the first plan's D-2026-10-20-ground-note-format, dropped in R11 for v3.9's format).

**Rationale**:
- It is written by hand, by an agent or a person, from a template (`templates/ground.md`), so it must be plain markdown with no generated part except the digest that `dkify ground pin` adds.
- Core parses it with two regular expressions: the fact heading and the source line. Everything else is prose.
- A heading per fact gives each fact a stable id, so a brief and a spec can cite `<area>/<id>` instead of restating it (#710: "a brief cites the notes").
- One source line per citation keeps a re-verified fact a one-line diff.
- `Sources` and `Proof` share one grammar and one staleness rule. The label only says which kind of evidence it is, as the issue distinguishes code from "the probe or fixture that proved it".

**Alternatives considered**:
- YAML front matter per fact, or a JSON sidecar beside each note: two things to keep in step, and the half a person reads carries no state.
- HTML comments holding the machine part (`<!-- ground: … -->`): invisible to a person reading the rendered note, who then cannot see what a fact rests on.
- One file per fact: hundreds of files per repository, and no place for an area's overview prose.

## R2 — Staleness as two git calls

**Question**: #710 states the rule as `git diff --quiet <commit> HEAD -- <its paths>`. Run per fact, that is one process per fact (or per distinct commit). Is there a cheaper exact equivalent?

**Decision**: one `git cat-file --batch-check`, fed for every source line the commit itself and `<commit>:<path>` and `HEAD:<path>` for each path, plus one `git --no-optional-locks status --porcelain -z --untracked-files=all -- <every cited path>` for uncommitted and untracked changes (D-2026-10-20-ground-staleness-rule).

**Rationale**: `git diff --quiet A B -- p` is true exactly when `A:p` and `B:p` name the same object, or both are absent. That holds for a directory too: `A:dir/` is a tree object whose id changes when anything under it changes. So comparing object ids from one batch is the issue's rule, for any number of facts.

The spike (`proto/ground_proto.py`, about 50 lines) ran these scenarios on a two-branch repository:

| Scenario | Result |
|---|---|
| file unchanged since the commit | fresh |
| file changed in a later commit | stale: `src/sched/cron.py changed since e8f7da2` |
| file moved (`git mv`) | stale: `src/other.py is gone at HEAD` |
| directory cited, a file under it changed | stale: `src/sched/ changed since e8f7da2` |
| fixture cited, uncommitted edit | stale: `tests/fx/rpc.json has uncommitted changes` |
| path that did not exist at the cited commit | invalid: `tests/fx/new.json is not at e8f7da2` |
| commit that does not exist | unknown: `commit deadbee is not in this clone` |
| fact with no source line | unsourced |
| `Sources: src/keep.py at HEAD` (malformed) | unsourced, plus `line 21: not … @ <commit>` |

Every run made exactly two git calls. On dkify's own repository, 200 facts of five paths each took 75 ms in total.

`--no-optional-locks` keeps `git status` from refreshing and writing the index, so a read never contends with another process's `index.lock`. A cited path that is untracked under a cited directory counts as a change: a new module in `src/scheduler/` can change behaviour.

**Alternatives considered**:
- `git diff --quiet <commit> HEAD -- <paths>` per commit: N processes, and it does not see uncommitted changes without a second diff per commit.
- `git diff --name-status <commit> -- <paths>` per commit (commit against the working tree): sees uncommitted changes, still N processes, and an untracked file under a cited directory is invisible to it.

## R3 — A squash merge orphans every commit a branch cites

**Question**: a fact is written on a feature branch and cites the commit the writer read at. What happens after the branch merges?

**Finding**: dkify's `main` is squash-merged. `git log origin/main --format='%h %p | %s'` shows single-parent pull-request commits (`f6212585 1008850b | chore(release): v3.8.1 (#703)`, `1008850b b8058a1d | fix(hooks): … (#673) (#700)`, …), and the repository allows squash merges (`gh api repos/data-kinetic/dkify`: `allow_squash_merge: true`). A branch commit never reaches `main`. The example repository in #710 merged its sibling pull request with a merge commit (two parents), so its branch commits do survive there; a repository can allow both, so the design must hold for either. A fresh clone of `main` after the branch is deleted does not hold it.

The spike: on branch `feat`, a fixture `tests/fx/new.json` was added and two facts cited it at the branch commit `7b86001`, one plain and one with a digest. After `git merge --squash feat` into `main`, a push, the branch's deletion and a fresh clone of `main`:
- the plain fact was `unknown` (`commit 7b86001 is not in this clone`);
- the pinned fact was `fresh`;
- after the fixture changed on `main`, the pinned fact was `stale` (`changed since its digest d056358d99df`).

A test must clone with `git clone --no-local` (or a `file://` URL). A plain clone of a local path copies the whole object store, unreachable objects included: in a third spike, the squash-orphaned branch commit was present in a plain local clone (`cat-file -t` said `commit`) and absent from a `--no-local` clone, as it is from a network clone.

**Decision**: `dkify ground pin` adds ` (digest <12 hex>)` to every source line whose commit is present and whose paths all exist at it. The digest is the first 12 hex of SHA-1 over the sorted lines `<path> <object id at the commit>`. When the commit is missing, the line is judged by recomputing the digest from HEAD's object ids. When the commit is present, the commit decides, as #710 states it.

**Rationale**: the digest records only what was at the cited commit, so pinning cannot make a stale fact fresh, and it needs no judgement: it is safe to run after every write. Asking writers to cite only default-branch commits fails for a fixture the branch itself adds: that path is not at any default-branch commit until the merge.

**Alternatives considered**:
- Cite only the base commit (`merge-base HEAD <default>`): fails for paths the branch adds, as above.
- No digest, and let facts go `unknown` after a merge: nearly every fact written during planning would expire on the day its feature merged.
- A digest only, no commit: loses the provenance #710 asks for ("the commit it was checked at") and makes a hand-written fact impossible without a tool.
- 12 hex characters: 48 bits. A collision between two contents of the same cited paths is not a realistic risk at the scale of one repository's notes; a longer digest only adds noise to the line.

## R4 — Per path, not per symbol

**Decision**: a symbol after a path (`#update`) is shown, but staleness is judged on the whole path.

**Rationale**: mapping a diff to a symbol needs a parser per language. Per-path judgement can only report a fact stale that is still true, which costs a re-check. It never reports fresh a fact whose code changed.

**Alternatives considered**: hunk headers from `git diff -U0` matched against the symbol name: unreliable (git's function-context heuristics), and one process per commit.

## R5 — Facts about external systems

**Decision**: `Proof:` cites a file in the repository: a test fixture holding a captured answer, the captured output of a probe, or the evidence file of the feature that ran the probe. A fact about an external system with no file behind it is `unsourced`.

**Rationale**: dkify can only tell when evidence changed if the evidence is in the repository. The issue's own examples have files: the tracker RPC's captured fixture, and T004's evidence on the scratch card.

**Limitation, stated in the template and in UPGRADING**: a fresh external fact means its evidence has not changed, not that the external system has not. A time-based expiry (`Re-check by:`) is possible later; #710 does not ask for it.

## R6 — Where notes live and how the existing gates treat them

**Finding**:
- The plan gate lets every path under `.dk/` through, except `.dk/specs/<feature>/…` past the pre-plan files (`src/dkify/hooks.py:489-503`; `.dk` at `:498`). A note can be written during `/dk-specify`, before any plan exists.
- `.dk/ground/` is not in `taskrun.PIPELINE_PATHS` (`src/dkify/taskrun.py:40-41`). So `task verify` treats a note a task writes as an ordinary task file and commits it on green (`owned()`, `taskrun.py:338-341`).
- 678's clean-tree check (`gates.py:643`) counts an uncommitted note as dirt, so `dkify gates run` does not record a full run then. That is right: the note is part of the head.
- `dkify init` and `sync` write nothing under `.dk/ground/`, and the default ignore list (`scaffold.py:527`) does not cover it, so notes are committed.
- `/dk-auto` commits only `.dk/specs/<feature>/` (`dk-auto.md:47`). It must add `.dk/ground/`. The same line also leaves the decision files that `/dk-plan` writes through `decisions.sh` (`.dk/memory/decisions/`, feature 677) uncommitted. That part is fixed in #749, where it was introduced (aafc3d25, T017 of 677-decision-files), and reaches this branch through #750; T008 checks that it has arrived and adds only `.dk/ground/`.

**Decision**: `.dk/ground/` stays an ordinary path (still true on v3.9, R11).

**Alternatives considered**: adding it to `PIPELINE_PATHS`: a note written during a task would then be the task's only when declared, and an undeclared one would be left uncommitted with no one told.

## R7 — Measuring the grounding cost

**Question**: what does the run log already record, and what is the smallest honest way to record "the tokens spent before the spec's first write"?

**Finding**:
- Task attempts carry `agent_session_id` from `CLAUDE_CODE_SESSION_ID` (`taskrun.py:581-582`), and 004's repository-only capture turns an attempt into a `task.usage` event from the session's transcript (`scripts/run_usage/capture.py:153-224`; D008, D009).
- The transcript reader already does the hard parts: it finds a session's main and subagent files by id (`transcript.py:105-112`), counts each API message once in a window (`usage()`, `transcript.py:249-284`), and lists tool calls (`tool_calls()`, `transcript.py:330-370`), but it keeps a path only for read tools: a `Write` comes back as a bare name. Shell command text is available through `_shell_commands()` (`transcript.py:139-172`).
- Planning makes no task attempt. The only dkify record a planning run leaves is the `feature.new` event (`features.py:152-153`, appended to `.dk/runs/events.jsonl` by `emit.event`, `emit.py:30-40`). It carries no session id.
- In the fixtures, a typed or headless prompt is a `type: user` line whose `message.content` is a string; a tool result is a `user` line whose content is a list of `tool_result` blocks (`tests/fixtures/transcripts/2.1.290-plain`).

**Decision** (the first plan's D-2026-10-20-ground-cost-measurement; R11 revises it as D-20261020-ground-cost-measurement):
- Core: `feature.new` gains `agent_session_id` when `CLAUDE_CODE_SESSION_ID` is set. Two lines.
- Repository-only: `scripts/run_usage/ground.py` and a `ground` subcommand in `scripts/run_usage/__main__.py`. For a feature, it reads the newest `feature.new` event for it, finds the session's files, and measures the window:
  - start: the last user prompt line at or before `feature.new`;
  - end: the first tool call in the session, a subagent's included, that writes `.dk/specs/<feature>/spec.md`, through `Write`, `Edit`, `MultiEdit` (their `input.file_path`), or a shell command whose write targets (`dkify.hooks.shell_targets`, `hooks.py:440-449`) name it. `ground.py` scans the `tool_use` blocks itself for this, since `tool_calls()` drops write paths.
- It appends one `ground.usage` event (`dk.ground-usage.v1`, `data-model.md`), once per feature unless `--recompute`, or a closed-list reason: `no-feature-new`, `no-session-id`, `transcript-missing`, `spec-write-not-found`, `window-empty`.

**Rationale**: the issue's boundary is the spec's first write. The start must cover a headless `claude -p "/dk-auto …"` (its first prompt) and an interactive session where the person typed `/dk-auto` after other work (the last prompt before `feature new`). Reading the code before `feature new` runs is counted, because the window starts at the prompt, not at `feature new`. Reusing `transcript.usage()` keeps the token rules of 004 (once per message id, unknown is null, never 0).

**What it cannot do**: Codex and OMP transcripts are not read (`no-session-id`). The measurement runs from a dkify checkout, like 004's capture, until dkify#615 moves capture into core.

**The proof**: SC-005 needs live planning runs in one area. Each is a real headless planning session that spends tokens, and only a person can start one and approve the spend. T014 is therefore a held row with its evidence file. The plan, all on Sonnet: in a scratch clone of a small repository, run (A) brief 1 with no notes through `/dk-specify` and `/dk-plan`, which write notes, then (C) brief 2 with no notes as the control, then (B) brief 2 with A's notes committed and cited by the brief, both through `/dk-specify` only, because the measured window ends at the spec's first write (about 0.2–0.45M tokens in all); measure each with `run_usage ground`. SC-005 holds when B < C and B < A. The deterministic part, that the measurement picks the right window and counts it right, is proven by T009's fixture tests.

## R8 — A `dkify check` leg?

**Decision**: no (D-20261020-no-ground-check-leg).

**Rationale**: `dkify check` legs (`check.py:132`) fail CI. A stale grounding fact is a cache miss that the next planning run re-checks; failing on it makes every change to cited code a notes change too. A warning-only leg would always pass. Product-model nodes (#711) must be current, so feature 742 adds a check for them on `ground.check`.

## R9 — Core lines

Counted as `test_core_line_budget` counts: non-blank lines of `src/dkify/**/*.py`. The base is 13,489 at `07e8476b` against `CORE_LINES = 13500` (`tests/acceptance/test_budgets.py:16`). The estimate comes from the spike prototype, which implements `cite`, `check` and the digest in about 50 lines.

| Area | Lines |
|---|---|
| `ground.py`: module docstring, imports, the two patterns | 10 |
| `ground.py`: `cite()` and `facts()` (parse an area file) | 18 |
| `ground.py`: `check()` and `_digest()` (the seam) | 30 |
| `ground.py`: `status()` (collect, judge, worst state per fact) | 14 |
| `ground.py`: `pin()` (rewrite source lines, atomic) | 12 |
| `ground.py`: `cmd_ground()` and `register()` | 14 |
| `cli.py`: `"ground"` in `COMMAND_MODULES` (`cli.py:148-164`) | 1 |
| `features.py`: `import os`, `agent_session_id` on `feature.new` (`features.py:6`, `:152-153`) | 2 |
| **Total** | **about 101** |

With the stack, `src/dkify` would be about 13,590: over 13,500, under #743's 15,000. Philipp accepted that on 2026-10-20. T012 is a trim pass before the final proof. The measurement, the template, the guidance and the tests add no core line.

**Kept out of core on purpose**: the transcript reader (about 1,700 lines, D008), a `ground add` command (agents and people write notes from the template), a rename hint for moved paths (one more whole-tree diff per commit), and a `dkify check` leg (R8).

## R10 — The seam feature 742 reuses

#711 says "Step 1 is #710", and its first Done-when bullet ("a PR that changes a node's cited code without updating the node fails `dkify check`") is this staleness rule applied to product-model nodes: a change to cited code since the node's commit makes the node stale, and updating the node re-cites it.

**Decision**: the source-line grammar and the staleness function are one shared piece in `src/dkify/ground.py`, with a fixed signature (`contracts/seam.md`):
- `ground.cite(line: str) -> dict | str | None`: one source line parsed, an error string for a malformed one, None for any other line;
- `ground.check(project: Path, cites: list[dict]) -> list[dict]`: each line's `{"state", "reasons"}`, in order, in two git calls;
- `ground.pin(project: Path, files: list[Path]) -> dict`: digests written into any markdown files given; it returns the lines pinned, the files changed and the lines left.

742 parses its own node headings, collects their source lines with `ground.cite`, judges them with `ground.check`, and pins with `ground.pin`. It adds its own `dkify check` leg. 742 changes nothing in `ground.py`; if it needs a new state, that is a change to this contract, made here.

## R11 — Re-scope against dkify 3.9.0 (2026-10-20)

**Question**: what of #710 does v3.9 already do, and what is left for this feature?

**Finding** (on `origin/main` 36690320; line numbers there):
- **v3.9 has the mechanics.** 005's T015 (4d7415b4, merged in #746, c9ff7d3d) added `src/dkify/ground.py`, 137 non-blank lines shared with #711's model.
  - Facts are bullets ending in `[src: … @ <sha>]` or `[probe: … @ <sha>]` (`:3-5`, `:24`).
  - A fact is stale when `git diff --name-only <sha> HEAD -- <paths>` names a file, and unverifiable when the sha is not hex or not in the clone (`:42-46`).
  - `dkify ground status [<area>]` prints `STALE` or `UNVERIFIABLE` before the fact and lists both in JSON, exiting 0, 1, 2 or 3 (`:51-65`, `:148-153`; `cli.py:180`).
  - Its test plants a change and keeps a control fresh (`tests/unit/test_ground_model.py:62-77`).
- **No planning surface reads or writes the notes.** `grep -rn 'ground' src/dkify/share/commands src/dkify/share/templates` finds no mention, and Codex has no allow rule for the report (`share/hooks/codex-dkify.rules:6-29`).
- **`dkify usage` measures task attempts only.** Its reasons include `verify-call-not-found` (`usage.py:28-29`), and `measure()` takes an attempt (`:592-605`). Its transcript readers are public enough to reuse: `session_files`, `read_lines`, `parse_ts` and `usage`, plus the private `_tool_uses` and `_shell_commands` (`:49-125`, `:173-188`). The repository-only `scripts/run_usage/` this plan first built on no longer exists: dkify#615 moved capture into core.
- **`/dk-auto` loses planning decisions.** Its commit step stages only `.dk/specs/<feature>/` (`dk-auto.md:47`), while `/dk-plan` appends to `.dk/memory/decisions.md` (`dk-plan.md:30`). #749's fix (aafc3d25) was for the decision-file layout, which v3.9 did not adopt: v3.9 kept one file with date-slug ids and `merge=union` (005 T019, da1cacec; `.gitattributes`).
- **`git add` refuses a path that matches nothing**: `fatal: pathspec '.dk/ground/' did not match any files`, exit 128. Neither `:(optional)` magic nor a glob pathspec avoids it (git 2.51.0, 2026-10-20). So `/dk-auto` stages `.dk/ground/` only when the run wrote notes.
- **dkify's `main` now merges with merge commits.** 36690320, 09f164d6, 4dcb53bc, 2bdb2e45 and c9ff7d3d each have two parents, so branch commits stay reachable there. The repository allows all three merge kinds.
- **Probe of v3.9's report**, in a scratch repository on 2026-10-20:
  - 200 facts of two paths: 1.2 s end to end, `uv run` start-up included, exit 0;
  - an uncommitted edit to a cited file: 0 stale (the rule compares commits);
  - after `git rm` of a cited file and a commit: every fact citing it stale;
  - a fact citing the merge-base of a branch whose cited path was unchanged stays fresh on `main` after a squash merge, the branch deleted and `git gc --prune=now`.
- **v3.9's `dkify check`** has a product-model leg (`check.py:11`, `:147-151`) and no grounding leg.

**Which of R1–R10 still hold**:

| Entry | Now |
|---|---|
| R1 (the fact format) | Superseded by v3.9's bullet format; facts have no ids and are cited by area note |
| R2 (staleness as two git calls) | Superseded: v3.9 runs one `git diff` per fact, fast enough (1.2 s for 200) and exactly #710's rule |
| R3 (a squash merge orphans every commit a branch cites) | Still true of squash merges. Answered by the citing rule (cite the merge-base when the paths are unchanged), not by a digest; dkify's own `main` now uses merge commits |
| R4 (per path, not per symbol) | Holds; v3.9 ignores `::symbol` (`ground.py:40`) |
| R5 (external facts) | Holds, as `probe:` |
| R6 (where notes live) | Holds: `hooks.py:498` lets `.dk/` through the plan gate; T007 keeps a control for it |
| R7 (measuring the grounding cost) | Re-based: `scripts/ground_cost.py` on core `dkify.usage`, given the session id that the headless run prints; no `feature.new` change |
| R8 (no `dkify check` leg) | Holds; v3.9 has none either |
| R9 (core lines) | Superseded: this feature adds 0 lines to `src/dkify` (15,075 of 15,100 on 36690320) |
| R10 (the seam 742 reuses) | Superseded: v3.9's seam is `ground.facts()` (`:33-48`), and the product model has its own check (`ground.findings`, `:88-110`). `contracts/seam.md` is deleted |

**Decision** (D-20261020-ground-cite-default-branch, D-20261020-ground-cost-measurement, D-20261020-no-ground-check-leg): build only the planning half, with no line in `src/dkify`:
- the guidance;
- the note and brief templates;
- `/dk-auto`'s commit step;
- the Codex rules;
- the measurement script;
- the held live proof.

**Alternatives turned down for the core budget** (25 lines free for the whole 739–743 stack and #792; "over budget means trim, not raise", D-20261018-core-budget-15000):

| Alternative | About |
|---|---|
| A core `dkify usage ground` subcommand: window, record, parser | 35 lines |
| `dkify ground pin` and a digest-aware check | 30 lines |
| `feature.new` carrying the agent session id | 1 line; not needed, because the measured runs print their id |
| Comparing with the working tree, so an uncommitted edit makes a fact stale | 1 token changed, but it changes a shipped command's meaning and #710's stated rule for a case planning never meets |

Any of them can follow if the owner wants them and the budget has room.
