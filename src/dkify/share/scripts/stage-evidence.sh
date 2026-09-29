#!/bin/sh
# dkify stage evidence (DKOSPLAT-77): print the `**Closed by**:` line for a merged PR, from gh.
#
#   stage-evidence.sh <PR>   -> **Closed by**: <sha> · CI <url> · <conclusion> · recorded <UTC> · source: gh
#
# The conclusion is the FIRST run whose conclusion is not success, skipped or neutral; only when
# every run passed is it `success` (so [skipped, failure] records failure). Exit 2, printing nothing
# on stdout, when the PR is not merged, a run is still going, or there are no runs at all: no
# evidence is never evidence. `dkify stage close` refuses a close without a success line.
set -eu
pr=${1:?usage: stage-evidence.sh <PR number>}
sha=$(gh pr view "$pr" --json state,mergeCommit --jq 'select(.state == "MERGED") | .mergeCommit.oid') || { echo "stage-evidence: gh could not read PR $pr" >&2; exit 2; }
[ -n "$sha" ] || { echo "stage-evidence: PR $pr is not merged" >&2; exit 2; }
runs=$(gh run list --commit "$sha" --json url,conclusion,status \
  --jq '.[] | [.status, (.conclusion // ""), .url] | @tsv') || exit 2
[ -n "$runs" ] || { echo "stage-evidence: no CI run on $sha; nothing to record" >&2; exit 2; }
printf '%s\n' "$runs" | awk -F'\t' -v sha="$sha" -v now="$(date -u +%Y-%m-%dT%H:%M:%SZ)" '
  $1 != "completed" { busy = 1 }
  $2 != "success" && $2 != "skipped" && $2 != "neutral" && !bad { bad = $2; url = $3 }
  NR == 1 { first = $3 }
  END {
    if (busy) { print "stage-evidence: CI on " sha " is still running" > "/dev/stderr"; exit 2 }
    printf "**Closed by**: %s · CI %s · %s · recorded %s · source: gh\n", sha, bad ? url : first, bad ? bad : "success", now
  }'
