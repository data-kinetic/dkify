---
id: "016"
title: "Owner-selected artifact-only release image"
version: "1.0.0"
created: "2026-10-21"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-21-release-image-artifact-fallback.md"
---

# Owner-selected artifact-only release image

Nick answered the pending #748 policy question on 2026-10-21: “Keep the rule: artifact-only fallback (Recommended)”. The standing ban on GitHub Releases and wheel release assets remains. Existing merge authorization covers this PR after its acceptance evidence and CI are green; no release/tag, registry publication or host change is authorized here.

1. Merge current main, record the owner decision in the spec/plan/contracts and unblock T028 only to record the answer through task begin/verify.
2. Add T030 after T028: remove the github-release command, workflow step and their tests; preserve record/notes in the run summary and the 90-day artifact; restore the release rule and update consumer/operator docs and meaningful negative tests. Keep zero core changes and all image reproducibility, smoke and attestation gates.
3. Complete T026's PR proof before opening its evidence task: green image build, a disposable PR with RUN false proving the image job fails, unchanged registry version set, and bounded local linux/amd64 reproduction of the same PR merge commit. Retain the negative run evidence and close the disposable PR. Do not commit while any task is open.
4. Run each task's configured gates at two workers, refresh main as needed, require full final head CI and image check, and merge with a merge commit. T027 remains deferred until Nick requests the first actual image release.

No policy reversal, budget raise, extra dependency, consumer pin change or peer-repository write. Local Docker builds are one at a time with cpuset 0-1 and exact-name cleanup.

## Delivery updates

Another session squashed the old #748 proposal onto main as08e1df39 while T030 was running. Its tree is byte-for-byte identical to this branch’s pre-plan integration646ddffb. After the task closes, record that already-incorporated ancestry while preserving the verified artifact-only tree, and open a new correction PR. Release-image workflow391337384 is temporarily disabled to preserve Nick’s freeze; no publication run existed. Re-enable it after the corrected main passes, without dispatching a release.

T030’s first full verify failed on leaked process-global hooks.AGENT (Codex state read by a later Claude-session test). The target passes alone and fails when seeded with AGENT=codex. The failed attempt is retained at refs/dkify/attempts/20261021T003234-339d7c/T030 and backup branch review/748-artifact-attempt1. Abandon closed the task before this scope adjustment. Declare tests/conftest.py for the isolation fix; keep the original assertion and every gate threshold. The next full verify is the second gate attempt across runs, not a reset of the retry budget.

T026 is now runnable: corrective PR818 passed its image and complete CI runs; disposable PR819 failed specifically at RUN false and passed again after restoring the exact Dockerfile. Both local cacheless builds of PR818's same merge commit match CI, and the registry digest set is unchanged (251). Record the full provenance in research/ci-evidence.md and update the capability ledger and changelog. Include the PR818 P2 repair in this task: restore scripts/bump_version.py's executable bit, unintentionally dropped by an atomic documentation rewrite, and prove direct --help execution. No contents or release behavior change in that repair. Preserve source permissions in future atomic rewrites. T027 remains held; no release is dispatched.

Final-head review found the downloaded artifact keeps release-out/image.json because root-level SBOM files share the upload. The official upload-artifact multi-path contract uses the least common ancestor as archive root. T031 corrects both consumer guides to release-record/release-out/image.json, explains the layout, and manually proves their actual commands against a temporary extracted layout derived from the workflow paths (old commands fail, corrected commands pass). Documentation and evidence only; no workflow or core change. Run task verification, fresh final-head CI/image/review and full gates before merging; T027 stays held.
