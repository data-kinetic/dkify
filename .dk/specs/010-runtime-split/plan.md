# Implementation Plan — Runtime Split

**Date:** 2026-09-19 (revised same day against `main` @ `697bf60`)
**Spec:** [spec.md](spec.md)
**Implementation home:** dkify. **No Carbon PR.**

## Summary

Invert the executor's canonical command form so it agrees with the rest of the
package, generate its allow-list from the catalog, then fix the project-side
surface. The runner, the image and the placement providers already exist and are
not touched.

## Technical context

| Dimension | Value |
|---|---|
| Language | Python >= 3.11 |
| New runtime deps | **none** |
| Touches | `execution/contract.py`, `commands.py`, `run_sync.py`, `agents/goose.py`, `scaffold/artifacts.py`, `templates/commands/*.md` frontmatter |
| Does not touch | `deploy/`, `execution/{server,worker}.py` semantics, any schema, the Carbon repo |
| Tests | pytest; shared normalization fixtures mirroring `carbon-core/runs/command-normalization.fixtures.json` |
| Prerequisite | [009](../009-config-state-authority/) Phase 5 merged — **met** 2026-09-20, [#209](https://github.com/data-kinetic/dkify/pull/209) |

## Why 009 first

A headless run's outcome comes home through the result envelope and the ledger,
not through git (D208). Today the ledger is git-ignored and the checkbox is the
committed truth, joined by a reprojection with two call sites. Widening headless
coverage on that foundation multiplies disagreements nobody notices.

## Phases

### Phase 1 — Invert the canonical form (1-2 days)

The whole of A-INV in [memory/decisions.md](memory/decisions.md).

- `COMMANDS` becomes the dashed canonical set, generated from the catalog.
- `validate()` upgrades v1 -> dashed; stops downgrading v2 -> dotted
  (`contract.py:46-53`).
- `to_v1_command()` restricted to v1 emission; a test asserts no other caller.
- Fixture parity with Carbon's `command-normalization.fixtures.json`.

**Gate:** a v2 request validates with no command rewrite; a v1 request is
upgraded; `schemas/dk.execution.v1.json` is byte-identical; `git diff` in the
Carbon repo is empty.

### Phase 2 — Headless coverage (1-2 days)

- `headless: true|false` in command frontmatter, default false.
- Non-headless command rejected at validation with a reason.
- Unknown command rejected naming the installed set.
- Request-time widening prohibition unchanged (FR-108).

**Gate:** every installed headless-capable command validates; an uninstalled one
is rejected and creates no job.

### Phase 3 — Project surface (1-2 days)

- Measure, per agent, whether the CLI resolves a pointer to
  `.dk/commands/<name>.md` in print mode. `commands.py`'s docstring asserts
  codex, gemini, qwen, cursor and opencode cannot — **verify, do not inherit.**
- Apply: pointer where supported, full copy where not.
- `.goose/slash-commands.yaml` into the manifest; stop registering orphan
  recipes (`agents/goose.py:459`). *(Also listed as 009 T081.)*
- Per-command size budget; overflow into the reference bundle.
- Confirm `DK_VENV` resolution is not regressed, including
  `.dk/make/common.mk:38`.

**Gate:** rendered surface shrinks by the measured amount; every agent still
resolves every command in print mode; `gates.py:96 preflight` green.

### Phase 4 — The plan hook (half day)

- `plan-before-edit.sh` derives the feature from the edited path and checks
  *that* feature's `plan.md`; falls back to today's behaviour only outside
  `.dk/specs/`. Or delete it and say so.

**Gate:** an edit under a plan-less feature blocks; under a planned feature
passes; the hook no longer passes unconditionally.

## Risks

| Risk | Mitigation |
|---|---|
| Inverting the canonical form breaks a v1 consumer | FR-104: v1 schema and `dk.run.sync.v1` untouched; FR-103 test pins where `to_v1_command()` may be called |
| The two normalizer ports drift | FR-105 shared fixture triples |
| Widening `COMMANDS` exposes commands that assume a human | FR-106 `headless` flag, default false |
| Pointer renders break an agent silently | Phase 3 measures first, then re-tests every agent |
| 009 slips and this ships anyway | D208 and "Why 009 first" |

## Out of scope

NG-101..105. In particular: no Carbon change, and no re-litigation of D201,
D202 or D205 — those describe shipped architecture.
