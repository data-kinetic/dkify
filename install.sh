#!/usr/bin/env bash
# Install dkify. [NOLOG]
#
# TWO CHANNELS, CHOSEN BY ONE VARIABLE.
#
#   dev (default)  build the tip of a branch — `main` unless DKIFY_REF says otherwise —
#                  stamp it with its commit, and `uv tool install` it. This is what
#                  `| bash` gets while dkify is in development and releases are not
#                  being cut.
#   certified      DKIFY_MANIFEST=<path|https url> installs only an accepted,
#                  immutable release, verified before anything is activated. Unchanged.
#
# The repo is internal, so the one-liner goes through gh's auth:
#
#   gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
#
# WHY THE DEV CHANNEL STAMPS. `_build.json` is generated and gitignored. A plain
# `uv tool install --from <checkout>` carries none, and an unstamped install reports
# `provenance: unknown` with no sha — which `release_baseline.compare()` can never
# match. There is one installed binary per machine, shared by every session on it,
# so an unstamped reinstall downgrades provenance for all of them without a word.
# Stamping a fresh clone costs one command and makes that impossible from here.
#
# The body is functions and the last line calls `main`, so a `curl | bash` that
# is cut off mid-download runs nothing rather than half an installer.
set -euo pipefail

DKIFY_REPO="data-kinetic/dkify"

die() {
  echo "dkify install: $*" >&2
  exit 1
}

require_uv() {
  # uv is how dkify is installed, and it fetches a managed interpreter when the host
  # has none — a macOS system `python3` is 3.9, below this project's 3.11 floor.
  if ! command -v uv >/dev/null 2>&1; then
    echo 'dkify install requires uv.' >&2
    echo 'Install it: https://docs.astral.sh/uv/getting-started/installation/' >&2
    echo 'uv provides the Python 3.11+ this installer needs, without depending on the system one.' >&2
    exit 1
  fi
}

install_dev() {
  require_uv
  command -v git >/dev/null 2>&1 || die "git is required to fetch the source."

  local ref="${DKIFY_REF:-main}" source="${DKIFY_SOURCE:-}" work checkout sha
  work="$(mktemp -d "${TMPDIR:-/tmp}/dkify-install-XXXXXX")"
  # Expanded now, not at exit: `work` is local and gone by the time the trap fires.
  # shellcheck disable=SC2064
  trap "rm -rf '$work'" EXIT
  checkout="$work/dkify"

  # Always a fresh clone, even from a local DKIFY_SOURCE: stamp-build refuses a dirty
  # tree and writes into the checkout it stamps, and neither should happen to yours.
  # A clone also means what gets installed is a commit, which is what the stamp names.
  local url hint="" gh_auth=""
  if [ -n "$source" ]; then
    [ -d "$source" ] || die "DKIFY_SOURCE is not a directory: $source"
    url="file://$(cd "$source" && pwd)"
  else
    url="https://github.com/$DKIFY_REPO.git"
    if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
      gh_auth=1
    else
      hint=" The repository is internal: run 'gh auth login' first."
    fi
  fi
  # A 7-39 character hex ref is tried as a branch, since one could be named that way,
  # but when it fails the likelier cause is an abbreviated commit, which cannot be
  # fetched by name.
  if [[ "$ref" =~ ^[0-9a-f]{7,39}$ ]]; then
    hint="$hint A commit must be given as its full 40-character sha: git rev-parse $ref"
  fi
  fetch_ref "$url" "$ref" "$checkout" "$gh_auth" \
    || die "could not fetch '$ref' from ${source:-$DKIFY_REPO}.$hint"

  sha="$(git -C "$checkout" rev-parse HEAD)"
  echo "dkify install: building $ref at ${sha:0:12}" >&2
  (cd "$checkout" && env -u PYTHONPATH -u PYTHONHOME \
      uv run --quiet --python 3.12 --no-project python scripts/stamp-build.py --sha "$sha") >&2 \
    || die "could not stamp the build; nothing was installed"
  uv tool install --force --python 3.12 "$checkout" >&2 \
    || die "uv tool install failed; the previous installation, if any, is unchanged"

  echo "Installed dkify from $ref at $sha."
  report_path "$(uv tool dir --bin 2>/dev/null || echo "$HOME/.local/bin")"
}

