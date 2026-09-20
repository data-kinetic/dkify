# Pre-merge checklist — 009-config-state-authority

## Config layer

- [ ] Every `.dk` config file has a registry entry with an owner module
- [ ] Every field has a declared type; `additionalProperties: false` throughout
- [ ] `command-id` fields normalize dotted legacy values and warn with file+line
- [ ] An unresolvable command id is an error naming the closest match
- [ ] Precedence is packaged < file < `DK_*` < flag, and tested
- [ ] `dkify config explain` names value, layer, file and line
- [ ] No direct `yaml.safe_load` of a registered `.dk` path outside `config/`
- [ ] No new runtime dependency (D105)

## The 2026-09-19 regression

- [ ] Dotted `.dk/pipelines/auto.yaml` is normalized with a warning, or rejected
- [ ] `dkify doctor` reports it and does not say "0 to fix"
- [ ] The brief reaches specify (`auto.py:358` path) under both spellings
- [ ] `dkify upgrade` rewrites project-owned dotted command ids and says so

## Dead config

- [x] `extensions.yml` hooks implemented, or the file removed from the scaffold — removed (T040)
- [ ] `tags.yaml applies_to` enforced, or removed from the model
- [ ] CI fails on a registry key with no reader

## State authority

- [ ] `work_items` has `actor`, `source`, `line_sha`; `task_files` exists
- [ ] Completing a task writes `work_items` and re-renders `tasks.md` together
- [ ] Re-render preserves every byte outside the checkbox mark
- [ ] A hand tick is recorded as an audited verdict with actor and timestamp
- [ ] `dkify store status` reports drift, exits non-zero, overwrites nothing
- [ ] `implement status` is correct with no intervening `store ingest`
- [ ] `ingest_work()` is documented as a repair tool only

## Not regressed

- [ ] `dk.run.sync.v1` and `dk.execution.v1` still carry dotted ids (D110)
- [ ] `DK_VENV` gate seam still works in a worktree (`gates.py:96` preflight)
- [ ] Spec prose is still markdown (D112)
