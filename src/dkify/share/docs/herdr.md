# Supervisor runtime (external)

dkify does not ship a terminal runtime. The coding agents run on `herdr`: `herdr-core` (`hc`) runs and keeps
their terminals, and the `herdr-app` desktop app owns the window. The full procedure is the hub runbook
`common/runbooks/herdr-supervisor.md`; this page keeps only the part dkify owns.

## What dkify requires of a supervisor

- One full-gate slot per repo: never two `dkify task verify` runs at once.
- The supervisor reads `dkify tasks` (and `mini-factory --json status` for a mission) and names one runnable task;
  it never edits that task's files.
- A worker runs `dkify task begin <T>` then `dkify task verify <T>`; the supervisor reads the result and decides
  the next dispatch.
- A block is answered through `mini-factory answer`, or handed to the person. The supervisor cannot approve its
  own high-risk change, widen a task's scope, or tick a gate.
- Progress goes to the ntfy `mini-factory` topic through the `dk-ntfy` skill; a credential never enters a terminal
  command line.

## Where to look

- The runtime's own commands: `hc --help` and `herdr-app commands` (or `herdr-app --skill`).
- The full layout, supervision loop and recovery: `common/runbooks/herdr-supervisor.md` in the hub.
