# Dispositions of the open-work list of 2026-11-04

4 November 2026 · feature `019-open-work-closeout` (intent `.dk/intents/019-open-work-closeout.md`) · source
`_attic/open-work-2026-11-04.md`, committed with one edit: the GitHub PAT's prefix is redacted to `ghp_…`; the token is
recorded here by its scopes only.

The list was written while PR #22 sat in the merge queue. It is now the record of what was open at that hour, and this
errata is the record of where each item went. Every row has exactly one state: **closed here** (a commit on this
feature), **owned elsewhere** (a named feature, intent or PR), or **person decision** (Operator's call, with what it
waits on). An item appears in exactly one row. Nothing in this feature applied to a cluster, host, DNS zone or
credential; those steps are procedures in `common/runbooks/hub-stage-operations.md` with the person who runs them.
Open rows are tracked as GitHub issues #24–#33, labelled `pre-launch` / `launch` / `post-launch` (2026-11-04).
`git grep -n 'ghp_[A-Za-z0-9]'` over the tree finds one line: dkify's own redaction test corpus
(`packages/py/dkify/tests/fixtures/data-moves/corpus.json`), a fake it exists to scrub.

## §1 In flight

| Item | State | Owner | Evidence | Closes when | Tracked in |
|---|---|---|---|---|---|
| PR #22 `007-publish-verdict` in the queue; publish after merge | **closed** (overtaken) | — | merged 2026-11-04T04:25Z as `fec658d`; queue run `41771626207` success; publish run `41774540119` succeeded and uploaded `verdict-fec658d1…` with `platform.compat` for `local` and `stage` | closed | — |

## §3 Open items

