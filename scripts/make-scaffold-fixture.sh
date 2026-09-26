#!/usr/bin/env bash
# Reproduce the released rc1 consumer scaffold from its tag. [NOLOG]
set -euo pipefail

repo="$(git rev-parse --show-toplevel)"
out="${1:-$repo/tests/fixtures/scaffold-3.0.0rc1.tar.gz}"
mkdir -p "$(dirname "$out")"
work="$(mktemp -d)"
checkout="$work/dkify-rc1"
consumer="$work/consumer"
cleanup() {
    if [[ -d "$checkout" ]]; then
        git -C "$repo" worktree remove --force "$checkout"
    fi
    rm -rf "$work"
}
trap cleanup EXIT

git -C "$repo" worktree add --detach "$checkout" v3.0.0rc1
mkdir "$consumer"
(
    cd "$consumer"
    DKIFY_SKIP_RUNTIME_SETUP=1 uv run --offline --project "$checkout" dkify init demo \
        --ai claude,codex,cursor,gemini,goose,opencode,qwen \
        --profile dev --distributor on --no-git --no-interactive
)
tar -C "$consumer" -czf "$out" \
    --exclude='./.dk/.venv' --exclude='*.sqlite' \
    --exclude='./.goose/slash-commands.yaml' .
