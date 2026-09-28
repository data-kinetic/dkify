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
- Review follow-up for #489 (on `fix/485-followup`, after #489 merged as 5a9c3ec):
  - **SIGINT uses the same Event.** Ctrl-C used to raise `KeyboardInterrupt`, which a weakref
    callback could swallow just like SIGTERM. Both previous handlers are restored on exit, so
    the docstring's "SIGTERM or SIGINT" is now true.
  - **The waiter no longer leaks.** When `serve_forever` ends without a signal (an exception,
    for example), the `finally` marks the server stopped, sets the Event and joins the
    waiter. The waiter exits without calling `shutdown()`, so an in-process caller does not
    leak the `arc-sigterm` thread.
  - **Tests.** The deterministic regression test is parametrized over SIGTERM and SIGINT.
    `test_serve_loop_failure_releases_the_signal_waiter` covers the exception path. On the
    previous loop, the SIGINT case failed ("SIGINT was lost ... 10.0s") and the waiter test
    failed (leaked `arc-sigterm` threads); both pass now.
  - **An inherited SIGINT ignore is kept** (review of #491). CPython leaves SIGINT ignored
    when it starts with SIG_IGN (nohup, `serve &` from a script, some supervisors). ARC now
    takes SIGINT only when Python would handle it, and restores it only if it took it.
    A previous handler of `None` (one installed by a C extension) is left in place rather
    than restored, which would raise `TypeError`. Two new tests cover this:
    `test_inherited_sigint_ignore_is_respected` (a SIGINT under SIG_IGN leaves the server
    running until SIGTERM, and SIG_IGN is still set) and
    `test_handlers_installed_outside_python_do_not_break_shutdown`. On f21fabc they fail
    with "SIGINT stopped the server despite SIG_IGN" and `TypeError`.
  - **Faster failure at startup.** The startup probe in `test_serve_sigterm_closes_cleanly`
    checks `process.poll()` and fails at once with the server's stderr if it died during
    startup, instead of waiting out the 30 s.

## How it was verified

| | Load | Runs | Hangs | Slowest clean exit |
|---|---|---|---|---|
| After the fix | 16 busy loops on 2 CPUs | 300 | 0 | 2.39 s |

- **Pair loop, wheel mode:** 200 iterations of the targeted test plus the regression test
  under 16 busy loops, 400 of 400 passed. Separately, 40/40 and 120/120.
- **Follow-up, wheel mode, Linux container, 16 busy loops on 2 CPUs:** 100 iterations of `test_serve_sigterm_closes_cleanly`, both signal cases of the regression test and the waiter test, 400 of 400 passed. Editable `test_arc_limits` plus the execution tests: 97 passed, 7 skipped.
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
