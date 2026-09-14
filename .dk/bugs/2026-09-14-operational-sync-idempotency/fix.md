# Fix and verification

Allow an explicit idempotency key in the shared transport, preserving the task
publication default. Operational synchronization supplies its captured mutation_id
for every retry. Existing pending journal rows need no rewrite.

A real loopback HTTP receiver enforces Carbon's header/body identity requirement,
returns an unavailable first response, then acknowledges an identical retry. The
queue transitions pending→accepted and subsequent sync makes no duplicate request.
Focused operational and task publication suites: 20 passed. This source fix does
not certify the previously published rc2 wheel; a new immutable candidate must be
built and its installed artifact must repeat staging acceptance.
