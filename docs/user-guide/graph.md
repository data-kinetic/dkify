# The dependency graph

`dkify graph` turns `.dk/specs/<feature>/tasks.md` into a real dependency DAG at
`.dk/graph/graph.json` — and then answers questions about it. The graph is the thing
`dkify swarm` plans waves from and `dkify implement` uses to know what a task can touch.

```bash
dkify graph build          # rebuild .dk/graph/graph.json from the task files
dkify graph waves          # safe parallel waves — the plan /dk-swarm executes
dkify graph render         # draw it (mermaid or dot)
```

## Where the graph comes from

`tasks.md` is a checklist with a machine-readable shape. The
[tasks template](../../templates/scaffold/tasks-template.md) defines the row grammar:

```text
- [ ] [ID] [P?] [Story?] [needs:IDs?] [model:alias?] Description — `file/path.ext`
```

Three fields are load-bearing for the graph:

| field | what the graph does with it |
|---|---|
| `[ID]` (`T001`, …) | the node id. Zero-padded on purpose: commit messages and the run ledger match on it. |
| `` `path` `` (backtick file) | the file the task **writes**. Two tasks writing the same path conflict. |
| `[needs:T004,T007]` | declared dependencies — the only ordering signal a row states outright. |

Markers are parsed **outside** backtick spans, so a body that quotes
`` `[needs:...]` `` in prose is not misread as a declaration.

### What `build` infers, and what it refuses to guess

- **Declared edges** come from `[needs:]`.
- **Inferred conflict edges** come from shared file writes. If `T004` and `T007` both
  write `src/auth.py`, the graph records `T004 conflicts-with T007` and marks it
  `inferred` — the only ordering signal available in a list with no `[needs:]` at all.
- **Orphan detection.** A task that declares neither a file nor a dependency is not an
  error — "read the docs" is a real task — but a list where most rows are orphans is one
  the graph knows nothing about, and its wave plan is a guess. `dkify graph orphans`
  lists them.

`build` also emits **diagnostics**: a `[needs:]` target that is not in the feature is
reported rather than silently dropped.

## The subcommands

```bash
dkify graph build --feature <name>   # only this feature dir
dkify graph build --check            # fail if the committed graph is out of date; writes nothing
```

`--check` is the CI-friendly form: it exits non-zero when `graph.json` is stale relative
to the task files, so a pull request that edits `tasks.md` without rebuilding is caught.
Staleness is per-source-file-hash; see `dkify graph waves --strict`, which refuses to
answer from a stale graph.

| command | answers |
|---|---|
| `build` | regenerate `.dk/graph/graph.json` |
| `waves` | the safe parallel schedule — see below |
| `cycles` | dependency cycles — **a real check**, where `dk-analyze` had prose review. A cycle means no topological order exists. |
| `blast-radius <path>` | every task that touches a file, and everything downstream of them. The question to ask **before starting work** — and the one nothing in the harness could answer before the graph existed. |
| `critical-path` | the longest dependency chain — what actually sets the schedule. |
| `orphans` | tasks with neither file nor dependency; see above. |
| `declarations` | rows that leave files undeclared — see below. Warnings only; exits 0. |
| `why <task-id>` | what this task waits on, what waits on it, and which of that dkify **inferred** (so a `conflicts-with` edge is labelled). |
| `render` | draw it — see below. |

### Declarations

A row's backtick paths should name **every** file its task creates or modifies: the
headline file, its test file(s), and for a new package its manifest, build/type config
and barrel, the wiring file that registers it, and any generated artefact it regenerates.
`/dk-tasks` asks for all of them. A file a row leaves out is invisible to the waves, so
two parallel lanes can both edit an undeclared `package.json`.

```bash
dkify graph declarations                  # every feature
dkify graph declarations --feature <n>    # one feature; --json for machines
```

| code | when |
|---|---|
| `TASK-NO-TEST` | a row declares Python, TS/JS or Go code but no test file, and no row declares a test with the same file stem |
| `TASK-NEW-PKG-NO-MANIFEST` | code lands in a new workspace member whose `package.json`/`pyproject.toml` no row declares. Members come from `package.json` `workspaces` or `pnpm-workspace.yaml`, else `packages/`, `apps/`, `services/` and `libs/`. An npm scope (`packages/@acme/auth`) is one member |
| `TASK-NEW-PKG-NO-TSCONFIG` | a new member's `package.json` is declared and `.ts` code goes in it, but no `tsconfig*.json` is |
| `TASK-NEW-PKG-NO-INIT` | Python code lands in a new directory under `src/` whose `__init__.py` no row declares |

A directory that already exists on disk is not new. Barrels, `*.d.ts`, `*.config.*`,
generated files and migrations are not "code" to the test check. Rows marked `[docs]`,
`[kind:docs]` or `[intent:verify]` are skipped. Other languages are not checked, so an
unknown stack gives no warnings. `/dk-analyze` runs this check and reports each warning as
`low`. Two `[P]` rows that declare the same manifest are already a `conflicts-with` edge,
so the check does not report them again.

### Waves

