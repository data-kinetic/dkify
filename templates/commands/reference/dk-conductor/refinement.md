# Conductor intent refinement

### 0. Route intent before requiring tasks

For `triage` and `refine`, use the graph commands above BEFORE the tasks prerequisite.
Import verified source artifacts with `dkify graph import-triage <path>` (schema
`dk.triage.v1`). The graph preserves issue identity and source revision / verifier
provenance. Triage orders intent; it never converts issue text directly into tasks.
`graph refine` resumes the same SQLite pipeline for a source intent, records ordered
refinement evidence, and only then makes its task sequence eligible for execution.
For reviewed legacy artifacts, `dkify graph adopt --feature <name>` explicitly records
adoption; specify clarification evidence with `--clarify-evidence <path>` if separate.
Missing or stale evidence blocks implement and swarm before any agent dispatch.
Checkboxes, `⏸` deferrals and routing markers never make it stale; a content edit does,
and the error names the file.

**Why this role exists.** The pipeline produces a spec, a plan, a task list and a graph —
then the person driving delivery is left to re-derive "what should happen next" by hand
each session. The sibling commands each know how to do ONE thing well. Nothing holds the
thread: which stories are unblocked, which backend fits the current frontier, whether a
stage can close, when to hold, when to escalate. That thread is this command's job. It
is deliberately **recommend-first** (1b): `decide` records a recommendation, and nothing
executes until `run <option>` is given.
