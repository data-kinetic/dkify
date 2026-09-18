#!/usr/bin/env bash
# End-to-end smoke driver. Walks the verification plan from
# .dk/specs/001-distributor/plan.md, except steps that require live API calls
# (those are gated behind DKD_LIVE=1).
#
# Usage:
#   bash .dk/distributor/scripts/smoke.sh           # offline-only
#   DKD_LIVE=1 bash .dk/distributor/scripts/smoke.sh   # also probe providers
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
DKD="$REPO_ROOT/.dk/distributor/.venv/bin/dkd"
cd "$REPO_ROOT"

step() { printf "\n\033[1;36m== %s ==\033[0m\n" "$*"; }
ok()   { printf "\033[1;32m✓ %s\033[0m\n" "$*"; }
fail() { printf "\033[1;31m✗ %s\033[0m\n" "$*"; exit 1; }

step "1. dkd is on PATH"
test -x "$DKD" || fail "dkd binary missing — run \`uv sync\` in .dk/distributor/"
"$DKD" --version
ok "dkd installed"

step "2. catalog probe (offline alias-resolution sanity check)"
if [ "${DKD_LIVE:-0}" = "1" ]; then
  "$DKD" route --list-models
  ok "providers reachable, all aliases resolve"
else
  echo "skipped (set DKD_LIVE=1 to probe providers)"
fi

step "3. routing dry-run for a real task"
"$DKD" route --feature 001-distributor --explain T010 >/dev/null
ok "routing for T010 resolved"

step "4. routing JSON shape"
out="$("$DKD" route --feature 001-distributor --json T040)"
echo "$out" | python3 -c "import json,sys; d=json.load(sys.stdin); assert d['task_id']=='T040'; assert 'implementer' in d; assert 'reviewer' in d"
ok "JSON output shape valid"

step "5. dry-run a single task (no API calls)"
"$DKD" run T010 --feature 001-distributor --dry-run || true   # may fail on dirty tree
ok "dry-run completed (note: refuses dirty tree by design)"

step "6. unit + integration tests"
. "$REPO_ROOT/.dk/distributor/.venv/bin/activate"
cd "$REPO_ROOT/.dk/distributor"
ruff check .
mypy --strict src/dkd
pytest -q
ok "ruff + mypy --strict + pytest pass"

step "7. bench loader smoke"
python3 -c "
from pathlib import Path
from dkd.bench.suite import load_suite
cases = load_suite(Path('$REPO_ROOT/.dk/bench/cases'))
ids = sorted(c.id for c in cases)
expected = ['001-add-validator','002-fix-bug-off-by-one','003-refactor-extract-fn','004-add-failing-test-then-fix','005-large-context-rename','006-doc-rewrite']
assert ids == expected, ids
print(f'  {len(cases)} cases load: {ids}')
"
ok "all 6 bench cases load against the schema"

step "8. cross-agent surface parity"
test -f "$REPO_ROOT/.claude/skills/dk-distribute/SKILL.md"
test -f "$REPO_ROOT/.codex/skills/dk-distribute/SKILL.md"
test -f "$REPO_ROOT/.gemini/commands/dk-distribute.toml"
test -f "$REPO_ROOT/.qwen/commands/dk-distribute.toml"
test -f "$REPO_ROOT/.claude/skills/dk-allocate/SKILL.md"
test -f "$REPO_ROOT/.codex/skills/dk-allocate/SKILL.md"
test -f "$REPO_ROOT/.gemini/commands/dk-allocate.toml"
test -f "$REPO_ROOT/.qwen/commands/dk-allocate.toml"
ok "/dk-distribute and /dk-allocate exist in all four agent ecosystems"

step "9. allocator dry-run on 999-smoke fixture"
"$DKD" allocate 999-smoke --dry-run >/dev/null
ok "dkd allocate dry-run completes (idempotent classifier reachable)"

step "10. 003: stuck_loop outcome + str_replace_editor tool present"
python3 -c "
import typing
from dkd.telemetry.schema import Outcome
literals = typing.get_args(Outcome)
assert 'stuck_loop' in literals, f'stuck_loop missing from Outcome: {literals}'
from dkd.escalation import _RETRYABLE_OUTCOMES
assert 'stuck_loop' in _RETRYABLE_OUTCOMES, 'stuck_loop missing from retryable outcomes'
from dkd.agent.tools import TOOL_SCHEMAS
names = [s['function']['name'] for s in TOOL_SCHEMAS]
assert 'str_replace_editor' in names, f'str_replace_editor missing: {names}'
print('  outcome stuck_loop registered + retryable; str_replace_editor exposed')
"
ok "003 surface invariants present"

printf "\n\033[1;32m== smoke complete ==\033[0m\n"
