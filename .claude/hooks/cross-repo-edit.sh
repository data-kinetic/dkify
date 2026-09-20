#!/usr/bin/env bash
# cross-repo-edit.sh — PreToolUse on Edit|Write.
#
# Plan 6.2, hard trigger 1: about to edit a path OUTSIDE the current project's repos list.
# This is the `Dkify upgrade` failure exactly — one session name spanning dkify, carbon and
# hydrogen — and it is the only one of the three hard triggers that a machine can catch at
# the moment it happens rather than in the post-mortem.
#
# It WARNS, it does not block. `org`/`project` are immutable for the life of a session, so
# the correct response is usually a new session — but that is a judgment about whether the
# work is instrumental or independent (plan 6.3), and a hook cannot make it. Blocking would
# also break the legitimate case the plan names: a project whose repos list is simply
# incomplete. Sharing the PreToolUse position with plan-before-edit.sh, which DOES block,
# keeps the distinction visible: that one enforces a rule, this one raises a question.
set -uo pipefail

payload=$(cat)
command -v dkify >/dev/null 2>&1 || exit 0

target=$(printf '%s' "$payload" | python3 -c \
  'import json,sys; d=json.load(sys.stdin) or {}; print((d.get("tool_input") or {}).get("file_path",""))' \
  2>/dev/null) || exit 0
[ -n "$target" ] || exit 0

dkify namespace owns "$target" --quiet >/dev/null 2>&1
case $? in
  0|2) exit 0 ;;   # same project, or unanswerable — carry on
esac

{
  echo "CROSS-REPO WRITE: $target is outside this session's project."
  echo ""
  echo "org, program and project are immutable for the life of a session, so work that"
  echo "lands in another project is a NEW session, not a rename. Before continuing, decide:"
  echo "  instrumental — a prerequisite of this mandate?  Carry on and note the excursion."
  echo "  independent  — a different deliverable?         Propose a spawn, offering both"
  echo "                                                  background and interactive."
  echo ""
  echo "Run 'dkify namespace resolve $target' to see which project owns it."
} >&2
exit 0
