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
#
# First stamp the clean checkout on the host:
#   python scripts/stamp-build.py --sha "$(git rev-parse HEAD)"
# This resolves normal checkouts and worktree pointers before .dockerignore removes
# Git metadata. The builder verifies that exact source digest without needing Git.

FROM python:3.12-slim AS build
ARG DKIFY_SOURCE_SHA

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1

# Build context is the dkify repo root. The hatch force-include (templates→dkify/templates,
# schemas→dkify/schemas/exported) is what makes the wheel self-contained — without the
# include, an installed dkify would look for templates beside a repo tree that is not there.
COPY . /build/dkify
WORKDIR /build/dkify
RUN python scripts/stamp-build.py --verify --sha "$DKIFY_SOURCE_SHA" \
 && pip install --no-cache-dir build \
 && python -m build --wheel \
 && mkdir -p /out \
 && cp dist/*.whl /out/ \
 && python scripts/build-release.py --commands-digest-wheel dist/*.whl > /out/commands-digest.txt

# ── Runtime ────────────────────────────────────────────────────────────────────────────
FROM python:3.12-alpine
ARG DKIFY_SOURCE_SHA

ENV PATH="/usr/local/bin:$PATH" PYTHONUNBUFFERED=1

# The sealed CLI, non-editable (install.sh installs non-editable — the wheel mode is the mode
# users get, not the editable one developers develop under). Plus git+make so `dkify tag
# check`'s `make`/`mypy` subprocesses are available inside the sandbox when the consumer
# mounts a tree with a matching venv.
# Alpine keeps Git's optional Perl helpers separate. Debian's git depends on
# Perl, so removing Perl for a scan also removed Git and broke real execution.
RUN apk add --no-cache bash git make

# Install the exact wheel built above.
COPY --from=build /out /dkify/dist
RUN pip install --no-cache-dir /dkify/dist/*.whl \
 && mkdir -p /opt/dkify \
 && cp /dkify/dist/commands-digest.txt /opt/dkify/commands-digest.txt \
 && chmod 0444 /opt/dkify/commands-digest.txt \
 && printf 'git:%s\n' "$DKIFY_SOURCE_SHA" > /opt/dkify/runner-pin

# The wheel depot, for a host that wants the same pinned bits pip-installed into its venv.
# Verify the CLI is the sealed one.
RUN git --version && make --version && bash --version && dkify --version
RUN python - <<'PY'
import importlib.metadata
import json
import os
import zipfile
from pathlib import Path
import dkify
import dkify.execution.worker
import dkify.execution.server
from dkify.command_bodies import digest
from dkify.scaffold.init import _find_templates_dir
from dkify.execution.resources import trusted_commands_digest, child_environment
import tempfile

sha = os.environ['DKIFY_SOURCE_SHA']
marker = json.loads(Path(dkify.__file__).with_name('_build.json').read_text())
assert marker['sha'] == sha, 'Installed wheel has a different source SHA'
assert marker['version'] == dkify.__version__ == importlib.metadata.version('dkify'), 'Installed version differs from provenance'
assert Path('/opt/dkify/runner-pin').read_text().strip() == f'git:{sha}', 'Worker pin differs from installed wheel'
assert trusted_commands_digest() == digest(_find_templates_dir()), 'Installed commands differ from built wheel digest'
with tempfile.TemporaryDirectory() as directory:
    assert child_environment(Path(directory), {})['DK_TRUSTED_COMMANDS_DIGEST'] == trusted_commands_digest()
wheels = list(Path('/dkify/dist').glob('*.whl'))
assert len(wheels) == 1, 'Runner must carry exactly one wheel'
with zipfile.ZipFile(wheels[0]) as wheel:
    assert json.loads(wheel.read('dkify/_build.json')) == marker, 'Depot wheel differs from installed provenance'
print(f'Verified installed runner and wheel depot: dkify {marker["version"]} git:{sha}')
PY

WORKDIR /workspace
ENTRYPOINT ["dkify"]
CMD ["--help"]
