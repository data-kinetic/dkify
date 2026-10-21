# Implementation plan

1. Read repository rules, both owner drafts, and the current sibling repository contracts, implementations and deployment evidence. Record exact checkout revisions; distinguish dkav3 branch work from main.
2. Add a real-socket regression for the reported occupied-port crash, run it red, then catch server construction OSError locally and emit an exit-2 diagnostic naming the requested address and `--port 0` remedy. Keep the port policy explicit.
3. Test the OS-selected-port success path and browser URL using a controlled server lifecycle. Write `alignment-review.md` with prioritized gaps, contract corrections, deployment boundaries and an evidence-based launch sequence. Preserve all input drafts.
4. Run focused tests, core budget, configured full gate through task verification, and `dkify --json check`. Record limitations; do not release, merge, promote or contact others.

No new dependencies, configuration, schema, network behavior, fallback port policy or budget increases.

## Verification

- Occupied-port regression reproduced Errno 48 before the fix in human and NDJSON modes.
- Focused dashboard/report and non-timing budget tests passed after the fix; core is 15,350 nonblank Python lines, within the unchanged limit.
- `dkify --json check`: pass; tags/model skip under the existing repository configuration.
- `dkify graph check --feature 820`: one row, zero errors/warnings.
- Native T001 verify run `20261021T051551-9b0122`: configured full gate passed, 3,422 tests in 155.17 seconds; commit `121378ea16afc315b08e1bdaa3ecb3d350b5707c`. Usage was explicitly unmeasured (`no-session-id`).
- Post-verification edits only record the planning documents and this evidence. The four pre-existing untracked root drafts remain unchanged; sibling repositories and the installed CLI remain unchanged.
