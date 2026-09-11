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
