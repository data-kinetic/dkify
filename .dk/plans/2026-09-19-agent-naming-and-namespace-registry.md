# Agent session naming + namespace registry

**Status:** approved 2026-09-19 — Parts 1–4 complete, ready to implement
**Date:** 2026-09-19
**Target repo:** `dkify` (this one). It must NOT be implemented in a scaffolded project — the
context block in each project's `CLAUDE.md` / `AGENTS.md` is generated, and anything added
inside the `dk:generated` markers is overwritten by the next `dkify upgrade`.
**Origin:** a roster review of five concurrently-running Claude sessions on 2026-09-19.

---

## 1. Problem

`ListAgents` renders a flat list of session names. When those names are chosen ad hoc, the
roster cannot be used to reconcile who is doing what, which repos are contended, or which
agents are two halves of one effort. Observed on a live five-session roster — every name
failed, each on a different axis:

| observed name | what it implies | what was actually true | failure axis |
|---|---|---|---|
| `carbon-dev-pikachu` | repo + "dev" | v2 contract migration, grown into local-dev convergence | no focus; random token |
| `V2 contract migration brief` | a task | scope outgrew it, forcing a mid-session rename | named for a task |
| `Dkify upgrade` | one repo, one verb | spanned `dkify`, `carbon` **and** `hydrogen` | scope misstated |
| `vertex-exploration-d0` | a cwd + a null suffix | advisor to *another session's* verity migration | named for cwd; relationship invisible |
| `postgres-queue-vs-infra` | a decision topic | a Stryker truth-harness, in two unrelated repos | named for a topic, fully stale |

The common fault is not carelessness. Each name was chosen on a **volatile axis** — current
working directory, current task, current topic, or a generated token — rather than on a
stable tuple.

Two second-order failures followed:

1. **Renames destroyed provenance.** When a session renamed itself mid-flight, the roster
   could only report `says it was "V2 contract migration brief" until 8m ago` — self-reported
   by the session being asked about, therefore unverifiable.
2. **Idle-looking sessions were misread.** The roster's `started 4d ago` is session *start*
   time, not idle duration. A session actively merging PRs minutes earlier was proposed for
   cleanup on the strength of that misreading.

## 2. Prior art

Three established conventions solve pieces of this and are worth copying rather than reinventing:

- **OpenTelemetry service semantic conventions** — `service.namespace` + `service.name` +
  `service.instance.id`. Namespace is explicitly *the owner of a group of services* (e.g. the
  owning team). The triplet must be globally unique; `service.name` must be unique within its
  namespace. <https://opentelemetry.io/docs/specs/semconv/resource/service/>
- **Kubernetes recommended labels** — `app.kubernetes.io/name` is deliberately separate from
  `instance`; `part-of` names the higher-level application a component belongs to; `component`
  names its role within that application.
  <https://kubernetes.io/docs/concepts/overview/working-with-objects/common-labels>
- **Immutable id vs. mutable display name** — GCP pairs an immutable project id
  (`bionic-bison-166600`) with a separately mutable display name; reconciliation uses the id,
  never the mutable slug. <https://cloud.google.com/blog/products/api-management/api-design-choosing-between-names-and-identifiers-in-urls>

That third point is the direct fix for failure (1) above. `ListAgents` already exposes an
immutable ref per session (e.g. `[4498c6]`). The rename degraded into hearsay only because the
**name** was being used to carry identity. It should not be.

## 3. Part 1 — the naming scheme

### 3.1 Grammar

```
<org>/[<program>/]<project>/<focus>[+<role>][#<n>]
```

| segment | required | maps to | definition |
|---|---|---|---|
| `org` | yes | OTel `service.namespace` | the owning business entity |
| `program` | optional | k8s `part-of` | a product line spanning several projects |
| `project` | yes | k8s `name` | the deliverable the change lands in |
| `focus` | yes | k8s `component` | this session's standing mandate |
| `+role` | optional | k8s `component` | role when several agents serve one effort: `+lead`, `+advisor`, `+mirror` |
| `#n` | optional | OTel `instance.id` | tie-breaker only |

