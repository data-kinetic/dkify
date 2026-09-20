#!/usr/bin/env bash
# plan-before-edit.sh — PreToolUse on Edit|Write. "Plan before code", enforced.
#
# WHAT WAS WRONG WITH IT (D209, 010 T130). It asked "does A plan exist ANYWHERE in this
# project?" — and the first thing it checked was `.dk/specs/*/plan.md`, which matches on
# the first feature that has ever been planned. So from the day feature 001 got a plan,
# every edit in the repo passed forever, including edits under a feature with no plan at
# all. A hook that cannot fail is not a gate, it is a comment.
#
# It also `cat > /dev/null`-ed its stdin, which is where the path being edited arrives.
# It had thrown away the one fact it needed to answer the question properly.
#
# WHAT IT DOES NOW. An edit under `.dk/specs/<feature>/` is judged by THAT feature's
# `plan.md` — the plan that actually governs the file being written. Anything outside
# `.dk/specs/` keeps the old project-wide search (T131).
#
# THE CARVE-OUT, AND WHY IT IS NOT A LOOPHOLE. Read literally, "block every edit under a
# plan-less feature" deadlocks the pipeline it exists to protect: `/dk-specify` could not
# write `spec.md` into a new feature, and `/dk-plan` could not write the very `plan.md`
# the hook is demanding. So the artifacts produced BEFORE a plan exists are exempt — and
# that list is not a guess, it is the `writes:` frontmatter of dk-specify, dk-clarify and
# dk-plan, copied. What remains gated is `tasks.md` and anything else, which is exactly
# right: tasks depend on a plan, and the pipeline order says so.
#
# HONEST LIMIT: for code paths (`src/`, `tests/`, …) this still only asks whether some
# plan exists somewhere, because T131 says to keep that behaviour. The hook is now a real
# gate for spec artifacts and remains advisory for code.
set -uo pipefail

payload=$(cat)

target=$(printf '%s' "$payload" | python3 -c \
  'import json,sys; d=json.load(sys.stdin) or {}; print((d.get("tool_input") or {}).get("file_path",""))' \
  2>/dev/null) || target=""

root=$(pwd)
rel=""
case "$target" in
  "$root"/*) rel="${target#"$root"/}" ;;
  /*)        rel="" ;;          # absolute, outside this project — cross-repo-edit.sh's job
  "")        rel="" ;;          # unparsable payload — fall through to the old check
  *)         rel="$target" ;;   # already relative
esac

# ---------- feature-scoped (T130) ----------
feature=""
rest=""
case "$rel" in
  .dk/specs/*/*)
    feature="${rel#.dk/specs/}"
    rest="${feature#*/}"
    feature="${feature%%/*}"
    ;;
esac

if [ -n "$feature" ]; then
  # Artifacts that legitimately precede a plan — the `writes:` of dk-specify, dk-clarify
  # and dk-plan. Blocking these would make the plan unwritable.
  case "$rest" in
    spec.md|plan.md|research.md|data-model.md|clarify.md|README.md) exit 0 ;;
    contracts/*|checklists/*|memory/*)                              exit 0 ;;
  esac

  [ -f ".dk/specs/$feature/plan.md" ] && exit 0

  echo "BLOCKED: feature '$feature' has no plan." >&2
  echo "  wanted: .dk/specs/$feature/plan.md" >&2
  echo "  editing: $rel" >&2
  echo "Run /dk-plan for this feature, or write the plan by hand, before its tasks." >&2
  echo "(spec.md, plan.md and the other planning artifacts are exempt — they are how a" >&2
  echo " plan comes to exist. tasks.md is not: tasks depend on a plan.)" >&2
  exit 1
fi

# ---------- project-wide, for everything outside .dk/specs/ (T131) ----------
plan_found=false

for f in .dk/specs/*/plan.md; do
  [ -f "$f" ] && plan_found=true && break
done

if [ "$plan_found" != true ]; then
  for f in .dk/plans/*.md; do
    [ -f "$f" ] && [ "$(basename "$f")" != "README.md" ] && plan_found=true && break
  done
fi

if [ "$plan_found" != true ]; then
  for f in .dk/bugs/*/report.md; do
    [ -f "$f" ] && plan_found=true && break
  done
fi

if [ "$plan_found" != true ] && [ -d ".claude/plans" ] && [ "$(ls -A .claude/plans/ 2>/dev/null)" ]; then
  plan_found=true
fi

if [ "$plan_found" != true ] && { [ -f "todo.md" ] || [ -f "TODO.md" ]; }; then
  plan_found=true
fi

if [ "$plan_found" != true ]; then
  for f in *.plan.md; do
    [ -f "$f" ] && plan_found=true && break
  done
fi

[ "$plan_found" = true ] && exit 0

echo "BLOCKED: No plan file found. Write a plan before editing code." >&2
echo "Preferred locations (under .dk/, keeps root clean):" >&2
echo "  .dk/specs/<feature>/plan.md    (feature work)" >&2
echo "  .dk/plans/<topic>.md           (ad-hoc work)" >&2
echo "  .dk/bugs/<desc>/report.md      (bug investigations)" >&2
echo "Also accepted: .claude/plans/*, todo.md, *.plan.md" >&2
exit 1
