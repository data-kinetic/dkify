# One self-hosted Actions runner, used for one job and thrown away (dk-runner.sh starts it with
# --jitconfig). The official image is minimal; ci.yml needs git (the tests drive real repos) and
# CA certificates (setup-uv downloads uv and Python). Bump RUNNER_VERSION within ~30 days of a
# new actions/runner release, or GitHub stops sending jobs to it.
ARG RUNNER_VERSION=2.337.0
FROM ghcr.io/actions/actions-runner:${RUNNER_VERSION}

USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*
USER runner
