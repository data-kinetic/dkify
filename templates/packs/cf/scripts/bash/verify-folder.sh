#!/usr/bin/env bash
set -euo pipefail
# verify-folder.sh — Assert the cf harness has its expected files.
# Usage: verify-folder.sh

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/common.sh"
CF_ROOT="$(find_cf_root)"

rc=0
need() {  # need <relpath under the cf pack root>
  local p="$CF_ROOT/$1"
  if [[ -e "$p" ]]; then ok "$1"; else err "missing: $1"; rc=1; fi
}

info "verify the cf pack structure"
need "config.yaml"
need "bootstrap.md"
need "memory/principles.md"
need "memory/accounts.md"
need "memory/sources.md"
need "memory/decisions.md"
need "memory/lessons.md"
need "processes/link.md"
need "processes/sync.md"
need "processes/reconcile.md"
need "processes/validate.md"
need "processes/close.md"
need "processes/spend.md"
need "processes/runway.md"
need "templates/reconciliation-report-template.md"
need "templates/fundraising-validation-template.md"
need "templates/month-end-close-template.md"
need "templates/close-checklist-template.md"
need "templates/spend-report-template.md"
need "templates/runway-forecast-template.md"
need "templates/rules.yaml"
need "runtime/pyproject.toml"
need "runtime/cf/_ctx.py"
need "runtime/cf/config.py"
need "runtime/cf/client.py"
need "runtime/cf/tokens.py"
need "runtime/cf/store.py"
need "runtime/cf/link_server.py"
need "runtime/cf/sync.py"
need "runtime/cf/reconcile.py"
need "runtime/cf/categorize.py"
need "runtime/cf/close.py"
need "runtime/cf/runway.py"
need "runtime/templates/index.html"

echo
[[ $rc -eq 0 ]] && ok "structure OK" || err "structure incomplete"
exit $rc