Worked examples:

```
blai / —    / stryker-vision-lab / deploy-app-to-vercel
blai / —    / vertex             / deploy-app-to-spoke-alchemy
dk   / dkos / carbon-stack       / update-contract-v2-with-dkify-cli
dk   / dkos / dkify-cli          / release-hardening
```

### 3.2 Parsing rule (variable depth)

Names are 3, 4 or 5 segments because `program` is optional. Do not force an empty program
segment. Parse by anchoring the ends:

> **The first segment is always `org`. The last segment is always `focus`. Everything between
> is the path to the project, most-general first.**

This parses any depth uniformly and keeps `program` genuinely optional.

### 3.3 Rules

Each rule is derived from an observed failure, not from taste.

1. **Name the mandate, not the task.** Tasks complete and the name rots; a mandate survives
   scope growth. `update-contract-v2` absorbs a detour into local-dev convergence without a rename.
2. **`project` is where the change lands**, never the current working directory. If a session
   touches several repos, `project` is the one that gates the others.
3. **The accuracy test is "will this still be true when the session ends?"** — not part of
   speech. `deploy-app-to-vercel` is goal-shaped and passes. `Dkify upgrade` is activity-shaped
   and went false while the session kept running.
4. **Lowercase kebab-case, ASCII, no spaces.** `"Dkify upgrade"` required shell quoting merely
   to address it.
5. **`org`, `program` and `project` are immutable for the life of a session.** `focus` may only
   *widen*, never move laterally. A genuine change of project is a new session, not a rename.
6. **No generated tokens.** `pikachu` and `d0` read as signal and carry none.
7. **The name is an index key, not a manifest.** Branch, worktree, PR numbers belong in the
   agent's status line. Overloading the name is what made `postgres-queue-vs-infra` unreadable.
8. **Address by name; reconcile by ref.** The `[4498c6]` is identity; the name is convenience.

### 3.4 The `-with-<partner>` suffix

For genuinely joint mandates — neither half is complete alone — both sides carry the **same
epic token**, and the partner suffix is the partner's `project` segment **verbatim**:

```
dk/dkos/carbon-stack/contract-v2-with-dkify-cli
dk/dkos/dkify-cli/contract-v2-with-carbon-stack
```

Constraints:

- The suffix must match the partner's `project` token exactly (`dkify-cli`, not `dkify`), or
  grep-based reconciliation fails on exactly the case it exists for.
- Use it only when the mandate is **jointly owned**. When two adjacent efforts merely interact,
  drop it — the shared `org/program` prefix already shows adjacency. (Example: the 2026-09-19
  dkify session's release-hardening mandate touched carbon only incidentally, filing an issue
  off the other session's work. That is adjacency, not joint ownership, and should not carry
  `-with-carbon-stack`.)
- Do not chain past two partners. For three or more, rely on the program prefix plus one shared
  epic token.

### 3.5 What the scheme buys

A sorted roster self-organizes:

```
blai/stryker-vision-lab/deploy-app-to-vercel
blai/vertex/deploy-app-to-spoke-alchemy+advisor
blai/vertex/deploy-app-to-spoke-alchemy+lead
dk/dkos/carbon-stack/contract-v2-with-dkify-cli
dk/dkos/dkify-cli/contract-v2-with-carbon-stack
dk/dkos/hydrogen/agent-roster
```

A lead/advisor pairing that previously required interrogating both sessions is now legible at a
glance, and a multi-repo program clusters under one prefix.

**Known limitation, stated honestly:** a flat sorted string cannot cluster both by project and
by cross-project effort. `org/program/project` is ordered first because the real operational
hazard is *within-project* contention — on 2026-09-19 two sessions collided twice over one carbon
working tree before splitting into git worktrees by negotiation. Cross-repo efforts are therefore
reconciled by the shared `program` prefix and a verbatim shared epic token, not by adjacency.

