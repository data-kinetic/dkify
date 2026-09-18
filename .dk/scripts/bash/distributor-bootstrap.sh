#!/usr/bin/env bash
# distributor-bootstrap.sh — first-run helper for the vendored dkd package.
#
# Creates .dk/distributor/.venv and installs the package in editable mode.
# Idempotent: skips work if the venv is already present and up to date.
#
# Usage:
#   bash .dk/scripts/bash/distributor-bootstrap.sh
#   bash .dk/scripts/bash/distributor-bootstrap.sh --force   # rebuild venv
#
# `dkify distributor run` (and route/allocate/report/sync-models) will offer to
# run this for you when the venv is missing and there is a TTY, or on
# --bootstrap when there is not.

set -euo pipefail

# Derive the project root from this script's own location (.dk/scripts/bash/),
# not from $PWD. The paths below used to be relative to the caller's directory,
# so running this from anywhere but the repo root failed with
# "error: .dk/distributor not found" — which reads as a missing scaffold rather
# than a wrong cwd.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"

DIST_DIR="$PROJECT_ROOT/.dk/distributor"
VENV_DIR="$DIST_DIR/.venv"
FORCE=0

for arg in "$@"; do
  case "$arg" in
    --force) FORCE=1 ;;
    -h|--help)
      grep '^#' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
  esac
done

if [[ ! -d "$DIST_DIR" ]]; then
  echo "error: $DIST_DIR not found. Run 'dkify upgrade --distributor on' first." >&2
  exit 1
fi

if [[ ! -f "$DIST_DIR/pyproject.toml" ]]; then
  echo "error: $DIST_DIR/pyproject.toml missing — distributor scaffold incomplete." >&2
  exit 1
fi

if [[ "$FORCE" == "1" && -d "$VENV_DIR" ]]; then
  echo "Removing existing venv (--force) ..."
  rm -rf "$VENV_DIR"
fi

if [[ ! -d "$VENV_DIR" ]]; then
  echo "Creating venv at $VENV_DIR ..."
  "${DKIFY_PYTHON:-python3}" -m venv "$VENV_DIR"
fi

ENGINE_ABI="$("${DKIFY_PYTHON:-python3}" -I -c 'import sys; print(sys.version_info[:2])')"
RUNTIME_ABI="$("$VENV_DIR/bin/python" -I -c 'import sys; print(sys.version_info[:2])')"
if [[ "$ENGINE_ABI" != "$RUNTIME_ABI" ]]; then
  echo "error: distributor Python differs from this engine; run dkify distributor bootstrap --force" >&2
  exit 1
fi

# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

echo "Installing dkd in editable mode ..."
pip install --quiet --upgrade pip
pip install --quiet -e "$DIST_DIR[dev]" 2>/dev/null || pip install --quiet -e "$DIST_DIR"

# [NOLOG] The provider loop delegates lifecycle to the invoking dkify engine.
# Reuse that engine and its dependencies, never install a floating engine from PyPI.
python - <<'PY'
import json, os, pathlib, site
paths = json.loads(os.environ.get("DKIFY_ENGINE_PATHS", "[]"))
if paths:
    if any("\n" in p or "\r" in p for p in paths):
        raise SystemExit("Invalid engine import path")
    pathlib.Path(site.getsitepackages()[0], "dkify-engine.pth").write_text("\n".join(paths) + "\n")
PY
python - <<'PY'
import inspect
try:
    from dkify.pipeline.implement import implement_task
    assert "review_config" in inspect.signature(implement_task).parameters
except (ImportError, AssertionError):
    raise SystemExit("Matching dkify engine unavailable; run dkify distributor run --bootstrap through the current installation")
PY

# pip can exit 0 having installed a package whose console script never landed
# (a stale build backend, a wheel cache hit against an older pyproject). The
# callers all look for this exact file, so check for it here too — otherwise
# the by-hand path reports success and the next command reports "dkd binary
# not found", and the two statements look unrelated.
if [[ ! -x "$VENV_DIR/bin/dkd" ]]; then
  echo "error: install finished but $VENV_DIR/bin/dkd is missing." >&2
  echo "       Retry with --force to rebuild the venv from scratch." >&2
  exit 1
fi

echo "OK. Verify with: source $VENV_DIR/bin/activate && dkd --help"
