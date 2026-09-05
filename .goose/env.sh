#!/usr/bin/env bash
# Source this to make dk's goose recipes discoverable by bare name:
#   source .goose/env.sh
#   goose run --recipe dk.plan --params arguments='<brief>'
#
# The directory is derived from this file's own location, not baked in at generate
# time: the repo is cloned to a different path on every machine that uses it, and a
# baked path fails there silently.
_dk_src="${BASH_SOURCE[0]:-$0}"   # zsh leaves BASH_SOURCE unset; $0 is the sourced file
_dk_goose="$(cd "$(dirname "$_dk_src")" && pwd)"
export GOOSE_RECIPE_PATH="${_dk_goose}/recipes${GOOSE_RECIPE_PATH:+:$GOOSE_RECIPE_PATH}"
unset _dk_src _dk_goose