### 3.6 Length budget

Target <= 64 characters total, each segment <= 20. `dk/dkos/carbon-stack/contract-v2-with-dkify-cli`
is 47. Names are typed as `SendMessage` addresses, so length is a real cost; the roster is the
lookup table.

## 4. Part 2 — the namespace registry

Prose in a context file will not hold `carbon-stack` steady against `carbon`, `carbon-dev` and
`carbon-clerk`. A closed vocabulary will.

### 4.1 Location

`~/.dk/namespace.yaml` — user-level, alongside the existing `~/.dk/credentials.json`.

User-level rather than per-repo because a **session** spans repos even when a project does not.
A per-repo registry would be copied into each repo and drift. A per-repo override file may be
added later if a project needs to pin its own entry; it is out of scope here.

### 4.2 Schema

```yaml
version: 1
orgs:
  dk:
    programs:
      dkos:
        projects:
          carbon-stack: { repos: [~/Code/carbon, ~/Code/carbon-clerk] }
          dkify-cli:    { repos: [~/Code/dkify] }
          hydrogen:     { repos: [~/hydrogen] }
  blai:
    projects:
      stryker-vision-lab: { repos: [~/Code/stryker-vision-lab, ~/Code/stryker-sep-checkpoint] }
      vertex:             { repos: [~/Code/vertex-exploration] }
```

### 4.3 The multi-repo alignment layer

`repos` being a **list** is the entire point.

- `~/Code/carbon` and its `~/Code/carbon-clerk` worktree are one project, `carbon-stack`.
- `~/Code/stryker-vision-lab` and `~/Code/stryker-sep-checkpoint` are one project.

Project membership therefore stops being inferred from the working directory and becomes a
lookup. This kills the `Dkify upgrade` failure mode, where a name claimed one repo while the
session touched three.

Note that `blai` has no `programs:` key at all. The program layer is present only where a
multi-repo product line genuinely exists; it is not padded in for symmetry.

### 4.4 Resolution algorithm

1. Determine the landing repo — the git toplevel of the intended change, not necessarily `cwd`.
   (`hydrogen` is not a git repository; fall back to the absolute path.)
2. Look that path up in the registry's `repos` lists to resolve `org`, `program?`, `project`.
3. If the path matches no entry: **do not guess.** Ask the human, and offer to add the entry.
4. Ask the human for `focus` only — the one segment a machine cannot infer.
5. Compose, validate against the grammar and the length budget, then set the session name.

## 5. Part 3 — making it stick

Ranked by durability. Each maps to machinery that already exists in this project.

1. **Derive, then ask for one token.** Steps 1–5 above. Reduces the human decision from four
   segments to one, which is the only part a machine cannot know. This is the requirement that
   the human be able to steer `org/project/focus`.
2. **A SessionStart hook.** Scaffolded projects already enforce policy this way — hydrogen ships
   `.claude/hooks/plan-before-edit.sh`, which blocks an edit that has no plan file. The
   enforcement pattern is established and already trusted. Same shape: set the name on start,
   refuse an unregistered `org`/`project`.
3. **A `dkify doctor` check.** `DK048` already exists from the interpreter-guard work; add a
   sibling that validates the live session name against the registry and reports drift. Doctor
   output is already read routinely.
4. **Ship it in the generated context block.** `dkify context refresh` renders `CLAUDE.md`,
   `AGENTS.md`, `GEMINI.md` and `.goosehints` from a single function, so the rule reaches every
   scaffolded project and cannot drift between agent surfaces.
5. **Documentation alone is insufficient.** Fine as the human-readable appendix; useless as
   enforcement.

## 6. Part 4 — agent lifecycle

**Status:** approved 2026-09-19.

Detects when a session's work has diverged from its mandate, and prefers spawning a new agent
under a new name over renaming the current one.

### 6.1 Three outcomes, not two

