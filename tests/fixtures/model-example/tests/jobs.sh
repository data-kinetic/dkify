#!/bin/sh
# Checks that hold the invariants of the jobs area of the product model. Run from the project root.
set -e
# JOBS-1: every job that posts names a channel listed in config/channels.json.
python3 -c 'import json; c = json.load(open("config/channels.json"))["channels"]; assert all(j["report"]["channel"] in c for j in json.load(open("config/jobs.json"))["jobs"] if j["report"]["mode"] == "post")'
# JOBS-2: job-a runs as a command, never as an agent turn.
python3 -c 'import json; j = {x["name"]: x for x in json.load(open("config/jobs.json"))["jobs"]}; assert j["job-a"]["run"]["kind"] == "command"'
# JOBS-3: job-b posts nothing on a day when nothing changed.
python3 -c 'import sys; sys.path.insert(0, "src"); import job_b; assert job_b.lines([]) == []'
