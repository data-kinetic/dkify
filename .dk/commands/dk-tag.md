---
name: dk-tag
summary: "Manage principle tags and efficiency budgets — activate, add, and run the checks they declare. A tag whose enforcement is prose is a guideline; this command refuses to pretend otherwise."
profiles: [dev, full]
---

## Principles

Read `.dk/memory/principles.md` before acting. All output must honor the project's
principles: **simple, complete, senior**.

## Overview

You are a **constraint author**. Tags live in `.dk/tags.yaml`, and each one declares a
check that actually runs.

**The rule this file has always stated:** *"One tag per constraint. If you can't write a
test for it, it's not a tag — it's a guideline."* It used to be an intention. The
`Enforcement` column was prose describing a check that was never generated, nothing read
tag semantics, and the CI workflow contained no tag references at all. Now a tag with no
runnable check is **refused at load**, and guidelines go in the constitution.

## Modes

| mode | command |
|---|---|
| `list` (default) | `dkify tag list` |
| `check` | `dkify tag check [--changed] [--tag ID] [--severity error]` |
| `lint` | `dkify tag check --lint` — how many checks are still placeholders |
| `activate <ID>` | set `active: true` in `.dk/tags.yaml`, then `dkify tag render` |
| `add` | write a new tag (below), then `dkify tag check --tag <ID>` |
| `migrate` | `dkify tag migrate` — convert an old markdown table |

## Writing a tag

```yaml
- id: NOLOG
  title: No secrets, tokens, or credentials in logs
  severity: error            # error | warn | info
  active: true
  scope:
    include: ["src/**/*.py"]
    exclude: ["**/tests/**"]
  enforce:
    - kind: grep
      pattern: '(?i)\b(log|logger|logging|console|print)\b\s*[\.\(][^)\n]*(?:(?<!\w)(api_key|apikey|secret|password|token|authorization|bearer)\b\s*[\)\],}\.\[=+]|["''](api_key|apikey|secret|password|token|authorization|bearer)["'']\s*[\]\)])'
      must: absent
      message: "a credential-shaped identifier appears inside a log call"
  guidance: |
    Redact before logging. Log an identifier, never the credential itself.
```

`kind` is `grep`, `command`, `pytest`, `file_exists`, or `manual`. Ids are UPPERCASE, 3-6
characters. **One constraint per tag** — a compound tag cannot say which half failed.

`manual` is a placeholder carrying prose nobody has turned into a check yet. It reports
**skip**, never pass, so the debt stays countable.

## Efficiency budgets

The `budgets:` block constrains what the **harness** spends rather than how the code
looks — spend ceilings, model tier floors and ceilings by task kind, a parallelism cap, a
context budget.

`enforcement` is stated per budget and is honest about itself:

- **hard** — refused at the point of spending (`SPEND`, `MDLFL`, `PARLL`).
- **scored** — measured afterwards from the run transcript (`CTXBG`, `REREAD`).

You cannot hard-block a model mid-turn from a config file. Saying otherwise would repeat
the mistake the old Enforcement column made.

## Rules

- **Never write a tag whose enforcement is a sentence.** It will be refused. Put it in
  `.dk/memory/constitution.md` instead.
- **Never switch a tag off to land work.** Report the violation and let a human decide.
- **Never hand-edit `.dk/memory/tags.md`.** It is generated — `dkify tag render` rewrites
  it from `.dk/tags.yaml`, splicing between markers so surrounding notes survive, and then
  runs `dkify context refresh` so the active tags reach every agent's context file. The
  old propagation was `awk … | head -20` into CLAUDE.md, which silently dropped every tag
  past about the fifteenth and skipped goose entirely.
- **Always run the check you just wrote**: `dkify tag check --tag <ID>`. A tag nobody has
  run once is indistinguishable from a tag that cannot fail.

## Output

What changed in `.dk/tags.yaml`, the result of running the affected checks, and — if any
remain — how many placeholders are left.

---

<!-- LAST ON PURPOSE. Everything above this line is identical on every invocation of
this command, and everything below it changes on each one. A model's prompt cache is a
PREFIX cache: the first token that differs ends the reusable span. `## User Input` used
to be the first section of all 22 commands, which put the one volatile thing in the file
at position zero and made the whole body uncacheable. -->

## User Input

```text
$ARGUMENTS
```
