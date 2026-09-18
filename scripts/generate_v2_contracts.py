#!/usr/bin/env python3
"""Generate additive v2 contracts without mutating the certified v1 inputs."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

CONTRACTS = ("dk.run.sync", "dk.task-sequence", "dk.execution", "dk.execution.event", "dk.execution.result")
PROTOCOLS = (*CONTRACTS, "dk.run")


def convert(value):
    if isinstance(value, dict): return {key: convert(item) for key, item in value.items()}
    if isinstance(value, list): return [convert(item) for item in value]
    if not isinstance(value, str): return value
    for contract in PROTOCOLS:
        value = value.replace(f"{contract}.v1", f"{contract}.v2")
    value = value.replace(r"^dk\.[a-z][a-z0-9._-]*$", r"^dk-[a-z][a-z0-9-]*$")
    if re.fullmatch(r"dk\.[a-z][a-z0-9-]*", value):
        value = "dk-" + value[3:]
    return value


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directories", nargs="+", type=Path)
    args = parser.parse_args()
    generated = 0
    for directory in args.directories:
        for contract in CONTRACTS:
            source = directory / f"{contract}.v1.json"
            if not source.exists(): continue
            target = directory / f"{contract}.v2.json"
            converted = convert(json.loads(source.read_text()))
            if contract == "dk.execution":
                converted["properties"]["budgetCents"] = {
                    "type": "integer",
                    "minimum": 1,
                    "description": (
                        "Hard per-run spend ceiling selected by the immutable "
                        "execution profile snapshot"
                    ),
                }
            target.write_text(json.dumps(converted, indent=2) + "\n")
            generated += 1
    print(f"generated {generated} v2 contract(s)")


if __name__ == "__main__": main()
