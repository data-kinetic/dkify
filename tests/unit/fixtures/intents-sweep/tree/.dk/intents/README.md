# Intents

An intent is the brief a piece of work starts from: what should be true when it is done, why, and the limits it
must respect. `/dk-auto` or `/dk-specify` turns one into a feature under `.dk/specs/NNN-name/`; the intent stays as
the source and its `features:` lists what it produced.

- **Name:** `NNN-descriptive-slug.md`: the next free number (check every branch, not only this one), at least three
  digits, lowercase kebab-case. Never reuse or overwrite a number.
- **Start from:** `dkify path templates/intent.md` prints the template. Set `kind:` (feature, bugfix, refactor, ops,
  spike) and keep only that kind's appendix section.
- **Which `dkify`:** the intent verbs (`create`, `check`, `split`, `submit`) exist in 3.20, the hub line. Run
  `./.venv/bin/dkify` (or `uv run --project packages/py/dkify dkify`) and check `dkify --version` says `3.20.1`; a
  `dkify` on PATH may be the older standalone 3.10.1, which has no `intent` verb at all. Shape validation and
  submission are separate: `check` never writes, `submit` checks, sets `ready` and commits the record.
- **Run:** `/dk-auto .dk/intents/NNN-slug.md` (in Codex, `$dk-auto`), or `/dk-specify` with the same path for the spec alone.
- **Status:** draft → ready → in-progress → complete, or deferred / superseded. Progress logs belong in the feature's
  memory, not in the intent.

Off a feature branch, an intent added on the branch is also what lets the plan-gate hook allow edits.
