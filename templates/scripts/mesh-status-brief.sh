#!/usr/bin/env bash
# mesh-status-brief.sh — terse mesh digest for the Claude SessionStart hook.
#
# Safe to run in any dkified project. Exits 0 silently when the mesh is off
# or missing; otherwise prints a short digest (peer status + handoffs
# involving this project).

set -u

# Fast path: if dkify isn't on PATH, do nothing. Don't fail the session.
if ! command -v dkify >/dev/null 2>&1; then
  exit 0
fi

# Fast path: if .dk/config.yaml is missing or mesh is off, do nothing.
CONFIG=".dk/config.yaml"
if [[ ! -f "$CONFIG" ]]; then
  exit 0
fi

# Read mesh.mode specifically; another feature can have its own mode first.
MODE="$(awk '
  /^mesh:/ { in_block=1; next }
  in_block && /^[a-zA-Z]/ { in_block=0 }
  in_block && /^[[:space:]]+mode:/ { sub(/^[[:space:]]+mode:[[:space:]]*/, ""); print; exit }
' "$CONFIG")"
MODE="${MODE%%#*}"
MODE="$(printf '%s' "$MODE" | tr -d "'\"[:space:]")"
case "$MODE" in
  on-local|on-git|on-http|on-sqlite|on-gh-default|on-gh-custom) ;;
  *) exit 0 ;;
esac

# Defer to the Typer CLI for the actual digest.
# --brief keeps output short; CLI already no-ops if mesh dir missing.
if BRIEF="$(dkify mesh status --brief 2>&1)"; then
  [[ -z "$BRIEF" ]] || printf '%s\n' "$BRIEF"
else
  # Collapse diagnostics to one non-failing SessionStart line, including the remedy.
  printf '%s\n' "${BRIEF:-dkify status unavailable; run dkify doctor}" | awk 'BEGIN { ORS="" } { gsub(/^[[:space:]]+|[[:space:]]+$/, ""); printf "%s%s", sep, $0; sep=" " } END { print "\n" }'
fi
exit 0
