# Ground: jobs

How scheduled jobs are defined and run today. A fact is trusted only while `dkify ground status jobs` reports it neither stale nor unverifiable.

- `config/jobs.json` is the only place that sets a job's schedule, run kind and report [src: config/jobs.json @ 0000000]
- job-b returns no lines when nothing changed, so nothing is posted [src: src/job_b.py::lines @ 0000000]
