"""[FROZN] The frozen wire contracts stay byte-identical. [NOLOG]

Pinned by sha256, not by a git ref: CI checks out a shallow clone without tags, so
`git diff <tag>` cannot run there. A change that needs a new shape ships a NEW schema
version file; it never edits these.
"""
import hashlib
import pathlib
import sys

PINNED = {
    "schemas/dk.execution.v2.json": "152c358de6215b679440c6c861629b8f98230353c5f2db32a4bf63b2ee2d9780",
    "schemas/dk.run.sync.v2.json": "22e717b7c93a5dde73fd169ee3956f4e15ef70acfef3755e48b4c3214fc789ae",
    "schemas/dk.run.v2.json": "5acb2d3e22c65906659172a764770485c9a46484b1d9ee8d557ca9ef38b5c7b7",
    "schemas/dk.routing.v1.json": "b937a5ec5f432a3b0d831a026463d8a80e57ca877dd5c963bce33bbe6766458c",
}

changed = [path for path, digest in PINNED.items()
           if not pathlib.Path(path).is_file()
           or hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest() != digest]
for path in changed:
    print(f"frozen contract changed or missing: {path}")
sys.exit(1 if changed else 0)
