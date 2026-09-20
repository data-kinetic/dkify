#!/usr/bin/env bash
# session-name.sh — SessionStart. Two jobs, and it is careful to do only what it can.
#
# 1. WRITE THE LINEAGE LEDGER. `~/.dk/sessions.jsonl` is append-only and is written HERE,
#    by the hook, never by an agent narrating what it thinks happened. Asking a session what
#    it used to be called returns that session's own account of itself, which is the
#    unverifiable answer a roster surfaces as `says it was X until Nm ago`. A record written
#    mechanically reconstructs lineage without trusting any self-report, and survives a
#    session that dies abruptly.
#
# 2. TELL THE AGENT WHAT ITS NAME SHOULD BE. It cannot set it: the session name lives in the
#    agent harness, and on Claude Code the only writable surface is the session's own job
#    state, which is protected against being written from inside the session. So this
#    derives org/program/project from the landing repo and prints it, leaving `focus` — the
#    one segment a machine cannot know — to the human.
#
# It never blocks. A SessionStart hook that can fail a session start over a naming
# convention is a worse problem than an unnamed session.
set -uo pipefail

payload=$(cat)
command -v dkify >/dev/null 2>&1 || exit 0

session_id=$(printf '%s' "$payload" | python3 -c \
  'import json,sys; print((json.load(sys.stdin) or {}).get("session_id",""))' 2>/dev/null) || exit 0
[ -n "$session_id" ] || exit 0

prefix=$(dkify namespace resolve 2>/dev/null)
status=$?

# Branch on the EXIT STATUS, never on whether $prefix looks empty: `namespace resolve`
# prints its failure explanation on stdout, so a failed call still captures text.
#
# Exit 2 is typer's "No such command" — an installed dkify older than the one that shipped
# `namespace`. That is NOT an unregistered repo, and conflating them would send every
# project on a stale CLI hunting through a registry that is not the problem. Which is every
# scaffolded project until it upgrades.
if [ "$status" -eq 2 ]; then
  echo "session naming: this dkify has no 'namespace' command, so no name can be derived."
  echo "Reinstall dkify from main, then run 'dkify namespace name --focus <mandate>'."
  exit 0
fi

if [ "$status" -eq 0 ] && [ -n "$prefix" ]; then
  dkify namespace record spawn --ref "$session_id" --name "$prefix" >/dev/null 2>&1 || true
  echo "session naming: this repo is ${prefix}. Your session name should be"
  echo "  ${prefix}/<focus>   — focus is your standing mandate, not the task in front of you."
  echo "Run 'dkify namespace name --focus <mandate>' to compose and validate it."
else
  echo "session naming: this repo is not in ~/.dk/namespace.yaml, so no name can be derived."
  echo "Run 'dkify namespace resolve' for the entry to add. Do not guess a project."
fi
exit 0
