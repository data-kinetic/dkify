# syntax=docker/dockerfile:1.27.1@sha256:4edf897a3ffa55b89f906fc8cc78afdb3f1834cc9c7083565e611a8a7d5fe99e
# The dkify release image (contracts/image.md). Build it only through scripts/release_image.py: it supplies the
# build context (git archive of one commit), SOURCE_DATE_EPOCH and the DKIFY_* arguments, and checks that two
# cacheless builds give the same digest. Every input is pinned (containers/dkify/README.md says how to move each one) and no
# timestamp comes from the build host, so the digest depends on the commit alone.
ARG PYTHON_IMAGE=python:3.14-slim@sha256:a2b82f3c48559aa0a8446d9af49826b6e2b2016f4cd2afabfe6013ec53729170
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.12.23@sha256:61d393e44e249f2e4b526b6c7ddcecce245946826e608e11c93ad4f5bba55b21

FROM ${UV_IMAGE} AS uv

# OS layer: git and CA certificates from a dated Debian snapshot, and the unprivileged user.
FROM ${PYTHON_IMAGE} AS os
ARG DEBIAN_SNAPSHOT=20261015T000000Z
# useradd writes the shadow date from SOURCE_DATE_EPOCH, so the stage must declare it.
ARG SOURCE_DATE_EPOCH
# A fixed archive eventually outlives Valid-Until. Ignore only freshness for this query;
# snapshot selection, Release signatures and package hashes remain mandatory.
RUN set -eux; \
    apt-get --snapshot "$DEBIAN_SNAPSHOT" update -o Acquire::Check-Valid-Until=false; \
    apt-get --snapshot "$DEBIAN_SNAPSHOT" install -y --no-install-recommends git ca-certificates; \
    rm -rf /var/lib/apt/lists/* /var/cache/apt/* /var/log/apt /var/log/dpkg.log /var/log/alternatives.log /var/cache/ldconfig/aux-cache /var/lib/dpkg/*-old /var/cache/debconf/*-old; \
    groupadd --gid 10001 dkify; \
    useradd --uid 10001 --gid 10001 --create-home --home-dir /home/dkify --shell /bin/bash dkify; \
    chmod 1777 /home/dkify; \
    rm -f /etc/shadow- /etc/gshadow- /etc/passwd- /etc/group- /var/log/lastlog /var/log/faillog; \
    git config --system --add safe.directory '*'

# Build layer: the wheel from the tag's tracked files, and the hash-checked runtime requirements.
FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ARG SOURCE_DATE_EPOCH
ARG DKIFY_SOURCE_SHA
ARG DKIFY_REF
ENV UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1
WORKDIR /src
COPY pyproject.toml uv.lock README.md ./
COPY LICENSE NOTICE LICENSING.md THIRD_PARTY_NOTICES.md REUSE.toml ./
COPY LICENSES ./LICENSES
COPY containers/dkify/build-constraints.txt ./containers/dkify/build-constraints.txt
COPY src ./src
RUN set -eux; \
    printf '{"sha": "%s", "ref": "%s"}\n' "$DKIFY_SOURCE_SHA" "$DKIFY_REF" > src/dkify/_build.json; \
    uv build --wheel --out-dir /dist --build-constraint containers/dkify/build-constraints.txt --require-hashes; \
    uv export --frozen --no-dev --no-emit-project --format requirements-txt -o /dist/requirements.txt

# Final image. pip installs into the system site-packages (uv writes a timestamped uv_cache.json for local wheels
# and a venv gets timestamp-mode bytecode); with SOURCE_DATE_EPOCH set, bytecode is checked-hash.
FROM os
ARG SOURCE_DATE_EPOCH
ARG DKIFY_SOURCE_SHA
ARG DKIFY_VERSION
ARG DKIFY_CREATED
COPY --from=build /dist/dkify-*.whl /dkify/dist/
COPY --from=build /src/LICENSE /src/NOTICE /src/LICENSING.md /src/THIRD_PARTY_NOTICES.md /src/REUSE.toml /usr/share/doc/dkify/
COPY --from=build /src/LICENSES /usr/share/doc/dkify/LICENSES
RUN --mount=type=bind,from=build,source=/dist/requirements.txt,target=/tmp/requirements.txt \
    set -eux; \
    pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check --no-deps --require-hashes -r /tmp/requirements.txt; \
    pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check --no-deps --no-index /dkify/dist/dkify-*.whl
ENV HOME=/home/dkify
LABEL org.opencontainers.image.source="https://github.com/data-kinetic/dkify" \
      org.opencontainers.image.revision="${DKIFY_SOURCE_SHA}" \
      org.opencontainers.image.version="${DKIFY_VERSION}" \
      org.opencontainers.image.created="${DKIFY_CREATED}" \
      org.opencontainers.image.title="dkify" \
      org.opencontainers.image.description="dkify: spec-driven development harness — the agent does the work, dkify reports and verifies." \
      org.opencontainers.image.licenses="Apache-2.0 AND MIT-0" \
      org.opencontainers.image.url="https://github.com/data-kinetic/dkify" \
      org.opencontainers.image.documentation="https://github.com/data-kinetic/dkify/blob/main/containers/dkify/README.md"
USER 10001:10001
WORKDIR /workspace
ENTRYPOINT ["dkify"]
CMD ["--help"]
