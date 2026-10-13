# Feature memory: 001-dkv3-port

Short-lived context for this feature, read at the start of every session that works on it. The changelog (`changelog.md`) is the diary.

## Key constraints

- `.dk/memory/principles.md`; `AGENTS.md` conventions (stdlib only, emit everything, exit codes 0/1/2/3, tests unit + acceptance with `DKIFY_HOME` in a temp dir).
- Core line budget `CORE_LINES = 11000`, 10,956 used at `3eb8210`: never edit it here (blocker B1 in the brief).
- Hook p95 < 80 ms; `--version` < 60 ms. On this shared host, run local gates with `DKIFY_BUDGET_SLACK=2`; CI keeps 1.0.
- Attribution: author `Dkify by Data Kinetic <dkify@datakinetic.com>`, trailer `Buy the ticket. Take the ride.` + `Co-Authored-By: Dkify <dkify@datakinetic.com>`; no Claude/GPT lines.

## Important context

- Source of truth: `briefs/00-dkv3-port-to-3.5.md` (one section per Plane item, reuse map, exit gates, staging, blockers).
- Plane client → the plane plugin in data-kinetic/dk-harnesses `plugins/plane` (B2, delivered 2026-10-07; D006); run sync → dkify-ops C3 (B3). Neither is built here.
- One stage = one draft PR against `main`, titled `[DKOSPLAT-n] … (3.5 port)`.

## Open questions

- [ ] B1: the owner's ruling on `CORE_LINES` (Philipp).

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Stages: `stage-status.md`
- Blockers: `memory/blockers.md`
