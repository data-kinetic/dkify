# Broker client completion and transport review

The approved unified baseline includes Carbon as the short-lived credential broker.
The server implementation exists but the common dkify credential interface has no
consumer. Complete this gap without adding another credential file format:

1. Add a profile, organization and destination-bound GitHub broker client. Validate
   actual expiry, repository, permission and grant identity before accepting a token.
2. Store ephemeral grants through the existing keyring/secure-file abstraction;
   expose non-secret issue/status/revoke results and an explicit token handoff command.
   Retain uncertain revocations and never silently retry uncertain issuance.
3. Test scope widening, wrong destinations, malformed acknowledgements, storage
   failure cleanup, expiry, token redaction and CLI behavior. Map cohort evidence
   and remaining live acceptance requirements to Carbon's canonical audit.

Historical decision repair also requires an audited server reconciliation operation;
coordinate that contract with Carbon before adding any repair client.

## Logout lifecycle review

The final integration review reproduced recovery of a prior actor's GitHub grant
after logout and a different actor's login into the same profile and organization.
The profile name was only a destination binding, not an issuing actor identity.

Bind token handoff to the verified OAuth subject (credential fingerprint when no
verified subject exists). Revoke broker grants before the existing OAuth revoke
sequence and remove remaining usable grant tokens on every local logout path.
Retain grant metadata and uncertain revocation evidence without retaining its token.

Verification: 77 broker, credential-store, OAuth and auth CLI regression tests pass,
including actor replacement, same-actor refresh, offline revocation and no-revoke
logout. No live credentials or providers were used.

## Sink isolation and migration replay review

Two additional source regressions were reproduced: malformed OTLP configuration
prevented Carbon export because the entire sink loop shared one error boundary;
a matching legacy source digest reported an already completed migration despite a
different requested organization or replaced profile material.

Each enabled sink now handles destination, contract, storage and credential errors
independently, reports a non-secret diagnostic and allows successful sibling queues
to start their detached flush. Legacy migration compares the intended profile and
preserved settings before accepting a replay, retaining conflicts without mutation.

Verification: 81 unified transport, exporter and credential tests pass. Six sink
failure cases exercise both directions; eight migration replay cases cover changed
organization, destination, credential and Doppler material in normal and dry runs.
