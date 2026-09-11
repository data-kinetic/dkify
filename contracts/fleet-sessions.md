# Fleet memberships and managed sessions

[NOLOG] `dkify fleet run --org ORG --repository UUID --agent codex --tag dk -- COMMAND`
registers one checkout and one process, sends running heartbeats at the server's
configured interval (default 30 seconds), and records completed, failed or
cancelled on process exit. Multiple tags are memberships of one checkout. A second
checkout gets a different persisted workspace key, and a second process gets a
new session key. Explicit `--profile` and `--api-base` bind all requests.

`--run-id` links an already registered Carbon run; omit it for a standalone
process whose run has not reached Carbon. Registration receipts validate matching
organization, repository, workspace and process identities before heartbeating.
A failed heartbeat is visibly unconfirmed; the remote record becomes stale after
the configured threshold (default 120 seconds). This client never claims a lost
heartbeat was durable or starts autonomous recovery.

`dkify fleet snapshot --org ORG --tag dk --limit 50 --offset 0` reads the hosted
membership, workspace and session records, including server-derived liveness and
total membership count independent of pagination.

Runtime integrations use `dkify.fleet_session.session_for_request`: existing
workspace and agent-session IDs from a dispatched request are heartbeated without
registering replacements. Requests without those IDs remain offline-capable.
The context yields a session with `finish(state)` so typed worker failures remain
failed even when a function returns normally. Lost heartbeats do not mask the
worker's own result. Missing matching credentials leave liveness unconfirmed.

## Accepted release comparison

`dkify fleet baseline --manifest /path/to/accepted.json` compares this installed
package's exact source SHA and version with the dkify source in a certified
`dk.release-baseline.v1` manifest. `DK_RELEASE_BASELINE` or project
`fleet.baseline_manifest` can configure a local file or published HTTPS URL.
`--offline` requires a local file and never fetches the URL.

Candidates, missing source/image/schema identities, blocked scenarios and missing
acceptance evidence cannot become accepted targets. The client requires AT01
through AT15 and any additional listed scenarios to pass. An unknown installed
SHA or dirty editable source reports mismatch, even if the version string agrees.
This checks an explicitly trusted manifest; publishing/approving that manifest is
a separate release action. It does not promote production or modify installations.

Release builds stamp `dkify/_build.json` with `{ "sha": "<actual full source SHA>",
"version": "<package version>" }` before wheel/container packaging. Editable
source installs read their actual Git SHA and working-tree status. Ordinary wheels
without build provenance remain unconfirmed. Fleet watch reports the shared
baseline comparison separately from its historical GitHub-main source diagnostic;
being current with main is not release certification.
