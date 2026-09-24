#!/usr/bin/env bash
# Run a verification tool over the Python files THIS task changed, not the whole repository.
#
# WHY THIS EXISTS. `.dk/gates.yaml` shipped as a template running `ruff check .` and
# `mypy --strict src/` over everything. On this repo that is 781 and 809 findings, almost
# none of them in the tree under work: most ruff findings are in other packs (`ci` alone is
# ~505), and 872 of the mypy error lines are in the ported `dkplane` client, which D002 says
# to keep verbatim and T159 schedules for Stage 8. A gate that cannot go green is a gate
# that gets waived, so every task after it would have been committed unverified — see B004.
#
# Scoped to the diff, the gate asks the question it was meant to ask: is what THIS task
# wrote clean? The repo-wide sweep is still owed, and is still T159's job.
#
# `dkify implement` runs gates after the work and before the commit, so the changes are
# uncommitted here: staged, unstaged and untracked all count. Deletions are excluded —
# there is nothing left to lint.
#
# Exit 0 when nothing Python changed. A task that edits only YAML or Markdown has nothing
# for these tools to say, and inventing a failure there would be noise.
#
# #57.3: this script must NEVER report green without having run the tool. The old
# implementation collected changed files through a `<(…)` process substitution, which
# `set -euo pipefail` does not reach — any git failure (bad pathspec, not a repo, corrupt
# index, a `safe.directory` refusal) degraded to "no Python files changed, exit 0" and
# silently disabled the gate on every task. Files are now collected into a temp file with
# the git exit status checked; any git failure refuses to report green.
set -euo pipefail

TOOL="${1:?usage: gate-changed.sh <ruff|mypy> [extra args...]}"
shift

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

VENV_BIN="${DK_VENV:-.dk/.venv}/bin"

# Tracked changes (excluding deletions, hence --diff-filter=d) plus untracked files.
#
# Collected into a temp file, NOT a process substitution: a failed `git` (bad pathspec,
# corrupt index, safe.directory refusal — the #57.3 failure class) must surface as a red
# gate here, and `set -euo pipefail` does not reach inside `<(...)`.
_tmp="$(mktemp)"
trap 'rm -f "$_tmp"' EXIT
# Tracked changes (excluding deletions) and untracked files are collected SEPARATELY,
# each with its own exit-status check — inside a `{ a; b; }` group only the LAST
# command's status decides, so a failing `git diff` followed by a green `git ls-files`
# would otherwise still report green. Any git failure refuses to report green.
if ! git diff --name-only --diff-filter=d HEAD -- '*.py' >"$_tmp" 2>/dev/null; then
  echo "gate-changed($TOOL): git failed to enumerate changed files — refusing to report green" >&2
  echo "  fix the repository state (git status) and re-run; the gate is not waived." >&2
  exit 2
fi
if ! git ls-files --others --exclude-standard -- '*.py' >>"$_tmp" 2>/dev/null; then
  echo "gate-changed($TOOL): git failed to enumerate untracked files — refusing to report green" >&2
  echo "  fix the repository state (git status) and re-run; the gate is not waived." >&2
  exit 2
fi

# A read loop rather than `mapfile`: this runs under whatever `/usr/bin/env bash` finds, and
# on macOS that is bash 3.2, where `mapfile` does not exist. The gate failing with
# "mapfile: command not found" would be indistinguishable, in the ledger, from the task's
# own code being wrong.
CHANGED=()
while IFS= read -r _f; do
  [ -n "$_f" ] && CHANGED+=("$_f")
done < <(sort -u "$_tmp")

# Vendored code is filtered out BEFORE the tool runs. Upstream Python filed byte-identical
# (with sha256 provenance) is code the task may not edit, so a gate over it can never go
# green — and ruff's `exclude` does not apply to explicit paths (only with --force-exclude),
# while mypy's never does. Defaults cover the usual homes for it; a project lists its own
# in `.dk/gate-exclude` (one glob per line, relative to the repo root, `#` comments). That
# file is the project's own: `dkify upgrade` never writes it. In a `case` pattern `*` also
# matches `/`, so `vendor/*` covers every depth.
EXCLUDES=("vendor/*" "third_party/*" ".dk/briefs/*")
if [ -f .dk/gate-exclude ]; then
  while IFS= read -r _pat || [ -n "$_pat" ]; do
    _pat="${_pat%%#*}"
    _pat="$(printf '%s' "$_pat" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
    [ -n "$_pat" ] && EXCLUDES+=("$_pat")
  done < .dk/gate-exclude
fi
KEPT=()
SKIPPED=0
for _f in ${CHANGED[@]+"${CHANGED[@]}"}; do
  _skip=0
  for _pat in "${EXCLUDES[@]}"; do
    # shellcheck disable=SC2254 — the pattern is meant to glob
    case "$_f" in $_pat) _skip=1; break ;; esac
  done
  if [ "$_skip" -eq 1 ]; then SKIPPED=$((SKIPPED + 1)); else KEPT+=("$_f"); fi
done
if [ "$SKIPPED" -gt 0 ]; then
  echo "gate-changed($TOOL): $SKIPPED changed file(s) excluded as vendored (see .dk/gate-exclude)"
fi
CHANGED=(${KEPT[@]+"${KEPT[@]}"})

# `${#CHANGED[@]}` on an unset array trips `set -u` in bash 3.2, so the array is always
# initialised above and expanded with the `+` guard below.
if [ "${#CHANGED[@]}" -eq 0 ]; then
  echo "gate-changed($TOOL): no Python files changed — nothing to check"
  exit 0
fi

if [ ! -x "$VENV_BIN/$TOOL" ]; then
  echo "gate-changed($TOOL): $VENV_BIN/$TOOL is not executable." >&2
  echo "  Run: bash .dk/scripts/bash/setup-runtime.sh" >&2
  echo "  (that script installs ruff/mypy/pytest into .dk/.venv)" >&2
  exit 127
fi

echo "gate-changed($TOOL): ${#CHANGED[@]} changed file(s)"
printf '  %s\n' "${CHANGED[@]}"
exec "$VENV_BIN/$TOOL" "$@" ${CHANGED[@]+"${CHANGED[@]}"}