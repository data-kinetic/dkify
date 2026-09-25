#!/usr/bin/env bash
set -euo pipefail
# setup-runtime.sh — build the one Python environment every pack runs under.
#
# Usage: bash .dk/scripts/bash/setup-runtime.sh
#
# Exit codes (kept stable — `dkify init` builds .dk/.venv by calling this script from a step
# that never raises, so these are its only signal):
#   0  the venv is built (and usable — see below for what "built" does and does not include).
#   1  no usable Python, an existing venv below the 3.11 floor, `python -m venv` itself failed,
#      the gate tools (ruff, mypy, pytest) could not install, or DK_UV names no runnable uv. Stderr names
#      `bash .dk/scripts/bash/setup-runtime.sh` as the re-run command.
#   3  the gate tools installed but the project itself (`pip install -e .`) did not. Stderr
#      names `DK_SKIP_PROJECT_INSTALL` as the opt-out for a project not meant to be installed.
# Env DK_SKIP_PROJECT_INSTALL=1 skips the editable install of this project's own package.
# Env DK_UV names the uv binary to use; DK_UV= (set, empty) forces the pip-only path.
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
# DK_VENV, when set, is honoured here exactly as the gates, `make` and `dkify check` honour it
# — building one venv while they look in another is a first-task gate_unavailable. A relative
# DK_VENV resolves against the repo root, never the caller's cwd.
VENV="${DK_VENV:-$REPO_ROOT/.dk/.venv}"
[[ "$VENV" == /* ]] || VENV="$REPO_ROOT/$VENV"

info() { printf "  %s\n" "$*"; }
err()  { printf "\033[31m✗\033[0m %s\n" "$*" >&2; }
ok()   { printf "\033[32m✓\033[0m %s\n" "$*"; }

# The interpreter the venv is BUILT from. `python3` alone is not it: on macOS that is the
# system 3.9, while packs declare `requires-python = ">=3.12"`, so the venv built fine and
# then every pack install failed with "requires a different Python: 3.9.6 not in '>=3.12'" —
# a first-run failure on a stock Mac, halfway through, with the packs half-installed.
#
# Order: $PYTHON if the caller set one; then a 3.12 uv already has (`uv python find`, as
# install.sh resolves the interpreter dkify itself runs on); then the newest 3.13/3.12/3.11
# on PATH, then plain python3; and only when none of those is usable, `uv python install`. `PYTHON=/path/to/python bash setup-runtime.sh`
# overrides everything.
#
# UV BEFORE THE SYSTEM PYTHONS (#273). Ubuntu 22.04 ships python3 3.10 and nothing newer, so
# this script failed "no Python >= 3.11 found" on a current LTS — on a machine where install.sh
# had just fetched a 3.12 through uv to install dkify. The interpreter was there; this script
# never asked the tool that put it there.
PY_FLOOR_MINOR=11
UV_PY_VERSION=3.12

# uv, when present, also builds the venv and installs into it: no dependency on the system
# python's venv/ensurepip (split into a separate apt package on Debian), and one resolver for
# the whole tool. `DK_UV=` (set and empty) forces the pip fallback, which is kept for a machine
# with no uv at all.
if [[ -n "${DK_UV+set}" ]]; then
  UV_BIN="$DK_UV"
  # A DK_UV that names nothing runnable is refused with a documented code, not left to die
  # as 127 on the first uv call halfway through the build.
  if [[ -n "$UV_BIN" ]] && ! command -v "$UV_BIN" >/dev/null 2>&1; then
    err "DK_UV='$UV_BIN' is not a runnable uv. Point it at uv, or set DK_UV= for the pip path."
    exit 1
  fi
else
  UV_BIN="$(command -v uv 2>/dev/null || true)"
fi

_usable() {
  command -v "$1" >/dev/null 2>&1 || return 1
  "$1" -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3, $PY_FLOOR_MINOR) else 1)" 2>/dev/null
}

_uv_find() {
  [[ -n "$UV_BIN" ]] || return 1
  "$UV_BIN" python find "$UV_PY_VERSION" 2>/dev/null
}

_uv_install() {
  [[ -n "$UV_BIN" ]] || return 1
  # To stderr: this function's stdout is the interpreter path its caller captures.
  info "no usable Python 3.$PY_FLOOR_MINOR+ on this machine; installing one (uv python install $UV_PY_VERSION)…" >&2
  "$UV_BIN" python install "$UV_PY_VERSION" >/dev/null 2>&1 || return 1
  _uv_find
}

# $PYTHON; then what uv already has; then the system's; and only when NONE of those is
# usable does uv download one — a machine with a good python3.11+ on PATH is not made to.
PYTHON_BIN=""
if [[ -n "${PYTHON:-}" ]] && _usable "$PYTHON"; then
  PYTHON_BIN="$PYTHON"
fi
if [[ -z "$PYTHON_BIN" ]]; then
  uv_python="$(_uv_find || true)"
  if [[ -n "$uv_python" ]] && _usable "$uv_python"; then PYTHON_BIN="$uv_python"; fi
fi
if [[ -z "$PYTHON_BIN" ]]; then
  for candidate in python3.13 python3.12 python3.11 python3; do
    if _usable "$candidate"; then PYTHON_BIN="$candidate"; break; fi
  done
fi
if [[ -z "$PYTHON_BIN" ]]; then
  uv_python="$(_uv_install || true)"
  if [[ -n "$uv_python" ]] && _usable "$uv_python"; then PYTHON_BIN="$uv_python"; fi
fi

if [[ -z "$PYTHON_BIN" ]]; then
  err "no Python >= 3.$PY_FLOOR_MINOR found. Tried \$PYTHON, uv python find/install $UV_PY_VERSION, python3.13, python3.12, python3.11, python3."
  [[ -n "$UV_BIN" ]] || err "  uv is not on PATH; with it, this script fetches its own $UV_PY_VERSION (https://docs.astral.sh/uv/)."
  err "  $(command -v python3 >/dev/null 2>&1 && echo "python3 on PATH is $(python3 --version 2>&1)" || echo "python3 is not on PATH")"
  err "  Install one, or point at it: PYTHON=/path/to/python bash \$0"
  exit 1
fi
# An explicit override that is too old is REPORTED, not silently skipped. Falling through to
# a different interpreter than the one the caller named, without saying so, is how someone
# spends an afternoon wondering why their pinned Python is not being used.
if [[ -n "${PYTHON:-}" && "$PYTHON_BIN" != "$PYTHON" ]]; then
  err "\$PYTHON was set to '$PYTHON' but it is not usable (needs >= 3.$PY_FLOOR_MINOR); using $PYTHON_BIN instead"
fi
info "interpreter: $PYTHON_BIN ($("$PYTHON_BIN" --version 2>&1))"

if [[ ! -d "$VENV" ]]; then
  info "creating the shared venv at $VENV"
  if [[ -n "$UV_BIN" ]]; then
    # --seed keeps pip in the venv: doctor's remedies and a hand-run `.dk/.venv/bin/pip`
    # must keep working on a uv-built venv.
    "$UV_BIN" venv --quiet --seed --python "$PYTHON_BIN" "$VENV"
  else
    "$PYTHON_BIN" -m venv "$VENV"
  fi
else
  info "shared venv already present"
  # A venv built by an older interpreter fails the same way a missing one does, but later and
  # less legibly — at the first pack install rather than here.
  if ! "$VENV/bin/python" -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3, $PY_FLOOR_MINOR) else 1)" 2>/dev/null; then
    err "the existing venv is $("$VENV/bin/python" --version 2>&1), below the 3.$PY_FLOOR_MINOR floor."
    err "  Remove it and re-run: rm -rf '$VENV' && bash \$0"
    exit 1
  fi
fi

PY="$VENV/bin/python"

# One installer for every install below: uv when present, else the venv's own pip.
_pip() {
  if [[ -n "$UV_BIN" ]]; then
    "$UV_BIN" pip install --quiet --python "$PY" "$@"
  else
    "$PY" -m pip install --quiet "$@"
  fi
}

if [[ -z "$UV_BIN" ]]; then
  # Best effort. Offline, the venv's bundled pip is still a working pip, and failing the whole
  # build over a self-upgrade turned "no network" into "no venv" — the worse of the two.
  "$PY" -m pip install --quiet --upgrade pip \
    || info "pip self-upgrade skipped (offline?) — continuing with the venv's bundled pip"
fi

# runtime-base first: every pack imports it, and an editable install of a pack that depends on
# it should not race the base being present.
if [[ -d "$REPO_ROOT/.dk/runtime-base" ]]; then
  info "installing dk_runtime (shared base)…"
  _pip -e "$REPO_ROOT/.dk/runtime-base"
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
  _pip -e "$runtime"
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
  _pip -e "$tree"
done

# `pytest-asyncio` is required by the distributor's own suite, which sets
# `asyncio_mode = "auto"` — without it every async test errors at collection rather than
# failing, which is a noisier and less obvious way to say the same thing.
#
# ruff and mypy are NEVER conditional: the shipped gates (gate-changed.sh) resolve them
# from this venv, so a bootstrap that skipped them would leave every ruff/mypy gate
# exiting 127 and — since #63 — refusing to dispatch at all (issue #57.1). "The project
# has no ruff config yet" is a task concern, not a reason to skip the install.
if ! _pip ruff mypy pytest; then
  err "could not install the gate tools (ruff, mypy, pytest) into $VENV — offline?"
  err "  Every gate that resolves through .dk/.venv reports gate_unavailable until they are."
  err "  Re-run once the network is back: bash .dk/scripts/bash/setup-runtime.sh"
  exit 1
fi
if [[ -f "$REPO_ROOT/.dk/distributor/pyproject.toml" ]]; then
  _pip pytest-asyncio
fi

# Assert the one import every pack makes — when there IS a shared base. A zero-pack
# project (packs: []) has no dk_runtime to import; that is a success, not a failure,
# and the old unconditional assertion made it impossible to bootstrap the venv the
# stock gates.yaml requires (issue #57.1). Pack-specific dependencies are the pack's
# business — a check that names them here goes stale the moment a pack changes.
if [[ -d "$REPO_ROOT/.dk/runtime-base" ]]; then
  if "$PY" -c "import dk_runtime" 2>/dev/null; then
    ok "runtime ready — $PY"
  else
    err "dk_runtime does not import under $PY"
    err "  re-run 'bash $0' after installing the packs (it is vendored when the"
    err "  first pack is installed)"
    exit 1
  fi
else
  ok "runtime ready — $PY (no shared base; packs: [])"
fi
# Show the operator the gate tools really are on the venv's PATH — the whole reason
# this script exists since #57.1 is that the shipped gates resolve them from here.
for _tool in ruff mypy pytest; do
  if [[ -x "$VENV/bin/$_tool" ]]; then ok "$_tool installed"; else err "$_tool NOT found in $VENV/bin"; fi
done

# #261: the project itself. The pytest gate imports the code under test, so a Python project
# whose package is not in this venv fails every task with ModuleNotFoundError — a red gate that
# says nothing about the change. Installed editable, with its `dev` extra when it declares one,
# and LAST, so a failed install still leaves the gate tools above in place.
# A pyproject.toml that only configures tools ([tool.*] and nothing else) is not a package.
# DK_SKIP_PROJECT_INSTALL=1 opts out, for a project that is not meant to be installed.
if [[ -f "$REPO_ROOT/pyproject.toml" && -z "${DK_SKIP_PROJECT_INSTALL:-}" ]]; then
  if ! target="$("$PY" - "$REPO_ROOT/pyproject.toml" <<'PYEOF'
import sys
import tomllib

with open(sys.argv[1], "rb") as fh:
    data = tomllib.load(fh)
if "project" in data or "build-system" in data:
    extras = (data.get("project") or {}).get("optional-dependencies") or {}
    print("[dev]" if "dev" in extras else "")
else:
    print("-")
PYEOF
  )"; then
    err "pyproject.toml does not parse; skipping the project install (fix it and re-run)"
    target="-"
  fi
  if [[ "$target" != "-" ]]; then
    # Installing the project editable runs the project's own build backend — arbitrary code from this repo.
    info "installing this project (pip install -e .$target)…"
    if ! _pip -e "$REPO_ROOT$target"; then
      err "could not install this project into $VENV (pip install -e .$target)."
      err "  The gate tools are installed; a gate that imports the project fails until this does."
      err "  Fix the install, or set DK_SKIP_PROJECT_INSTALL=1 if it is not meant to be installed."
      exit 3
    fi
    ok "project installed"
  fi
fi
