# ARC serve can lose SIGTERM and never exit (#485)

## Symptom

`dkify.execution serve` sometimes ignores SIGTERM and keeps serving. It surfaced as
`tests/test_arc_limits.py::test_serve_sigterm_closes_cleanly` timing out
(`process.wait(timeout=10)`) in the 3.0.0rc3 release run: the full wheel-mode suite on a
2-core GitHub runner, 65 minutes. It passed in every PR run and locally. In production, a
lost SIGTERM means the process is SIGKILLed and `ExecutionStore.close()` is skipped.

## Reproduction

A harness that does exactly what the test does, with the non-editable wheel under
`env -u PYTHONPATH` in `python:3.12-slim --cpus=2`:

| | Load | Runs | Hangs | Slowest clean exit |
|---|---|---|---|---|
| Before the fix | none | 30 | 0 | 0.02 s |
| Before the fix | 16 busy loops on 2 CPUs | 100 | 2 | 1.78 s |

Clean exits under load finish in under 3 s, so the 10 s timeout was never too short. The
process stops only if the signal is handled.

## Root cause

`serve` stopped the server by raising `KeyboardInterrupt` from its SIGTERM handler
(`execution/cli.py:83`). CPython runs a signal handler in the main thread at the next
bytecode boundary, which can fall inside a weakref callback. An exception raised there is
printed as "Exception ignored in ..." and dropped. The serve loop creates exactly that
situation: every request thread sits in `threading._dangling` (a `WeakSet`), and
`WeakSet._remove` runs as a callback when a finished thread is collected. If SIGTERM lands
then, the `KeyboardInterrupt` and the signal are both lost, and `serve_forever` goes on
polling forever. CPU load only changes that timing.

A `-X faulthandler` dump taken on a hang:

```
Exception ignored in: <function WeakSet.__init__.<locals>._remove ...>
  File ".../_weakrefset.py", line 45, in _remove
  File ".../dkify/execution/cli.py", line 83, in terminate
    raise KeyboardInterrupt
Current thread: selectors.py select <- socketserver.py serve_forever <- cli.py serve
```

Ruled out: `shutdown()` called from the handler (it never was); keep-alive handler threads
(they are HTTP/1.0 daemon threads); blocking reads; held locks; installing the handler after
the server was already serving.

Introduced in 83201c8 (2026-09-14, #110, "reconcile released rc2 ARC hardening onto main").
3.0.0rc2 and 3.0.0rc3 both carry it. Not a regression from the hygiene batch.
