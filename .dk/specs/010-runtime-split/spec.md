# Feature: Runtime Split

The runner is built. Finish it: one canonical command form, every command
headless-capable, and a project surface small enough to hand a sandbox.

**Implementation home:** dkify. **Carbon changes: none.**
**Date:** 2026-09-19 (revised same day against `main` @ `697bf60`)
**Depends on:** [009-config-state-authority](../009-config-state-authority/)

---

## Summary

The first draft of this spec proposed building a headless runner. It already
exists: `python -m dkify.execution` with `prepare` / `run` / `serve`, a
per-commit image pinned to GHCR by 40-char sha, and three Carbon placement
providers (ARC, E2B, local) that all drive it. See
[memory/context.md](memory/context.md) for the four draft findings that did not
survive the pull.

What remains is smaller and sharper:

1. `COMMANDS` is a hand-maintained literal of **five of twenty-three** commands.
2. The executor normalizes **backwards** — it downgrades a correctly-dashed
   `dk.execution.v2` request to dotted v1 so it can check a dotted allow-list,
   while the rest of dkify treats dashed as canonical.
3. The *project* surface, not the package, is what is slow and duplicated.
4. `plan-before-edit.sh` gates nothing.

---

## User Scenarios & Testing

### US-1: One canonical command form (P1)

**As a** maintainer,
**I want** `dk-plan` to be the command id everywhere inside dkify,
**so that** no module has to convert backwards to validate a correct request.

```gherkin
Given a dk.execution.v2 request with command "dk-plan"
When the executor validates it
Then the command is already canonical and is not rewritten
And it is checked against the dashed allow-list

Given a dk.execution.v1 request with command "dk.plan"
When the executor validates it
Then the command is upgraded to "dk-plan"
And validated against the same dashed allow-list
And any v1 artefact emitted in response is projected back with to_v1_command()
```

```gherkin
Given the frozen v1 wire contract
When this change ships
Then schemas/dk.execution.v1.json keeps its dotted enum unchanged
And dk.run.sync.v1 still carries dotted ids to Carbon
And no Carbon code changes
```

### US-2: Any command runs headless (P1)

```gherkin
Given a project with commands dk-specify .. dk-taskstoissues installed
When the execution service validates a request naming any headless-capable one
Then the request is accepted
And the allow-list was generated from the catalog, not a literal set

Given a request naming a command that is not installed
Then it is rejected with the installed set in the error, and no job is created

Given a request naming an installed command declared headless: false
Then it is rejected at validation with a reason, not failed mid-run
```

### US-3: The project surface is small (P2)

```gherkin
Given a project whose .dk is 124 MB, 123 MB of it .dk/.venv
When that project is prepared for a headless run
Then the venv is not transferred
And tool resolution goes through DK_VENV to the pinned image interpreter
And gates preflight passes without a project-local venv
```

### US-4: The plan gate gates something (P2)

```gherkin
Given feature 014-example has no plan.md, and feature 001-other has one
When an agent edits a file under feature 014-example
Then the hook blocks and names 014-example
```

---

## Requirements

### Canonical form (the inversion)

- **FR-101** `execution/contract.py` `COMMANDS` is the **dashed** canonical set,
  generated from the installed command catalog.
- **FR-102** `validate()` upgrades: a v1 request's command is normalized to
  dashed; a v2 request's command is already canonical and is not rewritten.
  The current `candidate["command"] = legacy_name(...)` downgrade is removed.
- **FR-103** `to_v1_command()` is called only where a v1 artefact is produced —
  the `dk.run.sync.v1` projection and any v1 response path. A test asserts no
  other caller.
- **FR-104** `schemas/dk.execution.v1.json` and its dotted enum are unchanged.
  `dk.run.sync.v1` still carries dotted ids. **No Carbon change is required or
  made.**
- **FR-105** A shared fixture set mirrors Carbon's
  `packages/carbon-core/runs/command-normalization.fixtures.json`, so both ports
  of the normalizer are tested against the same input/canonical/v1 triples.

### Headless coverage

- **FR-106** Every command declares `headless: true|false` in its frontmatter;
  default false. A non-headless command is rejected at validation with a reason.
- **FR-107** The rejection error for an unknown command names the installed set.
- **FR-108** Widening `COMMANDS` does not widen what a request may attach. The
  existing prohibition on request-time MCP/env widening stands.

### Project surface

- **FR-109** A headless run never transfers the project's `.dk/.venv`.
  Resolution is through the existing `DK_VENV` seam (`gates.py:113`,
  `implement.py:365`, and `.dk/make/common.mk:38` as the make knob). Not regressed.
- **FR-110** Per agent, determine whether the CLI resolves a pointer to
  `.dk/commands/<name>.md` in print mode. Pointer where it can, full copy where
  it cannot, recorded with evidence.
- **FR-111** `.goose/slash-commands.yaml` is manifest-tracked, and orphan files
  in `.goose/recipes/` are not registered as commands (`agents/goose.py:459`).
- **FR-112** Per-command size budget; overflow moves into the existing reference
  bundle at `.dk/commands/reference/<name>/`.
- **FR-113** `plan-before-edit.sh` is feature-scoped or removed.

### Non-goals

- **NG-101** A new HTTP run surface (D206).
- **NG-102** Changing `dk.execution.v1`, `dk.execution.v2` or `dk.run.sync.v1`.
- **NG-103** Any change in the Carbon repo.
- **NG-104** Re-litigating D201/D202/D205 — they are observed architecture.
- **NG-105** A second local venv, or removing `.dk/.venv` from local use.

---

## Success criteria

- A v2 request passes validation with no command rewrite; a v1 request is
  upgraded; both hit the same dashed allow-list.
- `to_v1_command()` has no caller outside v1 emission, asserted by test.
- A headless request naming any installed headless-capable command validates.
- Zero lines changed in the Carbon repo.
- `plan-before-edit.sh` blocks an edit in a feature that has no plan.
