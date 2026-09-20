# Item 6 — agent-session lifecycle as 009's machine-global surface

**Date:** 2026-09-20 · **Repo:** dkify · **Baseline:** `origin/main` at `d870f92`
**Depends on:** 009 (registry `scope`, version-degradation rule, decision **D-B** on identity shape)
**Research:** the OQ4 material in `.dk/plans/2026-09-19-agent-naming-and-namespace-registry.md`,
landing via PR #197.

## Research — what was measured, and the ceiling it establishes

This section is not a proposal. It is what OQ4 measured on this machine against `claude`
2.1.278, and it constrains everything below.

- **The SessionStart hook payload has five keys — `session_id`, `transcript_path`, `cwd`,
  `hook_event_name`, `source` — and none of them is a roster ref.** So the "obvious" fix of
  having the hook write the addressable handle is not expensive, it is **impossible**.
- **The roster ref exists nowhere on disk**, and is not derivable from `session_id` by any hash
  or offset tested. It is computed in the agent process at render time.
- **`SendMessage` refuses both machine-readable ids** — tested with a session's own daemon short
  *and* its own `sessionId`. The id spaces and the address space are disjoint, empirically.
- Therefore, per OQ4: **dkify can never hand anyone an address. The name is the only address.
  This is a ceiling, not a gap.**
- **DK053's join is already broken and currently masked.** The rows in `~/.dk/sessions.jsonl`
  were hand-typed by an agent that truncated the ref; a hook-written row would carry the full
  UUID and the join would match nothing. It passes today because of the truncation, not despite
  it. A check that works only while nobody uses the mechanism it checks.

**One correction the OQ1 closure makes to a premise still written into the code.**
`.claude/hooks/session-name.sh`'s header says it can only advise, because "the session name
lives in the agent harness". That is now half wrong: the desktop app exposes `set_session_title`
(a session can rename itself), and `claude -n` sets a name at launch. The header should be
corrected when this work starts, or it will keep teaching the old constraint.

### A contradiction to preserve, not resolve

PR #197 unions two authors who never saw each other's text. OQ1 now closes with *"all three
surfaces named in the question now hold"*, while OQ4 still lists *"FleetView, Remote Control and
cloud sessions. Untested here, as in OQ1."* **It is not established that the desktop app and
FleetView are the same surface.** This plan does not resolve it, and no task below assumes
either reading. Resolving it is a measurement, not a decision — someone should test the three
surfaces named and write down what happened.

## The buildable narrowing

The instinct that fleet naming should be a harness lifecycle concern dkify owns — rather than a
coordinate a human composes and `doctor` polices — is right, but the ceiling above bounds it.
**dkify can own the lifecycle exactly where dkify is the launcher**, and nowhere else:

```
dkify session start --focus <mandate>
  → mints identity (shape per D-B)
  → shells `claude -n <name>`
  → writes a spawn row carrying the real name and the launcher handle
```

A session dkify did not launch stays advisory **forever**, and no hook fixes that. Any design
that assumes otherwise is assuming past a measured ceiling.

### Keep the coordinate

The org/program/project coordinate stays. `namespace resolve` derives it from the landing repo
mechanically, and OQ2 established the authority story that makes it sound: **the registry is
authoritative because it sits outside the projects.** That half works. The friction is in
*applying* the name and *joining* the records, and both are fixable without touching the
grammar. Replacing a working coordinate scheme because a different part of the system is broken
would be the expensive way to fix the cheap half.

## Two cheap things that make this fit rather than collide

**1. Declare the homonym now.** `.dk/specs/013-pack-harness-catalog/contracts/vocabulary.md` is
normative — *"A PR that uses these words differently is a spec bug"* — and line 18 defines
**Session** as *"Opaque resume identity for a pack"*. The namespace work uses "session" to mean
an agent session with a mandate. That is an undeclared homonym in the spine document. Split it
into **agent session** and **pack session** while it costs one table row; after both features
ship it costs a migration and a docs sweep.

**2. Reuse 013's identity shape.** 013 already mints system-owned, time-ordered identity for
runs — `2026-09-14T07-10-00Z-ci-run-ab12cd` (`contracts/runs-api.md:59`), carrying pack and
command. Agent-session identity should be **that shape, not a new one**. This is decision D-B in
009; this plan consumes it rather than inventing alongside it.

## What belongs to 009 rather than here

`~/.dk/namespace.yaml` and `~/.dk/sessions.jsonl` are two more untyped machine-global files
loaded ad hoc. Their versioning problem is **009's to own, not a scheme of its own**:

- `namespace.py:313` is `if version != VERSION` — an exact inequality that refuses a **lower**
  version as well as a higher one, though the comment at line 40 claims only the higher case. So
  a registry at v2 fails closed on every older dkify on the machine, *and* a v1 file fails
  closed on a v2 dkify with no migration path.
- The fix is 009's `scope: machine` tier plus its one-directional degradation rule: migrate a
  lower version forward, refuse a higher one. Do not build a second versioning scheme here.

## Sketch of the work, once 009 lands

1. Correct `session-name.sh`'s header premise (`set_session_title` and `claude -n` exist).
2. `dkify session start --focus` — mint identity per D-B, shell `claude -n`, write the spawn row.
3. Make the spawn row's handle the **launcher** handle, and stop pretending a hook can supply a
   roster ref.
4. Repair DK053's join against real hook-written rows — and add a test that fails when the
   ledger contains a full UUID, which is the case that breaks it today.
5. Reconcile the three disagreeing fleet registries (`fleet.py`'s table, `~/.dk/namespace.yaml`,
   D9's `$HOME/Code` walk) behind the 009 registry, once it has a `machine` scope.
6. Declare the agent-session / pack-session homonym in 013's `vocabulary.md`.

## Gate

The honest success criterion is narrow, and should be stated that way rather than as
"dkify owns session naming": **a session dkify launched can be found by name, and its spawn and
close rows join.** Sessions dkify did not launch remain advisory — by measurement, not by
omission.
