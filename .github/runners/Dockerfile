# One self-hosted Actions runner, used for one job and thrown away (dk-runner.sh starts it with
# --jitconfig). It carries everything the gate needs without a job-time install: git, gh, Node with
# corepack, uv, jq, python3, make. The official image is minimal; ci.yml needs git (the tests drive real repos) and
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
 && apt-get install -y --no-install-recommends git ca-certificates curl xz-utils \
      jq python3 make unzip \
 && rm -rf /var/lib/apt/lists/*
RUN set -eu; arch="$(dpkg --print-architecture)"; \
    case "$arch" in amd64) sum="$GH_SHA256_AMD64" ;; arm64) sum="$GH_SHA256_ARM64" ;; *) echo "no gh pin for $arch" >&2; exit 1 ;; esac; \
    tarball="gh_${GH_VERSION}_linux_${arch}.tar.gz"; \
    curl -fsSLo "/tmp/$tarball" "https://github.com/cli/cli/releases/download/v${GH_VERSION}/$tarball"; \
    echo "$sum  /tmp/$tarball" | sha256sum -c -; \
    tar -xzf "/tmp/$tarball" -C /tmp; install -m 0755 "/tmp/gh_${GH_VERSION}_linux_${arch}/bin/gh" /usr/local/bin/gh; \
    rm -rf /tmp/gh_*; gh --version
# Node + corepack: the gate runs `corepack enable` and drives pnpm through it, and the official runner image has no
# Node — the pool failed `corepack: command not found` where GitHub-hosted images succeed (2026-11-12). Pinned and
# checksum-verified like gh; bump the version and the sum together.
ARG NODE_VERSION=24.22.3
ARG NODE_SHA256_AMD64=4f2b175a6d53a5c617a80dba2676238a0688cef28c6da4eba35c7d844e66fcfb
RUN set -eu; case "$(dpkg --print-architecture)" in \
      amd64) sum="$NODE_SHA256_AMD64" ;; \
      *) echo "no Node pin for $(dpkg --print-architecture)" >&2; exit 1 ;; esac; \
    tarball="node-v${NODE_VERSION}-linux-x64.tar.xz"; \
    curl -fsSLo "/tmp/$tarball" "https://nodejs.org/dist/v${NODE_VERSION}/$tarball"; \
    echo "$sum  /tmp/$tarball" | sha256sum -c -; \
    tar -xJf "/tmp/$tarball" -C /usr/local --strip-components=1 --no-same-owner; \
    rm -f "/tmp/$tarball"; node --version; corepack --version

# uv: the Python jobs install it via setup-uv, but a job that calls `uv run` itself (the factory, dkify's own gates)
# must not depend on that action. Pinned to the release asset's own sha256.
ARG UV_VERSION=0.13.7
ARG UV_SHA256_AMD64=c5221ff41b7892bfc223543883600125f6a47fe845093e0f5bdff4f359196d83
RUN set -eu; case "$(dpkg --print-architecture)" in \
      amd64) sum="$UV_SHA256_AMD64" ;; \
      *) echo "no uv pin for $(dpkg --print-architecture)" >&2; exit 1 ;; esac; \
    tarball="uv-x86_64-unknown-linux-gnu.tar.gz"; \
    curl -fsSLo "/tmp/$tarball" "https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/$tarball"; \
    echo "$sum  /tmp/$tarball" | sha256sum -c -; \
    tar -xzf "/tmp/$tarball" -C /tmp; \
    install -m 0755 /tmp/uv-x86_64-unknown-linux-gnu/uv /usr/local/bin/uv; \
    install -m 0755 /tmp/uv-x86_64-unknown-linux-gnu/uvx /usr/local/bin/uvx; \
    rm -rf /tmp/uv-*; uv --version
USER runner
