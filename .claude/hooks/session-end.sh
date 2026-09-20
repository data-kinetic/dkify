#!/usr/bin/env bash
# session-end.sh — SessionEnd. Writes the `close` record, and is the ONLY thing that does.
#
# WHY THIS IS A HOOK AND NOT A COMMAND AN AGENT CALLS. `close` means "this session ended",
# which is an observable fact. It does not mean "I believe my mandate is complete", which is
# an assertion a session makes about itself — and plan 6.7 is explicit that the ledger exists
# precisely so lineage does not depend on that kind of self-report.
#
# The distinction is not theoretical. The session that built this feature recorded its own
# `close` the moment it judged itself finished. In-scope work then arrived, and DK053 reported
# it as past its exit criteria while it was doing exactly what its mandate covered — a false
# positive produced by the author of the check, on the author's own session, within the hour.
#
# A session cannot observe its own ending. This hook can.
set -uo pipefail

payload=$(cat)
command -v dkify >/dev/null 2>&1 || exit 0

session_id=$(printf '%s' "$payload" | python3 -c \
  'import json,sys; print((json.load(sys.stdin) or {}).get("session_id",""))' 2>/dev/null) || exit 0
[ -n "$session_id" ] || exit 0

dkify namespace session-end --ref "$session_id" >/dev/null 2>&1 || true
exit 0
