#!/usr/bin/env bash
# plane-bootstrap.sh — first-run helper for the vendored dkplane package.
#
# Creates .dk/plane/.venv and installs the package in editable mode.
# Idempotent: skips work if the venv is already present.
#
# Usage:
#   bash .dk/scripts/bash/plane-bootstrap.sh
#   bash .dk/scripts/bash/plane-bootstrap.sh --force   # rebuild venv

set -euo pipefail

PLANE_DIR=".dk/plane"
VENV_DIR="$PLANE_DIR/.venv"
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

if [[ ! -f "$PLANE_DIR/pyproject.toml" ]]; then
  echo "error: $PLANE_DIR/pyproject.toml missing — plane scaffold incomplete." >&2
  exit 1
fi

if [[ "$FORCE" == "1" && -d "$VENV_DIR" ]]; then
  echo "Removing existing venv (--force) ..."
  rm -rf "$VENV_DIR"
fi

if [[ ! -d "$VENV_DIR" ]]; then
  echo "Creating venv at $VENV_DIR ..."
  python3 -m venv "$VENV_DIR"
fi

# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

echo "Installing dkplane in editable mode ..."
pip install --quiet --upgrade pip
pip install --quiet -e "$PLANE_DIR[dev]" 2>/dev/null || pip install --quiet -e "$PLANE_DIR"

echo "OK. Verify with: .dk/plane/plane-cli doctor --json"
