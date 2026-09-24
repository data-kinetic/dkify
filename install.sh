#!/usr/bin/env bash
# Install only an explicitly accepted, immutable release. [NOLOG]
set -euo pipefail
if [ -z "${DKIFY_MANIFEST:-}" ]; then
  echo 'Set DKIFY_MANIFEST to a certified release manifest path or HTTPS URL.' >&2
  echo 'For a pilot, download its checksum-verified wheel and install it with uv tool install.' >&2
  echo 'Developer source installs are explicit: uv tool install --from /path/to/dkify dkify.' >&2
  exit 1
fi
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
if ! command -v uv >/dev/null 2>&1; then
  echo 'dkify install requires uv.' >&2
  echo 'Install it: https://docs.astral.sh/uv/getting-started/installation/' >&2
  echo 'uv provides the Python 3.11+ this installer needs, without depending on the system one.' >&2
  exit 1
fi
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
