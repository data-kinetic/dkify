"""Print the job inventory of the product model from config/jobs.json and config/channels.json."""
import json
from pathlib import Path

jobs = json.loads(Path("config/jobs.json").read_text())["jobs"]
channels = json.loads(Path("config/channels.json").read_text())["channels"]


def schedule(s):
    if s["kind"] == "interval":
        when = f"every {s['interval_s'] // 60} min"
    else:
        when = f"cron `{s['expr']}` {s['tz']}"
    return when + (f", jitter {s['jitter_s']} s" if "jitter_s" in s else "")


def posts_to(r):
    return channels[r["channel"]]["name"] if r["mode"] == "post" else "-"


print("| Job | Enabled | Schedule | Runs as | Posts to |")
print("|---|---|---|---|---|")
for j in sorted(jobs, key=lambda j: j["name"]):
    print(f"| {j['name']} | {'yes' if j['enabled'] else 'no'} | {schedule(j['schedule'])} | {j['run']['kind']} | {posts_to(j['report'])} |")
