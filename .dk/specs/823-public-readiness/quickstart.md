# Quickstart: Review and later execute the readiness plan

## Inspect this planning result

```bash
uv run dkify --json ground status public-readiness
uv run dkify --json graph check --feature 823
uv run dkify --json graph waves --feature 823
uv run dkify --json tasks --feature 823
```

Read spec.md's three recorded assumptions, research.md's reproduced package defects and current hosted settings, plan.md's stage/authority boundaries, tasks.md's held rows and analysis.json. Intent 017 v1.2.0 remains the source brief. PR #806 remains open/held/conflicting and is excluded from this feature's merge scope.

## Next workflow

Run `$dk-stage init` for this feature if the plan is accepted. Start implementation through the normal task loop only when requested. Stage 1 creates/tests the maintainer tooling, refreshes the complete private inventory and proves backups. Do not treat the planning observations as that proof.

For later maintainer operations, supply an explicitly chosen private directory outside all publication worktrees. Never paste raw findings, absolute worktree/host paths, archives or credentials into feature docs. The proposed helper interface is documented in contracts/readiness-evidence.md; it is not implemented by dk-auto.

T006, T020, T022, T025 and T031 are actual operator-sign-off boundaries. Prepare the concrete packet before asking; match actual approval to the exact scope. Do not tick a held row, waive it, install the scanner, delete content, change settings or publish by assuming a yes. Replan exact cleanup paths at T007 and rerun graph/analyze if approved scope or active refs change.

## Implementation verification

Use isolated homes/tool/bin/cache and disposable Git repos for preservation, packaging, public-install and workflow controls. The configured full gate remains:

```bash
uv run pytest -n auto -m "not timing" -x --verbosity=-1
uv run pytest -m timing
```

Use the canonical image helper for approved current/legacy-layout build/reproducibility/smoke checks without publishing. Main/post-merge CI must pass before final exposure. Recheck later refs/logs/artifacts, backups and approvals in T029–030; final T031 go-ahead and conversion occur with no intervening task commit. Actual anonymous/fork tests happen only after separately authorized conversion.