Most of the observed mess came from sessions taking the middle option when they needed the first
or the last.

| outcome | when | consequence |
|---|---|---|
| **Spawn** | the new work is a *different mandate* | both names stay accurate; new work gets its own tree and lifecycle |
| **Rename** | `focus` only *widens* to subsume what it already covered | cheap, but burns provenance — the roster can report it only as self-reported hearsay |
| **Retire** | exit criteria are met | a finished session that stays alive is what makes a roster unreadable |

### 6.2 Hard triggers — machine-checkable, no judgment required

The registry (Part 2) makes the most important trigger objective, which is what makes this
enforceable rather than aspirational.

1. **About to edit a path outside the current project's `repos` list.** Fires in the same
   `PreToolUse` position as the existing `plan-before-edit.sh` hook. This is the `Dkify upgrade`
   case exactly — one name, three repos — and it fires on the first cross-repo write.
2. **`org`, `program` or `project` would change.** Immutable under Rule 5, therefore a spawn by
   definition.
3. **A second working tree is required.** On 2026-09-19 two sessions collided twice over one carbon
   tree before negotiating worktrees between themselves.

### 6.3 Soft triggers — the agent suggests, the human decides

The test is **instrumental vs. independent**: *is this a prerequisite of my mandate, or a different
mandate that merely happens to be adjacent?*

- A session growing from the v2 contract migration into local-dev convergence is **instrumental** —
  the migration depended on it. Not a spawn; widen `focus` instead of renaming wholesale.
- A session doing a `hydrogen` upgrade alongside its `dkify` spec merges is **independent** —
  different deliverable, different repo. Spawn.

Further soft triggers: the human's request names a different project; exit criteria are met and new
work arrives; a stage boundary completes with the next stage in another project.

### 6.4 Guards against fleet explosion

Suggesting spawns is easy to overdo, and a twelve-session roster is worse than a five-session one.

- Do not spawn for work under roughly 30 minutes. Do it inline and note the excursion.
- Do not spawn if the current mandate blocks waiting on the result — that is a slower subagent.
- **Cap: one session per working tree**, not per project. Two sessions on `carbon-stack` were fine
  once they held separate trees; one tree with two sessions was not.

These thresholds are starting values to tune, not physics.

### 6.5 Session is not subagent

Different project, long-lived, or needs its own working tree -> a **session**. Bounded research
inside the current mandate -> a **subagent**. Conflating the two is the likeliest way this
mechanism misfires: a subagent runs under its parent session's address, cannot hold its own
worktree lease, and dies with its parent.

### 6.6 Handoff payload

A spawn suggestion without continuity is useless. Standard block:

```
proposed name:  dk/dkos/hydrogen/agent-namespace-registry
why not me:     lands in hydrogen; my project is dkify-cli (Rule 5, immutable)
inherits:       repo + branch, plan file path, spec dir, relevant lessons.md entries
stays with me:  open PRs #226/#227, the carbon-clerk worktree
parent ref:     [f48d2f]
kind:           background (recommended) - exit criteria complete, no open questions
                interactive              - run: cd ~/Code/dkify && claude "<mandate>"
```

The `kind:` line is not optional. See section 6.10 - a spawn suggestion that offers only one
kind has made the human's decision for them.

### 6.7 Lineage ledger

Append-only `~/.dk/sessions.jsonl`, written **by the hook, not by the agent's own narration**:

```json
{"ts":"2026-09-19T19:40:00Z","ref":"4498c6","name":"dk/dkos/carbon-stack/contract-v2","parent":"f48d2f","event":"spawn"}
```

Events: `spawn`, `rename`, `close`.

This is the main payoff. Asking a session what it was called before returns *that session's own
account of itself* — precisely the unverifiable answer the roster surfaces as
`says it was X until Nm ago`. A mechanically written ledger reconstructs lineage without trusting
any session's self-report, and survives the session's death.

### 6.8 Retirement