```bash
dkify graph waves                # all features
dkify graph waves --feature <n>  # one feature
dkify graph waves --max 3        # cap tasks per wave
dkify graph waves --json         # machine-readable, for CI or /dk-swarm
dkify graph waves --strict       # refuse to answer from a stale graph
```

A **wave** is a set of tasks whose dependencies are already satisfied **and** which do not
write the same files as each other. That second half is what a `[P]` marker alone cannot
promise, and what the grep planner had no way to check. The waves are what
[`dkify swarm`](swarm.md) executes.

Satisfied dependencies include **declared `[needs:]` edges**, not just file conflicts —
so a semantic ordering the files cannot express (verify-before-trigger, test-before-code)
still lands the dependency in an earlier wave. A declared edge is a promise the graph
checks: a target that is not in the feature is a `GRAPH-MISSING-DEP` error, and a declared
cycle yields no wave plan at all (`GRAPH-CYCLE`).

### Render

```bash
dkify graph render                       # mermaid, to stdout
dkify graph render --format dot          # graphviz dot
dkify graph render --files               # include file nodes (verbose)
dkify graph render --feature <name>      # one feature
dkify graph render -o /tmp/graph.mmd     # write to a file
```

The picture is rendered from the **same model the planners read** — `graph.json` — so it
cannot disagree with the plan, which is exactly what the hand-written "Dependencies &
Execution Order" prose section always could. It is documentation that cannot drift.

## Staleness

`graph.json` is derived data. For each `tasks.md`, `built_from` records a *fingerprint*
that ignores checkbox and `/dk-stage` state. `dkify` reads that state live from the file
whenever it loads the graph, so ticking a task never makes the graph stale, while adding,
removing or re-wiring a task (`[needs:]`, `[model:]`, paths, description) does. Markers
the graph does not carry — `[kind:]`, `[model-auto:]`, `[reviewer:]` — do not. `⏸`
deferred and `⛔` blocked rows are **held**: they appear in the graph, are never
scheduled, and anything that `[needs:]` them, directly or through another open task,
waits. Phase order holds too: once a phase has a held row, or a row waiting on one, every
row in a later phase waits on it, because the graph makes each phase depend on the one
before. `graph waves`, swarm, the dkd walk, `dkify implement run`/`next`/`status` and the
MCP `tasks` tool (`pending_only`) all hold the same rows. An explicit `--task` on a held row,
or on a row waiting behind one (in `dkify implement run` or `dkd run` for a held row), refuses
and says how to release it. A graph built by an earlier release reads as stale once after
upgrading, even for unchanged `tasks.md`, because the parser now also extracts held rows
and dotfile writes (`.gitignore`, `.gitattributes`, `.env`), and reads a row's wrapped
continuation lines as part of the row. The rule (list items and code fences never fold):

- Before the row has its own ` — `path`` clause, an indented line folds when it carries
  the clause itself (` — ` followed only by backticked paths joined by `,`, `and`, `or`,
  each optionally annotated like `(new)`), whatever word it opens with. Otherwise it stops
  at an explicit note label (`Note:`, `NB:`, `Context:`, `Why:`, `See:`, `Warning:`,
  `Careful —`) or at a line with a ` — ` of its own, and folds plain prose as a
  mid-sentence wrap.
- After the clause, only a clause continuation folds: the row ends on its separator, a
  comma or `and`, or the line starts with a path, a comma or `—`. Prose under a finished
  row ("Note: do not touch `src/db.py`") is not part of it.

`tests/fixtures/row_folding_cases.json` lists every case with the paths it declares.
dkd reads rows the same way. Run `dkify graph build` once,
and commit it if you use `graph build --check`.

- `graph build --check` exits non-zero (CI).
- `graph waves --strict` refuses to answer (a wave plan from a stale graph is a guess).
- Every other `graph` command reads whatever is on disk and reports the staleness when it
  is relevant; none of them silently rebuild.
- `dkify conductor run --strategy auto` falls back to `implement` when swarm cannot plan,
  and prints why (also recorded as `decision_reason` in the run).

The same manifest discipline as every other generated file applies: `graph.json` records
what produced it, and regeneration never clobbers a manual edit.

**Downgrading** carries the same fail-closed rule in the other direction. A `tasks.md`
that exercises a rule this dkify's parser or certificate canonicalization added — a held
row, a dotfile write, a stripped routing marker — gets a different fingerprint from an
older dkify. That older build reports the graph, or the feature's refinement certificate
(see [unified-runtime.md](../unified-runtime.md)), as stale rather than trusting a hash it
cannot reproduce: run `dkify graph build` for the graph, or `dkify graph adopt --feature
<name>` (or `dkify auto`) to re-certify.

## Where it sits in the pipeline

```
/dk-tasks  →  task rows with [needs:] + backtick paths
dkify graph build  →  .dk/graph/graph.json (edges declared + inferred)
dkify graph waves  →  the schedule /dk-swarm executes
dkify graph blast-radius  →  "what breaks if I touch this file"
```

`graph` reads `.dk/specs/*/tasks.md` and writes `.dk/graph/graph.json`. It never touches
your specs, plans, or memory — those are inputs, not outputs, of the graph.