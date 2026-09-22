# `--json` is unparseable when FORCE_COLOR is set [NOLOG]

Issue #179. Rich honours `FORCE_COLOR` regardless of whether stdout is a TTY. That
is right for prose and wrong for a serialization flag: every `--json` payload that
went through `Console.print_json` came back wrapped in ANSI escapes and syntax
highlighting, and `json.loads` raised `Expecting value: line 1 column 1 (char 0)` —
an error that reads like empty output rather than coloured output, so it pointed
nowhere near the cause.

Two distinct failures, one root:

- `Console.print_json` — 29 call sites across `upgrades`, `telemetry`, `mesh`,
  `fleet`, `runs`, `auth`, `feature`, `project`, `credential_broker` and
  `distributor`. Escapes around every token.
- `graph_cli.cmd_waves` — `console.print(json.dumps(...))`. Rich read `[["T001"],
  ["T002"]]` as console markup and ate the brackets, so the wave plan came back as
  prose. A second bug with the same cause and a different shape.

`FORCE_COLOR=3` is injected by coding-agent harnesses; it is in no shell dotfile and
in no CI job, so CI stayed green while a bare `.dk/.venv/bin/pytest` on an unmodified
`main` reported 42 failures. 13 were `JSONDecodeError` from the defect above. The
other 29 were collateral of the same variable: tests asserting on rendered prose,
compared against bytes rich had coloured and, worse, re-segmented — `Already on v1.0`
arriving as `\x1b[32mAlready on v1.\x1b[0m\x1b[1;32m0\x1b[0m`.

The product defect is the first group. The second is test hygiene: a suite whose
verdict depends on the caller's terminal settings cannot be trusted by either party.