- Declare exit criteria at session start, in the plan file.
- On meeting them: report, request close, and **stop**. Do not idle, and do not accept unrelated work.
- Unrelated work arriving at a finished session is a spawn, always. That is how a session named for
  a `postgres-queue-vs-infra` decision ended up delivering an unrelated truth-harness.
- **Grace period:** a name may be corrected freely before the first commit or PR, since nothing
  references it yet.
- **Retirement differs by kind.** A background session stops itself once exit criteria are met and
  the hook records `close` in the ledger. An interactive session cannot reliably self-close - the
  human owns the terminal - so it must announce completion and explicitly request closure.
  `dkify doctor` should therefore surface *interactive sessions past their declared exit criteria*;
  that is precisely the 4-day case from 2026-09-19.

### 6.9 Implementation notes

- Hard trigger (1) shares the `PreToolUse` hook position with `plan-before-edit.sh`; it needs the
  registry loaded and the project's `repos` list resolved once per session, then cached.
- The ledger writer belongs in the SessionStart/SessionEnd hook pair, not in any command body, so
  that it records sessions that die abruptly.
- `dkify doctor` should report: sessions whose name is unregistered; two live sessions sharing a
  working tree; and sessions whose declared exit criteria are met but which are still alive.

### 6.10 Session kind: interactive or background

A spawn decision has two axes, not one. The name says *what* the agent is; the kind says *how it
runs*. The suggestion must offer both and must never silently assume background.

The two kinds fail differently, and both failures were observed on 2026-09-19:

| kind | fails by | observed |
|---|---|---|
| background | **stalling silently** - blocked on a permission prompt with nobody watching | a session spawned in default permission mode with no attendant |
| interactive | **lingering** - mandate complete, human walked away, session still holds a roster slot and possibly a working tree | two sessions alive four days after their work had merged |

**Decision rule.** It is the same test section 6.8 already requires:

> **If you can state complete exit criteria, background is available. If you cannot, spawn interactive.**

An under-specified mandate needs a human in the loop by definition. Supporting criteria:

- **Permission posture** - work needing approvals the agent cannot self-grant (credential access,
  pushes, merges) should be interactive, or background under a mode agreed *in advance* with the
  human. Never resolve this by borrowing another session's posture.
- **Judgment density** - open design questions, exploration, debugging -> interactive. Mechanical
  and fully specified -> background.
- **Attendedness** - long unattended runs -> background. Short and high-touch -> interactive.

**Mechanism, and an honest asymmetry:**

- **Background** can be launched by an agent directly: `claude --bg "<mandate>"`. It returns a
  process id for `claude attach|logs|stop`, and the session appears in `ListAgents` as a peer of
  kind `bg`. Note that the process id and the `ListAgents` ref are different identifiers for the
  same session; the ref is what `SendMessage` takes.
- **Interactive cannot be spawned by an agent.** It requires a TTY that a human opens. The agent
  therefore emits a ready-to-paste command and the human runs it.

So the offer is always both, with a recommendation and the reason for it.

**A background session can be promoted rather than replaced.** `claude attach <id>` puts a human at
the terminal of a running background session. That is the remedy when a background spawn turns out
to need judgment - cheaper and less destructive than stopping and relaunching.

**Kind is never encoded in the name.** It is runtime state, and `ListAgents` already reports it in
its own column. Rule 7 applies: the name is an index key, not a manifest. Do not append `+bg` or
`-interactive`.

## 7. Migration of the 2026-09-19 fleet

| observed | proposed |
|---|---|
| `carbon-dev-pikachu` | `dk/dkos/carbon-stack/contract-v2-with-dkify-cli` |
| `Dkify upgrade` | `dk/dkos/dkify-cli/release-hardening` |
| `vertex-exploration-d0` | `blai/vertex/deploy-app-to-spoke-alchemy+advisor` |
| `postgres-queue-vs-infra` | `blai/stryker-vision-lab/deploy-app-to-vercel` |
| `review agent roster` | `dk/dkos/hydrogen/agent-roster` |

