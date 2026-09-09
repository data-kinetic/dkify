# Local store

Per-repo SQLite at `.dk/dkify.sqlite` is the source of truth for telemetry
(runs, remaining work, errors), optional mesh coordination (`on-sqlite`),
and the distributor model scorecard.

The database is gitignored. Schema ships in the wheel and is copied to
`.dk/store/schema.sql` by `dkify store init` / `dkify init` / `dkify upgrade`.
No binary `.db` is in the package.

## Commands

```bash
dkify store init
dkify store status
dkify store remaining
dkify store errors
dkify store serve                  # http://127.0.0.1:7420
dkify store serve --tailscale     # then `tailscale serve --bg 7420`
dkify models review                # dry-run catalog diff
dkify models review --live
dkify models schedule --weekly     # macOS launchd
dkify models scorecard
```

## Topology

One sqlite per scaffolded checkout. Other machines query **this** repo over
the tailnet (`tailscale serve`, not Funnel). Live data is not replicated.
Schema is what `dkify upgrade` broadcasts to every deployment.

`on-sqlite` is this checkout's mesh, not a drop-in for `~/.dk-mesh/`. Keep
`on-git` or `on-http` when several local checkouts must share one coordinator.

## Privacy

HTTP handlers redact secret-shaped strings the same way the ledger does.
Transcripts, file paths, and prompts are not served.

## Linux schedule

A systemd user timer that runs `dkify models review --dry-run` weekly in the
project directory is the Linux equivalent of the launchd plist.
