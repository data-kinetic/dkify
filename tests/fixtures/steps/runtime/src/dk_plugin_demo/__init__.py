"""The fixture plugin's runtime: one entry point, two kinds, no dependencies.

`<entry> <kind>` with the input mapping as JSON on stdin; the result object is the last stdout
line. `echo` answers with a valid result; `mismatch` prints one its own output schema refuses.
"""

import json
import sys

KINDS = ("echo", "mismatch")


def main() -> int:
    kind = sys.argv[1] if len(sys.argv) > 1 else ""
    if kind not in KINDS:
        print(f"usage: dk-plugin-demo {{{'|'.join(KINDS)}}}", file=sys.stderr)
        return 2
    request = json.loads(sys.stdin.read() or "{}")
    if kind == "echo":
        print(json.dumps({"echoed": str(request.get("text", ""))}))
        return 0
    print(json.dumps({"count": "not an integer"}))
    return 0
