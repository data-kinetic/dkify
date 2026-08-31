"""Regenerate the committed JSON Schema files.

    python -m dkify.schemas            # write schemas/ at the repo root
    python -m dkify.schemas --check    # report drift, write nothing

The Python definitions are the source of truth. This only projects them.
"""

from __future__ import annotations

import argparse
import pathlib
import sys

from . import build_all, drift, write_all

DEFAULT_OUT = pathlib.Path(__file__).resolve().parents[3] / "schemas"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=pathlib.Path, default=DEFAULT_OUT)
    ap.add_argument("--check", action="store_true",
                    help="exit 1 if the committed files differ from a fresh build")
    args = ap.parse_args()

    if args.check:
        stale = drift(args.out)
        if stale:
            print(f"[schemas] FAIL — stale or missing: {', '.join(stale)}")
            print("[schemas] regenerate with: python -m dkify.schemas")
            return 1
        print(f"[schemas] OK — {len(build_all())} schemas match the source.")
        return 0

    for path in write_all(args.out):
        print(f"[schemas] wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
