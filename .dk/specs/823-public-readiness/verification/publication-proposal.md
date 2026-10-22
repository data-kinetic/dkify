# Publication preparation proposal

Private decision packet SHA-256 (`private_packet_sha256`): `e879aff4c61ed81948391a573484a9b4b13cf4991d3040a8d046181241df345b`. The local `scope_digest` binds inventory observation only; this separate packet hash binds the raw frozen decision packet and its disposition, payload, scanner and archived pre-binding policy inputs. T006 must name this exact packet hash. These metadata additions change no decision scope or held item.

Status: frozen T005 proposal, pending judge review and actual T006 owner decision. No cleanup, scanner acquisition/execution, settings change, retirement, history rewrite, release or publication authority is granted. Repository conversion remains separately held at T031. T006 sign-off: **blank / held**.

## Identity and private disposition packet

Observed source: `0370ab2eefa98393204d67f9cdc13c9bc5fa81b9` at `2026-10-22T21:43:52.806030Z`. Snapshot `c1d9b0ca922e40d38cc31a7ab0d134c1`; local scope digest `f74f19e41fa7bc546c0248ee98943e306cdf9fc6cd23af976da479c70bdc3d0f`. The external private packet contains exact per-item identities, dispositions, current ref/worktree/index state, T003/T004 evidence routing and deltas, hosted candidate records, payload paths/hashes and scanner metadata. No private paths, bodies, ref names or archive locations are committed here. The lead has ignored private routing.

There are 11511 current local entry dispositions across 18 worktrees and 435 refs, each entry exactly once, plus 7013 hosted metadata-record dispositions inherited from T004. All refs/worktrees and hosted originals remain retained/protected. Per-entry proposed actions are review proposals with approval false; an exact identity match does not prove rights or absence of confidential material.

T003 preservation covers only its frozen snapshot: 18 worktrees, 435 refs, 26,520 objects, 11,287 regular files, 216 uncaptured boundaries and zero eligible exclusions. No live symlink or missing-state recovery was proved. Current evidence does not extend that backup to new objects/files/indexes. Relative to T003: 1 added / 1 removed / 1 changed refs, 1 added / 1 removed registrations, 1 changed common worktree states and 11 changed entry states. Relative to T004: 1 added / 1 removed / 1 changed refs, 1 added / 1 removed registrations, 1 changed common worktree states and 9 changed entry states. Evidence/task commits, lane replacement and local environment changes are reconciled privately; 2 entry changes remain unexplained blockers, retained without inferred approval.

T004 requested paginated API candidate metadata is complete, while overall content/rights clearance is false. Logs/jobs, artifact archives, attachments, release assets, nested settings/details, per-PR surfaces, hidden refs and remote-only object closure remain blockers. Hosted changes after T004 are not refreshed here and are an explicit unknown blocker. Later T005 edits, verification commits, task lanes, merges, refs and hosted runs require fresh reconciliation/preservation at T007/T021/T029. Stop on source, ref, worktree, index, payload, hosted or decision drift; no approval fast-forward.

## Proposed maintained source and prose dispositions

Retain Python implementation, required shared commands/agents/contracts/templates/data, synthetic test controls, schema contracts, supported installer/upgrade flows and accurate public guidance. Preserve durable principles, lessons, decisions and numbered intent conventions. Keep active feature 823, held PR806 and all other active/held planning work. Directory association or age does not authorize removing plans.

The private item manifest proposes archival of original owner drafts `constitution.md`, `dkos-intent-sync.md`, `intent.md` and `strategic-proposition.md`, followed by extraction of durable current guidance and repair of `docs/planning-drafts.md` and live consumers. Propose concise, current `docs/agent-onboarding.md` / `docs/development.md`; privately preserve any approved sensitive originals before sanitization. All memory/intents/specs otherwise remain retained pending item review. These are exact proposal candidates, not the T007 execution lock: T007 must resolve exact approved paths, preserved bytes/modes and affected consumers, update plan/tasks and rerun graph/analyze before T009. New consumers or owner alternatives require replan.

Propose private archival then tracked removal of `.dk/dkify.sqlite` only after T008 restores the saved database, proves SQLite integrity and checks actual current callers. Record exact identities/recovery evidence and use only a narrow recurrence ignore. A snapshot backup alone is not database integrity or no-caller proof. No database deletion occurs here.

## Exact supported distribution payload proposal

The private manifest expands actual tracked runtime files (141 paths) and records hashes for the proposed 151 sdist paths, plus optional validated stamp. Use existing Hatchling target selection:

- Sdist: exact tracked files under `src/dkify/`, `pyproject.toml`, `uv.lock`, `README.md`, `LICENSE`, `LICENSES/Apache-2.0.txt`, `LICENSES/MIT-0.txt`, `NOTICE`, `LICENSING.md`, `THIRD_PARTY_NOTICES.md`, `REUSE.toml`; explicit canonical `src/dkify/_build.json` artifact when valid input supplies it.
- Wheel: existing `src/dkify` package selection, all required runtime/share resources and the canonical stamp when supplied; all seven licensing files through `.dist-info/licenses/`. Installed paths correspond to source paths beneath `src/`.
- Retain intentional fixture dotfiles under runtime tag-test assets, shared contracts including dkav3, agents/hooks/templates and runtime data. Do not apply a blanket dotfile exclusion to package resources.
- Exclude every other repository path from sdist: `.dk/` databases/memory/plans/runs, root drafts, runner definitions, workflows, tests, local agent/editor outputs, optional Context Mode package/locks and unrelated private operational material. Container inputs remain supported source-checkout assets, outside Python distribution selection.

