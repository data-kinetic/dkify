"""YAML shells for standalone consumers of the pure merge. [NOLOG]"""

from pathlib import Path

import yaml

from .lanes import DEFAULT_LANES
from .layered import merge, mode


def packaged(name):
    if name == "models":
        from copy import deepcopy

        return {"models": deepcopy(DEFAULT_LANES)}
    if name == "prices":
        return yaml.safe_load((Path(__file__).parent / "defaults/prices.yaml").read_text())
    raise ValueError(name)


def read(name, path):
    raw = yaml.safe_load(Path(path).read_text()) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: expected mapping")
    selected = mode(raw)
    if selected != "defaults":
        return {k: v for k, v in raw.items() if k != "_dk"}
    machine_path = Path.home() / ".dk" / f"{name}.yaml"
    machine = yaml.safe_load(machine_path.read_text()) or {} if machine_path.is_file() else {}
    return merge(name, [packaged(name), machine, raw])[0]
