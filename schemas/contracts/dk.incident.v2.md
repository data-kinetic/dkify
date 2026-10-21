# Schema Contract: `dk.incident.v2` — attributed dkify incidents

## TOC

- [Producer and compatibility](#producer-and-compatibility)
- [Attribution](#attribution)
- [Privacy](#privacy)

## Producer and compatibility

`dkify feedback incidents --schema dk.incident.v2` prints one compact, sorted JSON record per incident.
This is opt-in. The default remains the frozen `dk.incident.v1` projection, including its existing schema,
fixtures and output bytes. DK-OS consumers must explicitly adopt v2; this change does not change the pull contract.
All v1 fields retain their meaning. The schema identifier is `dk.incident.v2`, and the additional required
`agent_counts` object has exactly `claude`, `codex`, `omp`, and `unknown` nonnegative integer fields.
The counts sum to `count`.

## Attribution

Local records add `agent` (the most recent occurrence) and `agent_counts`; occurrence lines add `agent`.
Explicit hook identity takes priority over environment detection. Otherwise the existing task agent detector
uses `DKIFY_AGENT`, Claude environment markers, Codex environment markers, OMP environment markers, then unknown.
Only the four enumerated names are retained. Unrecognized explicit values become unknown, without fallback
or preservation of the untrusted value. The source is best-effort client attribution, not an authenticated identity.

Agent is deliberately excluded from the fingerprint. The same bug from Codex and Claude remains one incident,
with both agents' counts preserved. Counts are occurrence counts, not distinct users or independent bugs.
Historical records and missing attribution count as unknown. We never reconstruct old counts from the last
`detail` string: that field was overwritten on every observation. The next observation upgrades the local
aggregate while retaining all historical observations as unknown. There is no bulk migration.

## Privacy

V2 adds only fixed allowlisted labels and counts. It does not export the last-agent field, raw environment,
summary, project, path, traceback, detail, or occurrence lines. Commands retain v1 redaction. Neither exporting
nor recording sends network traffic. `feedback send` still requires `--yes` and respects `share = "never"`;
its reviewable draft includes safe per-agent counts alongside its existing summary.
