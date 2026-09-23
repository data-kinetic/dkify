# Commands

Each command has one canonical body at `.dk/commands/<name>.md`, rendered into every
agent's native format. The frontmatter is the declaration — name, summary, profiles, and
what it reads and writes:

```yaml
---
name: dk-plan
summary: "Create a technical implementation plan from a specification."
profiles: [minimal, dev, full]
stage: plan
writes: ["plan.md", "research.md", "data-model.md", "contracts/"]
---
```

Adding a command is adding a file. Nothing else needs editing.

## The pipeline

```
/dk-constitution  →  conventions and active tags
/dk-specify       →  spec.md, on a new feature branch
/dk-clarify       →  resolve ambiguities, max 5 questions
/dk-plan          →  plan.md, research.md, data-model.md, contracts/
/dk-tasks         →  tasks.md
/dk-graph         →  the dependency DAG
/dk-stage         →  stage-status.md, PR-sized stages with gates
/dk-implement     →  code, each task gated and committed or rolled back
/dk-analyze       →  cross-artifact audit
/dk-checklist     →  pre-merge checklist
```

## Profiles

A profile **filters** the catalog. It owns no files and there is one per project — which
is why it is not a pack. A pack is many, additive, and owns everything it brings; making
an exclusive selector a member of an additive set would make `dkify pack remove dev` a
legal command that deletes half the pipeline.

| profile | commands | |
|---|---|---|
| `minimal` | 5 | the SDD spine |
| **`dev`** | 17 | the developer surface — the default |
| `full` | 22 | everything |

`dev` is not "fewer commands", it is "no command that cannot do anything here":
`dk-plane`, `dk-business` and `dk-bind` need a Plane workspace, `dk-mesh` a coordinator,
`dk-sweep` a Grafana stack.

```bash
dkify profile show
dkify profile set full
dkify profile add dk-mesh        # keep dev, but add one
```

Switching goes through the same manifest/refresh table as every other write: a command
that leaves the profile is removed **only if it still matches what dkify wrote**. Edited,
it is reported and kept.

A project scaffolded before profiles existed has no `profile` key, and resolves to `full`
rather than to the `dev` default — it was installed with every command, and narrowing it
underneath would delete five of them. `dkify migrate --from dk-cli` writes the key so that
fallback stops being load-bearing; see [migrating.md](migrating.md).

## Running them without an agent session

```bash
dkify auto run brief.md          # specify → clarify → plan → tasks → graph → analyze
dkify auto status                # phase by phase
dkify auto resume <run_id>       # from the first incomplete phase
dkify auto adopt <run_id> --feature <dir> --reason <why>   # keep a feature an interrupted specify left

dkify implement run              # each task: pre-sha → agent → gates → commit or roll back
dkify implement run --stage      # only the current stage, per stage-status.md

dkify graph build                # from tasks.md
dkify graph waves                # safe parallel waves
dkify graph blast-radius <path>  # what breaks if I touch this

dkify swarm plan                 # the waves, spends nothing
dkify swarm run --max-workers 4  # isolated worktrees; your tree is stashed, not committed
```

`dkify auto` is resumable because a phase boundary is a process boundary with a ledger
record on both sides.

## Telemetry

`dkify telemetry` is the local face of run telemetry — the projection, consent, delivery
and audit surface. It is **off by default** and never egresses without explicit consent;
the design, the whitelist and the why-it-is-off notes live in
[telemetry.md](../tech/telemetry.md).

```bash
dkify telemetry preview <run_id>   # the exact outbound payload for a run, offline, pre-consent
dkify telemetry enable             # typed consent: render a real run, type the org id back
dkify telemetry flush [--quiet]    # deliver every due outbox item now (the detached loop)
dkify telemetry status             # consent keys, outbox, sent journal — a local readout
dkify telemetry audit <run_id>     # re-render what was sent; must equal sent.jsonl
```

