#!/usr/bin/env bash
# Runner containers run code from PRs (Copilot's included), so they reach the internet and nothing
# else: not this host, not its other containers (Mission Graph's postgres), not private LANs and
# not the tailnet. Idempotent; run before every slot starts (rules do not survive a reboot).
set -euo pipefail

net="${RUNNER_NETWORK:-dk-runners}"
bridge="br-dkrunners"
subnet="${RUNNER_SUBNET:-172.31.250.0/24}"

docker network inspect "$net" >/dev/null 2>&1 \
  || docker network create --driver bridge --subnet "$subnet" -o com.docker.network.bridge.name="$bridge" "$net" >/dev/null

iptables -nL DOCKER-USER >/dev/null 2>&1 || { echo "dk-runner-net: no DOCKER-USER chain (is Docker on iptables?)" >&2; exit 1; }

rule() {  # rule <chain> <args...>: insert once
  local chain="$1"; shift
  iptables -C "$chain" "$@" 2>/dev/null || iptables -I "$chain" "$@"
}

# Private, link-local and tailnet (CGNAT) ranges: other containers, the LAN, metadata, Tailscale.
for cidr in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10 169.254.0.0/16; do
  rule DOCKER-USER -i "$bridge" -d "$cidr" -j DROP
done
# The host itself (sshd, published ports, anything bound to the bridge address).
rule INPUT -i "$bridge" -j DROP
echo "dk-runner-net: $net ($subnet on $bridge) is internet-only"
