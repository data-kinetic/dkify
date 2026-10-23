# Contribution CI and effective-settings proposal

T024 proposes the exact preparation delta for FR-016, FR-017 and FR-021. It
does not apply a workflow, repository, organization, enterprise or host change.
T025 must record actual scoped authority against refreshed identities before
T026 applies source changes or an authorized operator changes settings. T027
must prove effective enforcement; T031 retains separate visibility and public
smoke authority. This document is not publication clearance.

## Observation and evidence boundary

Read-only observations completed on 2026-10-23 at 05:31:13 UTC. The repository
was internal, with its private flag true. The local source head is bound privately;
its SHA-256 identity is
`1cee525c3c06344831e253e8c19acecbd563a7e9adcf59e11aed376f741841ae`.
The contribution-check sample is one actual recent PR head, not a claim that
the local preparation head or final merged head has passed. All six sampled
checks concluded successfully and each had a positive observed App ID.

The evidence producer used 50 GET requests: 44 HTTP 200, one 204, two 404,
two 409 and one 422. No settings write, dispatch, workflow run, merge, release,
visibility change or host operation was performed. Connector capabilities did
not offer private response streaming for this collection; the existing CLI was
used through `proc.run`, with explicit GET, API version `2022-11-28`, JSON accept
header, 35-second child limits and bounded page sizes. Upfront request records
and actual exit/timeout, response headers, status, body hashes and observation
times are retained privately alongside raw stdout/stderr. Public upstream action
tag resolutions are separate from private repository evidence.

The external owned evidence directory is mode0700; raw files, producers and
journals are mode0600. Exact repository, ruleset, group, runner, run, job, check,
context and App identities remain there. A mode0600 ignored routing receipt
locates it for authorized reviewers; its value must never enter this document,
tool output, another publication worktree or a PR. No credentials were inspected
or requested, and no authentication scope was expanded.

Private schemas are `dk.t024.command.v1`, `dk.t024.result.v1`,
`dk.t024.response.v1`, `dk.t024.sources.v1`, `dk.t024.settings.v1`,
`dk.t024.commands.v1`, `dk.t024.check-bindings.v1` and
`dk.t024.mode-probe.v1`. The safe summary schemas are
`dk.t024.projection.v1` and `dk.t024.supplement.v1`; the ignored routing schema
is `dk.t024.routing.v1`. Producers are retained as `producer.py` and
`supplement-producer.py` in the private journal. Every private mapping is data;
reviewers must use the fixed projections rather than print arbitrary keys.

The same `proc.run` mechanism proved an actual child-created file0644 under the
inherited022 mask while the request journal stayed0600. Private modes were set
explicitly, without propagating077 to verification children. The initial
conservative ancestry preflight stopped before any API call; its correction to
check actual repository/worktree ancestry is recorded separately. Candidate
byte/mode identities and focused proof belong in the private freeze receipt.

## Source baseline and proposed workflow edits

All workflow files below are mode0644. Hashes bind these proposals to inspected
bytes; changed inputs require a refreshed proposal and approval.

| Source | SHA-256 |
| --- | --- |
| `.github/workflows/ci.yml` | `49281fff40704707784ac30447cc6043d1a4001dd8f1593110a61f9d19711d94` |
| `.github/workflows/image.yml` | `e11c113b4d2d00fa7ebc4438e93ecb2dfceb0cd9161062b3cdd9115c1c283f8a` |
| `.github/workflows/release-image.yml` | `dfafdfdd56c9fac43b4abb97cf9631fdaaa70520178a813e853def7bb897c663` |
| `.github/workflows/tag-version.yml` | `0436170e122c02f8e2f6e594405fd5cb2c4b87fc29ebcdc1dac7c687beae48ad` |

1. In `ci.yml`, set `jobs.test.runs-on` and
   `jobs.attribution.runs-on` to the literal `ubuntu-latest`. Remove their
   repository-variable override and its obsolete routing comment. Both jobs
   currently allow that override without a fork/event predicate. This is a
   routing gap, not evidence that a privileged runner executed the sampled PR.
2. Add `persist-credentials: false` to both CI checkout steps. Keep workflow
   `permissions: {contents: read}` and grant no PR job write, package, OIDC,
   environment-secret or publication privilege. Continue to pass PR text through
   environment variables and read attribution policy from the base commit.
