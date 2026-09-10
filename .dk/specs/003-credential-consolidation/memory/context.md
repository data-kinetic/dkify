# Context — 003-credential-consolidation

**Created**: 2026-09-09 · **Branch**: `spec/003-credential-consolidation`

## Decisions taken at specify time

| # | Decision | By |
|---|---|---|
| D1 | **dkify is the prime CLI.** dk-cli's client surface folds into it (dkify#74). | owner, 2026-09-09 |
| D2 | **platform-api's `dk_clerk_*` layer stays as-is until the CLI merge.** Its defects are fixed in place, not redesigned. | owner, 2026-09-09 |
| D3 | **Verity's separate Clerk tenant is deliberate** and out of consolidation scope. | owner, 2026-09-09 |
| D4 | dkify keeps a **local** credential store; carbon is a **broker**, not a vault. | recommended and accepted |

## Related

- **dkify#74** — fold dk-cli into dkify. This spec assumes that direction (A1) without
  depending on its completion.
- **dk-mcp#15** — the Clerk introspection fix that prompted this work (R-00).
- **dkify#72** — `dk.secrets.v1`, the declaration mechanism FR-012 generalises.

## Where the evidence lives

`research.md`, measured 2026-09-09. It carries `file:line` for every load-bearing claim so
the audit does not need repeating. Four defects (R-03a, R-03b, R-04a, R-06a) need no design
decision and are US-1.
