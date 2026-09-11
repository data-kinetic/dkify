# dkify runner — a sealed, versioned sandbox for the dkify CLI.
#
# Built on every push to `main` by .github/workflows/build-runner.yaml and published to
# GHCR pinned by the 40-char sha (`ghcr.io/data-kinetic/dkify:<sha>`), mirroring the house
# convention every image on this platform follows (DA-15: never a moving tag). The point of
# a per-commit image is that a consumer — CI, an agent worktree, a sandboxed job — runs the
# EXACT bits of one reviewed commit, not whatever happened to be on a laptop.
#
# WHY A WHEEL IS CARRIED, NOT ONLY THE INSTALLED CLI. `dkify tag check` shells out to
# `make`/`mypy`/`pytest` against the CONSUMER's tree and venv (DK_VENV is a make knob,
# .dk/make/common.mk:38) — it cannot be executed against a host-built venv from inside a
# container whose python layout differs. So this image is the *source of truth*: the wheel
# it carries is `pip install`able into the consumer's own venv, giving that host the exact
# pinned dkify. The image is both a runnable CLI (`docker run … dkify …`) and a wheel
# depot (`/dkify/dist/*.whl`).

FROM python:3.12-slim AS build
ARG DKIFY_SOURCE_SHA

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1

# Build context is the dkify repo root. The hatch force-include (templates→dkify/templates,
# schemas→dkify/schemas/exported) is what makes the wheel self-contained — without the
# include, an installed dkify would look for templates beside a repo tree that is not there.
COPY . /build/dkify
WORKDIR /build/dkify
RUN pip install --no-cache-dir build \
 && python scripts/stamp-build.py --sha "$DKIFY_SOURCE_SHA" \
 && python -m build --wheel \
 && mkdir -p /out \
 && cp dist/*.whl /out/

# ── Runtime ────────────────────────────────────────────────────────────────────────────
FROM python:3.12-slim
ARG DKIFY_SOURCE_SHA

ENV PATH="/usr/local/bin:$PATH" PYTHONUNBUFFERED=1

# The sealed CLI, non-editable (install.sh installs non-editable — the wheel mode is the mode
# users get, not the editable one developers develop under). Plus git+make so `dkify tag
# check`'s `make`/`mypy` subprocesses are available inside the sandbox when the consumer
# mounts a tree with a matching venv.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git make \
 && rm -rf /var/lib/apt/lists/*

# Install the exact wheel built above.
COPY --from=build /out /dkify/dist
RUN pip install --no-cache-dir /dkify/dist/*.whl \
 && mkdir -p /opt/dkify \
 && printf 'git:%s\n' "$DKIFY_SOURCE_SHA" > /opt/dkify/runner-pin

# Drop perl from the runtime (same fix as the Gladys image, DA-8/FR-020). The base
# python:3.12-slim carries perl-base + perl-modules-5.40 with three CRITICAL OS-package CVEs
# (CVE-2026-13221, CVE-2026-42496 fix_deferred, CVE-2026-8376), so Trivy fails the build on
# CRITICAL before push. dkify is a Python CLI; it never executes perl. Removing a
# Priority: required package needs --allow-remove-essential; safe because nothing the runner
# does invokes perl. Verified against the built image: `dkify --version` and the wheel install
# both still work, and Trivy exits clean at CRITICAL.
RUN apt-get remove -y --allow-remove-essential perl-base perl-modules-5.40 \
 && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/*

# The wheel depot, for a host that wants the same pinned bits pip-installed into its venv.
# Verify the CLI is the sealed one.
RUN dkify --version

WORKDIR /workspace
ENTRYPOINT ["dkify"]
CMD ["--help"]
