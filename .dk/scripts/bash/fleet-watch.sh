#!/usr/bin/env bash
# fleet-watch — observe every active DK project and capture SUGGESTED IMPROVEMENTS.
#
# stability.sh answers "is it up?" with an exit code. This answers a different question:
# "what did we learn that is worth fixing?" — and it remembers, so a finding seen on
# three consecutive runs is not reported three times.
#
# Each detector emits TSV rows on stdout:
#     severity <TAB> repo <TAB> slug <TAB> title <TAB> evidence
# `slug` is the identity of a finding across runs. Same slug = same finding.
#
# [NOLOG] No detector may print a credential value. Names and last-4 only.
# [NOMRG] This opens issues. It never opens, merges, or closes a pull request.
set -uo pipefail

LEDGER="${DK_WATCH_LEDGER:-$HOME/.dk/watch/findings.tsv}"
OPEN_ISSUES=0
ONLY=""
for arg in "$@"; do
  case "$arg" in
    --open-issues) OPEN_ISSUES=1 ;;
    --only=*)      ONLY="${arg#--only=}" ;;
    --ledger=*)    LEDGER="${arg#--ledger=}" ;;
    -h|--help)
      sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'
      echo; echo "usage: fleet-watch.sh [--open-issues] [--only=<detector>] [--ledger=<path>]"
      exit 0 ;;
  esac
done
mkdir -p "$(dirname "$LEDGER")"; touch "$LEDGER"

DKIFY_BIN="${DKIFY_BIN:-$HOME/Code/dkify/.dk/.venv/bin/dkify}"
# macOS ships bash 3.2, which has no associative arrays. Two lookup functions over a
# single newline-delimited table keep this runnable on the stock shell.
REPOS='dk-mcp|'"$HOME"'/Code/dk-mcp|data-kinetic/dk-mcp
dkify|'"$HOME"'/Code/dkify|data-kinetic/dkify
dk-alchemy|'"$HOME"'/Code/dk-alchemy|data-kinetic/dk-alchemy
carbon|'"$HOME"'/Code/data-kinetic-carbon-monorepo|data-kinetic/data-kinetic-carbon-monorepo'

repo_names() { echo "$REPOS" | cut -d'|' -f1; }
repo_dir()   { echo "$REPOS" | awk -F'|' -v n="$1" '$1==n{print $2}'; }
repo_slug()  { echo "$REPOS" | awk -F'|' -v n="$1" '$1==n{print $3}'; }

emit() { printf '%s\t%s\t%s\t%s\t%s\n' "$1" "$2" "$3" "$4" "$5"; }
run()  { [ -z "$ONLY" ] || [ "$ONLY" = "$1" ]; }

# ── D1 · branches fully merged into main but still present locally ────────────
d_stale_branches() {
  for name in $(repo_names); do
    d=$(repo_dir "$name"); [ -d "$d/.git" ] || continue
    git -C "$d" fetch -q origin 2>/dev/null
    while read -r b; do
      [ -n "$b" ] || continue
      [ "$b" = "main" ] && continue
      # A branch still sitting on main's tip is freshly cut, not merged-and-stale.
      [ "$(git -C "$d" rev-parse "$b")" = "$(git -C "$d" rev-parse origin/main)" ] && continue
      # `git cherry` is patch-equivalence, so it sees through a squash-merge.
      n=$(git -C "$d" cherry origin/main "$b" 2>/dev/null | grep -c '^+')
      if [ "$n" = "0" ]; then
        emit low "$name" "stale-branch-$name-$(echo "$b" | tr '/' '-')" \
          "Local branch '$b' is fully merged into main and can be deleted" \
          "git cherry origin/main $b -> 0 unmerged commits"
      fi
    done < <(git -C "$d" branch --format='%(refname:short)' 2>/dev/null)
  done
}

# ── D2 · uncommitted or unpushed work (another session may own it) ────────────
d_uncommitted() {
  for name in $(repo_names); do
    d=$(repo_dir "$name"); [ -d "$d/.git" ] || continue
    dirty=$(git -C "$d" status --porcelain 2>/dev/null | grep -vc '^?? \.cursor/')
    if [ "${dirty:-0}" -gt 0 ]; then
      emit info "$name" "dirty-tree-$name" \
        "Working tree has $dirty uncommitted change(s)" \
        "$(git -C "$d" status --porcelain 2>/dev/null | grep -v '^?? \.cursor/' | head -5 | awk '{print $2}' | tr '\n' ' ')"
    fi
  done
}

# ── D3 · mesh staleness and handoffs that have gone quiet ─────────────────────
d_mesh() {
  [ -x "$DKIFY_BIN" ] || return 0
  out=$(cd "$HOME/Code/dkify" && "$DKIFY_BIN" mesh check 2>/dev/null)
  stale=$(echo "$out" | awk '/^  stale/{$1="";print}' | tr -s ' ')
  exp=$(echo "$out" | awk '/^  expired/{print $2}')
  [ -n "${stale// /}" ] && emit medium mesh "mesh-stale-projects" \
    "Mesh projects have gone quiet and their status is stale" "stale:$stale"
  if [ -n "${exp:-}" ] && [ "$exp" != "0" ]; then
    emit medium mesh "mesh-expired-handoffs" \
      "$exp open handoff(s) have gone quiet — prune or respond" \
      "dkify mesh check -> expired=$exp; fix: dkify mesh prune"
  fi
}

