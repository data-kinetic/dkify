# Model: jobs

What the scheduled jobs do now. Each node is one behaviour that the people who read the jobs' reports see. Trust a node only while `dkify model status jobs` reports nothing for it.

## inventory: every scheduled job, whether it is enabled, when it runs, how it runs and where it posts
For: anyone adding, removing or rescheduling a job
Changed by: `.dk/specs/001-job-inventory/`
Sources: `config/jobs.json`, `config/channels.json`, `scripts/model/jobs.py` @ 0000000

<!-- dk:render python3 scripts/model/jobs.py -->
| Job | Enabled | Schedule | Runs as | Posts to |
|---|---|---|---|---|
| job-a | yes | cron `0 6 * * *` UTC | command | #channel-a |
| job-b | yes | cron `1 7 * * *` UTC | command | #channel-a |
| job-c | yes | cron `2 8 * * *` UTC | agent | - |
| job-d | no | cron `3 9 * * *` UTC | command | - |
| job-e | yes | cron `4 10 * * *` UTC | agent | - |
| job-f | yes | cron `5 11 * * *` UTC | agent | - |
| job-g | yes | cron `6 12 * * *` UTC | command | #channel-a |
| job-h | yes | cron `7 13 * * *` UTC | agent | - |
| job-i | yes | cron `8 14 * * *` UTC | command | - |
| job-j | yes | cron `9 15 * * *` UTC | command | #channel-a |
| job-k | yes | every 240 min, jitter 300 s | agent | - |
| job-l | yes | cron `11 17 * * *` UTC | command | - |
| job-m | yes | cron `12 6 * * *` UTC | agent | - |
| job-n | yes | cron `13 7 * * *` UTC | agent | - |
| job-o | yes | cron `14 8 * * *` UTC | command | - |
| job-p | no | cron `15 9 * * *` UTC | command | - |
| job-q | yes | every 60 min | command | - |
| job-r | yes | cron `17 11 * * *` UTC | command | #channel-a |
| job-s | yes | cron `18 12 * * *` UTC | command | - |
| job-t | yes | cron `19 13 * * *` UTC | command | - |
| job-u | yes | cron `20 14 * * *` UTC | command | - |
| job-v | no | cron `21 15 * * *` UTC | command | - |
<!-- dk:render:end 3fa5633322ad -->

**JOBS-1** Every job that posts names a channel listed in `config/channels.json`.

## job-a: job-a posts the day's open items to #channel-a and runs as a command
For: the people who read #channel-a each morning
Changed by: `.dk/specs/001-job-inventory/`
Sources: `src/job_a.py` @ 0000000

**JOBS-2** job-a runs as a command, never as an agent turn.

## job-b: job-b posts what changed since yesterday to #channel-a, and nothing on a quiet day
For: the people who read #channel-a each morning
Changed by: `.dk/specs/002-job-b-quiet-days/`
Sources: `src/job_b.py` @ 0000000
Proof: `tests/jobs.sh` @ 0000000

**JOBS-3** job-b posts nothing on a day when nothing changed.
