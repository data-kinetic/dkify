# Fix: SIGTERM only sets an Event; a waiter thread shuts the server down (#485)

## What changed

- The serve loop moved from `cli.py` into `server.run_until_terminated(server)`. The SIGTERM
  handler now only sets a `threading.Event`, which cannot be swallowed. A daemon thread,
  started before the handler is installed, waits on the event and calls `server.shutdown()`,
  the documented way to stop `serve_forever` from another thread. `server_close()` and
  restoring the previous handler are unchanged. (8c99647)
- `test_sigterm_is_not_lost_when_delivered_inside_a_swallowing_callback` delivers a real
  SIGTERM with `signal.raise_signal`, on the main thread, inside a weakref callback run by
  `service_actions` during `serve_forever`. It is deterministic and runs on every platform.
  It fails on the old handler ("SIGTERM was lost; stopped only by the safety net after
  10.0s", with the same swallowed-`KeyboardInterrupt` warning as the CI trace) and passes
  with the fix in about 1 s. (8c99647)
- The test's server-start probe allows 30 s instead of 5 s. At 32 busy loops, 26 of 60
  starts took longer than 5 s (max 7.7 s). The SIGTERM assertion itself is unchanged: exit 0
  within 10 s. (36c695b)
- Lesson recorded in `.dk/memory/lessons.md`.

## How it was verified

| | Load | Runs | Hangs | Slowest clean exit |
|---|---|---|---|---|
| After the fix | 16 busy loops on 2 CPUs | 300 | 0 | 2.39 s |

- **Pair loop, wheel mode:** 200 iterations of the targeted test plus the regression test
  under 16 busy loops, 400 of 400 passed. Separately, 40/40 and 120/120.
- **Editable (macOS):** `test_arc_limits` 16 passed, 4 skipped (Linux-only).
- **Wheel mode, Linux container:** all of `test_arc_limits` passed.

## Known gaps

- **An unexplained run.** One earlier 200-iteration run showed 56 failures in
  `test_serve_sigterm_closes_cleanly`. Its tracebacks were not captured before the container
  was deleted, and three reruns did not reproduce it. The most likely cause is the old 5 s
  startup deadline, since that was the only slow step measured, but it is unconfirmed. The
  30 s deadline addresses that cause.
- **Failures in the container that are not from this change.** In the Linux container,
  `test_execution_worker.py::test_sigterm_records_cancellation_and_preserves_work` and
  `test_arc_protocol_executes_real_pinned_checkout_and_replays_result[legacy|wheel]` fail
  identically on a wheel built from unmodified HEAD. They pass in GitHub CI.
- **A local-only failure.** On macOS,
  `tests/dkd/test_worktree.py::test_prune_skips_live_owners_whose_tz_and_locale_differ_from_the_walk`
  fails on unmodified HEAD too. It is unrelated to this change, and CI passes.