3. Replace each CI action reference using this exact public upstream resolution:

   | Action | Observed mutable ref | Proposed full commit |
   | --- | --- | --- |
   | `actions/checkout` | `v4` | `11d5960a326750d5838078e36cf38b85af677262` |
   | `astral-sh/setup-uv` | `v6` | `d0cc045d04ccac9d8b7881df0226f9e82c39688e` |
   | `oven-sh/setup-bun` | `v2` | `0c5077e51419868618aeaa5fe8019c62421857d6` |

   Revalidate commit provenance and compatibility before T025 approval and T026
   implementation. Preserve existing tool-version files and locked dependency
   installation. The installed uv/Bun version check does not establish action
   immutability; extend the scoped static controls to assert full action commits.
4. Keep `pull_request` and push-to-main CI/image execution without path filters.
   Preserve Python3.12/3.13/3.14, the nonblocking Python3.15 canary,
   `fail-fast: false`, serial timing, startup budget, Bun requirement and private
   runtime setup with normal installed modes. Preserve every existing assertion,
   resource budget and timeout. Do not rename jobs in this proposal: their
   emitted contexts require fresh actual observation after any later rename.
5. `image.yml` already uses fixed hosted routing, read-only permissions, immutable
   action commits and checkout without persisted credentials. Retain its two
   cacheless amd64 builds/digest comparison and both amd64/arm64 smoke tests.
   No registry login, push or release privilege enters the PR workflow.
6. Set `tag-version.yml`'s tag job to literal `ubuntu-latest`, removing its
   variable override. Move `contents: write` and `actions: write` to that trusted
   job, with a read-only workflow default. Preserve its main push and
   `pyproject.toml` path filter, version extraction, authenticated checkout/tag
   push, existing-tag no-op and dispatch only after a newly created tag. Do not
   disable that checkout's intentional credential persistence without separately
   designing and authorizing replacement authentication. No version bump or
   dispatch is requested by T024.
7. Preserve `release-image.yml`'s fixed hosted routing, v-tag push/manual triggers,
   release-job write privileges and unprivileged checkout. Keep the tag target,
   version and main-ancestry validation; it does not require the tag target to
   equal today's main tip. Preserve reproduce/local-smoke/login/publish/pushed-
   smoke/attestation/SBOM/record ordering and both-platform guarantees. Retain
   old supported refs' image-layout compatibility. Release-only jobs are not
   unconditional PR-required checks.

Neither contribution workflow currently declares `merge_group`. This proposal
does not enable a merge queue. Any queue proposal must first amend both event
sets, preserve required-check names and prove real queue execution under new
authority; enabling the queue alone would leave required checks unreported.

T026 already owns all four workflow files, the tool-version checker and
`tests/unit/test_public_workflows.py`. Its regression controls must cover hostile
runner-routing edits, untrusted event/checkout privilege, immutable action refs,
the advisory canary and trusted tag/release semantics. Existing image workflow
and attribution consumer assertions must still pass. If implementation requires
editing additional consumers, amend task ownership before those edits; no test
or authenticated publication assertion may be weakened to fit this proposal.

