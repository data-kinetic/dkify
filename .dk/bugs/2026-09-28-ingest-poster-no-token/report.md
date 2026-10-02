# IngestPoster starts without DK_EVENTS_TOKEN (#487) [NOLOG]

## Symptoms

A worker started with `DK_EVENTS_URL` or `DK_RESULT_URL` set but `DK_EVENTS_TOKEN`
unset or empty posted every event batch and the result without an `Authorization`
header. The ingest route refused each one with 401, the worker logged a failure per
batch on stderr, and the stdout result carried a `deliveryError`. DK-OS worked around it
by stripping all three variables from the worker environment (DK-OS T024); any other
environment hit it on every run.

## Reproduction

Set `DK_EVENTS_URL=http://127.0.0.1:<port>/events` with no `DK_EVENTS_TOKEN` and run
`python -m dkify.execution run`. The loopback server receives unauthenticated POSTs.
`tests/test_execution_poster.py::test_a_url_without_a_token_sends_nothing_and_says_so_once`
reproduces it for every URL/token combination.

## Root cause

`IngestPoster.from_env` (`src/dkify/execution/poster.py`) decided whether to build a
poster from the two URLs alone. The token was passed through as optional, and `_post`
simply omitted the header when it was empty, so a missing credential became a stream of
guaranteed 401s instead of a configuration error.
