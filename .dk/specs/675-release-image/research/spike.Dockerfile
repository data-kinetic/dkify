# syntax=docker/dockerfile:1.27.1@sha256:4edf897a3ffa55b89f906fc8cc78afdb3f1834cc9c7083565e611a8a7d5fe99e
# SPIKE EVIDENCE (2026-10-16), not the product: the reproducibility spike of research.md R1, built from
# `git archive f6212585` with build-constraints.txt in the context root. image/Dockerfile (T003) is written from
# this, plus R2's world-writable HOME, the OCI labels of contracts/image.md and image/build-constraints.txt.
ARG PYTHON_IMAGE=python:3.14-slim@sha256:a2b82f3c48559aa0a8446d9af49826b6e2b2016f4cd2afabfe6013ec53729170
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.12.23@sha256:61d393e44e249f2e4b526b6c7ddcecce245946826e608e11c93ad4f5bba55b21

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS os
ARG DEBIAN_SNAPSHOT=20261015T000000Z
ARG SOURCE_DATE_EPOCH
RUN set -eux; \
    apt-get --snapshot "$DEBIAN_SNAPSHOT" update; \
    apt-get --snapshot "$DEBIAN_SNAPSHOT" install -y --no-install-recommends git ca-certificates; \
    rm -rf /var/lib/apt/lists/* /var/cache/apt/* /var/log/apt /var/log/dpkg.log /var/log/alternatives.log /var/cache/ldconfig/aux-cache /var/lib/dpkg/*-old /var/cache/debconf/*-old; \
    groupadd --gid 10001 dkify; useradd --uid 10001 --gid 10001 --create-home --home-dir /home/dkify --shell /bin/bash dkify; \
    rm -f /etc/shadow- /etc/gshadow- /etc/passwd- /etc/group- /var/log/lastlog /var/log/faillog; \
    git config --system --add safe.directory '*'

FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ARG SOURCE_DATE_EPOCH
ARG DKIFY_SOURCE_SHA
ARG DKIFY_REF
ENV UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1
WORKDIR /src
COPY pyproject.toml uv.lock README.md build-constraints.txt ./
COPY src ./src
RUN set -eux; \
    printf '{"sha": "%s", "ref": "%s"}\n' "$DKIFY_SOURCE_SHA" "$DKIFY_REF" > src/dkify/_build.json; \
    uv build --wheel --out-dir /dist --build-constraint build-constraints.txt --require-hashes; \
    uv export --frozen --no-dev --no-emit-project --format requirements-txt -o /dist/requirements.txt

FROM os
ARG SOURCE_DATE_EPOCH
ARG DKIFY_SOURCE_SHA
ARG DKIFY_VERSION
COPY --from=build /dist/dkify-*.whl /dkify/dist/
RUN --mount=type=bind,from=build,source=/dist/requirements.txt,target=/tmp/requirements.txt \
    set -eux; \
    pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check --no-deps --require-hashes -r /tmp/requirements.txt; \
    pip install --no-cache-dir --root-user-action=ignore --disable-pip-version-check --no-deps --no-index /dkify/dist/dkify-*.whl
ENV HOME=/home/dkify
LABEL org.opencontainers.image.source="https://github.com/data-kinetic/dkify" \
      org.opencontainers.image.revision="${DKIFY_SOURCE_SHA}" \
      org.opencontainers.image.version="${DKIFY_VERSION}"
USER 10001:10001
WORKDIR /workspace
ENTRYPOINT ["dkify"]
CMD ["--help"]
