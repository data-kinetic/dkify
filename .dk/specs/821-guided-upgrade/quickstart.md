# Proposed walkthrough and approval checks

These commands describe the proposal. **`dkify upgrade` and the two new skills do not exist yet.** This walkthrough does not authorize changes to the current machine.

## Expected maintainer flow

1. `dkify upgrade --check` shows installed/upstream identities, including commit changes without version changes.
2. `dkify upgrade` opens terminal selection. Review target/shared impact, select registered projects, inspect settings/defaults and file actions, then save/review the plan. Cancel before apply changes no tool, configuration or project files.
3. Clear active work and unresolved choices. Confirm the target/action digest. Preparation proves candidate and recovery material before activation; project migrations follow fresh-runtime verification.
4. Review each project's doctor/sync/verification evidence. Hook trust or an edited render remains visibly awaiting-trust/manual rather than disappearing into a success count.
5. Invoke `$dk-upgrade <report-path>` in the current agent session for unresolved alignment choices. New repairs get separate review and verification.
6. Optionally invoke `$dk-memory-audit <selected-scope/report-path>`. Read evidence-linked recommendations and patches before approving source-memory edits.

## Expected automated flow

```bash
dkify --json upgrade --plan /private/path/upgrade.json --all
# Review plan, exclusions, shared impact and digest outside this process.
dkify --json upgrade --apply /private/path/upgrade.json --yes
```

A nonzero plan result may contain a useful plan with unresolved findings. `--all` grants no consent. Changed inputs invalidate the plan. JSON execution never waits for a terminal decision.

Resume/rollback uses a private run journal and retains conflict evidence. A recovery rehearsal in a temporary machine must reconstruct the old CLI with the network disabled; moving a staged virtual environment into place does not qualify.

## Milestone 1 evidence to bring back

- Actual core allocation/reclaim proposal, preserving existing capabilities and startup budgets.
- Temporary-install experiment: normal upgrade, interrupted uv replacement, termination recovery, offline reconstruction and fresh-process target verification.
- Supported installation/platform boundary and explicit unsupported/manual cases.
- Preview fixture proving zero installed/config/project-content changes and stable action digests.
- Typed doctor finding codes and target-build central-share identity behavior.

Plan approval does not authorize an upgrade of Nick's installation or registered projects. Those mutations require the later concrete plan/consent flow.
