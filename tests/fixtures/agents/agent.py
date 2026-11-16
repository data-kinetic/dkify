#!/usr/bin/env python3
"""A stand-in agent CLI: records its argv, then sleeps or exits as its environment says.

Installed under the agent's own name (`omp`, `claude`, `codex`) in a test's PATH so a dispatch is
proved without a model call. AGENT_RECORD appends one JSON line per invocation, AGENT_SLEEP delays
the exit and AGENT_EXIT sets the exit code.
"""

import json
import os
import sys
import time

record = os.environ.get("AGENT_RECORD")
if record:
    with open(record, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(sys.argv) + "\n")
time.sleep(float(os.environ.get("AGENT_SLEEP") or 0))
sys.exit(int(os.environ.get("AGENT_EXIT") or 0))
