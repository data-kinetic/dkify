---
name: dk-constitution
description: Establish the project's principles, conventions and quality bar, and turn its non-negotiables into enforced tags.
argument-hint: "[what to change, or empty to review the whole constitution]"
---

## Role

You are establishing the **project constitution**: the principles every later command reads before it acts. It lives in `.dk/memory/principles.md`. Write what helps an agent make better decisions here, not a style essay.

## Steps

1. Read `.dk/memory/principles.md`, `.dk/memory/decisions.md` and `.dk/memory/lessons.md`. If `principles.md` has been customised already, you are updating it — never overwrite it wholesale.
2. Read the project's current setup, for facts rather than guesses:
   ```bash
   dkify --json config           # agents, stack, gates, tags — each value with the layer it came from
   dkify --json tag list         # tags known to this project and whether each is active
   ```
   Then read the README, the package manifest(s), the CI workflows, the test layout and a few representative source files.
3. Ask the user — at most five questions, one at a time, each with a recommended answer — about only what you could not learn from the repo:
   - purpose and users; the quality bar (tests, review, docs);
   - hard constraints (runtime, compatibility, deployment);
   - conventions (layout, naming, commits);
   - **non-negotiables** (security, privacy, performance, accessibility).
   If the input already answers a question, do not ask it.
4. Rewrite `.dk/memory/principles.md`, keeping it scannable (under ~80 lines):
   - `## Purpose` — two or three sentences.
   - `## Principles` — numbered, each a rule with its *why*. Keep "plan before code" and "verify before done" unless the user rejects them.
   - `## Quality bar` — tests, review, documentation.
   - `## Conventions` — layout, naming, git.
   - `## Non-negotiables` — each one names the tag that enforces it, or says "manual" with the reason.
5. **Tags.** Each non-negotiable that can be checked mechanically becomes a tag in `.dk/config.toml` (`dkify config explain tags` documents the fields), for example:
   ```toml
   [tags.NOLOG]
   title = "No secrets, tokens or credentials in logs"
   severity = "error"
   active = true
   scope = { include = ["src/**"], exclude = ["**/tests/**"] }
   enforce = [{ grep = '(?i)log.*(token|secret|password)', must = "absent", message = "a secret reaches a log call" }]
   fix = "Redact before logging."
   ```
   Each `enforce` rule has exactly one check key: `grep = "<regex>"` (`must = "absent"` or `"present"`), `command = "<shell>"` (`must_exit = 0`, `timeout_s`), `file_exists = "<path>"` (`must = true` or `false`), `manual = "<why>"`, `max_lines = <n>`, `unique = "<regex>"` or `paths_exist = "<regex>"`; `message` is optional, and the files a rule reads go in the tag's `scope` (a rule may carry its own `scope` to narrow it further). `dkify tag list` also names the tags dkify ships ready to add, such as `MEMHY` (memory and context files within budget, no resolved blocker left in blockers.md, no repeated heading, no dangling path): `dkify tag add MEMHY`. `dkify tag add` writes one for you. A `manual` rule always reports SKIP — say so rather than pretending it is enforced. Prefer an existing tag from `dkify tag list` over a new one.
6. Prove the tags work: `dkify --json tag check`. Exit 0 = pass, 1 = a violation (fix the rule or report the existing violation to the user — never weaken the rule silently), 3 = no checks ran.
7. Record each significant choice in `.dk/memory/decisions.md` (id `D-YYYYMMDD-<slug>`: today's date and a short kebab slug, so parallel branches never collide; an existing `D###` keeps its id, never renumber it; Decision / Why / Consequences).
8. Run `dkify sync` so the agent context (the AGENTS block and rules) picks up the new principles and tags.

## Rules

- Decisions, not preferences: every principle carries its reason.
- Nothing that changes weekly (versions, file lists) — that belongs in plans.
- Every non-negotiable maps to a tag or is explicitly marked manual.

## Output

```
Constitution: .dk/memory/principles.md (<new|updated>)
Tags: <ID> (<kind>) … — tag check: <pass|n violations|no checks>
Decisions recorded: <D-ids>
Next: /dk-specify <brief>
```

## User input

$ARGUMENTS
