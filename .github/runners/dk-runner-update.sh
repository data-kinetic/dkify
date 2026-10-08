#!/usr/bin/env bash
# Keep the runner image current: build the latest actions/runner release when it changes. Slots
# start every job from dk-runner:latest, so the new image is used from the next job on; nothing
# restarts and no running job is touched. Run daily by dk-runner-update.timer.
set -euo pipefail

latest=$(curl -fsS https://api.github.com/repos/actions/runner/releases/latest | jq -r .tag_name)
latest="${latest#v}"
current=$(docker image inspect dk-runner:latest --format '{{index .Config.Labels "dk.runner.version"}}' 2>/dev/null || true)
if [ "$latest" = "$current" ]; then
  echo "dk-runner-update: $current is current"
  exit 0
fi
docker build -q --build-arg RUNNER_VERSION="$latest" -t "dk-runner:$latest" -t dk-runner:latest /opt/dk-runner >/dev/null
# Older tags go; one still used by a running job's container is kept until the next run.
docker images dk-runner --format '{{.Tag}}' | grep -vx -e latest -e "$latest" \
  | while read -r tag; do docker rmi "dk-runner:$tag" >/dev/null 2>&1 || true; done
echo "dk-runner-update: ${current:-none} -> $latest"
