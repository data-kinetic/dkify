#!/usr/bin/env bash
set -euo pipefail
# setup-runtime.sh — build the one Python environment every pack runs under.
#
# Usage: bash .dk/scripts/bash/setup-runtime.sh
#
# ONE VENV, AT .dk/.venv. It used to be one per pack, and in practice only the first two packs
# ever got one — the rest were run under a neighbour's interpreter via a hand-typed PYTHONPATH,
# which is undocumented, unreproducible, and means `make test` can be gated by a different
# interpreter than the one that produced the figures. This is the path `.dk/make/common.mk`
# names in DK_VENV, so make, CI and a laptop all reach the same environment by the same route.
#
# Every pack's runtime is discovered FROM DISK, not from a hardcoded list. A pack added later
# must not be silently absent from the environment that runs the tests — a missing dependency
# surfaces as a skipped test or an import error attributed to the wrong thing.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
# .dk/scripts/bash/ -> repo root
REPO_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"
VENV="$REPO_ROOT/.dk/.venv"

info() { printf "  %s\n" "$*"; }
err()  { printf "\033[31m✗\033[0m %s\n" "$*" >&2; }
ok()   { printf "\033[32m✓\033[0m %s\n" "$*"; }

command -v python3 >/dev/null 2>&1 || { err "python3 not found on PATH"; exit 1; }
info "python3: $(python3 --version 2>&1)"

if [[ ! -d "$VENV" ]]; then
  info "creating the shared venv at .dk/.venv"
  python3 -m venv "$VENV"
else
  info "shared venv already present"
fi

PY="$VENV/bin/python"
"$PY" -m pip install --quiet --upgrade pip

# runtime-base first: every pack imports it, and an editable install of a pack that depends on
# it should not race the base being present.
if [[ -d "$REPO_ROOT/.dk/runtime-base" ]]; then
  info "installing dk_runtime (shared base)…"
  "$PY" -m pip install --quiet -e "$REPO_ROOT/.dk/runtime-base"
fi

# Both layouts: `.dk/packs/<slug>/runtime` (current) and `.dk-<slug>/runtime` (older sibling
# layout). A half-migrated project has some of each, and skipping either half would leave a
# pack that imports but cannot resolve its own dependencies.
shopt -s nullglob
for runtime in "$REPO_ROOT"/.dk/packs/*/runtime "$REPO_ROOT"/.dk-*/runtime; do
  [[ -f "$runtime/pyproject.toml" ]] || continue
  slug="$(basename "$(dirname "$runtime")")"
  slug="${slug#.dk-}"
  info "installing pack ${slug}…"
  "$PY" -m pip install --quiet -e "$runtime"
done
shopt -u nullglob

# The vendored trees — `.dk/distributor/` (the dkd dispatcher) and `.dk/plane/` (the Plane
# client). Both are registered as make suites when present, so `make test` collects them; both
# were absent from this script, so that collection died at import with `ModuleNotFoundError`
# before running a single test. A suite that cannot import is indistinguishable, from the
# summary, from a suite that fails — and both read as "the tree is broken" rather than "the
# environment was never built for it".
for tree in "$REPO_ROOT/.dk/distributor" "$REPO_ROOT/.dk/plane"; do
  [[ -f "$tree/pyproject.toml" ]] || continue
  info "installing $(basename "$tree")…"
  "$PY" -m pip install --quiet -e "$tree"
done

# `pytest-asyncio` is required by the distributor's own suite, which sets
# `asyncio_mode = "auto"` — without it every async test errors at collection rather than
# failing, which is a noisier and less obvious way to say the same thing.
"$PY" -m pip install --quiet pytest
if [[ -f "$REPO_ROOT/.dk/distributor/pyproject.toml" ]]; then
  "$PY" -m pip install --quiet pytest-asyncio
fi

# Assert the one import every pack makes. Pack-specific dependencies are the pack's business —
# a check that names them here goes stale the moment a pack changes its own pyproject.
if "$PY" -c "import dk_runtime" 2>/dev/null; then
  ok "runtime ready — $PY"
else
  err "dk_runtime does not import under $PY"
  err "  is .dk/runtime-base/ present? (it is vendored when the first pack is installed)"
  exit 1
fi
