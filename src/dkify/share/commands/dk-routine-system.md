---
name: dk-routine-system
description: Routine (4× daily) — cluster and estate health before it breaks (Argo apps, crash loops, the soak record and its red causes, gateway lanes, certificates, disk, backups), one finding per cause, and the prd pin PR only on a green soak.
argument-hint: "[--dry-run] [--tier read|pr] [--repo owner/name] [area]"
---

## Routine

This is a **routine**: a scheduled dkify skill with one job and one record (`common/routines/README.md` in the dk
hub), run through `dkify routine`. It watches the running system, never the queue.

- **Cadence**: four times daily. A person may run it by hand at any time; nothing in dkify schedules it.
- **Tier**: ceiling `pr`. A run **defaults to `read`** and writes nothing outside its record. `--tier pr` adds its
  only two writes: one marked issue per at-risk cause, and a pull request moving a prd digest after a soak record
  proves it green.
- **Sources**: the estate list the repo declares (in this hub, `common/estate/services.md`): every Argo application's
  sync and health, crash-looping workloads and their restart counts, the soak record for the pinned digest
  (`soak/<cluster>/<sha>.yaml`) and the cause each red window names, the gateway's lane keys and their caps,
  certificates and their expiry, disk and backup age. A source that does not answer is recorded `unavailable` and
  exits 1: a blind window is not a green one.
- **One finding per cause, not per window**: the same crash loop seen in four windows is one issue with four pieces of
  evidence. `<!-- dk-routine:system:<cause> -->` names the cause (`crashloop:os-api`, `cert:<name>`,
  `soak:red:<sha>`, `disk:<host>`).
- **The green soak is the only path to the pin**: a prd digest moves by one PR, opened from a soak record named in the
  finding, and only when that record's own verdict says green. Never hand-edit `k8s/overlays/prd/`, never apply to a
  cluster, never rotate or read a secret value, never restart a workload: each is a person's, and the finding names it.
- **Budget**: `[routines.budget] other` in `.dk/config.toml`. A step that would pass it is not attempted, and the
  record says so.
- **Record**: `dk.routine-run.v1` under `.dk/runs/routines/system/`, never committed.
- **`--dry-run`**: every step with `--dry-run`, which writes nothing a real run reads and needs no single flight.

## Steps

1. `dkify --json routine begin system --tier read` (add `--dry-run` for the rehearsal). A refusal naming an open run
   means another window holds the flight: report it and stop.
2. For each area in the estate list, record the source with
   `dkify --json routine source system <area> --status ok|unavailable --detail '<what it answered>'`, then read it.
   Keep reads read-only: `kubectl get`, `argocd app get`, the API's own status endpoints. No `apply`, `delete`,
   `restart`, `exec` or secret read, in any window, at any tier.
3. Judge each area against its last green window: applications not Synced or not Healthy, workloads restarting,
   certificates inside their renewal window, disk or backup age past its limit, a lane at or over its cap. Print the
   current value and the limit beside it.
4. Record each cause with
   `dkify --json routine finding system <area> --class bug|improve|unknown --title '<one line>' --evidence '<the
   window, the object and the value>'`. `unknown` is a source that did not answer: it never becomes a bug claim.
5. When the report is asked for and the tier allows it, file one issue per at-risk cause
   (`dkify --json routine action system issue.create --target <n> --cause <cause>`), then, only if a soak record for
   the candidate digest proves green and prd does not hold it, open the pin PR and record it
   (`--cause soak:green:<sha>`). The PR names the soak record, the digest it moves and the person who merges it.
6. `dkify --json routine finish system`. Report from that record: every area with its value and limit, the causes,
   the writes, and every source that did not answer.

## Output

```
dk-routine-system: <run_id> on <repo> [read] — <n> area(s), <u> unreadable, <k> cause(s), <w> write(s)
  argocd     os-api: Progressing 12m (limit 10m)                    → issue #<n>
  cert       os.example.com: 19 days (renew at 21)                  → a person
  soak       <sha>: green, 62 min, zero gaps                        → pin PR #<n>
  gateway    lane premium: 98% of its daily cap                     → a person
  record: .dk/runs/routines/system/<run_id>.json
Next: <the owner verb or person for the first cause, or nothing at risk>
```

## User input

$ARGUMENTS