fetch_ref() {
  # A branch or tag is a shallow clone. A full commit sha is a shallow fetch of that one
  # commit, because `git clone --branch` accepts only names — and pinning an exact
  # commit is what you want when re-testing a merge. GitHub serves any reachable
  # commit by sha, as does a local repository over file://.
  #
  # With gh signed in, git borrows gh's token for this one command, so an internal
  # repository needs no separately configured credential helper.
  local url="$1" ref="$2" checkout="$3" gh_auth="$4"
  local -a remote=(git)
  if [ -n "$gh_auth" ]; then
    remote=(git -c credential.helper= -c 'credential.helper=!gh auth git-credential')
  fi
  if [[ "$ref" =~ ^[0-9a-f]{40}$ ]]; then
    git -c init.defaultBranch=dkify-install init --quiet "$checkout" \
      && "${remote[@]}" -C "$checkout" fetch --quiet --depth 1 "$url" "$ref" \
      && git -C "$checkout" checkout --quiet --detach FETCH_HEAD
  else
    "${remote[@]}" clone --quiet --depth 1 --branch "$ref" "$url" "$checkout"
  fi
}

resolved_path() {
  # A best-effort canonical path for $1, or empty when nothing on the host can produce
  # one. `-ef` alone is not enough here (see `report_path`): this is what a genuine
  # difference is confirmed against once the two strings are not already identical.
  # `realpath`, then `readlink -f` (GNU and modern BSD, macOS included), then a Python
  # fallback so a minimal host with neither still resolves correctly.
  local target="$1" out
  if command -v realpath >/dev/null 2>&1; then
    out="$(realpath -- "$target" 2>/dev/null)" && [ -n "$out" ] && { printf '%s\n' "$out"; return; }
  fi
  if command -v readlink >/dev/null 2>&1; then
    out="$(readlink -f -- "$target" 2>/dev/null)" && [ -n "$out" ] && { printf '%s\n' "$out"; return; }
  fi
  if command -v python3 >/dev/null 2>&1; then
    out="$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' \
      "$target" 2>/dev/null)" && [ -n "$out" ] && { printf '%s\n' "$out"; return; }
  fi
}

report_path() {
  # uv installs into one bin directory, but what runs is whatever `dkify` is first on
  # PATH. A stale pip or venv install ahead of it keeps answering, so the new build
  # looks installed while every session still runs the old one. Say so here rather
  # than leaving `dkify --version` to reveal it later.
  #
  # `[ "$found" -ef "$target" ]` used to decide this alone, and gave a false warning for
  # the identical path: `-ef` is unsupported by some shells' `test`, and either side can
  # fail to resolve at the moment this runs (a dangling or not-yet-created uv shim).
  # Equal strings are the same binary without needing `-ef` at all; anything else is
  # compared by resolved path, and only reported apart when that comparison actually
  # differs.
  local bin="$1" found target
  found="$(command -v dkify 2>/dev/null || true)"
  target="$bin/dkify"
  if [ -z "$found" ]; then
    echo "dkify install: $bin is not on PATH, so 'dkify' will not be found." >&2
    echo "  Run 'uv tool update-shell' and open a new shell, or call $bin/dkify directly." >&2
    return
  fi
  if [ "$found" != "$target" ]; then
    local resolved_found resolved_target
    resolved_found="$(resolved_path "$found")"
    resolved_target="$(resolved_path "$target")"
    if [ -z "$resolved_found" ] || [ -z "$resolved_target" ] \
        || [ "$resolved_found" != "$resolved_target" ]; then
      echo "dkify install: 'dkify' on PATH is $found, not the one just installed at $target." >&2
      echo "  Remove $found, or put $bin earlier on PATH." >&2
      return
    fi
  fi
  echo "Run: dkify --version   (uv's tool bin: $bin)"
}

install_certified() {
  require_uv
# `-P` (do not prepend cwd to sys.path) is required here: this script feeds Python on
# stdin from whatever directory the user happens to be in, and a local `hashlib.py` or
# `zipfile.py` would otherwise be imported in preference to the stdlib. `-P` landed in
# 3.11, which is already this project's declared floor (`requires-python = ">=3.11"`).
#
# Do not resolve that interpreter by probing the host. A macOS system `python3` is 3.9
# and rejects `-P` with `Unknown option: -P` and exit 2 — an unreadable failure for a
# supported configuration — and hunting for `python3.12`/`python3.13` on PATH just moves
# the guesswork around. uv is already how dkify is installed (`uv tool install`), and it
# will fetch a managed interpreter when the host has none. Require it and let it answer.
#
# 3.12 matches the runner image (deploy/dkify/Dockerfile), so the installer bootstraps
# under the same minor the sealed CLI is built against.
env -u PYTHONPATH -u PYTHONHOME uv run --python 3.12 --no-project python -P - <<'PY'
import hashlib, json, os, pathlib, re, shutil, subprocess, sys, tempfile, urllib.request, urllib.parse, zipfile

def run(argv):
    # Keep the tail of the child's stderr: "gh release download exited 1" alone does not
    # say whether it was auth, a missing asset, or a network failure.
    result = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors='replace')
    if result.returncode:
        command = ' '.join([pathlib.Path(argv[0]).name, *map(str, argv[1:3])])
        detail = ''.join('\n    ' + line for line in result.stderr.strip().splitlines()[-5:])
        raise ValueError(f'{command} exited {result.returncode}{detail}')

