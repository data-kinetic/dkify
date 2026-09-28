# Fix: no token, no poster (#487) [NOLOG]

## What changed

- `IngestPoster.from_env` returns `None` when a URL is set and `DK_EVENTS_TOKEN` is
  unset, empty or blank. `None` is the value its only caller, `worker.run_stdio`,
  already handles for "no ingest variables", so no caller changed.
- `_warn_no_token` prints one line per process (module flag under a lock), naming the
  URL variable(s) that are set and `DK_EVENTS_TOKEN`. It prints no value: not the
  token, not the URLs (which may carry userinfo or query-string credentials).
- Module docstring and `docs/user-guide/arc-worker.md` describe the behaviour.

The neither-set path is unchanged. The both-set path differs in one respect: the token
is now `.strip()`ped before use, so a token with surrounding whitespace is sent trimmed.
That is an improvement: a trailing newline (e.g. from a secret file) used to make
`http.client` reject the `Authorization` header. A token without surrounding whitespace
is sent exactly as before.

## How disabled delivery is recorded

Only as that stderr diagnostic. Delivery that never started is not a delivery failure:
the result gets no `deliveryError`, and its outcome, exit status and stdout rows are
identical to a run with no ingest variables. `deliveryError` stays reserved for posts
that were attempted and failed. (It never changed a run's outcome in any case.)

## Verification

- New tests in `tests/test_execution_poster.py`: events URL only, result URL only, both
  URLs without a token, empty token, blank token (each asserts no request reached the
  loopback server or the patched `urlopen`, exactly one diagnostic across two runs in
  one process, no secret or host in any output, no `deliveryError`, outcome unchanged);
  `from_env` directly with an injected log; token only; neither; both set (still posts
  with the bearer, no diagnostic). The six no-token tests failed before the fix.
- Execution tests pass editable and against the built wheel (`env -u PYTHONPATH`,
  private venv); full editable suite passes; `check-frozen-schemas.py` passes.
