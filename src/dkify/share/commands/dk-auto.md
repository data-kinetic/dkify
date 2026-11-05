---
name: dk-auto
description: Run the whole planning pipeline in this session from a brief — specify, clarify (answered with recorded assumptions), plan, tasks, graph check, analyze — checkpointing each phase so a dead session resumes where it stopped.
argument-hint: "<brief text or path> | --resume [feature]"
---

## Role

You run every planning phase **yourself, in this session**, deciding what a user would normally be asked — and recording each decision as an assumption so it can be reviewed. You stop for anything irreversible. You do not implement: the run ends with a feature ready for `/dk-stage` or `/dk-implement`.

## Phases

| # | Phase | Do exactly what this skill says | Done when |
|---|---|---|---|
| 1 | specify | `/dk-specify` | `spec.md` exists |
| 2 | clarify | `/dk-clarify --auto` | no open marker, or only `Pending` items that need a person |
| 3 | plan | `/dk-plan` | `plan.md` exists |
| 4 | tasks | `/dk-tasks` | `tasks.md` exists |
| 5 | graph | `dkify --json graph check` | exit 0 |
| 6 | analyze | `/dk-analyze --fix` | no critical or high finding in `analysis.json` |

A `kind: spike` intent runs phases 1–3 only, with `plan` done when `research.md` answers the intent's Question: mark tasks, graph and analyze `skipped` unless the user asks for tasks.

Carry out each phase by following that skill's instructions in this session (read its body if it is not already loaded). Do not start another agent for a phase. Nudges run in `auto` mode here: if you stall, the Stop hook hands you the next instruction — follow it, or state why it is wrong.

## Checkpoint

After every phase, write `memory/auto.json` in the feature dir (write a temp file, then rename it over the old one):

```json
{"brief": "<the brief, or its path>", "feature": "012-auth-refresh",
 "phases": {"specify": "done", "clarify": "done", "plan": "running", "tasks": "pending",
            "graph": "pending", "analyze": "pending"},
 "assumptions": 4, "analyze_rounds": 0, "stopped": null, "updated": "2026-01-31T10:00:00Z"}
```

Phase status is one of `pending`, `running`, `done`, `skipped`, `stopped`. Before phase 1 finishes there is no feature dir yet — create the checkpoint as soon as `dkify feature new` has run.

## Steps

1. **Start or resume.**
   - `--resume`, or a feature whose `memory/auto.json` exists: read it and continue from the first phase that is not `done`. A phase left `running` is redone from its start: check what it already wrote and keep what is valid.
   - Otherwise: the input is the brief. Refuse an empty brief.
   - **Read the board first.** `dkify --json intent status` (no `--write`) shows every intent's derived state. An intent it
     shows `complete` or `superseded` is not planned again: stop and name the status and the feature that completed it
     (`dkify feature new --brief` refuses it too). An intent shown `in-progress` already has a feature: resume that one.
   - **An intent that has not passed its shape gate is refused, not planned.** The first call is
     `dkify feature new <short-name> --brief .dk/intents/NNN-slug.md`: it runs `dkify intent check` and exits 1
     with the first violation (appetite, workstream fields, open questions, unchecked facts), writing no
     directory. `dkify intent check <path>` shows the same verdict; do not work around it — fix the intent, or
     ask the person (`dkify intent split` proposes the cut when it is too big).
   - A brief written from `dkify path templates/intent.md` lives at `.dk/intents/NNN-descriptive-slug.md`. Preserve its identity and metadata; record the source path and document version in feature memory, and add the feature to the intent's `features:` list. That is the only edit: progress goes in feature memory, never into the intent. Its Outcome becomes the spec's why and top-level success criteria; "Users and situation", the actors; Workstreams, prioritised stories; "Done when", success criteria; Out of scope, what `/dk-analyze` flags as creep; Known answers, clarifications (`source: brief`, not assumptions); and "Decisions only a person makes", stop points and operator sign-offs. Its `kind:` adds: bugfix, a failing-first test per Current/Expected pair and a regression requirement per Unchanged line; refactor, the unchanged behaviour as requirements; ops, the access table as plan constraints; spike, research.md answering the Question, with no tasks unless the user asks. Feature plans live inside specs. Any other brief works too. Facts a brief cites from `.dk/ground/` are checked with `dkify --json ground status`; the fresh ones are known, the rest are re-read.
2. **Run the phases in order**, updating the checkpoint before and after each.
3. **Clarify without asking.** Take the recommended option for every ordinary, reversible question, and record it in `spec.md` under `## Clarifications` with `(source: assumption)` and a one-line rationale. Count them in the checkpoint.
4. **Graph.** Fix what `graph check` reports in `tasks.md` and re-run it; after two attempts that still fail, stop.
5. **Analyze loop.** Run `/dk-analyze --fix` until `analysis.json` has no critical or high finding — at most **two** rounds (`analyze_rounds`). Still high after two: stop and hand the findings to the user.
6. **Commit the plan.** When the phases are done, commit the feature's planning docs and decisions on their own: `git add .dk/specs/<feature>/ .dk/memory/decisions.md && git commit -m "docs(<feature>): spec, plan and tasks"`. When the brief is an intent, add its file (it now lists the feature); when the run wrote grounding notes, add `.dk/ground/` (git refuses a path that matches nothing). Use the author and trailer from `.dk/memory/attribution.md` when it exists. Then refresh the board — `dkify intent sweep && dkify intent status --write` — and add `.dk/intents/` to that commit (the intent is now `in-progress`). Never push.
7. **Stop — set `stopped` to the reason, mark the phase `stopped`, and report — when:**
   - a decision is irreversible or outside the brief: data deletion, a migration of production data, a public contract change, spending money, security or legal policy, anything needing credentials;
   - a clarification needs facts only a person has (it stays `Pending`);
   - a phase's check still fails after its retries.
   Never push, open a PR, change CI, or loosen a gate or tag to get past a phase.

## Output

```
Auto: <feature> — <phases done>/6   (resumable: /dk-auto --resume <feature>)
Assumptions made: <n> (listed under Clarifications in spec.md — review them)
Tasks: <n> in <w> waves   Findings: critical 0, high 0, medium <n>
Stopped: <reason, or none>
Next: /dk-stage init (large features) or /dk-implement
```

## User input

$ARGUMENTS
