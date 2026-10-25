# Feature memory: 849-project-dkify-pins

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- AGENTS.md startup budgets: `--version` < 60 ms, hooks < 80 ms. Stdlib only. Never touch the real `~/.dk` in tests.
- No version bump or release before the v3 launch. PRs are opened by the dkify GitHub account for owner approval.

## Important context

- Source: intent `.dk/intents/029-project-pinned-dkify.md` (version 1.0.0), issue #901.
- `dkify upgrade` (upgrade.py) already gives a reviewed, consented, journaled machine upgrade, and `config.review`
  classifies a changed packaged default as `inherited-change`. `install.sh` bypasses it (force install, then
  `setup --sync-all`). US3 reuses that path instead of the intent's behaviour-changes.toml register.
- The hook shim `~/.dk/bin/dkify` is one `exec` line today. `doctor.ci_findings` already reads the CI pin files.

## Open questions

- [ ] The intent's person decision: does an install with listed changes require `--yes`, or is a printed plan
  enough? The spec takes "consent required" (FR-008). Owner to confirm (Nick King).

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Stages: `stage-status.md`
- Blockers: `memory/blockers.md`
