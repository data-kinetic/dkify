#!/usr/bin/env bash
# common.sh — Shared utilities for the cf pack's scripts.
# Source from other scripts:
#   SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
#   source "$SCRIPT_DIR/common.sh"

set -euo pipefail

# ─── Colors / logging ─────────────────────────────────────────────────
if [[ -t 1 ]]; then
  C_RED=$'\033[31m'; C_GRN=$'\033[32m'; C_YEL=$'\033[33m'; C_DIM=$'\033[2m'; C_RST=$'\033[0m'
else
  C_RED=''; C_GRN=''; C_YEL=''; C_DIM=''; C_RST=''
fi
info() { echo "${C_DIM}·${C_RST} $*"; }
ok()   { echo "${C_GRN}✓${C_RST} $*"; }
warn() { echo "${C_YEL}!${C_RST} $*" >&2; }
err()  { echo "${C_RED}✗${C_RST} $*" >&2; }

# ─── Roots ────────────────────────────────────────────────────────────
# Find the repo root by walking up for the marker `.dk/config.yaml`, then resolve the pack
# beneath it. Both layouts are supported, nested first.
#
# THIS USED TO SEARCH FOR A DIRECTORY NAMED `.dk-cf`. That is the sibling layout, and packs have
# resolved from `.dk/packs/<slug>/` since the move — so on any current project the search walked
# all the way to `/` and every cf script aborted with ".dk-cf/ not found (run from inside the
# project)". The message is the worst part: it blames the operator's working directory for a
# layout the script never learned about.
#
# Marker-based, not level-counting, for the same reason `dk_runtime.paths` is: counting parents
# encodes the layout into every caller, and a layout change then becomes a sweep.
find_repo_root() {
  local dir="$PWD"
  while [[ "$dir" != "/" ]]; do
    if [[ -f "$dir/.dk/config.yaml" ]]; then echo "$dir"; return 0; fi
    dir="$(dirname "$dir")"
  done
  err "no .dk/config.yaml above $PWD — run from inside a dk project"; return 1
}

find_cf_root() {
  local repo
  repo="$(find_repo_root)" || return 1
  if [[ -d "$repo/.dk/packs/cf" ]]; then echo "$repo/.dk/packs/cf"; return 0; fi
  if [[ -d "$repo/.dk-cf" ]]; then echo "$repo/.dk-cf"; return 0; fi
  err "the cf pack is not installed (looked in .dk/packs/cf and .dk-cf)"; return 1
}

get_repo_root() { find_repo_root; }

# Path to the shared dk_runtime base, vendored into the project at .dk/runtime-base/.
runtime_base() { echo "$(get_repo_root)/.dk/runtime-base"; }

# THE ONE interpreter, at .dk/.venv — built by `.dk/scripts/bash/setup-runtime.sh` and named by
# DK_VENV in `.dk/make/common.mk`. It used to return the pack's own `runtime/.venv`, which is
# the state the single-venv migration ended: a second environment that `make test` never uses,
# so a figure produced through this script and a figure produced through `make` could come from
# different installed dependencies.
venv_python() { echo "$(get_repo_root)/.dk/.venv/bin/python"; }

# ─── Config (grep-based, no yq dependency) ────────────────────────────
# Read a top-level "key: value" from the cf pack's config.yaml.
read_config() {
  local key="$1" cfg
  cfg="$(find_cf_root)/config.yaml"
  [[ -f "$cfg" ]] || { err "config.yaml not found"; return 1; }
  grep -E "^[[:space:]]*${key}:" "$cfg" | head -1 | sed -E "s/^[[:space:]]*${key}:[[:space:]]*//" | tr -d "\"'"
}

# ─── .env.local loading (Plaid credentials; never printed) ────────────
# Export PLAID_CLIENT_ID / PLAID_SECRET / PLAID_ENV from the repo-root .env.local.
load_env() {
  local envf
  envf="$(get_repo_root)/.env.local"
  [[ -f "$envf" ]] || { err ".env.local not found at $envf"; return 1; }
  set -a
  # shellcheck disable=SC1090
  source "$envf"
  set +a
}

# ─── Validation helpers ───────────────────────────────────────────────
check_dir()  { [[ -d "$1" ]] || { err "${2:-directory} not found: $1"; return 1; }; }
check_file() { [[ -f "$1" ]] || { err "${2:-file} not found: $1"; return 1; }; }
