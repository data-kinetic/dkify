# Maintainer and community proposal

Private decision packet SHA-256 (`private_packet_sha256`): `e879aff4c61ed81948391a573484a9b4b13cf4991d3040a8d046181241df345b`. The local `scope_digest` binds inventory observation only; this separate packet hash binds the raw frozen decision packet and its disposition, payload, scanner and archived pre-binding policy inputs. T006 must name this exact packet hash. These metadata additions change no decision scope or held item.

Status: reviewable proposal; T006 owner sign-off is blank/held. This document enables no reporting channel or CODEOWNERS routing.

## Decisions still needed

| Decision | Concrete options | Current state / completion condition |
|---|---|---|
| Monitored private security route | Owner supplies a monitored email, or explicitly chooses GitHub private vulnerability reporting after checking effective availability and monitoring | Unknown; no mailbox/team is invented and no route is represented as enabled. T014 remains blocked until the selected route is actually approved and usable. |
| Maintainer ownership | Owner supplies the exact GitHub user or team handle(s), ownership scope and availability | Unknown; no placeholder CODEOWNERS ships. Confirm repository/team access and matching paths before T014. |
| Outside human contribution policy | Retain submitter authorship, provenance and applicable file license; disclose imported work and authority; preserve valid earlier grants | Proposed for actual owner approval, with no assignment, historical-author rewrite or waiver. |

The already settled Apache-2.0 default, exact REUSE.toml MIT-0 scope, Data Kinetic Corp holder and explicit dkav3 grant remain valid within their recorded scope. These questions are not reopened.

## Proposed T014 content

SECURITY.md should state the actual monitored private route and supported versions, ask for a minimal reproducer/version/full commit and private handling of sensitive details, and avoid promised response times until an owner commits to them. Do not direct vulnerabilities to public issues, install a speculative email address or switch routing before approval. Missing contacts block those files, not this honest proposal.

CODEOWNERS should contain only the approved real handles/team and reviewed ownership patterns, with actual access checked. CONTRIBUTING.md should explain isolated source setup, the configured tests and review expectations, applicable inbound file licenses, import provenance and authority to contribute. Keep optional agents/integrations optional and source-access requirements truthful before cutover.

Bug template proposal: version/full commit, OS/Python, expected versus actual behavior, minimal sanitized reproduction and relevant redacted output; warn against posting credentials or private transcripts. Feature template proposal: user problem, proposed behavior, alternatives and affected contracts. PR template proposal: concrete behavior change, task/spec link where relevant, meaningful validation, imported-material provenance/licenses and user-facing compatibility. Do not require private infrastructure, machine data or a rights assignment.

## Human and automation attribution

Proposed owner wording: outside human contributions retain their actual authorship, copyright and provenance; maintainers may preserve those authors through normal Git authorship and accurate trailers. The existing Dkify automation identity/trailer applies to automation-authored task commits. Do not silently replace a human submitter with that identity, add fabricated coauthors or rewrite past authors. Reconcile AGENTS.md and .dk/memory/attribution.md deliberately in T014 after approval; this task changes neither file nor license text.

## Approval record boundary

Actual owner security choice, contact publication consent, CODEOWNERS identity and incoming-human policy must be recorded against the reviewed packet in T006. A proposed email option is not a monitored service. T025 separately gates repository/security settings; T031 separately gates source conversion and controlled smokes. No approval is inferred from this proposal or from green tests.
