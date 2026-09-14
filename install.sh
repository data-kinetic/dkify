#!/usr/bin/env bash
# Install only an explicitly accepted, immutable release. [NOLOG]
set -euo pipefail
if [ -z "${DKIFY_MANIFEST:-}" ]; then
  echo 'Set DKIFY_MANIFEST to a certified release manifest path or HTTPS URL.' >&2
  echo 'For a pilot, download its checksum-verified wheel and install it with uv tool install.' >&2
  echo 'Developer source installs are explicit: uv tool install --from /path/to/dkify dkify.' >&2
  exit 1
fi
env -u PYTHONPATH -u PYTHONHOME python3 -P - <<'PY'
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
