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
  if [ -n "$source" ]; then
    [ -d "$source" ] || die "DKIFY_SOURCE is not a directory: $source"
    git clone --quiet --depth 1 --branch "$ref" "file://$(cd "$source" && pwd)" "$checkout" \
      || die "could not clone ref '$ref' from $source"
  elif command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
    gh repo clone "$DKIFY_REPO" "$checkout" -- --quiet --depth 1 --branch "$ref" \
      || die "could not clone $DKIFY_REPO at '$ref' with gh"
  else
    git clone --quiet --depth 1 --branch "$ref" "https://github.com/$DKIFY_REPO.git" "$checkout" \
      || die "could not clone $DKIFY_REPO at '$ref'. The repository is internal: run 'gh auth login' first."
  fi

  sha="$(git -C "$checkout" rev-parse HEAD)"
  echo "dkify install: building $ref at ${sha:0:12}" >&2
  (cd "$checkout" && env -u PYTHONPATH -u PYTHONHOME \
      uv run --quiet --python 3.12 --no-project python scripts/stamp-build.py --sha "$sha") >&2 \
    || die "could not stamp the build; nothing was installed"
  uv tool install --force --python 3.12 "$checkout" >&2 \
    || die "uv tool install failed; the previous installation, if any, is unchanged"

  echo "Installed dkify from $ref at $sha."
  echo "Run: dkify --version   (uv's tool bin: $(uv tool dir --bin 2>/dev/null || echo "$HOME/.local/bin"))"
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
    result = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise ValueError('Installation verification failed; existing installation retained')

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
except Exception:
    print('Accepted release installation failed; verify manifest, artifact, credentials and acceptance evidence. Existing installation retained.', file=sys.stderr)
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
