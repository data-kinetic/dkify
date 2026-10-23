# Proposed changes to the dk-alchemy-v3 tag-catalog contract (N14)

For the dk-alchemy-v3 lead, through a comment on dk-alchemy-v3#24 and then a PR to its `contracts/`
(dk-alchemy-v3#24, "Resolving cross-repo questions"). The contract calls its entry shape "proposed"; none of these
changes a semantic rule. This file is the text to send; nothing has been posted. Philipp or the coordinator posts it.

## The four departures

1. **One data file, not one file per id.** Entries live in dkify's packaged `share/data/tags.toml` (the existing
   dictionary file and reader), not in `share/tags/<ID>.toml`. A second major of an id is a second table
   (`[tags."TYPED@2"]`) in the same file.
2. **Parameters and rule-level scope, not `[stack.*]` sections.** Stack differences are parameters
   (`params = ["typecheck", "no_any"]`) and per-rule `scope`, which dkify already supports, rather than one `enforce`
   list per stack.
3. **`proven_by` is a rule-level list of test files**, proven by a `dk.proof.v1` envelope that `dkify proof run`
   writes in the same CI job, rather than "recorded CI step results". The binding is stricter than the contract's:
   tree, checkset, dkify build, producer workflow, run, job, runner and attempt, plus per-file JUnit attribution with
   no failed, errored or skipped testcase and no suite-level error. A missing declared test file fails.
4. **Fixtures at `share/data/tag-tests/<ID>/{control,violation}/`** (today's dkify convention), not `fixtures/<ID>/`.

## Cost if refused

If (1) and (2) are refused, dkify adds about 40 core lines (a per-file reader and a stack selector) and about a day
to Stage 2. (3) and (4) have no cheaper alternative inside dkify's core budget.

## Also asked of the dk-alchemy-v3 lead

- **GITOP@1:** take dk-alchemy-v3's verb list (`kubectl|helm` × apply, create, replace, patch, edit, delete,
  install, upgrade, rollout, scale, set, annotate, label) as the seed. Recommended: yes.
- **NODUP@1:** "generic checkers come from the pinned dkify, never vendored" (no dkify directory in the tree, no
  `sys.path` hack), dk-alchemy-v3's meaning; other meanings use `override`. Recommended: yes.
- **VERLOG@1:** `CHANGELOG.md` has `## Unreleased`, `VERSION` is one `MAJOR.MINOR.PATCH` line, as two
  must-present greps; the append-only and untouched-in-a-PR halves stay dk-alchemy-v3's own gate. Recommended: yes.
- **ENVSEP:** at @1 it means "a non-production deployment never writes to production services" (Philipp,
  2026-10-23); dk-alchemy-v3 keeps "staging is an overlay, not a branch" as a local tag with `override`.
