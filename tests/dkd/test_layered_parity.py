"""The installed standalone source and dkify use the same pure merge. [NOLOG]"""

import json
import subprocess
import sys


def test_pure_merge_standalone_without_dkify(tmp_path):
    from dkify.pipeline.retry_policy import packaged_dkd_module, packaged_dkd_path

    module = packaged_dkd_module("layered")
    layers = [
        {
            "gates": [
                {"name": "test", "command": "old"},
                {"name": "jev", "command": "jev"},
            ]
        },
        {
            "_dk": module.MARKER,
            "gates": [
                {"name": "test", "enabled": False},
                {"name": "mine", "command": "mine"},
            ],
            "reviewer": None,
        },
    ]
    script = """import importlib.util, json, sys
sys.path[:] = [p for p in sys.path if "site-packages" not in p and "dkify" not in p]
spec = importlib.util.spec_from_file_location("standalone", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
print(json.dumps(m.merge("gates", json.loads(sys.argv[2])), sort_keys=True))
assert not any(k == "dkify" or k.startswith("dkify.") for k in sys.modules)
"""
    child = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            script,
            str(packaged_dkd_path("layered")),
            json.dumps(layers),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(child.stdout) == json.loads(
        json.dumps(module.merge("gates", layers))
    )
