# Artifact-only fallback proof (2026-10-21)

Nick selected “Keep the rule: artifact-only fallback (Recommended)” for Q1. T028 recorded the answer and passed the full configured task gate on its first attempt (run `20261021T002605-54d37e`, commit `fda5a234`). T027 remains deferred; no release was cut.

T030 removes the release-creation command/helper and workflow step. The release job has `contents: read`, preserving package and attestation permissions. Record/notes stay in the run summary and 90-day `release-image-record` artifact. Consumer/operator docs explain selecting the successful run, downloading the named artifact and retaining the record with the pin. Record fields are unchanged; only the schema description changes.

Red before: the retired-command check exited with supported-command help (0 instead of rejection 2); the workflow contract rejected both contents-write and release creation. Both tests failed against the old implementation. Log: `/tmp/dkify-748-artifact-red.log`.

Green focused: `uv run pytest tests/unit/test_release_image_publish.py tests/unit/test_image_workflows.py -q` — 95 passed. Existing publish/idempotence, record/schema/summary, attestation and reproducibility checks remain. Obsolete GitHub Release creation tests/stubs are removed because that capability is removed; a negative CLI check and planted workflow cases enforce the owner’s freeze, summary, artifact contents and 90-day retention. Log: `/tmp/dkify-748-artifact-focused.log`.

The first configured full gate, run `20261021T003234-339d7c`, stopped on the unrelated nudge test after 2,583 passes: a previous in-process hook left hooks.AGENT=codex, while the existing test correctly expected its simulated Claude session. The case passes alone and fails when seeded with Codex state (`/tmp/dkify-748-nudge-seeded-red.log`). The task was closed before adding tests/conftest.py to its declared scope, then restored from the retained attempt, its metadata diff and the preserved untracked proof. The shared fixture now resets that process-global agent alongside emit/paths state; the original assertion is unchanged.

The second full gate is owned by `task verify T030`, run `20261021T004238-ef8e1a`; the retry budget is counted across both runs. Live CI/negative-build/registry/cross-host evidence belongs to T026 and must pass before the corrective PR merges. Another session merged old #748 as08e1df39 while this work ran; publication is paused until the artifact-only correction lands. This local proof does not satisfy T026 or T027. No src/dkify change or budget raise.
# Artifact extraction review proof (T031, 2026-10-21)

PR818 review thread `PRRT_kwDOUIeTPs6upO5c` reproduced a real documentation
failure in both consumer guides. The workflow uploads these four paths:
release-out/image.json, release-out/notes.md, sbom-amd64.spdx.json and
sbom-arm64.spdx.json. Their common parent is the workspace. The official
[upload-artifact multi-path contract](https://github.com/actions/upload-artifact#upload-using-multiple-paths-and-exclusions)
therefore preserves release-out/ in the downloaded archive.

Manual proof used the actual upload paths parsed from the workflow: create a
temporary ZIP with each path relative to their common parent, using a sample
image.json reference; extract it under release-record/. Execute the actual
json.tool and reference-extraction shell lines read from each guide in that
temporary directory. Before correction all four commands exit1 with missing
file errors. After reading release-record/release-out/image.json, all four
exit0 and return the exact sample reference. The layout, not a fabricated live
release, is what this control proves. Temporary input/output stayed outside
the repository; no publication, workflow or core change. The actual-release
T027 proof remains held.
