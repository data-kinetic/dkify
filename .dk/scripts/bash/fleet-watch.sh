#!/usr/bin/env bash
# SHIM — this is now `dkify fleet watch`.
#
# The detectors moved into the binary, where they are pure functions over a FleetState
# and have tests. That was the point: the version of D9 that shipped here searched
# `-maxdepth 2` for files three levels down, matched nothing, and read as a clean bill
# of health for two commits — because the search and the judgement were the same line,
# and nothing could unit-test it.
#
# This shim stays because other machines and docs already reference this path. Deleting
# it would break them silently, which is the failure mode the thing it calls exists to
# detect. It forwards every argument, rewriting `--flag=value` to `--flag value`.
set -uo pipefail

if ! command -v dkify >/dev/null 2>&1; then
  echo "  dkify is not on PATH — cannot forward to \`dkify fleet watch\`." >&2
  echo "  Install it:  uv tool install \"\${DKIFY_REPO:-\$HOME/Code/dkify}\" --force" >&2
  exit 2
fi

args=()
for arg in "$@"; do
  case "$arg" in
    --ledger=*) args+=(--ledger "${arg#--ledger=}") ;;
    --only=*)   args+=(--only   "${arg#--only=}") ;;
    --open-issues)
      echo "  note: --open-issues is not carried over. Filing an issue is a decision," >&2
      echo "  and this watcher's own loudest finding is that 60 auto-filed issues had" >&2
      echo "  buried the real work in dk-alchemy. Read the findings; file the ones that" >&2
      echo "  earn it." >&2
      ;;
    *) args+=("$arg") ;;
  esac
done

exec dkify fleet watch ${args+"${args[@]}"}