| # | Item | State | Owner | Evidence | Closes when | Tracked in |
|---|---|---|---|---|---|---|
| 1 | Argo owns stage | decided, person step | Operator | 2026-11-04 read-only: Argo runs on the guest, no `Application` exists; the overlay `k8s/overlays/stage` is on `main` (`fec658d`). **Decided: Argo from `main`** (D-20261104-argo-owns-stage); the manifest is `infra/argocd/os-api-stage.yaml` | **deferred by Operator, 2026-11-04**, to `common/pre-production-checklist.md` row 2: runbook §7, then `Synced` | pre-production checklist row 2; runbook §7; issue [#25](https://github.com/data-kinetic/dk/issues/25) |
| 2 | Registry row + updater (`APP_UPDATER_WIRED` unset, no `dk` tenant row, stale `dk-os` row) | owned elsewhere | 007-alchemy | the brief; nothing promotes by itself today | an update commit lands with `stage` scope only | parked row "The updater and the `dk` tenant row that move the stage pin" (`common/parked-items.md`); `007-alchemy-promotes-staging` |
| 3 | Stage image digest hand-pinned (`sha256:e3d0f649…`) | owned elsewhere | 007-alchemy (resolved by 2) | `k8s/overlays/stage/kustomization.yaml`; the cluster runs that digest (read 2026-11-04) | the updater writes the pin | same parked row; hand moves per runbook §6 |
| 4 | Rotate the GitHub PAT (scopes `write:packages`, `delete:packages`, `repo`, `workflow`; pasted in chat, used for the hand push of the runtime image) | decided, person step | Operator | the brief; the cluster's `ghcr-pull` Secret logs in as `data-kinetic` (read 2026-11-04), so it is assumed to be this token. **Decided** (D-20261104-runtime-image-credential): pushes use the workflow's `GITHUB_TOKEN` `packages: write`; pulls use a `read:packages`-only classic PAT on the `dkify` account | **deferred by Operator, 2026-11-04**, to `common/pre-production-checklist.md` row 1 (replace `ghcr-pull`, prove a pull, revoke) | pre-production checklist row 1; runbook §8; issue [#24](https://github.com/data-kinetic/dk/issues/24) |
| 5 | Runtime image built and pushed by hand | owned elsewhere | intent 018 W2 | the brief; `DK_RUNTIME_*` pins in both overlays name the hand-built image | CI publishes the pinned runtime with provenance (018 W2) | parked row "CI publication of the runtime image with provenance" (`common/parked-items.md`); `.dk/intents/018-cli-api-docker-openhands.md` |
| 6 | LiteLLM over plain http on the LAN | owned elsewhere | infra (Operator: DNS and edge) | `infra/compute-node/compose.yaml` publishes `4000:4000`; `env.ts` refuses a loopback-http issuer outside `local` and the app does not call the gateway yet | a TLS name in front of the gateway before any key leaves the LAN | parked row "LiteLLM under a TLS name" (`common/parked-items.md`); runbook §5; issue [#33](https://github.com/data-kinetic/dk/issues/33) |
| 7 | Stage DSNs only as cluster Secrets; Doppler holds Clerk keys only | **decided** | — | the brief. **Rule** (D-20261104-credential-homes): a credential for an in-cluster resource stays a cluster Secret; a credential for an external service lives in Doppler. In-cluster Postgres keeps its DSNs in the cluster; they move to Doppler when Postgres becomes a managed database | closed as a rule; reopens with a managed database | runbook §5 |
| 8 | Two vocabularies for one environment | **closed here** | — | `PLATFORM_ENVIRONMENTS` in `apps/os-api/src/config/env.ts` maps `local → local`, `stage → staging`, `prd → production` (commit `4ab7ed7`); `apps/os-api/test/config/environment-names.test.ts` holds `.dk/app.toml` and every declared overlay to it and fails a planted `stage` or `prod` naming the fix (commit `c83b72c`); brief decision 4 answered "a check that maps them" (D-20261103-environment-mapping-in-env-ts) | closed | — |
| 9 | `DK_LITELLM_URL` not in the workload; no metered model calls | owned elsewhere | intent 018 | `git grep DK_LITELLM_URL k8s apps/os-api/src/config` finds nothing (2026-11-04) | 018 wires the gateway into admission with lane keys | `.dk/intents/018-cli-api-docker-openhands.md` (W2, model calls) |
| 10 | `runtime-policy.ts` requires the runtime pins under `DK_HOSTED_EXECUTION=unavailable` | **decided: rule kept** | intent 018 W2 removes the cost | `test/runs/profile-unavailable.test.ts` encodes the rule, and the pins are also what `ArtifactsModule`'s `VERIFICATION_RUNTIME` provider loads (`k8s/overlays/local/os-api.yaml` header), so they are not only a hosted-execution input. **Decided** (D-20261104-runtime-pins-stay): keep requiring them; CI publishes the runtime image (018 W2) so a pin never depends on a hand push again. Requiring them only under `available` is reopened only if 018 shows verification does not read them | closed as a rule | `.dk/intents/018-cli-api-docker-openhands.md` W2 |
| 11 | k3s `--tls-san` is `198.51.100.15` only | **closed** (applied 2026-11-04 on Operator's instruction) | — | `/etc/rancher/k3s/config.yaml` with `tls-san: [192.0.2.15]`, k3s restarted 07:28 UTC, no pod restarts; the served certificate on `192.0.2.15:6443` carries `IP Address:192.0.2.15` (`verification/T013.md`) | closed; a workstation kubeconfig is Operator's when wanted (runbook §3 step 4) | runbook §3 |
| 12 | Stage Postgres: no backup, 1 Gi limit, `local-path` 10 Gi | owned elsewhere | 007-alchemy / Operator before soak | 2026-11-04 read-only: StatefulSet `postgres` 1/1, PVC `data-postgres-0` 10 Gi `local-path` | a backup and limits exist before a soak claims durability | runbook §5; `007-alchemy-promotes-staging`; issue [#27](https://github.com/data-kinetic/dk/issues/27) |
| 13 | DNS leftovers (`hub-api`, `hub-litellm`, `hub-argocd` flat records) | **closed** (deleted 2026-11-04 on Operator's instruction, profile `ops-profile`) | — | the listing matched `infra/dns/delete-flat-hub-records.json` exactly before the delete; change `C0000000EXAMPLE00001` `INSYNC`; `hub-*` listing empty; `stage` and `*.stage` kept; authoritative `dig` empty (`verification/T013.md` addendum) | closed | runbook §4 |
| 14 | `k3s-slave-1` drained and uncordoned; pods recreated | person check | Operator | the brief's timeline | Operator confirms nothing in `tenant-a-prod`/`-staging` regressed | this row; issue [#28](https://github.com/data-kinetic/dk/issues/28) |
| 15 | Pre-existing `Error` pods in the old cluster (CronJob history) | person check | Operator | the brief (none caused on 2026-11-03) | Operator looks, separately | this row; issue [#28](https://github.com/data-kinetic/dk/issues/28) |
| 16 | Compute-node still in the old fleet registry | owned elsewhere | alchemy PR | `common/runbooks/compute-node-bringup.md` §3 never run | the alchemy PR moves `compute-node` from `hosts.yaml` to `retired.yaml` | `common/runbooks/compute-node-bringup.md` §3; dk-alchemy-v3; issue [#30](https://github.com/data-kinetic/dk/issues/30) |
| 17 | Worker-node unreachable by SSH (`192.0.2.20`) while `k3s-slave-2` is Ready | person check | Operator | the brief | Operator restores SSH; growth to three nodes needs it | this row; issue [#29](https://github.com/data-kinetic/dk/issues/29) |
| 18 | Two separate `10.0.0.0/24` L2 domains; the management NIC | **closed here** | — | `infra/README.md` § Networks documents both domains and the NIC; `infra/edge/hub-stage.yaml` names the serving backend `192.0.2.15` with the reason, after the read-only probe `.dk/specs/019-open-work-closeout/verification/T006.md` (commit `4fd413b`); applying the file is runbook §2 (Operator) | **closed**: applied 2026-11-04 on Operator's instruction (`endpoints/hub-k3s configured`, live Endpoints `192.0.2.15`, readiness 200; `verification/T013.md`) | runbook §2 |
| 19 | `test_closed_stdout.py` timing-flaky on `hook_slow` | **closed here** | — | `incidents()` ignores dkify's own timing telemetry by kind and nothing else; a planted `hook_slow` leaves it empty and a planted `exception` with a `BrokenPipeError` is still listed, both through the real `feedback.record()` (commit `d9cb3aa`); `HOOK_BUDGET_MS` untouched (D-20261103-hook-slow-is-telemetry) | closed | — |
| 20 | Two publish runs red earlier that day (`54f2f894` 22:47, `2e385ab3` 20:52), unexamined | **closed here** (explained and fixed) | — | not the flake: queue runs `41730443817` and `41712198730` concluded `failure` (job `docker` failed, receipts read 2026-11-04), so the landings were rightly refused — but as `no_queue_proof`, because `queueProof` only read a landing's own red or pending run when no queue run had ever succeeded. `queueProof` now classifies from the landing's own runs (head equality, else the commit→PR link) before the receipt-by-tree fallback (commit `67e346f`), with the two runs reproduced as fixtures and failing first (commit `c9d8c45`, `verification/T001.md`); the retry on `queue_proof_pending` now reaches a landing still in the queue (D-20261103-own-queue-runs-decide) | closed | — |

## §4 Decisions only a person makes

| # | Decision | State | Waits on |
|---|---|---|---|
| 1 | Argo from `main` vs manual applies for stage until the updater exists | **decided 2026-11-04**: Argo from `main`, auto-sync, no prune; the bootstrap deferred to the pre-production checklist (row 2) | row 1; D-20261104-argo-owns-stage |
| 2 | Doppler as the source of truth for stage DSNs, or cluster Secrets | **decided 2026-11-04**: by where the credential is born (cluster for in-cluster resources, Doppler for external services) | row 7; D-20261104-credential-homes |
| 3 | `runtime-policy.ts` under `unavailable`: publish images forever, or require pins only when hosted execution is on | **decided 2026-11-04**: keep the rule; CI publishes the image (018 W2) | row 10; D-20261104-runtime-pins-stay |
| 4 | Vocabulary: one word, or a check that maps them | **decided**: a check that maps them | row 8; D-20261103-environment-mapping-in-env-ts |
| 5 | PAT rotation and the long-term CI credential for the runtime image | **decided 2026-11-04**: revoke after replacing `ghcr-pull`; `GITHUB_TOKEN` pushes, a `read:packages` PAT pulls; the rotation deferred to the pre-production checklist (row 1) | row 4; D-20261104-runtime-image-credential |

## §5 Commands

Moved, with the additions the closeout needed, to `common/runbooks/hub-stage-operations.md` §1.
