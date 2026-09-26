#!/usr/bin/env bash
# distributor-status-brief.sh — terse distributor digest for SessionStart.
#
# Safe to run in any dkified project. Exits 0 silently when the distributor is
# off or missing; otherwise prints a short digest (budget remaining, last 3
# runs, top alias per kind from the leaderboard).

set -u

# Fast path: if dkify isn't on PATH, do nothing.
if ! command -v dkify >/dev/null 2>&1; then
  exit 0
fi

# Fast path: if config is missing, do nothing.
CONFIG=".dk/config.yaml"
if [[ ! -f "$CONFIG" ]]; then
  exit 0
fi

# Look for `distributor:` block — the next non-empty indented `mode:` line is
# its mode. Avoid a full Python startup if distributor isn't present at all.
if ! grep -q '^distributor:' "$CONFIG" 2>/dev/null; then
  exit 0
fi

# Pull the distributor.mode by scanning lines after `distributor:`.
MODE="$(awk '
  /^distributor:/ { in_block=1; next }
  in_block && /^[a-zA-Z]/ { in_block=0 }
  in_block && /^[[:space:]]+mode:/ { sub(/^[[:space:]]+mode:[[:space:]]*/, ""); gsub(/"/, ""); print; exit }
' "$CONFIG")"
MODE="${MODE%%#*}"
MODE="$(printf '%s' "$MODE" | tr -d "'\"[:space:]")"

if [[ "$MODE" != "on" ]]; then
  exit 0
fi

# Defer to the Typer CLI for the actual digest.
if BRIEF="$(dkify distributor status --brief 2>&1)"; then
  [[ -z "$BRIEF" ]] || printf '%s\n' "$BRIEF"
else
  # Collapse diagnostics to one non-failing SessionStart line, including the remedy.
  printf '%s\n' "${BRIEF:-dkify status unavailable; run dkify doctor}" | awk 'BEGIN { ORS="" } { gsub(/^[[:space:]]+|[[:space:]]+$/, ""); printf "%s%s", sep, $0; sep=" " } END { print "\n" }'
fi
exit 0
