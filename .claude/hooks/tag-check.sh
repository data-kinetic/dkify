#!/usr/bin/env bash
# tag-check.sh — run the project's principle tags against what just changed.
#
# WHY THIS EXISTS ALONGSIDE plan-before-edit.sh
#
# `plan-before-edit.sh` is a once-ever gate: it passes if ANY plan file exists anywhere
# in the project. `/dk-specify` creates one on day one, after which it passes forever,
# for every file, in every feature. It also matches only `Edit|Write`, so `sed -i` walks
# straight past it.
#
# This one is per-change. It runs after each edit, scoped to the files git reports as
# changed, and blocks on an `error`-severity tag failure — which is what `.dk/tags.yaml`
# claims those tags do.
#
# Scoped to `--changed` deliberately: running every project-wide grep on each Write would
# make the hook slower than the edit it is checking.
set -uo pipefail

command -v dkify >/dev/null 2>&1 || exit 0     # not installed here; do not block work
[ -f .dk/tags.yaml ] || exit 0                 # no tags declared

out=$(dkify tag check --changed --severity error --quiet 2>&1)
status=$?
if [ "$status" -ne 0 ]; then
  echo "BLOCKED by a principle tag:" >&2
  echo "$out" >&2
  echo "" >&2
  echo "Fix the violation, or if the tag is wrong, change it in .dk/tags.yaml —" >&2
  echo "do not switch a tag off to land work." >&2
  exit 1
fi
exit 0
