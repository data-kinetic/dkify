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
carbon|'"$HOME"'/Code/data-kinetic-carbon-monorepo|data-kinetic/data-kinetic-carbon-monorepo
dk-data|'"$HOME"'/Code/dk-data|data-kinetic-research/dk-data
vertex-explore|'"$HOME"'/Code/vertex-exploration|data-kinetic-projects/vertex-exploration
ship-it-2.0|'"$HOME"'/Code/ship-it-2.0|data-kinetic/ship-it-2.0'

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


# ── D7 · mesh cutover drift ───────────────────────────────────────────────────
# After the move to the hosted mesh, a repo left on the filesystem backend still
# accepts every publish and reports success — into an archive nobody reads. It goes
# silently invisible to the fleet. Same for a wrong `tag`: dk-mcp enrolled under
# `default` during the cutover and was isolated from all ten peers while looking fine.
d_mesh_drift() {
  ENROLLED=$(python3 -c "
import json,pathlib,urllib.request
p=pathlib.Path.home()/'.dk/credentials.json'
if p.exists():
    c=json.load(open(p))['profiles']['default']
    r=urllib.request.Request(f\"{c['api_base']}/orgs/{c['org_id']}/mesh/projects?tag=dk\")
    r.add_header('Authorization',f\"Bearer {c['token']}\"); r.add_header('User-Agent','dkify-fleet-watch/1')
    print(' '.join(x['name'] for x in json.load(urllib.request.urlopen(r,timeout=20))))
" 2>/dev/null)
  for name in $(repo_names); do
    d=$(repo_dir "$name"); [ -f "$d/.dk/config.yaml" ] || continue
    read -r mode tag ro <<EOF
$(python3 -c "
import yaml
m=(yaml.safe_load(open('$d/.dk/config.yaml')) or {}).get('mesh') or {}
print(m.get('mode','?'), m.get('tag','?'), m.get('read_only',False))" 2>/dev/null)
EOF
    [ "${mode:-?}" = "?" ] && continue
    if [ "$mode" = "off" ]; then
      # `off` is a legitimate opt-out — UNLESS the project is enrolled in the hosted
      # mesh, in which case peers see a row that this checkout will never update again.
      case " $ENROLLED " in
        *" $name "*)
          emit high "$name" "mesh-off-but-enrolled-$name" \
            "Mesh is 'off' locally but '$name' is enrolled in the hosted mesh" \
            "Peers see a row that this checkout can no longer update. Its status will silently rot." ;;
      esac
      continue
    fi
    if [ "$mode" != "on-http" ]; then
      emit high "$name" "mesh-mode-drift-$name" \
        "Mesh mode is '$mode', not 'on-http' — publishes go to the archive, not the fleet" \
        "The fleet cut over to the hosted mesh; this repo still writes to a filesystem backend."
    fi
    if [ "$mode" = "on-http" ] && [ "$tag" != "dk" ]; then
      emit high "$name" "mesh-tag-drift-$name" \
        "Mesh tag is '$tag', not 'dk' — this repo is isolated from every peer" \
        "Enrolled under a different tag; mesh status will look healthy and show nobody."
    fi
  done
}

# ── D8 · the offline queue is a silent coordination outage ────────────────────
# A queued handoff looks like a success to the sender and never arrives for the
# recipient. Depth is the only signal that cross-project coordination has stopped.
d_mesh_queue() {
  org=$(python3 -c "
import json,pathlib
p=pathlib.Path.home()/'.dk/credentials.json'
print(json.load(open(p))['profiles']['default']['org_id'] if p.exists() else '')" 2>/dev/null)
  [ -n "$org" ] || return 0
  q="$HOME/.dk/mesh-queue/$org"
  [ -d "$q" ] || return 0
  n=$(ls -1 "$q"/*.json 2>/dev/null | wc -l | tr -d ' ')
  if [ "${n:-0}" -gt 0 ]; then
    emit high mesh "mesh-queue-pending" \
      "$n mesh write(s) stuck in the offline queue — senders think they succeeded" \
      "$q holds $n record(s). \`dkify mesh sync\` drains it; if it drains 0, the endpoint is rejecting."
  fi
}

# ── D9 · two checkouts, one mesh identity ─────────────────────────────────────
d_name_collision() {
  find "$HOME/Code" -maxdepth 3 -name config.yaml -path "*/.dk/*" 2>/dev/null \
    | while read -r c; do
        python3 -c "
import yaml,sys
d=yaml.safe_load(open('$c')) or {}
m=d.get('mesh') or {}
n=(d.get('project') or {}).get('name') or d.get('name')
if n and m.get('mode') not in (None,'off') and not m.get('read_only'):
    print(n, '$c')" 2>/dev/null
      done | sort | awk '{c[$1]=c[$1]" "$2; n[$1]++} END {for (k in n) if (n[k]>1) print k, c[k]}' \
    | while read -r nm paths; do
        emit medium mesh "mesh-name-collision-$nm" \
          "Two writable checkouts both publish as '$nm' — last write wins" \
          "$paths — set one to read-only with \`dkify mesh init --read-only\`."
      done
}


# ── D10 · is the ONE globally-installed dkify current with GitHub? ────────────
# Every repo but the dkify checkout resolves `dkify` from ~/.local/bin, a uv tool
# install of a LOCAL DIRECTORY. `--version` cannot answer this: it reads pyproject,
# which moves on a release and not on a commit. On 2026-09-10 that binary sat a full
# minor behind — no User-Agent pin, no secrets.py, no `mesh migrate` at all — while
# reporting a version that looked perfectly fine. So compare commits and content.
d_dkify_version() {
  repo="$HOME/Code/dkify"
  [ -d "$repo/.git" ] || return 0
  git -C "$repo" fetch -q origin 2>/dev/null
  behind=$(git -C "$repo" rev-list --count HEAD..origin/main 2>/dev/null || echo 0)
  if [ "${behind:-0}" -gt 0 ]; then
    emit medium dkify "dkify-checkout-behind" \
      "The dkify checkout is $behind commit(s) behind origin/main" \
      "$repo — everything installed from it is that far behind GitHub. Fix: .dk/scripts/bash/dkify-self-upgrade.sh"
  fi
  if [ -x "$repo/.dk/scripts/bash/dkify-self-upgrade.sh" ]; then
    if ! "$repo/.dk/scripts/bash/dkify-self-upgrade.sh" --check --quiet >/dev/null 2>&1; then
      emit high dkify "dkify-install-stale" \
        "The globally-installed dkify differs from the checkout — every repo runs the old build" \
        "Content comparison over the shipped package files disagrees. Fix: .dk/scripts/bash/dkify-self-upgrade.sh"
    fi
  fi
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
    run mesh_drift     && d_mesh_drift
    run mesh_queue     && d_mesh_queue
    run name_collision && d_name_collision
    run dkify_version  && d_dkify_version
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
