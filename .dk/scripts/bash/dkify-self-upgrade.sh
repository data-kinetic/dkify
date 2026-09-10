#!/usr/bin/env bash
# SHIM — this is now `dkify fleet upgrade`.
#
# It moved into the binary so it arrives with dkify instead of being copied between
# machines by hand. That mattered: the machine most in need of a current upgrade check
# was always the one least likely to have a current copy of the script.
#
# This shim stays because other machines, launchd plists and docs already reference this
# path. Deleting it would break them silently, which is precisely the failure mode the
# thing it calls exists to detect. It forwards every argument unchanged.
set -uo pipefail

if ! command -v dkify >/dev/null 2>&1; then
  echo "  dkify is not on PATH — cannot forward to \`dkify fleet upgrade\`." >&2
  echo "  Install it:  uv tool install \"\${DKIFY_REPO:-\$HOME/Code/dkify}\" --force" >&2
  exit 2
fi

# --quiet was this script's flag; the subcommand has no equivalent because its output is
# already one line per fact. Drop it rather than fail on an unknown option.
args=()
for arg in "$@"; do
  case "$arg" in
    --quiet) ;;
    *) args+=("$arg") ;;
  esac
done

exec dkify fleet upgrade ${args+"${args[@]}"}
