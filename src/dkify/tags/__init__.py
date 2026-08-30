"""Principle tags — constraints this project enforces, and can prove it enforces.

THE RULE THE SYSTEM STATED AND COULD NOT KEEP

`tags.md` opens with: *"One tag per constraint. If you can't write a test for it, it's
not a tag — it's a guideline. Tags are enforced at CI."*

None of that was true. The `Enforcement` column was prose DESCRIBING a check —
"Grep log statements for key patterns", "Coverage gate on CI" — and no such grep or gate
was ever generated. Nothing in the codebase read tag semantics. The CI workflow dkify
installs contained zero tag references. The only real enforcement anywhere was the
vendored distributor's own pytest suite for `[NOPSH]`/`[NOMDL]`/`[FAMLY]`, and the
distributor is `mode: 'off'` by default.

Propagation was `awk … | head -20` into CLAUDE.md, which silently dropped every tag past
about the fifteenth and skipped goose entirely.

WHAT CHANGED

`.dk/tags.yaml` holds the tags, and `enforce` is a list of RUNNABLE checks. A tag with an
empty `enforce` list fails validation — which turns the project's own stated rule from a
sentence in a markdown header into something that refuses.

`.dk/memory/tags.md` becomes a generated human view of the same data.

AND A SECOND NAMESPACE, FOR THE THING NO TAG COULD SAY

Every tag constrains the CODE. Nothing constrained the harness's own spending. `budgets:`
does: a ceiling per run and per day, a model tier floor and ceiling per task kind, a
parallelism cap, a context budget. Some of those are hard and some are scored, and the
module is explicit about which — because claiming enforcement you do not have is the
exact mistake the `Enforcement` column made.
"""

from dkify.tags.model import (
    SCHEMA,
    TAGS_REL,
    Budget,
    CheckKind,
    Enforcement,
    Severity,
    Tag,
    TagFile,
    TagValidationError,
    load_tags,
    validate,
)

__all__ = [
    "SCHEMA",
    "TAGS_REL",
    "Budget",
    "CheckKind",
    "Enforcement",
    "Severity",
    "Tag",
    "TagFile",
    "TagValidationError",
    "load_tags",
    "validate",
]
