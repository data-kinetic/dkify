# One self-hosted Actions runner, used for one job and thrown away (dk-runner.sh starts it with
# --jitconfig). The official image is minimal; ci.yml needs git (the tests drive real repos) and
# CA certificates (setup-uv downloads uv and Python). RUNNER_VERSION is the floor: on trinity,
# dk-runner-update.sh rebuilds with each new actions/runner release (GitHub stops sending jobs to a
# runner ~30 days behind). gh is pinned and checksum-verified: dk-alchemy-v3's bootstrap and gates
# (repo_labels, ruleset_drift) call it, and the image has no package source for it.
ARG RUNNER_VERSION=2.337.0
FROM ghcr.io/actions/actions-runner:${RUNNER_VERSION}
ARG RUNNER_VERSION
LABEL dk.runner.version=${RUNNER_VERSION}

# gh 2.102.0 (2026-09-30), sha256 from its gh_2.102.0_checksums.txt; bump the three together.
ARG GH_VERSION=2.102.0
ARG GH_SHA256_AMD64=bb766f710eef8ede859c18578c72c327597cd4c8a85b06001b1f3843c6019386
ARG GH_SHA256_ARM64=7862c86c72f43df3a2d93ddde6f473285b4e2af61b494849846827e513ef6484

USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*
RUN set -eu; arch="$(dpkg --print-architecture)"; \
    case "$arch" in amd64) sum="$GH_SHA256_AMD64" ;; arm64) sum="$GH_SHA256_ARM64" ;; *) echo "no gh pin for $arch" >&2; exit 1 ;; esac; \
    tarball="gh_${GH_VERSION}_linux_${arch}.tar.gz"; \
    curl -fsSLo "/tmp/$tarball" "https://github.com/cli/cli/releases/download/v${GH_VERSION}/$tarball"; \
    echo "$sum  /tmp/$tarball" | sha256sum -c -; \
    tar -xzf "/tmp/$tarball" -C /tmp; install -m 0755 "/tmp/gh_${GH_VERSION}_linux_${arch}/bin/gh" /usr/local/bin/gh; \
    rm -rf /tmp/gh_*; gh --version
# corepack + pnpm: the gate runs `corepack enable` as the unprivileged `runner` user, and `/usr/local/bin` is
# root-owned — the symlink step exits 1 with EACCES (seen on trinity-1, 2026-11-12). The shims are created here as
# root, pnpm is pre-activated from the repo's own pin so a job does not download it, and the directories are left
# group-writable for `runner` so a future pin bump still works from inside a job.
ARG PNPM_VERSION=11.28.11
ENV COREPACK_HOME=/usr/local/share/corepack
RUN set -eu; mkdir -p "$COREPACK_HOME"; \
    corepack enable --install-directory /usr/local/bin; \
    corepack prepare "pnpm@${PNPM_VERSION}" --activate; \
    chown -R root:runner /usr/local/bin /usr/local/share/corepack; \
    chmod -R g+w /usr/local/bin /usr/local/share/corepack; \
    pnpm --version

USER runner
