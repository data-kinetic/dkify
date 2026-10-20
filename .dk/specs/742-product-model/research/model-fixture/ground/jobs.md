# Ground: jobs

How scheduled jobs are defined and run today. Facts are trusted only while `dkify ground status jobs` says fresh.

## config-is-the-schedule: `config/jobs.json` is the only place that sets a job's schedule, run kind and report
Sources: `config/jobs.json` @ 0000000

## quiet-day-posts-nothing: job-b returns no lines when nothing changed, so nothing is posted
Sources: `src/job_b.py` @ 0000000
