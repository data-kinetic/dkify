#!/bin/sh
# dkify stage evidence (DKOSPLAT-77): print the `**Closed by**:` line for a merged PR, from gh.
#
#   stage-evidence.sh <PR>   -> **Closed by**: <sha> · CI <url> · <conclusion> · recorded <UTC> · source: gh
#
# The conclusion: the FIRST run whose conclusion is not success, skipped or neutral decides
# ([skipped, failure] records failure); otherwise `success` needs at least one real success, and a
# set of skipped/neutral runs records that (all skipped records skipped, never success). A
# conclusion GitHub does not document refuses the whole record, wherever it appears. Exit 2,
# printing nothing on stdout, when the PR is not merged, a run is still going, or there are no
# runs: no evidence is never evidence. `dkify stage close` refuses a close without a success line.
set -eu
pr=${1:?usage: stage-evidence.sh <PR number>}
sha=$(gh pr view "$pr" --json state,mergeCommit --jq 'select(.state == "MERGED") | .mergeCommit.oid') || { echo "stage-evidence: gh could not read PR $pr" >&2; exit 2; }
[ -n "$sha" ] || { echo "stage-evidence: PR $pr is not merged" >&2; exit 2; }
# `gh run list --commit` is not in every gh (a 2.5x host refused it, #886): the REST route is. `{owner}/{repo}` is
# filled from the checkout's remote by gh itself, so this works in a fork too.
runs=$(gh api "repos/{owner}/{repo}/actions/runs?head_sha=$sha&per_page=100" \
  --jq '.workflow_runs[] | select(.event != "dynamic") | [.status, (.conclusion // ""), .html_url] | @tsv') || exit 2  # dynamic: Dependabot Updates, not CI (#773)
[ -n "$runs" ] || { echo "stage-evidence: no CI run on $sha; nothing to record" >&2; exit 2; }
printf '%s\n' "$runs" | awk -F'\t' -v sha="$sha" -v now="$(date -u +%Y-%m-%dT%H:%M:%SZ)" '
  BEGIN { split("success skipped neutral failure cancelled timed_out action_required startup_failure stale", d, " ")
          for (i in d) known[d[i]] = 1 }
  $1 != "completed" { busy = 1 }
  !($2 in known) && !unknown { unknown = ($2 == "" ? "(none)" : $2) }
  $2 != "success" && $2 != "skipped" && $2 != "neutral" && !bad { bad = $2; url = $3 }
  $2 == "success" && !ok { ok = $3 }
  NR == 1 { first = $3; firstc = $2 }
  END {
    if (busy) { print "stage-evidence: CI on " sha " is still running" > "/dev/stderr"; exit 2 }
    if (unknown) { print "stage-evidence: CI conclusion \"" unknown "\" is not one GitHub documents; not recording it" > "/dev/stderr"; exit 2 }
    c = bad ? bad : ok ? "success" : firstc
    printf "**Closed by**: %s · CI %s · %s · recorded %s · source: gh\n", sha, bad ? url : ok ? ok : first, c, now
  }'