`preview` and `status` work before telemetry is enabled in any way — they read only the
local ledger, the outbox and the consent keys, and never touch the network. `enable`
refuses while no org id is set and only then writes the three consent keys into
`.dk/config.yaml`; `flush` honors the current consent gate and `DK_TELEMETRY=0` exactly
as the detached run does. `audit` is the determinism check: the re-render's sha256 must
match what the append-only `.dk/telemetry/sent.jsonl` recorded, so an alteration on
either side flips the verdict.

## Verification

`.dk/gates.yaml` holds the gates each task passes before it is committed. A task whose
gates fail is **rolled back**, not left in the tree with a tick beside it.

```yaml
gates:
  - {name: ruff,   command: "ruff check .",   must_exit: 0, timeout_s: 60}
  - {name: pytest, command: "pytest -x -q",   must_exit: 0, timeout_s: 180}
```

A project with no gates is told so before tasks are committed unverified.

## The dependency graph

`tasks.md` carries two ordering signals, both already in the template:

```
- [ ] T012 [P] [US1] [needs:T004,T007] Add auth middleware — `src/auth/mw.ts`
```

`[needs:]` is a **declared** dependency. The backtick path gives an **inferred** one: two
tasks writing the same file cannot share a wave regardless of `[P]` — and `[P]` is a claim
by whoever wrote the row.

Every edge records whether it was declared or inferred, so `dkify graph why T012` explains
a plan rather than asserting it.

## Packs

A pack is an additive domain bundle — commands, a runtime, processes, memory.

```bash
dkify pack list
dkify pack add gtm
dkify pack validate --all
```

`pack.yaml` is `dk.pack.v1` with `additionalProperties: false`, so `require:` instead of
`requires:` is a hard error naming the fix — rather than installing cleanly and silently
dropping every service, env var and MCP server it declared.

## Command bodies: a spine, and a bundle

Every command ships agent-neutral at `.dk/commands/<name>.md`, and is rendered into each
agent's own format from that same body.

Three of them were long enough to be a problem: `dk-debug` at 18KB, `dk-stage` at 15KB,
`dk-sweep` at 11KB — loaded in full on every invocation, most of it procedure that matters
for one branch of one mode. Those are now a **spine** plus a **reference bundle**:

```
.dk/commands/dk-stage.md                     the spine — when to use it, the modes, the rules
.dk/commands/reference/dk-stage/modes.md     each mode's steps, gate questions, exact edits
.dk/commands/reference/dk-stage/example.md   one feature from `init` to `close`
.dk/commands/reference/dk-stage/conventions.md
```

The spine names the file for the branch you are on, and says to read only that one.

**One copy, not one per agent.** claude, codex and gemini use `<name>/SKILL.md`
*directories* and could each carry a bundle — but goose recipes, cursor and qwen are single
files and could not, and five copies of the same reference text is five things to keep in
step. `.dk/commands/reference/` is a path every agent's spine can name identically.

Tests pin both halves: a spine that grows past 8KB fails, and so does a spine pointing at a
reference file that does not ship — the second because a model reading a dead pointer
improvises the procedure, which is worse than the 18KB body it replaced, since it looks
like it worked.

The other nineteen commands are 3–5KB already. Splitting those would be churn without a
benefit.

## Where the arguments go

`## User Input`, containing `$ARGUMENTS`, is the **last** section of every command.

A model's prompt cache is a prefix cache: the first token that differs between two calls
ends the reusable span. That block used to be the first section of all 22 commands, which
put the one volatile thing in the file at position zero and made the whole body
uncacheable. Seven commands also substituted `$ARGUMENTS` mid-body, reintroducing the same
problem a few sections down while reading as harmless prose; they refer to "the user input"
now, and the token appears exactly once, at the end.

Pack commands follow the same layout, with one exception: their arguments are often passed
straight through to their own CLI (`python -m cf close $ARGUMENTS`), where the substitution
is the point. Those keep it.
