#!/usr/bin/env bash
# One runner slot: ask GitHub for a just-in-time (single-job) runner, run it in a fresh container,
# remove its registration, repeat. systemd runs one copy per slot (dk-runner@<n>.service).
#
#   dk-runner.sh <slot>
#
# Settings come from /etc/dk-runner/env (see install.sh). The token needs the org permission
# "Self-hosted runners: read and write" (fine-grained PAT) and is read from Doppler when
# DOPPLER_PROJECT is set, else from GH_RUNNER_TOKEN.
set -euo pipefail

slot="${1:?usage: dk-runner.sh <slot>}"
: "${GH_ORG:=data-kinetic}"
: "${RUNNER_LABELS:=trinity}"
# A slot can carry its own labels: RUNNER_LABELS_4=trinity-dkav3 dedicates slot 4 to the repo that asks for that
# label (dk-alchemy-v3, CI_RUNNER=trinity-dkav3); dkify's `trinity` jobs never land there.
labels_for_slot="RUNNER_LABELS_$slot"
RUNNER_LABELS="${!labels_for_slot:-$RUNNER_LABELS}"
: "${RUNNER_GROUP_ID:=1}"
: "${RUNNER_IMAGE:=dk-runner:latest}"
: "${RUNNER_CPUS:=3}"
: "${RUNNER_MEMORY:=8g}"
: "${RUNNER_NETWORK:=dk-runners}"
: "${RUNNER_TMPFS:=4g}"
api="https://api.github.com/orgs/$GH_ORG/actions/runners"
# Each slot owns its own cores, so `pytest -n auto` sees RUNNER_CPUS of them (a --cpus quota would
# still show every core) and slots never compete: slot 1 = 0..2, slot 2 = 3..5, …
first=$(( (slot - 1) * RUNNER_CPUS ))
cpus="$first-$(( first + RUNNER_CPUS - 1 ))"

token() {
  if [ -n "${DOPPLER_PROJECT:-}" ]; then
    doppler secrets get GH_RUNNER_TOKEN --plain --project "$DOPPLER_PROJECT" --config "${DOPPLER_CONFIG:-prd}"
  else
    printf '%s' "${GH_RUNNER_TOKEN:?set GH_RUNNER_TOKEN or DOPPLER_PROJECT in /etc/dk-runner/env}"
  fi
}

gh_api() {  # gh_api <method> <url> [json]: prints the body, fails on HTTP >= 400
  # The token reaches curl on stdin (-K -), never in argv, where any user on the host can read it with ps.
  printf 'header = "Authorization: Bearer %s"\n' "$(token)" | curl -fsS -K - -X "$1" "$2" \
    -H "Accept: application/vnd.github+json" -H "X-GitHub-Api-Version: 2022-11-28" ${3:+-d "$3"}
}

id=""
fails=0  # containers in a row that died within FAST_FAIL_S: a broken host, not a finished job
: "${FAST_FAIL_S:=30}"
# A stop or restart (systemd TERM) removes this slot's registration, so none is left offline.
trap '[ -z "$id" ] || gh_api DELETE "$api/$id" >/dev/null 2>&1; exit 0' TERM INT

while true; do
  name="trinity-$slot-$(date +%s)"
  labels=$(jq -cn --arg l "$RUNNER_LABELS" '$l | split(",")')
  body=$(jq -cn --arg n "$name" --argjson g "$RUNNER_GROUP_ID" --argjson l "$labels" \
    '{name: $n, runner_group_id: $g, labels: $l, work_folder: "_work"}')
  if ! reply=$(gh_api POST "$api/generate-jitconfig" "$body"); then
    echo "dk-runner[$slot]: could not get a jit config from GitHub; retrying in 60 s" >&2
    sleep 60
    continue
  fi
  id=$(jq -r '.runner.id' <<<"$reply")
  echo "dk-runner[$slot]: $name (runner $id) waiting for a job"
  # The config travels as an env var, so it is not on the host's process list. The job's workspace
  # and /tmp are RAM disks: this suite builds thousands of small files and git repos, and on the
  # overlay filesystem three concurrent jobs took 185 s each against 43 s on tmpfs (measured).
  started=$(date +%s)
  JIT=$(jq -r '.encoded_jit_config' <<<"$reply") docker run --rm --name "dk-runner-$slot" \
    --network "$RUNNER_NETWORK" --cpuset-cpus "$cpus" --memory "$RUNNER_MEMORY" --pids-limit 4096 \
    --security-opt no-new-privileges -e JIT \
    --tmpfs "/tmp:rw,exec,size=$RUNNER_TMPFS,mode=1777" \
    --tmpfs "/home/runner/_work:rw,exec,size=$RUNNER_TMPFS,uid=1001,gid=1001" \
    "$RUNNER_IMAGE" bash -c './run.sh --jitconfig "$JIT"' || echo "dk-runner[$slot]: container exited $?" >&2
  # A jit runner deletes itself after its job; this covers a container that died first.
  gh_api DELETE "$api/$id" >/dev/null 2>&1 || true
  id=""
  # Back off when the host cannot start a container (a full disk, a broken image): every retry costs two
  # GitHub API calls, and at a 2 s pace four slots spent the org's shared rate limit (trinity, 2026-10-07).
  if [ $(( $(date +%s) - started )) -lt "$FAST_FAIL_S" ]; then
    fails=$(( fails + 1 ))
    wait_s=$(( 5 << (fails < 7 ? fails - 1 : 7) ))
    [ "$wait_s" -le 600 ] || wait_s=600
    echo "dk-runner[$slot]: $fails fast failure(s) in a row; next try in ${wait_s} s (df -h /, docker info)" >&2
    sleep "$wait_s"
  else
    fails=0
  fi
done
