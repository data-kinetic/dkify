"""Stamp a wheel from verified source provenance, never from an execution request."""
from pathlib import Path
import argparse
import json
import re
import subprocess
import tomllib

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--sha', help='Full checkout SHA supplied by the trusted build job')
args = parser.parse_args()
sha = args.sha
if sha is None:
    sha = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    if subprocess.check_output(['git', 'status', '--porcelain', '--untracked-files=no'], cwd=root, text=True).strip():
        raise SystemExit('Refusing to stamp a dirty source checkout; commit or build the reviewed revision')
if not re.fullmatch(r'[a-f0-9]{40}', sha):
    raise SystemExit('A full source commit SHA is required')
# In a checkout, even an explicit build argument must name these source bytes.
if (root / '.git').exists():
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    if sha != actual:
        raise SystemExit('Build SHA does not match the checked out revision')
version = tomllib.loads((root / 'pyproject.toml').read_text())['project']['version']
(root / 'src/dkify/_build.json').write_text(json.dumps({'sha': sha, 'version': version}, sort_keys=True) + '\n')
print(f'Stamped dkify {version} at {sha}')
