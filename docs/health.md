# `dkify health` — the report-only scorecard

One command, six sections, one JSON shape. It consumes no gate and changes nothing: a finding never
changes the exit code. Cycles, convergence reviews and promotion read the report; policy decides
thresholds later.

```bash
dkify health --json        # dk.health.v1
dkify health --scorecard   # one row per section
dkify health --only docs,contract
```

| Section | Source | What it reports |
|---|---|---|
| `dependencies` | lockfiles, Renovate/Dependabot config | missing automation, lockfiles older than 90 days |
| `dead_code` | vulture/knip/ts-prune config | whether a dead-code lane exists; the report does not run it |
| `architecture` | import-linter/dependency-cruiser/ArchUnit | whether an import/architecture rule exists |
| `docs` | `docs/**/*.md` | broken local links (http, anchors and mailto skipped) |
| `cluster` | `.dk/app.toml`, `k8s/overlays/` | declared environments without an overlay |
| `contract` | `.dk/app.toml` | missing keys the app contract requires |

Every section is `pass`, `findings` or `unavailable`, with a `source` string and a list of findings:

```json
{"file": "uv.lock", "rule": "lockfile is 120 days old", "fix": "refresh the lockfile", "severity": "warn"}
```

Report-only is deliberate (intent 860): the estate is still establishing, and a blocking hygiene gate
would freeze repos before their floor exists. Promotion and the weekly convergence move a section to
blocking per repo once its debt budget is met.
