#!/usr/bin/env bash
set -euo pipefail

# update-agent-context.sh — COMPATIBILITY SHIM. Use `dkify context refresh`.
#
# WHAT THIS USED TO DO, AND WHY IT NO LONGER DOES IT
#
# This script composed a context file from `.dk/memory/` and wrote it with:
#
#     generate_context "$agent" > "$context_file"
#
# A truncate-and-rewrite of CLAUDE.md with no awareness of the `dk:generated` markers.
# dkify splices between those markers precisely so that a note you wrote above or below
# the block survives regeneration — and it refuses outright when it finds only one
# marker, because a write that cannot locate its end would eat the file. This script had
# neither guard, so running /dk-plan, /dk-constitution or /dk-tag destroyed the managed
# block and any prose around it.
#
# Three smaller defects went with it:
#   * its `case` covered claude, codex, gemini and qwen and skipped goose and opencode,
#     so `.goosehints` was never updated after init on a claude,goose project;
#   * it piped the active-tag table through `head -20` and the decision log through
#     `head -50`, dropping later tags silently and cutting decisions mid-sentence;
#   * its command list was a hardcoded 14 entries against the 21 that exist.
#
# The replacement reads the same project memory, renders it for EVERY configured agent,
# and writes only between the markers.
#
# This shim stays for one minor version so an older command file, a checkout mid-upgrade,
# or somebody's muscle memory keeps working. It takes the same optional agent argument.

if ! command -v dkify >/dev/null 2>&1; then
  echo "update-agent-context.sh: dkify is not on PATH." >&2
  echo "  Install it, then run: dkify context refresh" >&2
  exit 1
fi

echo "note: update-agent-context.sh is deprecated — run \`dkify context refresh\` instead." >&2

if [[ $# -gt 0 && -n "${1:-}" ]]; then
  exec dkify context refresh --agent "$1"
fi
exec dkify context refresh
