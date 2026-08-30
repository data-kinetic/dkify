#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOL_NAME="dkify"

# Colors
bold="\033[1m"
green="\033[32m"
yellow="\033[33m"
red="\033[31m"
reset="\033[0m"

info()  { echo -e "${bold}${green}▸${reset} $*"; }
warn()  { echo -e "${bold}${yellow}▸${reset} $*"; }
error() { echo -e "${bold}${red}▸${reset} $*" >&2; }

# --- Detect installer ---
if command -v uv &>/dev/null; then
    INSTALLER="uv"
elif command -v pipx &>/dev/null; then
    INSTALLER="pipx"
else
    INSTALLER="pip"
fi

info "Installing ${TOOL_NAME} from ${SCRIPT_DIR}"
info "Installer: ${INSTALLER}"
echo

# Install non-editable (templates ship inside the wheel, so the tool is detached
# from this checkout) with the `runtime` extra (SQLAlchemy/pandas/psycopg2 — what
# the vendored dk_runtime needs to run packs). The trailing [runtime] is a pip/uv
# path-with-extras spec resolved from SCRIPT_DIR.
SPEC=".[runtime]"

# --- Install / reinstall ---
case "$INSTALLER" in
    uv)
        # uv tool install --force handles both fresh install and reinstall
        ( cd "$SCRIPT_DIR" && uv tool install --force "$SPEC" )
        ;;
    pipx)
        # Uninstall first if present (pipx install has no --force)
        pipx uninstall dkify 2>/dev/null || true
        ( cd "$SCRIPT_DIR" && pipx install "$SPEC" )
        ;;
    pip)
        warn "No uv or pipx found — falling back to pip install (not isolated)"
        ( cd "$SCRIPT_DIR" && pip install "$SPEC" )
        ;;
esac

echo
# --- Verify ---
ACTIVE="$(command -v "$TOOL_NAME" || true)"
if [ -z "$ACTIVE" ]; then
    error "${TOOL_NAME} not found on PATH after install."
    error "You may need to add ~/.local/bin to your PATH:"
    error '  export PATH="$HOME/.local/bin:$PATH"'
    exit 1
fi

info "Installed successfully: ${ACTIVE}"

# Detect a shadowing install. uv/pipx drop the executable in ~/.local/bin, but if
# an earlier PATH entry holds another ${TOOL_NAME} (e.g. a stale editable
# `pip install -e .` in a pyenv/conda env), that one wins — so the user silently
# keeps running a different build than the one we just produced. Warn loudly.
all_paths="$(type -ap "$TOOL_NAME" 2>/dev/null | awk '!seen[$0]++')"
if [ "$(printf '%s\n' "$all_paths" | grep -c .)" -gt 1 ]; then
    warn "Multiple ${TOOL_NAME} on PATH — the first one wins (active: ${ACTIVE}):"
    printf '%s\n' "$all_paths" | nl -ba | sed 's/^/    /'
    warn "If the active one is not the copy just installed, fix PATH order or remove"
    warn "the stale install (e.g. 'pip uninstall dkify')."
fi

"$ACTIVE" --help 2>&1 | head -5 || true