def download(source, target):
    url = urllib.parse.urlsplit(source)
    if not url.scheme:
        shutil.copyfile(pathlib.Path(source).expanduser(), target)
        return
    if url.scheme != 'https' or url.username or url.password or url.fragment:
        raise ValueError('Only local files or credential-free HTTPS release URLs are supported')
    match = re.fullmatch(r'/([^/]+)/([^/]+)/releases/download/([^/]+)/([^/]+)', url.path)
    if url.hostname == 'github.com' and match and shutil.which('gh'):
        owner, repo, tag, filename = match.groups()
        run(['gh', 'release', 'download', tag, '--repo', owner+'/'+repo, '--pattern', filename, '--output', str(target)])
        return
    req = urllib.request.Request(source, headers={'User-Agent':'dkify-release-installer'})
    with urllib.request.urlopen(req, timeout=30) as response:
        if urllib.parse.urlsplit(response.geturl()).scheme != 'https':
            raise ValueError('Release download redirected outside HTTPS')
        with target.open('wb') as out: shutil.copyfileobj(response, out)

try:
    with tempfile.TemporaryDirectory(prefix='dkify-install-') as temporary:
        root = pathlib.Path(temporary)
        manifest_path = root/'accepted.json'
        download(os.environ['DKIFY_MANIFEST'], manifest_path)
        manifest = json.loads(manifest_path.read_text())
        if manifest.get('schema') != 'dk.release-baseline.v1' or manifest.get('status') != 'certified':
            raise ValueError('A certified baseline is required; candidates are not stable updates')
        artifact = manifest['artifacts']['dkify_wheel']
        if not re.fullmatch(r'sha256:[0-9a-f]{64}', artifact['sha256']): raise ValueError('Missing wheel digest')
        filename = pathlib.PurePosixPath(urllib.parse.urlsplit(artifact['url']).path).name
        if not filename.endswith('.whl'): raise ValueError('Expected a wheel artifact')
        wheel = root/filename
        source = artifact['url']
        if not urllib.parse.urlsplit(source).scheme and not pathlib.Path(source).is_absolute():
            if urllib.parse.urlsplit(os.environ['DKIFY_MANIFEST']).scheme:
                raise ValueError('Remote manifests require absolute wheel URLs')
            source = str(pathlib.Path(os.environ['DKIFY_MANIFEST']).expanduser().resolve().parent/source)
        download(source, wheel)
        if 'sha256:'+hashlib.sha256(wheel.read_bytes()).hexdigest() != artifact['sha256']:
            raise ValueError('Wheel checksum mismatch')
        with zipfile.ZipFile(wheel) as archive: marker=json.loads(archive.read('dkify/_build.json'))
        expected=manifest['sources']['dkify']
        if marker['sha'] != expected['sha'] or marker['version'] != expected['version']:
            raise ValueError('Wheel provenance differs from accepted source')
        # Stage bootstrap separately. The packaged validator checks all acceptance
        # and contract evidence before updater atomically activates anything.
        env=root/'bootstrap'
        run([sys.executable,'-m','venv',str(env)])
        python=str(env/'bin/python')
        run([python,'-m','pip','install','--disable-pip-version-check',str(wheel)])
        manifest['artifacts']['dkify_wheel']['url']=str(wheel)
        manifest_path.write_text(json.dumps(manifest))
        run([python,'-P','-c',
             'import json,sys; from dkify.updater import update; update(json.load(open(sys.argv[1])))',str(manifest_path)])
    print('Installed the accepted dkify release. Run ~/.local/bin/dkify --version.')
except Exception as error:
    # Name the check that refused. Nothing here carries a secret: download() rejects
    # URLs with credentials, and urllib's errors carry a status or reason, not the URL.
    print(f'Accepted release installation failed: {type(error).__name__}: {error}', file=sys.stderr)
    print('Verify manifest, artifact, credentials and acceptance evidence. Existing installation retained.', file=sys.stderr)
    sys.exit(1)
PY
}

main() {
  if [ -n "${DKIFY_MANIFEST:-}" ]; then
    install_certified
  else
    install_dev
  fi
}

main "$@"
