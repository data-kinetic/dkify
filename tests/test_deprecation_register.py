"""Removal deadlines are parsed versions, including prereleases. [NOLOG]"""

import subprocess
import sys

from packaging.version import Version

from dkify import __version__
from dkify.deprecations import REGISTER, expired


def test_register_has_required_legacy_surfaces():
    names = {entry.name for entry in REGISTER}
    assert len(names) == len(REGISTER)
    assert {"mesh bold-key reader", "linear config", "plane.spawn_cmd", "refinement legacy digest",
            "pre-3.0 lane aliases", "sibling pack layout", "pack add"} <= names
    assert all(entry.where and entry.note and Version(entry.since) < Version(entry.remove_in)
               for entry in REGISTER)
    assert not expired(__version__)


def test_deadline_handles_prerelease_boundary():
    assert not expired("4.0.0rc1", entries=(REGISTER[-1],))
    assert expired("4.0.0", entries=(REGISTER[-1],))


def test_doctor_checks_cold_import():
    result = subprocess.run([sys.executable, "-c", "from dkify.doctor_checks import DoctorCtx; print(DoctorCtx.__name__)"],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "DoctorCtx"
