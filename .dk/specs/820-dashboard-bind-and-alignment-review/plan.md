# Implementation plan

1. Read repository rules, both owner drafts, and the current sibling repository contracts, implementations and deployment evidence. Record exact checkout revisions; distinguish dkav3 branch work from main.
2. Add a real-socket regression for the reported occupied-port crash, run it red, then catch server construction OSError locally and emit an exit-2 diagnostic naming the requested address and `--port 0` remedy. Keep the port policy explicit.
3. Test the OS-selected-port success path and browser URL using a controlled server lifecycle. Write `alignment-review.md` with prioritized gaps, contract corrections, deployment boundaries and an evidence-based launch sequence. Preserve all input drafts.
4. Run focused tests, core budget, configured full gate through task verification, and `dkify --json check`. Record limitations; do not release, merge, promote or contact others.

No new dependencies, configuration, schema, network behavior, fallback port policy or budget increases.

## Full viewport follow-up

The owner requested the dashboard use the full viewport. Remove the shell's 1,230px width cap, make its minimum height track the viewport (with a vh fallback), and push the footer to the bottom when content is short. Keep existing gutters, responsive breakpoints and natural document scrolling. Render the actual dashboard and inspect wide and narrow viewport layout; run the existing dashboard tests and required task gate. No implementation-mirroring CSS test is needed for this reversible styling change.

Observed in Chrome: at 2,056 × 1,024 the shell starts at x=0 and is 2,056px wide with a 1,024px minimum height; at 375 × 812 it is 375px wide, the three-card row stacks into one 343px content column, and document width remains 375px (no page-level horizontal overflow). The temporary mobile viewport override was reset. All 12 existing dashboard tests and `dkify --json check` passed. The active browser tab now uses the checkout's source server at `http://127.0.0.1:51706/dashboard/index.html`; the installed CLI is unchanged. Native T002 verification records the configured full gate.

## Verification

- Occupied-port regression reproduced Errno 48 before the fix in human and NDJSON modes.
- Focused dashboard/report and non-timing budget tests passed after the fix; core is 15,350 nonblank Python lines, within the unchanged limit.
- `dkify --json check`: pass; tags/model skip under the existing repository configuration.
- `dkify graph check --feature 820`: one row, zero errors/warnings.
- Native T001 verify run `20261021T051551-9b0122`: configured full gate passed, 3,422 tests in 155.17 seconds; commit `121378ea16afc315b08e1bdaa3ecb3d350b5707c`. Usage was explicitly unmeasured (`no-session-id`).
- Post-verification edits only record the planning documents and this evidence. The four pre-existing untracked root drafts remain unchanged; sibling repositories and the installed CLI remain unchanged.
