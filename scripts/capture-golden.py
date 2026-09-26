#!/usr/bin/env python3
"""Explicitly recapture scaffold characterization goldens. [NOLOG]"""

from __future__ import annotations

import argparse
import os
import subprocess
import tempfile
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("surface", choices=("upgrade", "init"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    env = os.environ.copy()
    env["DKIFY_CAPTURE_GOLDEN"] = "1"
    count = int(env.get("GIT_CONFIG_COUNT", "0") or "0")
    env[f"GIT_CONFIG_KEY_{count}"] = "commit.gpgsign"
    env[f"GIT_CONFIG_VALUE_{count}"] = "false"
    env["GIT_CONFIG_COUNT"] = str(count + 1)
    with tempfile.TemporaryDirectory(prefix="dkify-golden-") as update_home:
        env["DKIFY_UPDATE_HOME"] = update_home
        test_file = "tests/test_init_steps.py" if args.surface == "init" else "tests/test_upgrade_steps.py"
        return subprocess.run(
            [str(root / ".dk/.venv/bin/pytest"), "-q", "-p", "no:cacheprovider",
             test_file, "-k", "matches_golden"],
            cwd=root, env=env, check=False,
        ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
