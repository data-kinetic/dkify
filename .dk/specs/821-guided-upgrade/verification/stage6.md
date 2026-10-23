# Stage 6 completion evidence

All 28 tasks are implemented and independently reviewed. All six stages closed locally; no remote merge is claimed.

| Check | Result |
|---|---|
| Tested combined head | `8256258aa67475eab192ef363f5520307c0ea210` |
| Full gate | Run `20261021T155904-d128b4`: **3,824 passed, no skips**, 467.80s pytest time (468.111s gate time) |
| Captured legacy cases | Included in the combined run; all ran |
| Serial timing | `uv run pytest -m timing -q`: exit0, **46 passed**; selected collection46/3870 |
| `dkify check` | PASS: config, sync, graph, harness; intentional SKIP: inactive error tags and absent model |
| Core footprint | **18,309 / 18,350** nonblank physical Python lines;41 remain |
| Core snapshot SHA-256 | `11372546bf3c22b1a4c1fa4616e6b7961f56421d621bb46cfadfbf964a765473` |
| Task state |28 landed;0 waiting, held, runnable or awaiting merge |
| Review history |38 task attempts;75% first-pass (21/28);all required independent source reviews approved or resolved by approved follow-ups |
| Active feature blockers |None |

The tool's report records0 automatic escalations and0 Jev verdicts. The lead separately recorded T017's move to premium and the independent agent reviews; these are not Jev results. Per-task evidence is retained in this directory and compact private run logs.

The final integration test exercised actual installed CLI and local immutable upstream builds through curses, numbered prompts and automation, without substituting the migration engine. Its three cold scenarios passed before the full gate. It verifies selection/consent/refusal, exact inventory and action/settings accounting, fresh installed doctor/sync, user/config/model/memory/ops/Git/ownership preservation, both rendered skills, partial outcomes, resume, conflict-aware rollback and pre-proven offline runtime/share/shim restoration. See `T020.md`.

T028 corrected the independently reproduced isolated-watchdog bytecode write. Both actual cold-venv and installed first-plan regressions failed before `-B` and passed afterward; signal/session/watchdog behavior remained covered. Its installed harness explicitly disables ordinary Python bytecode writes; the watchdog now honors that constraint despite isolated mode. See `T028.md`.

Alignment and memory-audit semantics were exercised by independent fresh agents on raw synthetic fixtures. All7 alignment and10 audit source byte/mode manifests were independently recomputed and unchanged. The final audit used the tested redacting reader/canary, produced six qualified findings and disclosed a conservatively withheld authority line. Earlier diagnostic reader/fixture failures remain private historical evidence; they are not counted as final success. See `T017-forward-review.md`, `T018-forward-review.md` and their task proofs.

Support remains bounded to the exact measured activation matrix documented in `UPGRADING.md`. Unknown/editable/pip installations and unrecognized partial runtime files require the documented manual route. No universal format conversion, power-loss recovery, semantic detection or redaction guarantee is claimed.

No real installed tool or registered fleet was upgraded. The approved local render recipe refreshed only ignored agent surfaces and their ownership record, preserving the tracked AGENTS file. The four original untracked user drafts retain their baseline hashes. Local feedback draft contains12 machine incidents (including historical reports); nothing was transmitted. `dkify feedback send` shows the draft.

The final completion commit adds documentation/checkpoint/checklist evidence only. Functional source and tests match the tested combined head. Local proof files include `.dk/runs/821-stage6-check.ndjson`, `821-stage6-timing-proof.json`, `821-final-core.json`, `821-final-drafts-proof.json` and the gate's pytest log.
