"""Release bootstrap refuses mutable/uncertified inputs before installation. [NOLOG]"""
from pathlib import Path
import json
import os
import subprocess

SCRIPT=Path(__file__).resolve().parents[1]/'install.sh'


def test_installer_requires_explicit_accepted_manifest(tmp_path):
    env={**os.environ};env.pop('DKIFY_MANIFEST',None)
    result=subprocess.run(['bash',str(SCRIPT)],cwd=tmp_path,env=env,text=True,capture_output=True)
    assert result.returncode==1
    assert 'certified release manifest' in result.stderr
    assert not list(tmp_path.iterdir())


def test_candidate_refused_before_wheel_or_installer(tmp_path):
    manifest=tmp_path/'candidate.json'
    manifest.write_text(json.dumps({'schema':'dk.release-baseline.v1','status':'candidate'}))
    result=subprocess.run(['bash',str(SCRIPT)],cwd=tmp_path,
            env={**os.environ,'DKIFY_MANIFEST':str(manifest),'TMPDIR':str(tmp_path)},text=True,capture_output=True)
    assert result.returncode==1
    assert 'Existing installation retained' in result.stderr
    assert list(tmp_path.iterdir())==[manifest]


def test_installer_refuses_wrong_wheel_digest_before_execution(tmp_path):
    wheel=tmp_path/'dkify-2.2.0-py3-none-any.whl'
    wheel.write_bytes(b'not executable')
    manifest=tmp_path/'accepted.json'
    manifest.write_text(json.dumps({'schema':'dk.release-baseline.v1','status':'certified',
        'artifacts':{'dkify_wheel':{'url':str(wheel),'sha256':'sha256:'+'0'*64}}}))
    result=subprocess.run(['bash',str(SCRIPT)],cwd=tmp_path,
        env={**os.environ,'DKIFY_MANIFEST':str(manifest),'TMPDIR':str(tmp_path)},text=True,capture_output=True)
    assert result.returncode==1
    assert 'Existing installation retained' in result.stderr
    assert len(list(tmp_path.iterdir()))==2
