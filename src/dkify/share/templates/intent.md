<!--
intent.md — the brief that drives /dk-auto (spec → clarify → plan → tasks → graph → analyze) and then
/dk-stage and /dk-build.

How to use
  1. Copy this file into the repo root as intent.md:   cp "$(dkify path templates/intent.md)" intent.md
  2. Have the agent investigate first and fill in "Current state" with facts it has checked (commands,
     URLs, versions, issue/PR numbers). Correct anything wrong before going on.
  3. Write the outcome, the workstreams, the constraints and the person-only decisions in your own words.
  4. Run:  /dk-auto intent.md   then review the Clarifications it recorded as assumptions in spec.md,
           /dk-stage init        then
           /dk-build stages 1-N  (it stops for anything listed under "Decisions only a person makes").

What each section becomes
  Outcome                        → the spec's "why" and its top-level success criteria (SC-…)
  Current state / Evidence       → research.md and plan.md context; stops the agent re-discovering facts.
                                   Facts already in .dk/ground/ are cited as .dk/ground/<area>.md, not restated
  Workstreams                    → one prioritised user story each (P1, P2 …), its FRs and acceptance
                                   scenarios; "Done when" becomes measurable SCs and verification tasks
  Constraints                    → plan constraints and principles; violations are critical findings
  Decisions only a person makes  → operator-sign-off deferrals (/dk-stage) and /dk-build stop points
  Known answers                  → pre-answered clarifications, so fewer assumptions are guessed
  Out of scope                   → what /dk-analyze flags as scope creep
  Open questions                 → at most three [NEEDS CLARIFICATION] markers; everything else gets a default

Write facts and outcomes. Leave the "how" to planning. Delete these comments when done.
-->

# Intent: <one line — the outcome, not the activity>

Recorded <YYYY-MM-DD> by <name>. Repo: <org/repo>. Brief for `/dk-auto`.

## Outcome

<2–4 sentences: what is true when this is done that is not true now, and who notices. Say what "done"
looks like to a user or operator, not which files change.>

## Current state (verified)

<Facts the agent has checked, each with how it was checked. Unverified beliefs go under Open questions. A fact that
.dk/ground/<area>.md already holds fresh (`dkify ground status`) is cited by that file, not restated.>

| | Production | Staging |
|---|---|---|
| URL / health | <https://…  → `/api/health` result> | <…> |
| Runs on / version | <cluster, namespace, image tag or commit> | <…> |
| Data | <database, size, last backup and where it lives> | <…> |
| Config / secrets | <source of truth, e.g. Doppler project/config — names only, never values> | <…> |
| Observability | <logs, metrics, analytics, error tracking> | <…> |

Open issues and PRs that matter: <#n title — state> …

## Evidence

<What is wrong and how we know: user reports (who, when, what they saw), log lines, error messages,
failing checks, screenshots. Quote exact text. Link issues and PRs.>

## Workstreams

<One block per independently shippable piece. Order by priority. Each becomes a user story.>

### W1. <title> — P1

- **Problem:** <what is broken or missing, for whom>
- **Evidence:** <links, logs, issue numbers>
- **Candidate causes (confirm before fixing):** <hypotheses from reading the code; the agent must
  reproduce before changing anything>
- **Do:** <the change in outcome terms; name existing PRs to replace or reuse>
- **Don't:** <tempting changes that are out of bounds for this workstream>
- **Done when:** <measurable and checkable — a test that fails today and passes after, a command and its
  expected output, a metric threshold, a person's confirmation>
- **Risk / lane hint:** <low | medium | high — e.g. "touches auth", "prod data", "cross-repo">

### W2. <title> — P2

- **Problem:**
- **Evidence:**
- **Do:**
- **Done when:**

## Constraints (non-negotiable)

<Rules every task must obey. Concrete and checkable.>

- **Data:** <e.g. no data loss; back up before any prod write; migrations are additive only>
- **Access:** <how the agent may reach systems (e.g. DB only via <jump host / tool>), and what it must
  never do (no exec into prod pods, no reading secret values)>
- **Delivery:** <e.g. every change lands by PR; never push to main; staging before prod; image tags immutable>
- **Quality gates:** <the commands that define green, e.g. `pnpm exec tsc --noEmit`, `pnpm test`, lint>
- **Compatibility / cost / security:** <limits that apply>

## Decisions only a person makes

<The build stops and hands these back. Name who decides.>

| Decision | Who | When it comes up |
|---|---|---|
| Promote to production | <name> | after staging is verified |
| Delete or migrate production data | <name> | <…> |
| Spend money / change plans or quotas | <name> | <…> |
| Rotate or create credentials | <name> | <…> |
| Merge PRs that need human review | <name / team> | <…> |

## Environments and access

| What | How the agent reaches it | Allowed | Not allowed |
|---|---|---|---|
| <cluster / VM> | <kubeconfig path, tunnel, jump host> | <get/list, create Jobs> | <exec, secret reads> |
| <database> | <…> | <read-only queries, backups> | <writes without a backup> |
| <secrets store> | <CLI + project/config> | <set named keys when asked> | <printing values> |
| <CI / GitHub> | <gh> | <open PRs, comment> | <merge to main without review> |

## Known answers

<Answer the questions planning would otherwise ask, so they become facts instead of assumptions.>

- <Which environment is the source of truth for …? → …>
- <Which issues/PRs are superseded by this work? → …>
- <Preferred approach where there is a real choice? → …>

## Out of scope

- <things this effort must not do, even if they look related>

## Verification (whole effort)

<How to prove the outcome end to end once every workstream is done.>

- <command / URL / test suite and the expected result>
- <who signs off, and where the sign-off is recorded (e.g. `verification/<task>.md`)>

## Open questions

<At most three, each one that changes scope, security or UX. Everything else: give a default above.>

1. <question — why it matters — the default if no answer>
