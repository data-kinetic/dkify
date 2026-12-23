---
id: "019"
title: "Every item in the 2026-11-04 open-work list is closed here or owned elsewhere"
kind: "ops"
status: "draft"
owner: "Operator / Example"
created: "2026-11-03"
updated: "2026-11-04"
version: "1.0.1"
appetite: "one stage"
features: ["019-open-work-closeout"]
depends_on: ["006-publish-verdict"]
repository: "https://github.com/data-kinetic/dk.git"
---

# Intent: the open work of 2026-11-04 is closed by this repository or carries one owner and a release condition

Source: `_attic/open-work-2026-11-04.md` (the list; §1–§5 and items 1–20 cited by number).

## Outcome

The four defects the list found in this repository are fixed with tests: the publisher names a landing's own queue
proof (`queue_proof_pending` or `queue_proof_failed`) instead of `no_queue_proof`; the closed-stdout acceptance test no
longer goes red on dkify's own `hook_slow` telemetry; the environment vocabulary (`stage` declared, `staging` at
runtime) is checked, not commented; the committed edge configuration names the backend that serves stage. Every other
item is recorded once in `common/` with its owner, its evidence and what closes it. The list stops being the record.

## Users and situation

When Operator returns after the publish-verdict work landed, he wants to see what is still open without re-reading a
day's notes, make the decisions that are his and leave the rest to their owners. Intents 017, 018 and 007-alchemy want
the findings as dispositions they can cite.

## Current state (verified)

Verified 2026-11-03; the check is in parentheses. Cluster and host facts are the list's and intent 018's.

- PR #22 merged as `fec658d`; publish run 41774540119 succeeded and uploaded `verdict-fec658d1…` (`gh pr view 22`;
  `gh run list -w publish.yml`). §1 is closed.
- Publish runs 41733854539 (`54f2f894`) and 41716537440 (`2e385ab3`) refused `no_queue_proof`; the queue runs for
  those landings (41730443817, 41712198730) had concluded `failure`, so the true refusal was `queue_proof_failed`.
  `queueProof` in `tools/scripts/publish-subject.mjs` lists successful queue runs of any head and reaches the pending
  and failed branches only when none has ever succeeded (`gh run view --log-failed`; `gh run list -e merge_group`).
- Under the merge-commit method the queue head is the landed sha (`merge_group` run for `fec658d1`; `gh api`).
- `tests/acceptance/test_closed_stdout.py` asserts `incidents() == []` over every feedback-store file; `hooks.py`
  records `hook_slow` past `HOOK_BUDGET_MS`; `nudge.py` already excludes that kind as dkify's own telemetry (§1).
- `.dk/app.toml` declares `["local", "stage"]`; `apps/os-api/src/config/env.ts` accepts `local | test | staging |
  production`; `k8s/overlays/stage/os-api.yaml` sets `DK_ENV: staging` and a comment is the only join (the files).
- `infra/edge/hub-stage.yaml` names Endpoint `198.51.100.15`; the serving route reaches `192.0.2.15:80`, the
  management NIC the two `10.0.0.0/24` L2 domains force (§2; item 18; intent 018 saw `198.51.100.15` fail).
- `k8s/overlays/stage/kustomization.yaml` pins `sha256:e3d0f649…` by hand; the verdict for `fec658d` names
  `sha256:124547c4…`; nothing moves the pin (intent 018; item 2).
- Intent 018 (draft, v1.1.0) routes items 12–18 to owners in `common/` and item 19 to CI ownership, retains the
  runtime pins under `unavailable` (item 10) and validates `stage → staging` instead of renaming (item 8).

## Workstreams

### W1. The publisher names a landing's own queue proof (P1)

- **Problem:** two red publish runs read `no_queue_proof` when the queue had proved those landings red. Once any queue
  run has ever succeeded, a landing still in the queue is told "no proof" instead of `queue_proof_pending`, so the retry
  loop never retries it, and a reader cannot tell a bypass from a red proof.
- **Do:** classify from the queue runs that belong to this landing (head is the landed sha, else the commit→PR link) before
  the fallback that matches receipts by tree; keep every existing refusal. Fixtures: an earlier success for another tree
  plus this landing in flight → `pending`; plus this landing red → `failed`, naming the run and its receipt's failed
  jobs; this landing green → publishes as today; nothing of this landing → `bypassed_push`.
- **Don't:** change the merge policy, ruleset, verdict profile or retry rule; never publish an unproven landing
  (D-20261103-queue-gates-on-replay-verdict-gates-on-proof).
- **Done when:** the two real shapes, as fixtures, refuse `failed` naming the queue run; the in-flight fixture gives
  `pending`; every existing publisher test passes.
- **Risk:** medium — the publish gate; green landings are unchanged.

### W2. The closed-stdout acceptance test judges pipe semantics only (P1)

- **Problem:** shared runners push `hook plan-gate` over `HOOK_BUDGET_MS`; the test fails on dkify's own telemetry.
- **Do:** the incident assertion ignores `hook_slow` as `nudge.py` does; everything about the pipe stays. Paired: a
  planted `hook_slow` does not fail the test; a planted broken-pipe incident still does.
