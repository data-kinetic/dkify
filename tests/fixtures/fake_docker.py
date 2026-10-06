"""A fake `docker` CLI for the cleanup tests (DKOSPLAT-103). [NOLOG]

Installed on PATH as `docker` by `tests/acceptance/test_cleanup.py`. It keeps containers and
volumes, with their labels, in a JSON file (`FAKE_DOCKER_STATE`) and appends every call's
argv to `FAKE_DOCKER_LOG`, one JSON list per line, so a test can assert what dkify ran.

Only the calls dkify makes are understood: `ps -aq --no-trunc --filter label=…`,
`volume ls -q --filter label=…`, `inspect`, `volume inspect`, `rm -fv`, `volume rm -f`,
and `run -d --name N --label K=V … IMAGE` for a gate that starts a container.
`FAKE_DOCKER_DOWN=1` answers every call like a CLI with no daemon; `FAKE_DOCKER_FAIL=rm`
makes removals fail the way a daemon refusal does.
"""

import json
import os
import sys
from pathlib import Path

STATE = Path(os.environ["FAKE_DOCKER_STATE"])
LOG = Path(os.environ["FAKE_DOCKER_LOG"])


def load():
    return json.loads(STATE.read_text()) if STATE.exists() else {"containers": {}, "volumes": {}}


def save(state):
    STATE.write_text(json.dumps(state))


def matches(labels, selector):
    key, _, value = selector.partition("=")
    return key in labels and (not _ or labels[key] == value)


def label_filter(args):
    return [a.split("=", 1)[1] for a in args if a.startswith("label=")]


def main(argv):
    with LOG.open("a") as fh:
        fh.write(json.dumps(argv) + "\n")
    if os.environ.get("FAKE_DOCKER_DOWN"):
        sys.stderr.write("Cannot connect to the Docker daemon at unix:///var/run/docker.sock. "
                         "Is the docker daemon running?\n")
        return 1
    state = load()
    if argv[:1] == ["ps"]:
        for cid, c in state["containers"].items():
            if all(matches(c["labels"], s) for s in label_filter(argv)):
                print(cid)
        return 0
    if argv[:2] == ["volume", "ls"]:
        for name, v in state["volumes"].items():
            if all(matches(v["labels"], s) for s in label_filter(argv)):
                print(name)
        return 0
    if argv[:1] == ["inspect"]:
        print(json.dumps([{"Id": cid, "Name": "/" + state["containers"][cid]["name"],
                           "Config": {"Labels": state["containers"][cid]["labels"]}}
                          for cid in argv[1:] if cid in state["containers"]]))
        return 0
    if argv[:2] == ["volume", "inspect"]:
        print(json.dumps([{"Name": n, "Labels": state["volumes"][n]["labels"]}
                          for n in argv[2:] if n in state["volumes"]]))
        return 0
    if argv[:1] == ["rm"] or argv[:2] == ["volume", "rm"]:
        if os.environ.get("FAKE_DOCKER_FAIL") == "rm":
            sys.stderr.write("Error response from daemon: removal of container is already in progress\n")
            return 1
        kind = "volumes" if argv[0] == "volume" else "containers"
        for ident in (a for a in argv[1:] if not a.startswith("-") and a != "rm"):
            state[kind].pop(ident, None)
        save(state)
        return 0
    if argv[:1] == ["run"]:
        labels, name, rest = {}, "", argv[1:]
        while rest and rest[0].startswith("-"):
            flag = rest.pop(0)
            if flag in ("--label", "-l"):
                key, _, value = rest.pop(0).partition("=")
                labels[key] = value
            elif flag == "--name":
                name = rest.pop(0)
        cid = f"c{len(state['containers']) + 100:064d}"[-64:]
        state["containers"][cid] = {"name": name or cid[:12], "labels": labels}
        save(state)
        print(cid)
        return 0
    sys.stderr.write(f"fake docker: unsupported {argv}\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
