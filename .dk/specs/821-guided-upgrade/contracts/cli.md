# CLI and terminal contract

**Status**: Implemented interface; automatic activation is bounded by the measured support matrix in [UPGRADING.md](../../../../UPGRADING.md#reviewed-upgrade). Global `--json` means NDJSON and disables interactive UI.

```
dkify upgrade
dkify upgrade --check [--ref REF]
dkify upgrade --plan PATH [--ref REF] [--project PATH ... | --all]
dkify upgrade --apply PATH [--yes]
dkify upgrade --resume RUN_ID [--yes]
dkify upgrade --rollback RUN_ID [--yes]
```

Modes are mutually exclusive. Target and project selectors belong only to discovery/planning, never apply/resume/rollback. `--all` selects eligible registered projects; it grants no mutation consent. Repeated `--project` accepts only registered, canonicalized roots in v1. Installation-only is an explicit empty-project selection in a plan with shared impact still acknowledged.

## Read-only modes

- `--check`: compare installed/upstream identities; return source evidence and availability. Authentication, network failure or an unknown installed commit is an unresolved/precondition result, not “up to date.” No project render hydration or validation scripts run.
- `--plan PATH`: resolve/fetch the immutable target, inspect registered roots and selected configurations, stage candidate assessments, and write a private reviewable plan. Only explicit plan/staging cache artifacts may be written; no install/share/shim/config/registry/project content mutation. Preview must not call current setup or uncontrolled render hydration.
- No mode: interactive flow when a usable terminal exists; otherwise behave like `--check`. `--json` always follows the non-interactive path. Discovery resolves trusted source evidence; unavailable network/authentication evidence is reported. Cached candidate staging is not a general offline discovery guarantee.

Plan results include a human-readable action summary, the canonical action digest and all unresolved actions, with no secret values in stdout/events. Applying a plan does not fetch a newer target. Any changed target or relevant input invalidates it and requires re-planning/review.

## Consent and application

Interactive apply presents the target commit, machine/shared-runtime scope, selected roots, exclusions, fixed doctor/sync validation IDs, backups, unresolved choices and digest. The final affirmative action records consent to that exact plan. In automation, `--apply PATH --yes` asserts that the plan was reviewed; it cannot waive stale-input, activity, backup, trust or ownership checks. Without `--yes`, non-interactive mutation exits 2 with instructions. No implicit default-yes choices.

Resume uses only the journal's pinned target/actions and revalidates inputs for pending steps. It explains the remaining mutation scope and requires consent again unless `--yes` is explicitly supplied. Rollback previews restoration/conflicts and requires the same consent rules. Neither supports a blanket force switch.

If known active work remains, machine activation is blocked. Excluded/unreachable projects are explicitly shown as still sharing the runtime with unverified compatibility; the maintainer must acknowledge that uncertainty. No active-work claim is inferred solely from an empty current-task directory: inspect known swarm/worktree state too, and ask the user to stop external agent sessions before the final activation check.

## TUI sequence

```
1  TARGET       installed version@sha → candidate version@sha; source/ref
2  MACHINE      shared runtime impact; settings/default changes; recovery readiness
3  PROJECTS     [ ] repo-a   eligible      8 changes, 1 review
               [ ] repo-b   awaiting trust
               [!] repo-c   offline       retained, compatibility unknown
               [!] repo-d   active work   activation blocked
               [select eligible] [inspect diff] [back] [cancel]
4  REVIEW/RUN   exact plan → explicit apply → progress → per-root proof/next actions
```

Start with no project selected; selection is deliberate. Arrow keys or j/k navigate, Space toggles, Enter inspects/advances, b returns, q cancels before apply; a selects eligible roots and r replans. Show labels beyond color; support resize and a numbered line-prompt fallback. Final confirmation lists any redacted settings that require a separate local inspection. After apply begins, signals use the process-group contract and retain the journal; recovery still requires recognized images and valid artifacts. The TUI reads the same structured plan/results as automation; it has no independent migration logic.

## Results and exit codes

| Mode/outcome | Code |
|---|---:|
| Check: current; plan successfully produced; apply/resume selected scope verified; rollback verified | 0 |
| Check: update available; plan produced with actionable unresolved findings; apply/resume partial/failed/awaiting required trust; rollback conflicts | 1 |
| Usage, unavailable evidence, unsupported installation/plan, stale inputs, missing consent, unmet activation precondition | 2 |
| Termination by signal n | 128+n |

Normal interactive cancellation before mutation returns 0 with `cancelled: true` and `changed: false`. A project explicitly excluded before consent is not a failed selected migration, but remains in the result inventory. A selected project that cannot be verified is not silently reclassified as excluded. Upgrade defines no use of exit 3 or 4. `--check` outside a project is supported.

Every mutation emits a state-change event through `emit.event`, with run/action IDs and redacted identity/status; final output uses `emit.result`. Events include `upgrade.planned`, `upgrade.preparing`, `upgrade.prepared`, `upgrade.controller-ready`, `upgrade.runtime-intent`, `upgrade.runtime-verified`, `upgrade.recovery` and `upgrade.finished`. Preserve events after partial failure. Reports and journals reference diagnostic codes, not free-form text matching.

## Existing interfaces

- `doctor` keeps its current human surface and exit semantics; structured codes are additive.
- `sync`, `setup --sync-all`, and the installer are not silently redefined as interactive. The installer must document its existing non-interactive fleet sync and point existing users toward the reviewed upgrade path. New upgrade code uses safe shared primitives instead of setup's destructive cleanup.
- Normal `sync --force` remains separate; upgrade never invokes it as a universal scrub mechanism.
- No automatic commit, stash, branch switch, pull, dependency update of the user's application, provider installation or agent session launch is part of this command.

## Recovery and proof limits

The private run retains immutable plan/digest, journal, artifact closure and an external controller. `--resume` consents to remaining mutations; `--rollback` consents to restoration/conflicts. Completed replay verifies recorded postimages and target before reporting no change. Restored runs refuse forward apply/resume; reassess with a fresh plan. Stale consent never authorizes added actions.

If the CLI is unavailable, execute the exact reviewed run-root `recovery-command.txt`; its quoted `DKIFY_HOME` and absolute base-Python controller survive tool replacement. Recovery handles measured image-compatible interruptions and refuses unrecognized partial files/subsequent edits. Preserve evidence and follow [manual conflict recovery](../../../../UPGRADING.md#recovery-and-completion); no universal killed-install or power-loss guarantee exists.

Post-upgrade proof runs fixed installed-target doctor collection and pure sync preview, not arbitrary configured application gates. Advisory CI/model warnings remain visible and may coexist with verified selected scope. Blocking prerequisites, missing proof, trust and failures remain classified. Every root and excluded-runtime uncertainty has explicit accounting and next actions, including `$dk-upgrade` and optional recommendation-only `$dk-memory-audit`.
