#!/usr/bin/env bash
set -euo pipefail
# setup-runtime.sh — SUPERSEDED. The cf pack no longer builds an environment of its own.
#
# There is ONE interpreter for every pack, at `.dk/.venv`, built by:
#
#     bash .dk/scripts/bash/setup-runtime.sh
#
# It installs the shared `dk_runtime` base and every pack runtime it finds on disk, so cf is
# covered by it. `.dk/make/common.mk` names that same path in DK_VENV, which is what makes
# "the interpreter that ran the tests" and "the interpreter that produced the figures" the
# same sentence.
#
# This file remains only so that an operator who has the old command in their shell history,
# or a stale note pointing here, is redirected rather than silently building a second
# environment that `make test` will never use.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
source "$SCRIPT_DIR/common.sh"

REPO_ROOT="$(get_repo_root)" || exit 1
SHARED="$REPO_ROOT/.dk/scripts/bash/setup-runtime.sh"

if [[ -x "$SHARED" || -f "$SHARED" ]]; then
  info "the cf pack shares the project runtime; running $SHARED"
  exec bash "$SHARED"
fi

err "expected the shared runtime script at .dk/scripts/bash/setup-runtime.sh and it is absent."
err "  Run \`dkify upgrade\` to install it, then re-run this command."
exit 1