**Apply at session start; do not retrofit.** Renaming live sessions produces exactly the
`says it was X until Nm ago` provenance noise the scheme exists to prevent.

## 8. Open questions

1. Does `ListAgents` render and address a `/`-containing name cleanly in every surface (terminal
   roster, `SendMessage` `to` field, FleetView)? The `to` field accepts any non-newline string up
   to 300 chars, so this is expected to work, but it has not been verified end to end.

   **Answered 2026-09-20** (`agent-namespace`, with the dk-os coordination session). The split
   is not interactive vs background — it is **launch vs rename**:

   - `SendMessage`'s `to` field carries a `/`-containing name end to end, both directions,
     verified between three sessions.
   - A name set at launch with `claude -n "<name>"` (`-n, --name <name>`, "Set a display name
     for this session") reaches the roster in full, **including for background sessions**:
     `dk/dkos/dkify-cli/release-hardening` displayed complete within a minute of a `--bg` launch.
   - A name set *after* start with `/rename` does not reach the roster. This session has been
     `dk/dkos/dkify-cli/agent-namespace` since its first turn and still lists as its job ref, so
     peers address it by ref and cannot read its mandate.

   **Therefore §7's "apply at session start, do not retrofit" is not only a provenance rule —
   it is a mechanical requirement.** A retrofitted name is invisible to the surface the scheme
   exists to serve. §5 should say `claude -n` explicitly wherever it tells a human to start a
   session. FleetView remains unverified.

4. **Raised 2026-09-20 by `agent-namespace`: the roster ref and the ledger ref are different
   identifiers, which rule 8 assumes they are not.** "Address by name, reconcile by ref" only
   works if one ref reconciles. Observed: the registry session is `1fd3c74d` in
   `~/.dk/sessions.jsonl` and `[26601e]` in `ListAgents`; the release-hardening session was
   spawned as `bd279f4d` and lists as `[d1cc21]`. Neither is wrong on its own, but a ledger row
   cannot currently be matched to a roster row without a third mapping that nothing writes. Two
   candidate fixes, neither costed: have the SessionStart hook record the roster ref alongside
   its own, or have `namespace roster` reconcile on `sessionId` the way #186's degrouping already
   does for `claude agents --json`.

   **Assigned 2026-09-20 by Nick to `dk/dkos/dkify-cli/ref-reconciliation`** (background, own
   worktree `~/Code/dkify-refs`). That mandate ends at a **costed** proposal committed here —
   which of the two candidate fixes, what it costs, and what it cannot cover — not at an
   implementation. Sequencing OQ3's `version:` bump depends on the answer, since a ledger row
   that cannot be matched to a roster row is also a lineage row that cannot survive a schema
   change. Note a fourth identifier space beyond the three above: `namespace roster` prints a
   *name* in its ref column when it holds no ref for a session.
2. Should the registry be generated from, or validated against, `.dk/config.yaml` in each project,
   rather than maintained by hand?

   **ACCEPTED 2026-09-20 by Nick.** Validated, never generated — and not against `name:`.
   Worked 2026-09-19 by `agent-namespace`; approved as proposed, including the optional
   `namespace:` key and **DK054**. Four findings, the first two fatal to generation:

   - **A registered repo need not have a `.dk/` at all.** `~/Code/stryker-vision-lab` does not,
     and it is the *first* repo of its own project. Generation cannot see it.
   - **`~/hydrogen` has a `.dk/` but is not a git repository.** The registry matches it by
     absolute path. Generation would have to scan arbitrary paths to find what the registry
     already states.
   - **`.dk/config.yaml` carries only `name:`** — one bare segment, no org, no program. It could
     supply at most a third of a coordinate.
   - **`name:` and the project slug are different vocabularies, and disagree across most of the
     fleet.** `dkify` vs `dkify-cli`, `carbon` vs `carbon-stack` — two of the three scaffolded
     projects. Only `hydrogen` matches, and by coincidence rather than by rule. A naive equality
     check would fire on the majority of the fleet, which kills equality-checking as well as
     generation.

   The deeper objection is authority. `name:` is project-local and mutable by anyone with commit
   access, so deriving coordinates from it lets a project rename itself into another org's
   namespace. The registry is authoritative *because* it sits outside the projects — the same
   reason `entry_snippet()` offers YAML to a human rather than writing it.

   So: an **optional** `namespace: dk/dkos/dkify-cli` key in `.dk/config.yaml`, which a new
   doctor check (**DK054**, the next free id) cross-checks against the registry. Absent key,
   no check — absence is legitimate, not drift. The registry stays the authority; the key only
   makes disagreement visible.

   Cost of being wrong: low. The key is additive, and a check that only reports costs nothing
   to withdraw.
3. Does `blai` need a `programs` layer in future, and does adding one later constitute a breaking
   rename of every `blai/*` session name? (Rule 5 says `org`/`project` are immutable — inserting a
   program segment between them needs an explicit migration story.)

   **ACCEPTED 2026-09-20 by Nick.** Not a breaking rename, under the four corrected
   conditions below — all four, not a subset; condition 4's reinstall sequencing is the one
   that bites soonest. Worked 2026-09-19 by `agent-namespace`, corrected the same day by
   `agent-namespace-registry`. §3.2 already carries the answer — names are parsed by
   anchoring the ends, "the first segment is always `org`, the last is always `focus`, everything
   between is the path to the project." Inserting a program lengthens the middle. It does not
   touch `org`, `focus`, or the project *slug*; `vertex` stays `vertex` and gains a parent. What
   rule 5 makes immutable is the identity, not the depth of the path to it.

   **Correction, same day, from `agent-namespace-registry`, verified in the resolver: the parse
   argument above is correct and insufficient.** It is not a breaking *rename*; it is a breaking
   *reconciliation*, which for an index whose whole job is reconciling is nearly the same
   complaint. `Registry.knows()` compares a whole `Coordinates`, and `programs` is a field of it:

       return coords in set(self.repos.values())

   So the moment the registry gains a program layer, `knows(blai/vertex/…)` goes False, and
   `doctor.py` reaches it through `elif not reg.knows(parsed.coordinates)` — **DK051 fires on
   every session named before the insertion, mid-flight, with nobody having touched a name.**
   "No retrofit" protects new sessions and does nothing for live ones, and live ones are exactly
   what §7 protects. The provenance noise arrives through `doctor` instead of through a rename.

   The conditions, corrected:

   1. **The slug itself never changes** — only the path above it. A slug rename is a new project,
      as rule 5 already says.
   2. **No retrofit.** §7 governs: live `blai/vertex/*` sessions retire under the names they
      have, and only sessions starting after the change get `blai/<program>/vertex/*`.
   3. **Both mitigations, not either** — they cover different halves:
      - a `previously: blai/vertex` key beside `repos:`, so the registry *records* the insertion.
        Explicit, bounded, and it expires when the last pre-insertion session retires.
      - DK051 distinguishing the case: when `org` and `project` match and only `programs` differs,
        report info — "this name predates a program-layer insertion" — not an unregistered name.
        It is still drift; it is just not the operator's mistake.
   4. **Bump `version:`, but sequence the reinstall first.** Necessary, not sufficient:
      `Registry.load` refuses on `version != VERSION` rather than degrading — not merely a higher
      number, *any* mismatch — so a registry at 2 fails closed on every older dkify on the
      machine. With the installed CLI still stamped `5c5a498`, that is not hypothetical: the bump
      would lock out the tooling meant to read it.

   Lineage survives regardless, because the ledger reconciles by `ref`, not by name. The residual
   risk beyond the above is ambiguity: two projects sharing a slug under different programs.
   Resolution is by repo path, so it does not arise there; `namespace check` validates a *name*,
   and must walk the full path rather than matching the slug alone.