- **Don't:** widen `HOOK_BUDGET_MS`, skip or retry the test, or change how hooks record themselves (017).
- **Done when:** the paired tests in `test_closed_stdout.py` pass.
- **Risk:** low.

### W3. One checked meeting point for the environment vocabulary (P2)

- **Problem:** only a comment joins `stage` and `staging`; an overlay named the wrong way fails at boot.
- **Do:** a test in the existing gate asserts each declared overlay's `DK_ENV` is the runtime name the one recorded
  mapping gives (`local → local`, `stage → staging`, `prd → production`) and one the runtime accepts.
- **Don't:** rename either vocabulary or change the platform schema.
- **Done when:** a planted `DK_ENV: stage` fails; the committed overlays pass.
- **Risk:** low.

### W4. Infra files and `common/` tell the truth, and every other item has one owner (P2)

- **Problem:** the committed edge endpoint is not the serving one; items 4–7 and 11–18 exist only in the list.
- **Do:** correct `infra/edge/hub-stage.yaml`; document the management NIC and the two L2 domains in `infra/README.md`.
  A stage operations runbook in `common/runbooks/`: the §5 commands, the `--tls-san` procedure, the DNS scheme
  (wildcard; flat records to delete), the backup gap. A dated errata in `common/errata/` with one row per item 1–20:
  state (closed here · owned elsewhere · person decision), owner, evidence, what closes it, where tracked. Parked rows
  for deferred scope (runtime-image CI publish → 018; updater and tenant row → 007-alchemy; LiteLLM TLS name → infra).
  Record the PAT exposure by scopes, never the token.
- **Don't:** apply to a cluster or host, delete a DNS record, rotate a credential, move the stage pin, or write a secret.
- **Done when:** every item 1–20 is in exactly one row; `dkify check` (MEMHY) passes; each apply, restart or deletion is
  a command a named person runs.
- **Risk:** low; the applies are person actions outside the appetite.

## Constraints

- One stage, one PR. Green is `[gates]` in `.dk/config.toml`.
- Workspace dkify 3.20.1. No ruleset or merge-policy change; `.github/workflows/` edited only if a test demands it
  (then the push needs the `workflow` scope, L-20261102-workflow-scope-blocks-the-push).
- Fail closed: W1 adds precision to a refusal, never a publish path. No secret or token fragment in any file.
- Cluster, host and DNS changes are person actions recorded as procedures.

## Out of scope

- Items 1–3 and 12 (updater, tenant row, Argo ownership, the stage pin, stage backups): 007-alchemy and dk-alchemy-v3.
- Items 5 and 9 (runtime-image CI publish, `DK_LITELLM_URL` in the workload): 018. Any CI timing change: 017.
- Renaming environments; `runtime-policy.ts` under `unavailable` (retained; item 10).
- Items 14–17 (drain follow-up, old-cluster pods, Compute-node's registry row, Worker-node): Operator and an alchemy PR.

## Known answers

- §1 is closed (merged `fec658d`, publish succeeded) → a closed row. Item 20: red queue proofs refused as designed;
  only the reason code was wrong → W1. Items 8, 10, 19: as intent 018 decided → W3, no change, W2.
- Homes per AGENTS.md: `common/errata/` corrections, `common/runbooks/` procedures, `common/parked-items.md` deferred
  scope.

## Decisions only a person makes

| Decision | Who | When it comes up |
|---|---|---|
| Rotate the exposed PAT; the long-term CI credential for the runtime image | Operator | now; open until done |
| Doppler/External Secrets or cluster secrets for stage DSNs | Operator | before the second environment |
| Argo from `main` or manual applies until the updater exists | Operator | when 007-alchemy starts |
| Apply the edge fix, add the k3s `--tls-san`, delete the flat DNS records | Operator, or me on his word | after this PR lands |
| Expose LiteLLM under a TLS name | Operator with me | before any key leaves the LAN |

## Verification

- Every task green under `dkify task verify`; `./.venv/bin/dkify check` green.
- W1: fixtures of runs 41733854539 and 41716537440 refuse `queue_proof_failed`; the in-flight fixture refuses
  `queue_proof_pending`; a green landing is unchanged.
- W2: passes with a planted `hook_slow`; fails with a planted broken-pipe incident.
- W3: a planted `DK_ENV: stage` fails; the committed overlays pass.
- W4: every item in exactly one errata row; MEMHY passes. Operator accepts the owners.

## Open questions

1. Should the person-decision rows become GitHub issues? Default: no; the errata table is the record.

## Environments and access (kind: ops)

| What | How the agent reaches it | Allowed | Not allowed |
|---|---|---|---|
| This repository | git, workspace dkify | edit, test, commit on the branch | push, merge, ruleset change |
| GitHub Actions and PRs | `gh` | list runs, read logs and artifacts | re-run, dispatch, settings |
| Stage API | `curl https://api.stage.example.com/v1/health/ready` | read | — |
| hub-k3s, edge-node, compute-node | `ssh -J compute-node dk@198.51.100.15`, `ssh edge-node` | read-only `get`, `ps` | apply, restart, delete, print a secret |
| DNS, Doppler, Clerk, registry tokens | — | none | any change |
