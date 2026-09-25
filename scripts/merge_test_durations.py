"""Fold per-shard `--store-durations` files into `tests/.test-durations.json`.

CI's test jobs write one durations file per (Python version, shard) and, on pushes to main,
upload them as `test-durations-*` artifacts. `--shard` (tests/conftest.py) packs the suite by
these weights, so refresh them when the shard times drift apart:

    gh run download <main-run-id> -R data-kinetic/dkify -p 'test-durations-*' -D /tmp/durations
    python scripts/merge_test_durations.py /tmp/durations

A test measured on several Python versions weighs the mean of its measurements. The result
REPLACES the committed file — a full set of shards covers the whole suite, so tests that no
longer exist drop out. Pass `--update` to merge over the existing entries instead (for a
partial set). Weights only move balance; every test still lands in exactly one shard.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

DEST = Path(__file__).resolve().parent.parent / "tests" / ".test-durations.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sources", nargs="+", type=Path,
                        help="durations JSON files, or directories searched for durations-*.json")
    parser.add_argument("--out", type=Path, default=DEST)
    parser.add_argument("--update", action="store_true",
                        help="merge over the existing file instead of replacing it")
    args = parser.parse_args(argv)

    files = [f for s in args.sources
             for f in (sorted(s.rglob("durations-*.json")) if s.is_dir() else [s])]
    if not files:
        parser.error("no durations files found")

    samples: dict[str, list[float]] = defaultdict(list)
    for f in files:
        for nodeid, seconds in json.loads(f.read_text()).items():
            samples[nodeid].append(float(seconds))

    merged = json.loads(args.out.read_text()) if args.update and args.out.exists() else {}
    merged.update({k: round(sum(v) / len(v), 3) for k, v in samples.items()})
    args.out.write_text(json.dumps(dict(sorted(merged.items())), indent=0) + "\n")
    print(f"{len(files)} file(s) -> {len(merged)} tests, "
          f"{sum(merged.values()):.0f}s total, written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
