#!/usr/bin/env bash
set -euo pipefail
# check-prerequisites.sh — Verify the harness is ready to talk to Plaid.
# Checks: .env.local creds present, venv built + imports, ≥1 linked token.
# Usage: bash .dk/packs/cf/scripts/bash/check-prerequisites.sh

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/common.sh"
CF_ROOT="$(find_cf_root)"
rc=0

# 1. Credentials (presence only — never print values).
if load_env 2>/dev/null && [[ -n "${PLAID_CLIENT_ID:-}" && -n "${PLAID_SECRET:-}" && -n "${PLAID_ENV:-}" ]]; then
  ok "Plaid credentials present (PLAID_ENV=${PLAID_ENV})"
else
  err "Plaid credentials missing in .env.local (need PLAID_CLIENT_ID, PLAID_SECRET, PLAID_ENV)"; rc=1
fi

# 2. Runtime.
PY="$(venv_python)"
if [[ -x "$PY" ]] && "$PY" -c "import plaid, flask, pandas, dk_runtime" 2>/dev/null; then
  ok "Python runtime ready"
else
  err "Python runtime not ready — run: bash .dk/scripts/bash/setup-runtime.sh"; rc=1
fi

# 3. Linked tokens.
TOKENS="$CF_ROOT/secrets/tokens.json"
if [[ -f "$TOKENS" ]] && grep -q '"access_token"' "$TOKENS" 2>/dev/null; then
  n="$(grep -c '"access_token"' "$TOKENS" 2>/dev/null || echo 0)"
  ok "linked items: $n"
else
  warn "no linked accounts yet — run: /cf-link"
fi

echo
[[ $rc -eq 0 ]] && ok "prerequisites OK" || err "prerequisites incomplete"
exit $rc
