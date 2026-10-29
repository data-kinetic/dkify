#!/usr/bin/env bash
# Install dkify from the tip of main (or DKIFY_REF), stamped with its commit, then write
# the central share (~/.dk/share) and re-sync every registered project.
#
#   gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
#   DKIFY_SOURCE=~/Code/dkify-v3 bash install.sh      # from a local checkout
#
# main is the default; DKIFY_REF selects a branch or tag (not an arbitrary commit).
# Re-running installs noninteractively and syncs registered projects; it does not
# provide the reviewed upgrade workflow or its recovery guarantees.
# The body is functions and the last line calls main, so a truncated download runs nothing.
set -euo pipefail

DKIFY_REPO="${DKIFY_REPO:-data-kinetic/dkify}"

die() { echo "dkify install: $*" >&2; exit 1; }

main() {
  command -v uv >/dev/null 2>&1 || die "uv is required: https://docs.astral.sh/uv/getting-started/installation/"
  command -v git >/dev/null 2>&1 || die "git is required"

  local ref="${DKIFY_REF:-main}" work checkout url sha
  work="$(mktemp -d "${TMPDIR:-/tmp}/dkify-install-XXXXXX")"
  trap "rm -rf '$work'" EXIT
  checkout="$work/dkify"

  if [ -n "${DKIFY_SOURCE:-}" ]; then
    [ -d "$DKIFY_SOURCE" ] || die "DKIFY_SOURCE is not a directory: $DKIFY_SOURCE"
    url="file://$(cd "$DKIFY_SOURCE" && pwd)"
  else
    url="https://github.com/$DKIFY_REPO.git"
  fi
  local -a git_cmd=(git)
  if [ -z "${DKIFY_SOURCE:-}" ] && command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
    git_cmd=(git -c credential.helper= -c 'credential.helper=!gh auth git-credential')
  fi
  "${git_cmd[@]}" clone --quiet --depth 1 --branch "$ref" "$url" "$checkout" \
    || die "could not fetch '$ref' from ${DKIFY_SOURCE:-$DKIFY_REPO} (check ref and repository access; gh auth login is optional for GitHub credentials)"

  sha="$(git -C "$checkout" rev-parse HEAD)"
  uv run --no-project --python 3.14 python - "$checkout/src/dkify/_build.json" "$sha" "$ref" "$url" <<'PYTHON'
import json, os, sys
from pathlib import Path
stamp = Path(sys.argv[1])
temporary = stamp.with_suffix(".tmp")
temporary.write_text(json.dumps(dict(zip(("sha", "ref", "repository"), sys.argv[2:]))) + "\n")
os.replace(temporary, stamp)
PYTHON
  echo "dkify install: $ref at ${sha:0:12}" >&2
  uv tool install --force --quiet --python 3.14 "$checkout" >&2 \
    || die "uv tool install failed; the previous installation, if any, is unchanged"

  local bin
  bin="$(uv tool dir --bin 2>/dev/null || echo "$HOME/.local/bin")"

  # #920: setup names every registered project's outcome and the ones that need attention, and the install
  # carries that summary as its ending. A refused peer project is reported, never fatal, unless
  # DKIFY_FAIL_ON_ATTENTION=1 asks for it: the install itself did work.
  local -a setup_cmd=("$bin/dkify" setup --sync-all)
  if [ "${DKIFY_FAIL_ON_ATTENTION:-0}" = "1" ]; then
    setup_cmd+=(--fail-on-attention)
  fi
  # No `tee`, `sed`, `grep` or `tail`: install.sh also runs on a PATH that carries nothing but the tools it
  # needs (tests/acceptance/test_public_install.py's isolated boundary), so the report is written to a file
  # and replayed, and its summary read, with shell builtins only.
  local report="$work/setup.log" status=0 line summary=""
  "${setup_cmd[@]}" >"$report" 2>&1 && status=0 || status=$?
  while IFS= read -r line; do
    printf '%s\n' "$line"
    case "$line" in
      "dkify sync: "*) summary="${line#dkify sync: }" ;;
    esac
  done <"$report"
  if [ "$status" -ne 0 ]; then
    if [ "${DKIFY_FAIL_ON_ATTENTION:-0}" = "1" ]; then
      die "dkify setup: registered projects need attention (DKIFY_FAIL_ON_ATTENTION=1; named above)"
    fi
    die "dkify setup failed"
  fi

  local found
  found="$(command -v dkify 2>/dev/null || true)"
  if [ -z "$found" ]; then
    echo "dkify install: $bin is not on PATH; add it to use 'dkify'." >&2
  elif [ "$(cd "$(dirname "$found")" && pwd -P)/dkify" != "$(cd "$bin" && pwd -P)/dkify" ]; then
    echo "dkify install: warning: '$found' is first on PATH, not $bin/dkify." >&2
  fi
  echo "Installed dkify $("$bin/dkify" --version | cut -d' ' -f2-) — run 'dkify init' in a repo."
  if [ -n "$summary" ]; then
    echo "dkify install: $summary"
  fi
}

main "$@"
