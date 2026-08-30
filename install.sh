#!/usr/bin/env bash
set -euo pipefail

# Where this script lives — or nothing, when it has no file of its own.
#
# `${BASH_SOURCE[0]}` is UNBOUND when the script is piped (`curl ... | sh`), and with
# `set -u` that aborts on line 4 with "unbound variable" before anything useful runs.
# That is what stopped a piped install from working at all.
SCRIPT_DIR=""
if [ -n "${BASH_SOURCE+x}" ] && [ -n "${BASH_SOURCE[0]:-}" ]; then
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi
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

# --- Where are we installing FROM? ---
#
# Two ways this script runs, and it has to tell them apart:
#
#   ./install.sh                    from a checkout — install that working tree
#   curl ... | sh                   piped — there is no checkout, so install from git
#
# The piped form used to install `.` regardless, which resolves to whatever directory
# the user happened to be standing in. That either failed with a confusing pip error or,
# worse, installed some entirely unrelated project.
#
# `$0` is not a path when the script is piped, so the presence of our own pyproject.toml
# next to it is the reliable test.
REPO="${DKIFY_REPO:-data-kinetic/dkify}"
REF="${DKIFY_REF:-main}"

if [ -f "${SCRIPT_DIR}/pyproject.toml" ] && grep -q '^name = "dkify"' "${SCRIPT_DIR}/pyproject.toml" 2>/dev/null; then
    SOURCE="checkout"
    # The `[runtime]` extra pulls SQLAlchemy/pandas/psycopg2 — what the vendored
    # dk_runtime needs to run packs.
    SPEC=".[runtime]"
    info "Installing ${TOOL_NAME} from ${SCRIPT_DIR}"
else
    SOURCE="git"
    # dkify is an INTERNAL repository, so an anonymous clone gets a 404 that reads as
    # "no such repository" rather than "you are not authenticated" — which sends people
    # looking for a typo instead of at their credentials. Pick the transport most likely
    # to already be working on this machine:
    #
    #   1. an explicit DKIFY_GIT_URL
    #   2. the `gh` CLI's token over https — whoever is running this almost certainly
    #      has `gh` set up, and it needs no ssh key
    #   3. ssh
    #
    # The token is interpolated into the URL and never echoed; `info` below prints the
    # transport, not the URL.
    if [ -n "${DKIFY_GIT_URL:-}" ]; then
        GIT_URL="$DKIFY_GIT_URL"
        TRANSPORT="DKIFY_GIT_URL"
    elif command -v gh &>/dev/null && GH_TOKEN="$(gh auth token 2>/dev/null)" && [ -n "$GH_TOKEN" ]; then
        GIT_URL="git+https://x-access-token:${GH_TOKEN}@github.com/${REPO}@${REF}"
        TRANSPORT="https (gh auth token)"
    else
        GIT_URL="git+ssh://git@github.com/${REPO}@${REF}"
        TRANSPORT="ssh"
    fi
    SPEC="dkify[runtime] @ ${GIT_URL}"
    info "Installing ${TOOL_NAME} from ${REPO}@${REF}  [${TRANSPORT}]"
fi
info "Installer: ${INSTALLER}"
echo

# --- Install / reinstall ---
run_in_source() {
    # From a checkout the spec is a relative path and must resolve against SCRIPT_DIR;
    # from git it is a URL and the working directory is irrelevant.
    if [ "$SOURCE" = "checkout" ]; then
        ( cd "$SCRIPT_DIR" && "$@" )
    else
        "$@"
    fi
}

case "$INSTALLER" in
    uv)
        # uv tool install --force handles both fresh install and reinstall
        run_in_source uv tool install --force "$SPEC"
        ;;
    pipx)
        # Uninstall first if present (pipx install has no --force)
        pipx uninstall dkify 2>/dev/null || true
        run_in_source pipx install "$SPEC"
        ;;
    pip)
        warn "No uv or pipx found — falling back to pip install (not isolated)"
        run_in_source pip install "$SPEC"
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
