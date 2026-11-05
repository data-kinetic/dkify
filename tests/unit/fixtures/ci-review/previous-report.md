# CI review 2026-11-02

**Window**: 24h to 2026-11-03T00:00:00Z · **Sha**: `b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0b0` · **Previous**: none

A fixture: the report `dkify ci review` would have written the day before `scenario.json`'s first day, so the deltas
have something to stand against. The numbers are made up but shaped like the real table (`test_ci_review.py`).

## Metrics

| Metric | Value | Unit | Window | Inputs | Method |
|---|---|---|---|---|---|
| replay_p50_cold | 840 | s | 24h | 7101, 7102 | replay job start→end; cold = `Cached: 0 cached` |
| replay_p95_cold | 900 | s | 24h | 7101, 7102 | nearest rank |
| replay_p50_warm | unmeasured | s | 24h | — | no warm run in the window |
| replay_p95_warm | unmeasured | s | 24h | — | no warm run in the window |
| cache_hit_rate | 0.0 | ratio | 24h | 7101, 7102 | cached / total from the replay log |
| queue_wait_p50 | 1200 | s | 24h | 4901 | added_to_merge_queue → merged |
| queue_wait_p95 | 1200 | s | 24h | 4901 | nearest rank |
| group_size_mean | 1.0 | PRs | 24h | 4901 | runs sharing a base_sha |
| group_size_max | 1 | PRs | 24h | 4901 | runs sharing a base_sha |
| rebuilds_per_red_entry | unmeasured | rebuilds | 24h | — | no red entry |
| flake_rate | 0.0 | ratio | 24h | 7101, 7102 | differing outcomes on one checkset |
| landings_per_day | 1 | PRs | 24h | 4901 | merged events |
| deployments_per_day | no updater | pins | 24h | — | 007-alchemy's updater does not exist |
| landing_to_stage_p95 | no updater | s | 24h | — | 007-alchemy's updater does not exist |
| proof_p50 | 780 | s | 24h | 4901 | queue run created→updated with a receipt |
| proof_p95 | 780 | s | 24h | 4901 | nearest rank |
| publish_refusals | 0 | runs | 24h | 5901 | failed `verify` jobs by reason |

## Deltas

n/a (first report)

## Ladder

No entries.

## Recommendations

None: fewer than three landings in the window.
