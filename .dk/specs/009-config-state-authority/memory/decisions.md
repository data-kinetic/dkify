# Decisions — 009-config-state-authority

Made during research on 2026-09-19. Implementation must not reopen these
without updating this file.

| ID | Decision | Status |
|---|---|---|
| D101 | The problem is the absence of a **type** for a config value, not the number of files. Do not merge the sixteen files; give them one loader that knows what each field is. | locked |
| D102 | `command-id` is a first-class field type. `normalize_command()` runs at load; an unresolvable id is an error. This is what would have caught the 2026-09-19 `auto.yaml` break. | locked |
| D103 | Precedence is fixed and declared: packaged default < `.dk/<file>` < `DK_*` env < CLI flag. One resolver, no per-module variation. | locked |
| D104 | `additionalProperties: false` everywhere, consistent with the existing manifest posture. A typo must be louder than silence. | locked |
| D105 | No new runtime dependency. Validation is hand-rolled like `packs/validate.py`; `jsonschema` stays dev-only. | locked |
| D106 | **Split the authority by kind, not by store.** `tasks.md` owns task *definition*; SQLite owns task *execution state*. Neither store owns both. | locked |
| D107 | The checkbox in `tasks.md` becomes a **rendered projection** of `work_items.tick`, not the source. A hand edit is an input *event*, detected by content hash and recorded as an operator verdict — never silently adopted, never silently overwritten. | locked |
| D108 | Write-through, not reprojection. The operation that completes a task writes `work_items` and re-renders `tasks.md` together. `ingest_work()` survives only as a repair tool. | locked |
| D109 | Drift is reported and exits non-zero. dkify never picks a winner between markdown and ledger on the user's behalf. | locked |
| D110 | The v1 wire contract is out of scope. Dotted command ids on `dk.run.sync.v1` / `dk.execution.v1` are correct and stay. | locked |
| D111 | Dead config is a defect, not a placeholder. `extensions.yml` hooks and `tags.yaml applies_to` are implemented or deleted in this change set — not carried. | locked |
| D112 | Spec prose stays in markdown. This spec moves execution state only. A spec kit that cannot be read and edited as files is not the product. | locked |
