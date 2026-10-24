# Intents

An intent is the brief a piece of work starts from: what should be true when it is done, why, and the limits it
must respect. `/dk-auto` or `/dk-specify` turns one into a feature under `.dk/specs/NNN-name/`; the intent stays as
the source and its `features:` lists what it produced.

- **Name:** `NNN-descriptive-slug.md`: the next free number (check every branch, not only this one), at least three
  digits, lowercase kebab-case. Never reuse or overwrite a number.
- **Start from:** `dkify path templates/intent.md` prints the template. Set `kind:` (feature, bugfix, refactor, ops,
  spike) and keep only that kind's appendix section.
- **Run:** `/dk-auto .dk/intents/NNN-slug.md` (in Codex, `$dk-auto`), or `/dk-specify` with the same path for the spec alone.
- **Status:** draft → ready → in-progress → complete, or deferred / superseded. Progress logs belong in the feature's
  memory, not in the intent.

Off a feature branch, an intent added on the branch is also what lets the plan-gate hook allow edits.
