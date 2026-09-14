"""Build immutable pilot/stable artifacts from a clean source revision. [NOLOG]"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args=parser.parse_args()
    output=args.output.resolve()
    if output.exists() and any(output.iterdir()):
        parser.error('Output directory must be empty; release artifacts are never overwritten')
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable,str(ROOT/'scripts/stamp-build.py')],cwd=ROOT,check=True)
    marker=json.loads((ROOT/'src/dkify/_build.json').read_text())
    subprocess.run([sys.executable,'-m','build','--outdir',str(output)],cwd=ROOT,check=True)
    wheels=list(output.glob('*.whl'))
    if len(wheels)!=1: raise ValueError('Expected exactly one release wheel')
    with zipfile.ZipFile(wheels[0]) as archive:
        if json.loads(archive.read('dkify/_build.json')) != marker:
            raise ValueError('Packaged provenance differs from stamped source')
        for required in ['dkify/templates/commands/dk.specify.md','dkify/store/schema.sql',
                         'dkify/schemas/exported/dk.execution.v1.json','dkify/local_worker.py']:
            archive.getinfo(required)
    artifacts=[{'name':p.name,'sha256':'sha256:'+hashlib.sha256(p.read_bytes()).hexdigest()}
               for p in sorted(output.iterdir()) if p.is_file()]
    manifest={'schema':'dk.package-release.v1','status':'candidate',
              'version':marker['version'],'source':marker,'artifacts':artifacts,
              'acceptance':'Not certified. Use the shared Carbon/dkify acceptance baseline for promotion.'}
    (output/'release.json').write_text(json.dumps(manifest,indent=2)+'\n')
    all_files=[*artifacts,{'name':'release.json','sha256':'sha256:'+hashlib.sha256((output/'release.json').read_bytes()).hexdigest()}]
    (output/'SHA256SUMS').write_text(''.join(f'{a["sha256"][7:]}  {a["name"]}\n' for a in all_files))
    print(f'Built {marker["version"]} at {marker["sha"]}; certification remains separate.')


if __name__=='__main__': main()
