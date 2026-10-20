#!/usr/bin/env bash
# Install, update or remove the self-hosted runner pool on trinity. Run as root from this folder:
#
#   ./install.sh [--slots N]     build the image, install the units, start N slots (default 4)
#   ./install.sh --uninstall     stop and remove every slot (the env file and image are kept)
#
# Re-running it is an update: the image is rebuilt and every slot restarts, which cancels a job in
# progress, so run it while CI is idle.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
slots=4
die() { echo "dk-runner install: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "run as root"
case "${1:-}" in
  --uninstall)
    for unit in $(systemctl list-units --all --plain --no-legend 'dk-runner@*' | awk '{print $1}'); do
      systemctl disable --now "$unit"
    done
    systemctl disable -q --now dk-runner-update.timer 2>/dev/null || true
    rm -f /etc/systemd/system/dk-runner@.service /etc/systemd/system/dk-runner-update.{service,timer}
    systemctl daemon-reload
    echo "dk-runner: slots stopped and removed (kept /etc/dk-runner/env and the dk-runner image)"
    exit 0 ;;
  --slots) slots="${2:?--slots needs a number}" ;;
  "") ;;
  *) die "unknown option: $1" ;;
esac
for cmd in docker jq curl iptables systemctl; do command -v "$cmd" >/dev/null || die "$cmd is required"; done

install -d -m 0755 /opt/dk-runner
install -m 0755 "$here/dk-runner.sh" "$here/dk-runner-net.sh" "$here/dk-runner-update.sh" /opt/dk-runner/
install -m 0644 "$here/Dockerfile" /opt/dk-runner/Dockerfile
install -m 0644 "$here/dk-runner@.service" "$here/dk-runner-update.service" "$here/dk-runner-update.timer" \
  /etc/systemd/system/
# The image: the Dockerfile's version, or newer if actions/runner has released since.
version=$(sed -n 's/^ARG RUNNER_VERSION=//p' "$here/Dockerfile")
docker build -q -t "dk-runner:$version" -t dk-runner:latest /opt/dk-runner >/dev/null
/opt/dk-runner/dk-runner-update.sh
install -d -m 0700 /etc/dk-runner
if [ ! -f /etc/dk-runner/env ]; then
  install -m 0600 /dev/null /etc/dk-runner/env
  cat >/etc/dk-runner/env <<'EOF'
# dk-runner settings (root only). Set ONE token source:
#   DOPPLER_PROJECT / DOPPLER_CONFIG  read GH_RUNNER_TOKEN from Doppler (needs `doppler login` or
#                                     DOPPLER_TOKEN, a service token, set here)
#   GH_RUNNER_TOKEN                   the token itself
# The token is a fine-grained PAT owned by data-kinetic with the org permission
# "Self-hosted runners: read and write" (nothing else).
#DOPPLER_PROJECT=dk-infra
#DOPPLER_CONFIG=prd
#DOPPLER_TOKEN=
#GH_RUNNER_TOKEN=
GH_ORG=data-kinetic
RUNNER_LABELS=trinity
# Dedicate a slot to another repo by giving it its own label (README, "A dedicated slot"):
#RUNNER_LABELS_4=trinity-dkav3
RUNNER_GROUP_ID=1
RUNNER_CPUS=3
RUNNER_MEMORY=8g
EOF
  echo "dk-runner: wrote /etc/dk-runner/env; add the token there, then run this again"
  exit 0
fi
grep -Eq '^(GH_RUNNER_TOKEN|DOPPLER_PROJECT)=.+' /etc/dk-runner/env \
  || die "no token source in /etc/dk-runner/env (GH_RUNNER_TOKEN or DOPPLER_PROJECT)"

cpus_per_slot=$(sed -n 's/^RUNNER_CPUS=//p' /etc/dk-runner/env); cpus_per_slot="${cpus_per_slot:-3}"
[ $(( slots * cpus_per_slot )) -le "$(nproc)" ] \
  || die "$slots slots x $cpus_per_slot cores is more than this host's $(nproc); lower --slots or RUNNER_CPUS"

systemctl daemon-reload
systemctl enable -q --now dk-runner-update.timer
for n in $(seq 1 "$slots"); do systemctl enable -q "dk-runner@$n" && systemctl restart "dk-runner@$n"; done
# Slots above N from an earlier, larger install.
for unit in $(systemctl list-units --all --plain --no-legend 'dk-runner@*' | awk '{print $1}'); do
  n="${unit#dk-runner@}"; n="${n%.service}"
  [ "$n" -le "$slots" ] || systemctl disable -q --now "$unit"
done
echo "dk-runner: $slots slots running. Logs: journalctl -fu 'dk-runner@*'"
