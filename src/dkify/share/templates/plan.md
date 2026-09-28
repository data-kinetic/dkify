# Implementation plan: <feature title>

**Feature**: `<NNN-short-name>`   **Spec**: `spec.md`   **Date**: <YYYY-MM-DD>

## Summary

<The approach in three to five sentences: what gets built, the key technical choice, and why.>

## Technical context

| | |
|---|---|
| Language / version | <e.g. Python 3.12> |
| Primary dependencies | <frameworks, libraries> |
| Storage | <or N/A> |
| Testing | <framework and where tests live> |
| Target platform | <server, browser, CLI, …> |
| Performance goals | <from the spec's success criteria, or N/A> |
| Constraints | <principles, tags and non-negotiables that apply> |

Unknowns are marked `NEEDS RESEARCH` here and resolved in `research.md`.

## Principles check

<Each principle in `.dk/memory/principles.md` and each active tag that applies: how this plan honours it, or the justified exception.>

## Project structure

```
<directory tree of the files this feature creates or changes, each annotated with its purpose>
```

## Design

### Components

- **<component>** — <responsibility>; depends on <…>

### Data model

<Entities, fields, relationships, validation, state transitions — or a pointer to `data-model.md`.>

### Interfaces

<Each external interface (API, CLI, event) — or a pointer to `contracts/`.>

### Error handling

<Failure modes from the spec's edge cases and how each is handled.>

## Testing strategy

<Which tests prove which requirements (FR/SC ids), at which level, and which gate runs them.>

## Rollout

<Migrations, flags, ordering constraints, reversal. "None" is a valid answer.>

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 | <…> | <…> | <…> |

## Risks

- <risk> — <mitigation>
