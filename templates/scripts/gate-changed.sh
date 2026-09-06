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
set -euo pipefail

TOOL="${1:?usage: gate-changed.sh <ruff|mypy> [extra args...]}"
shift

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

VENV_BIN="${DK_VENV:-.dk/.venv}/bin"

# Tracked changes (excluding deletions, hence --diff-filter=d) plus untracked files.
#
# A read loop rather than `mapfile`: this runs under whatever `/usr/bin/env bash` finds, and
# on macOS that is bash 3.2, where `mapfile` does not exist. The gate failing with
# "mapfile: command not found" would be indistinguishable, in the ledger, from the task's
# own code being wrong.
CHANGED=()
while IFS= read -r _f; do
  [ -n "$_f" ] && CHANGED+=("$_f")
done < <(
  {
    git diff --name-only --diff-filter=d HEAD -- '*.py'
    git ls-files --others --exclude-standard -- '*.py'
  } | sort -u
)

# `${#CHANGED[@]}` on an unset array trips `set -u` in bash 3.2, so the array is always
# initialised above and expanded with the `+` guard below.
if [ "${#CHANGED[@]}" -eq 0 ]; then
  echo "gate-changed($TOOL): no Python files changed — nothing to check"
  exit 0
fi

if [ ! -x "$VENV_BIN/$TOOL" ]; then
  echo "gate-changed($TOOL): $VENV_BIN/$TOOL is not installed." >&2
  echo "  Run: bash .dk/scripts/bash/setup-runtime.sh && $VENV_BIN/pip install -e 'src/gladys[dev]'" >&2
  exit 127
fi

echo "gate-changed($TOOL): ${#CHANGED[@]} changed file(s)"
printf '  %s\n' "${CHANGED[@]}"
exec "$VENV_BIN/$TOOL" "$@" ${CHANGED[@]+"${CHANGED[@]}"}
