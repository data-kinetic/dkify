"""Committed vendored retirement provenance works without historical Git. [NOLOG]"""

import hashlib
import json
import tarfile
from pathlib import Path

from dkify.packs import RETIRED_VENDORED_FILES, VENDORED_TREES


ROOT = Path(__file__).resolve().parents[1]


def test_committed_register_has_safe_schema_and_covers_release_fixtures():
    register = json.loads((ROOT / "src/dkify/packs/retired_vendored.json").read_text())
    assert set(register) <= set(VENDORED_TREES)
    assert "tests/test_commit.py" in register["distributor"]
    for tree, files in register.items():
        assert files
        template = ROOT / "templates" / VENDORED_TREES[tree][0]
        for rel, hashes in files.items():
            path = Path(rel)
            assert not path.is_absolute() and ".." not in path.parts
            if tree != "distributor":
                assert not (template / rel).exists()
            assert hashes == sorted(set(hashes))
            assert all(len(h) == 64 and set(h) <= set("0123456789abcdef") for h in hashes)
            assert set(hashes) <= RETIRED_VENDORED_FILES[tree][rel]

    for version in ("3.0.0rc1", "2.5.1", "2.6.0"):
        archive = ROOT / "tests/fixtures" / f"scaffold-{version}.tar.gz"
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar.getmembers():
                prefix = ".dk/distributor/"
                if not member.name.startswith(prefix) or not member.isfile():
                    continue
                rel = member.name.removeprefix(prefix)
                assert rel in RETIRED_VENDORED_FILES["distributor"], (version, rel)
                blob = tar.extractfile(member).read()
                assert hashlib.sha256(blob).hexdigest() in RETIRED_VENDORED_FILES["distributor"][rel], (version, rel)
