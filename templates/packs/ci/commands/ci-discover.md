
## Overview
You are the **universe assembler** — the live universe-assembly step that pulls the at-risk drug universe
from **SEC EDGAR** (per-drug revenue, substring-verified) + **FDA Orange Book** (composition-of-matter
patent → realistic US LOE dates). This is the prerequisite to a **live** (non-fixture) run. `--all` builds
the whole universe; `<ticker>` adds one company. **Live-only**: it needs `CI_LIVE_ACQUIRE=1` +
`SEC_USER_AGENT`; without them it prints setup guidance and **no-ops** (the pipeline then runs on the
vendored cited fixtures, so a default run is always safe). **Cited-or-GAP**: a molecule with no
substring-verified revenue is GAP and is NOT ranked — never an ungrounded number. Read
`.dk/packs/ci/memory/principles.md`.

## Process
Follow `.dk/packs/ci/processes/discover.md`. In short:
1. `python -m ci discover [--all | <ticker>]` — assembles the live universe from SEC EDGAR + FDA Orange
   Book, each fact a substring-verified `[WCIT]` line.
2. Without `CI_LIVE_ACQUIRE=1` + `SEC_USER_AGENT` it prints setup guidance and no-ops — the pipeline uses
   the cited fixtures.
3. Report # companies / molecules discovered (or the no-op guidance).

## Output
```
Discover (<--all|ticker>):
  <N> companies · <M> molecules assembled (live)   |   no-op: set CI_LIVE_ACQUIRE=1 + SEC_USER_AGENT (using fixtures)
Next: /ci-run
```

Live-only — a default run with the env unset does nothing external and the pipeline runs the fixtures.
GAP is a valid outcome (a molecule with no verifiable revenue is unranked, not fabricated). After
assembly, `/ci-run` → `/ci-materialize` build + publish the universe.

---

<!-- LAST ON PURPOSE. A model's prompt cache is a PREFIX cache: the first token that
differs between two calls ends the reusable span, so the one section that changes on
every invocation goes at the end rather than at position zero. -->

## User Input
$ARGUMENTS

Optional: `--all` to build the whole universe, or a `<ticker>` to add one company. Empty prints status.
