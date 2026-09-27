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
V230_REPOSITORY = "data-kinetic/dkify"
V230_TAG = "v2.3.0"
V230_CANDIDATE_TITLE = "dkify 2.3.0 candidate"
V230_STABLE_TITLE = "dkify 2.3.0"
V230_TARGET = "main"
V230_ASSETS = {
    "dkify-2.3.0-py3-none-any.whl": "sha256:ca448d1e7a9b1aa0a1f80fd1f27ace388bcb9e28abf85089cee4a6dc1497e96c",
    "dkify-2.3.0.tar.gz": "sha256:b010ec92ab7071a612f9c719bc0a90cd5eea181eef27ba0ae6bc27e3f8593dd3",
    "release.json": "sha256:5afe47c64fff6b15f1602d7e69773aea0d522c90a95e56c74220737f31210d7b",
    "SHA256SUMS": "sha256:d8868a881360f14adb1e2f2749758fa00bdff922f887d7c19fb0e6df80010dd9",
    "standalone-acceptance.json": "sha256:e867e26b620cdfa4c1929fa41609d932415ca931df095f0d5d00ffa39177c415",
}


def _release_view(runner=None):
    runner = runner or subprocess.run
    result = runner(
        [
            "gh", "release", "view", V230_TAG, "--repo", V230_REPOSITORY,
            "--json", "tagName,name,isDraft,isPrerelease,targetCommitish,url,assets",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise ValueError("The v2.3.0 release metadata could not be read")
    try:
        value = json.loads(result.stdout)
    except (TypeError, ValueError):
        raise ValueError("The v2.3.0 release metadata is invalid") from None
    assets = value.get("assets")
    if not isinstance(assets, list):
        raise ValueError("The v2.3.0 release asset inventory is missing")
    observed = {asset.get("name"): asset.get("digest") for asset in assets}
    if len(assets) != len(V230_ASSETS) or observed != V230_ASSETS:
        raise ValueError("The v2.3.0 release assets differ from the certified inventory")
    if (value.get("tagName") != V230_TAG
            or value.get("isDraft") is not False
            or value.get("targetCommitish") != V230_TARGET):
        raise ValueError("The v2.3.0 release identity is not promotable")
    return value


def promote_v230(receipt, runner=None):
    """Change release metadata only, then prove all published assets are unchanged."""
    runner = runner or subprocess.run
    before = _release_view(runner)
    if (before.get("isPrerelease") is not True
            or before.get("name") != V230_CANDIDATE_TITLE):
        raise ValueError("The v2.3.0 release is not the expected candidate")
    result = runner(
        [
            "gh", "release", "edit", V230_TAG, "--repo", V230_REPOSITORY,
            "--prerelease=false", "--title", V230_STABLE_TITLE,
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise ValueError("The v2.3.0 release metadata update failed")
    after = _release_view(runner)
    if (after.get("isPrerelease") is not False
            or after.get("name") != V230_STABLE_TITLE
            or after.get("targetCommitish") != before.get("targetCommitish")
            or after.get("url") != before.get("url")):
        raise ValueError("The v2.3.0 stable metadata readback differs")
    evidence = {
        "schema": "dk.release-promotion.v1",
        "status": "passed",
        "repository": V230_REPOSITORY,
        "tag": V230_TAG,
        "before": {"name": before["name"], "prerelease": True},
        "after": {"name": after["name"], "prerelease": False},
        "target": after["targetCommitish"],
        "url": after["url"],
        "assets": [
            {"name": name, "sha256": digest}
            for name, digest in sorted(V230_ASSETS.items())
        ],
    }
    receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt.write_text(json.dumps(evidence, indent=2) + "\n")
    return evidence


def wheel_commands_digest(wheel_path):
    """Hash command bytes from the built artifact using command_bodies.digest framing."""
    prefix = 'dkify/templates/'
    with zipfile.ZipFile(wheel_path) as wheel:
        names = sorted(name for name in wheel.namelist()
                       if name.startswith(prefix + 'commands/')
                       and name.endswith('.md')
                       and '/' not in name[len(prefix + 'commands/'):])
        if not names or len(names) != len(set(names)):
            raise ValueError('Wheel must contain unique core command bodies')
        result = hashlib.sha256()
        for name in names:
            result.update(name[len(prefix):].encode())
            result.update(b'\0')
            result.update(hashlib.sha256(wheel.read(name)).hexdigest().encode())
            result.update(b'\0')
        return result.hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--commands-digest-wheel', type=Path)
    parser.add_argument('--promote-v230', action='store_true')
    parser.add_argument('--receipt', type=Path)
    args=parser.parse_args()
    if args.commands_digest_wheel:
        if args.output or args.promote_v230 or args.receipt:
            parser.error('--commands-digest-wheel cannot be combined with release operations')
        print(wheel_commands_digest(args.commands_digest_wheel))
        return
    if args.promote_v230:
        if args.output or not args.receipt:
            parser.error('--promote-v230 requires --receipt and cannot build artifacts')
        promote_v230(args.receipt.resolve())
        return
    if not args.output or args.receipt:
        parser.error('--output is required for artifact construction')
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
        for required in ['dkify/templates/commands/dk-specify.md','dkify/store/schema.sql',
                         'dkify/schemas/exported/dk.execution.v1.json','dkify/local_worker.py']:
            archive.getinfo(required)
    (output/'commands-digest.txt').write_text(wheel_commands_digest(wheels[0]) + '\n')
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