# ── D4 · hosted mesh reachability, endpoint by endpoint ───────────────────────
# The hosted mesh 401'd for a day on a banned User-Agent while auth was fine.
# A detector that only checks one endpoint would have called that healthy.
d_hosted_mesh() {
  python3 - <<'PY' 2>/dev/null
import json,pathlib,urllib.request,urllib.error
p=pathlib.Path.home()/".dk/credentials.json"
if not p.exists(): raise SystemExit(0)
c=json.load(open(p)).get("profiles",{}).get("default")
if not c: raise SystemExit(0)
def emit(*a): print("\t".join(a))
for path,want in [("projects?tag=dk",200),("handoffs",200),("decisions",200),("health",200)]:
    r=urllib.request.Request(f"{c['api_base']}/orgs/{c['org_id']}/mesh/{path}")
    r.add_header("Authorization",f"Bearer {c['token']}"); r.add_header("User-Agent","dkify-fleet-watch/1")
    try:
        with urllib.request.urlopen(r,timeout=20) as x: code=x.status
    except urllib.error.HTTPError as e: code=e.code
    except Exception: code=0
    if code!=want:
        sev="high" if path.startswith("projects") else "low"
        emit(sev,"carbon",f"hosted-mesh-{path.split('?')[0]}",
             f"Hosted mesh GET mesh/{path.split('?')[0]} returns {code}, expected {want}",
             f"{c['api_base']}/orgs/<org>/mesh/{path} -> {code}")
if c.get("expires_at") is None:
    emit("medium","dkify","credential-no-expiry",
         "Stored credential records no expires_at — expiry cannot be checked before use",
         "~/.dk/credentials.json profiles.default.expires_at is null; auth login never populates it")
PY
}

# ── D5 · declared-vs-bound credential drift ───────────────────────────────────
d_secrets() {
  [ -x "$DKIFY_BIN" ] || return 0
  for name in dk-mcp dkify; do
    d=$(repo_dir "$name"); [ -f "$d/.dk/secrets.yaml" ] || continue
    out=$(cd "$d" && "$DKIFY_BIN" secrets check 2>&1)
    # names only — `secrets check` is already [NOLOG]-safe, but keep the excerpt short
    echo "$out" | grep -qiE 'undeclared|legacy|missing' && emit medium "$name" "secrets-drift-$name" \
      "dkify secrets check reports credential drift" "$(echo "$out" | grep -iE 'undeclared|legacy|missing' | head -3 | tr '\n' '; ')"
  done
}

# ── D6 · duplicated alert issues drowning the real ones ───────────────────────
d_alert_noise() {
  for name in $(repo_names); do
    dup=$(gh issue list -R "$(repo_slug "$name")" --state open --limit 100 --json title \
          --jq '[.[].title | select(test("^\\[(WARNING|CRITICAL)\\]"))] | length' 2>/dev/null)
    if [ -n "${dup:-}" ] && [ "$dup" -ge 5 ]; then
      emit medium "$name" "alert-noise-$name" \
        "$dup open auto-filed alert issues — real work is buried" \
        "gh issue list -R $(repo_slug "$name"): $dup titles match ^\\[WARNING|CRITICAL\\]. Suggest dedupe-on-fingerprint before filing."
    fi
  done
}

# ── ledger: report a finding once, and say when it first appeared ─────────────
main() {
  tmp=$(mktemp); trap 'rm -f "$tmp"' EXIT
  {
    run stale_branches && d_stale_branches
    run uncommitted    && d_uncommitted
    run mesh           && d_mesh
    run hosted_mesh    && d_hosted_mesh
    run secrets        && d_secrets
    run alert_noise    && d_alert_noise
  } > "$tmp"

  now=$(date -u +%Y-%m-%dT%H:%M:%SZ); new=0; seen=0
  echo "── fleet-watch $now ──"
  while IFS=$'\t' read -r sev repo slug title evidence; do
    [ -n "${slug:-}" ] || continue
    seen=$((seen+1))
    if grep -qF "	$slug	" "$LEDGER" 2>/dev/null; then
      first=$(grep -F "	$slug	" "$LEDGER" | head -1 | cut -f1)
      printf '  %-6s %-11s %s\n' "$sev" "$repo" "$title"
      printf '         %s(known since %s)\n' "" "$first"
    else
      new=$((new+1))
      printf '  %-6s %-11s %s  [NEW]\n' "$sev" "$repo" "$title"
      printf '         %s\n' "$evidence"
      printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$now" "$slug" "$sev" "$repo" "$title" "$evidence" >> "$LEDGER"
      target=$(repo_slug "$repo")
      if [ "$OPEN_ISSUES" = "1" ] && [ -n "$target" ]; then
        gh issue create -R "$target" \
          --title "watcher: $title" \
          --body "$(printf 'Filed by `fleet-watch.sh` on %s.\n\n**Finding** (`%s`, severity %s)\n\n%s\n\n**Evidence**\n\n```\n%s\n```\n\nThis issue was opened by a detector, not a person. Close it if the detector is wrong — and say so, so the detector can be fixed.\n' "$now" "$slug" "$sev" "$title" "$evidence")" \
          >/dev/null 2>&1 && printf '         -> issue opened in %s\n' "$target"
      fi
    fi
  done < "$tmp"
  echo "  ── $seen finding(s), $new new · ledger: $LEDGER"
  [ "$new" -eq 0 ]
}
main
