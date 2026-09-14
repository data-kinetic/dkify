# Explicit-body recipe and validation

Record whether the runtime caller supplied an explicit body. Goose preserves the
installed recipe path for canonical commands, including their configured extensions.
For explicit-body calls it renders a per-run recipe through the ordinary prewrite
boundary, with the developer extension, supplied body, result path, and payload
schema. Dynamic context is escaped before Goose's Jinja pass so literal template
syntax, braces, quotes, and control characters survive actual rendering.

The generated recipe lives beside that run's result.json. Invocation construction
and dry-run do not write it; the execution boundary creates it. It remains with the
run's local evidence, never overwrites a canonical recipe, and needs no global temp
file or independent cleanup lifecycle.

Validation: actual pinned Goose 1.50 rendering and canonical/multiline regression
suite; agent runtime and independent reviewer suites. Published rc3 and its failed
acceptance remain unchanged. A new immutable pilot must verify live review.

Final focused results: Goose suite 29 passed, including real rendering with empty
review arguments and multiline/template-like arguments. Agent runtime and reviewer
suites contributed 69 additional passing tests. No model provider calls were made.

## Follow-up: actual headless startup requires a nonempty prompt

Installed rc4 loaded the dynamic recipe but rejected its empty prompt before any
provider request. Dynamic invocations with empty arguments now pass a meaningful
instruction to execute the supplied body and write the required result. Canonical
empty-argument behavior remains unchanged. A real Goose subprocess reaches a
loopback fake provider with the task context (synthetic key, external HTTP routes
blocked), covering the startup boundary that render-only tests missed.

Final Goose suite: 30 passed. A separate source-only diagnostic ran the complete
independent Goose 1.50 review using the authorized staging provider on a fresh
clone of the retained rc4 task diff: done, approved, score 5, no blockers/nits.
This proves the source fix's actual review flow, not a published artifact. The rc4
failed attempt remains immutable; a new pilot must repeat installed acceptance.