Preserve existing canonical producer stamp fields, validated full commit, ref and repository where supplied through direct wheel and sdist-rebuilt wheel. Current version comes from canonical metadata; do not invent a new identity schema, build hook, startup Git lookup or SHA. Respect currently supported stamp producers: not every producer supplies every optional field. Missing/invalid stamps must remain honest, with explicit missing-identity controls. T012 proves runtime/license closure, poison-content exclusion, fixture dotfiles and direct/rebuilt identity; T013 proves isolated source install/init/setup/sync and user-file preservation without public gh/auth dependency. No package, wheel, sdist, image or release is published.

## Retained container and private operations proposals

Approve a coherent `image/` to `containers/dkify/` move of Dockerfile, Dockerfile.dockerignore, builder.toml, build-constraints.txt and README.md. T010 updates `scripts/release_image.py`, `scripts/bump_version.py`, both image workflows, maintained docs and declared tests together. Select the build layout from the **target commit**, preserving legacy `image/` behavior for older supported refs; fail on missing/malformed target inputs. Prove current two-platform builds and old-ref reproduction without push. Review independent component notices/source obligations. Owner alternatives to keep in place or retire require T007 replan, not a silent skip or obsolete-layout rewrite.

Propose narrowly scoped private archival of `.github/runners/` definitions and `.github/workflows/runner-heartbeat.yml` after exact backup plus operational/monitoring dependency evidence. Identify CI/tag-version consumers and replace or remove heartbeat coupling only in approved source scope. Obtain actual owner monitoring disposition first; retained services and monitoring must not be represented as disabled by source deletion. No runner host, DK-OS connection, other repository, credentials or current security reporting route changes. T024/T025 separately define and authorize hosted CI/settings policy.

## Rights, contacts and human attribution

Use [rights-matrix.json](rights-matrix.json) and [maintainer-proposal.md](maintainer-proposal.md). Retain existing Apache-2.0, exact MIT-0 scope, Data Kinetic Corp holder and explicit dkav3 schema/corpus Apache grant without requesting them again. Other imports/contributors, transcripts, Context Mode and independently installed container components remain unresolved. No assignment, rights waiver or relicensing is implied. License texts remain unchanged. Security contact and CODEOWNERS identities are unknown; the packet gives concrete owner options without enabling a speculative route.

## Pinned scanner acquisition and execution decision

Propose only Gitleaks **v8.30.1**, using [official release metadata](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1) and [official checksum text](https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_checksums.txt). Metadata/checksum text was read; no binary was acquired, installed or executed. Exact official asset URLs/IDs and checksum text are preserved privately. Proposed supported assets and publisher SHA-256 values:

| Official asset | SHA-256 |
|---|---|
| `gitleaks_8.30.1_darwin_arm64.tar.gz` | `b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5` |
| `gitleaks_8.30.1_darwin_x64.tar.gz` | `dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709` |
| `gitleaks_8.30.1_linux_arm64.tar.gz` | `e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080` |
| `gitleaks_8.30.1_linux_x64.tar.gz` | `551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb` |

T006 must explicitly approve acquisition of only the selected host asset into an owned external private directory, checksum verification before extraction, safe extraction and execution of the verified binary. Checksums provide integrity against publisher metadata; no independent attestation is claimed. No package-manager install, floating version, global PATH mutation or extra tool is authorized.

Execution proposal for T016-T018: frozen explicit private mirror of all proposed exposed local/remote/PR object closure, plus safely acquired explicit hosted logs/artifacts/attachments and unpacked files. Never scan machine home, DK-OS, other repositories or external symlink targets by traversal. Pin binary/config/rule digests, capture stdout/stderr and raw matches only privately, normalize allowlisted metadata and manually review history/private prose/rights. Bound archives/decoding/size and record inaccessible inputs as blockers. Seeded findings prove history/ref/hosted coverage and redaction; narrow synthetic exceptions cannot suppress unexplained real matches. T020 separately accepts actual reviewed findings/coverage, never an unexecuted scan or inaccessible surface. Tool acquisition authority is not rotation, history rewriting or content/publication clearance.

## Owner decision sheet and freeze rules

T006 must bind the authentic owner instruction to this packet and exact reviewed source/scope: approve or revise item dispositions/payload, container move, scoped runner/heartbeat archive and operational prerequisites, selected scanner acquisition/execution inputs, unresolved-rights handling, actual monitored security route, CODEOWNERS and retained human attribution. Sign-off remains null. Existing grants are recorded as settled and do not imply new grants. Missing contacts/rights prevent later implementation or exposure as applicable; this proposal is complete with those honest holds.

No current retirement candidate is approved; [retirement-proposal.json](retirement-proposal.json) retains every ref/worktree. T007 locks exact cleanup scope after actual T006 authority; T008 proves database safety; T019/T020 resolve rights/content; T022 gates retirement; T025 gates settings. T029 refreshes post-merge and hosted deltas, T030 freezes the final packet, T031 needs fresh final go-ahead with no intervening task/evidence commit before conversion. Stop on any drift. Preserve startup/dependency/core limits, stdlib plus existing lazy PyYAML, no-wheel/no-GitHub-Release policy and separate GHCR visibility. No host change, credential rotation, other-repository write, history rewrite or publication occurs in T005.