These privilege and immutable-reference choices follow GitHub's
[secure-use guidance](https://docs.github.com/en/actions/reference/security/secure-use).

## Effective policy observations and exact desired settings

| Surface | Fresh observation | Proposed setting or required evidence |
| --- | --- | --- |
| Active main rules | Branch-rules GET200 returned zero applicable active rules, with no next page. The includes-parents ruleset inventory and detail returned one active tag ruleset, zero active branch rulesets and zero bypass actors. Exact tag conditions remain private. | Preserve the tag rule. Add an active main-only branch ruleset as specified below, subject to resolving legacy policy and inheritance. The tag rule does not establish main protection. |
| Legacy main protection | Protection and required-check endpoints both returned404. | Treat legacy policy as unknown, including concealed/inapplicable cases. Obtain authoritative access or owner-supplied effective evidence before claiming complete main protection; do not replace or delete unknown policy. |
| Actions scope | Repository enabled, allowed actions `all`, SHA pinning false; organization permits all repositories/actions, SHA pinning false. | Keep this repository enabled for hosted contribution CI after isolation proof. Set repository SHA pinning true after checking every enabled workflow/action is compatible. Keep allowed-actions mode `all` in this bounded proposal; existing transitive and reusable dependencies require separate review before a selected-action allowlist can be exact. Do not change organization-wide action scope. |
| Selected actions | Repository and organization selected-actions GETs returned409. | Not an observed allowlist and not a security failure by itself under mode `all`; retain raw responses and refresh if mode changes. |
| Default token/review powers | Repository and organization default workflow permission `write`; token PR-review approval true. | At repository scope set `default_workflow_permissions: read` and `can_approve_pull_request_reviews: false`. Keep publication writes explicit in trusted jobs. Organization defaults remain unchanged unless separately scoped and authorized. |
| Private/internal fork execution | Repository and organization: fork workflows false, write-token delivery false, secrets-and-variables delivery false, approval requirement false. | Keep fork workflows disabled during internal preparation; keep write-token and secrets-and-variables delivery false. If a separately approved internal-fork proof needs execution, require approval before enabling it. Public controls must be re-read after conversion because this private-fork API is not the public policy. |
| Public fork approval | Repository endpoint422; organization policy `first_time_contributors`. | Propose repository `all_external_contributors` once supported for the repository's visibility, with no secrets or write token. Confirm supported behavior during the restricted cutover; approval alone is not runner isolation. Do not infer the unavailable repository setting from the organization default. |
| Runner access | Repository runner inventory is complete and empty. Four organization-visible groups were read, including one inherited group; all report public-repository access false. Group details and repository lists were retained with completed pagination. One group is broadly visible to repositories. | Preserve public denial in every applicable group, including inherited enterprise controls, and zero direct repository self-hosted registrations. The owner must bind actual effective repository/group/enterprise access, creation/registration permissions and public denial. Do not change a broad group's access for other repositories or alter any host under this proposal. |
| Dependency security | Vulnerability-alert GET204 and automated-security-fixes GET200/enabled true. | Preserve alerts and automated fixes; verify dependency-graph availability/effective scope and delivery route with the owner. Existing settings do not prove alert triage or historical clearance. |
| Secret-scanning controls | Repository reports advanced security, secret scanning, push protection, non-provider patterns and validity checks disabled. | Enable secret scanning and push protection where supported by the approved repository plan/visibility. Record exact supported controls, bypass rights and effective response; missing entitlement remains blocked proof. No purchase, advanced-security billing change or scanner-result waiver is implied. Non-provider/validity extras require separate capability/cost review. |

The branch-rules endpoint reports active applicable repository and organization
rules, excluding evaluate/disabled rules. Inventory and detail provide different
evidence and neither substitutes for legacy protection or an actual blocking
test. See [rules REST semantics](https://docs.github.com/en/rest/repos/rules).
Repository and organization Actions policies have distinct endpoints; private
fork and public approval settings have different applicability. See
[Actions permissions](https://docs.github.com/en/rest/actions/permissions).

The runner inventory does not establish group isolation, clean ephemeral hosts,
network separation or which runner actually executed a historical job. Actual
job metadata is retained privately but is not proof of those host properties.
Enterprise-level policy authority and effective inherited constraints remain
unverified. If those controls cannot be proven before cutover, keep execution
restricted and visibility unchanged until the owner approves a concrete
restricted-Actions conversion procedure. Do not expose source merely to test
an unknown isolation boundary.

## Main protection and actual check bindings

Propose a repository branch ruleset with target `branch`, enforcement `active`,
condition include `refs/heads/main`, no excludes and an empty bypass-actor list.
Require pull requests, one approving review, dismissal of stale approvals,
approval of the most recent reviewable push and resolution of review threads.
Disallow deletion and non-fast-forward updates. Require strict up-to-date
checks. Do not add a code-owner requirement without an approved owner map or
enable a merge queue. Existing inherited or legacy rules must be reconciled,
never silently replaced. If the plan/API cannot enforce this configuration,
record the unsupported requirement before approval.

The required-status-check parameter list must use the **exact context plus
observed App binding** for B01, B02, B03, B05 and B06 from the private binding
receipt. For a ruleset this maps each context to its `integration_id`; for an
explicitly approved legacy-policy alternative it maps to `checks[].app_id`.
Never substitute job IDs for contexts or drop the App binding. An any-App
sentinel, null or missing binding is insufficient without a fresh explicit
decision. Check contexts and numeric App IDs are intentionally not published.

| Binding | Observed role | Proposed requirement | Binding SHA-256 |
| --- | --- | --- | --- |
| B01 | Python3.12 | Required | `3b03a7622a5b78c915ccd8dfd2b0eacfb73a6e52d4e17f7f6e681e2b9578ebe1` |
| B02 | Python3.13 | Required | `6d986301187775b2e8c65fabffac3367624d8b884b270e11d60c87476029561f` |
| B03 | Python3.14 | Required | `b5bae0218ee62c2c9155ba7451d0b7e6d4eb30f1377f1c1c4008e89311e43acb` |
| B04 | Python3.15 canary | Advisory; excluded from required list | `d2514ce9169e57d57f41a2974af4952cab13add38c3a7669e5604c89af8788a6` |
| B05 | Attribution | Required | `1507dd6eecfa9b24f3a085131770f17427f239d051891240ee5b664ea408adc2` |
| B06 | Image build and smokes | Required | `c659b3a4f7318cb6a87ccc9056d0929fd22479c63974a6fd1024e11967a2b291` |

Private `check-bindings.json` SHA-256:
`bf995eb1b73fe3ce10ab3770a9c78198b9f1d74fbbb319ca9820283ba8e3a1fe`.
Each binding contains its exact observed context, positive App ID, check and
suite identity, run/attempt, job, workflow path, PR event, head SHA and result.
Matching required actual check/job URLs and head identity, not name alone.
All six have one matched observation in this bounded sample. Commit check-runs
used `filter=all`; all listed check suites were enumerated independently, with
completed pagination. Combined commit status and paginated legacy statuses were
retained separately, as were workflow inventory, exact-head runs, run details
and jobs using `filter=all`. No suite-success aggregate replaces individual
checks. A check's head SHA does not prove which PR merge ref was checked out.

This is complete pagination for the selected sample, not all historical runs.
The initial recent-PR selection was deliberately bounded to one100-item page;
subsequent inventories were capped at five100-item pages, 40 suites and 30 runs.
Reaching a cap must retain incomplete status. A changed workflow, head, context,
App source, applicable rule or repository visibility invalidates the affected
approval and requires new actual observations, not reuse of these digest labels.

## Authority, application order and outstanding proof

T025 must approve the exact source identities, immutable action commits,
repository policy delta, five private context/App tuples, review settings and
runner-access boundary. Its approval must name the acting owner/operator,
affected repository and any separately scoped parent-policy authority, timestamp,
freshness condition and rollback/containment plan. General preparation approval
does not authorize remote policy or host changes. Inaccessible legacy or
enterprise facts require current authoritative evidence; no reauthentication,
scope expansion or guessed setting is part of T024.

After that authority, T026 can implement the declared source delta and run its
unchanged gates. Observe the resulting real PR/main checks before activating
their requirements so stale context names do not deadlock main. Apply only the
approved settings, retain before/after responses privately and read back all
effective repository/inherited/legacy rules. Existing tag restrictions and
trusted release behavior remain intact. Unexpected drift or unsupported controls
stop the affected action and return to scoped approval.

T027 must bind fresh proof to the resulting head and policy identities:

1. Inspect actual effective runner-group/enterprise exclusion and direct-runner
   access, fork token/secret policies, default token permissions, action pinning
   and security controls. Prove hostile workflow routing cannot acquire internal
   infrastructure without starting untrusted code on such a runner. Static YAML
   checks alone cannot satisfy this requirement.
2. Under explicit test authority, create a harmless temporary PR that makes one
   required check fail on its real head. Retain actual unsuccessful check/App
   identity and protected-branch merge refusal through a non-bypass test actor.
   Also prove stale-head, missing-check, missing-review and unresolved-review
   requirements block as applicable. A displayed red check or green CI alone is
   not merge enforcement. Do not merge the deliberate failure, use real secrets
   or relax policy to make the test pass. Record cleanup and refusal evidence.
3. Correct the harmless failure and observe all five required checks on the new
   head with required independent review. Demonstrate B04 remains advisory and
   a different check producer cannot satisfy an App-bound requirement. Any
   spoof/fork test that needs additional actors, runs or access requires its
   scoped authorization; a synthetic response is not actual protection proof.
4. Retain unavailable, inherited and public-only cases as explicit open proof.
   T028/T029 still own final-head/post-merge integration, image, serial-budget
   and supported-platform evidence. T031 alone can authorize conversion and real
   anonymous clone/install plus controlled external-fork execution. Its approved
   containment plan must restrict Actions on failure; returning to private does
   not undo disclosure.

The source proposal does not change dependencies, startup/core limits, history,
credentials, another repository, machine configuration, package visibility or
rights. No GitHub release or wheel publication is authorized. Existing
tag-driven image semantics are preserved, without requesting a new image,
version or release. Unknown protection, inaccessible parent policy, unsupported
security controls and unperformed live/public tests remain outstanding even
after this documentation task passes its local gates.
