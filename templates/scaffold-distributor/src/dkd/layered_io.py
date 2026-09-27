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


def read(name, path, *, home=None, project_root=None, cache=True):
    raw = yaml.safe_load(Path(path).read_text()) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: expected mapping")
    selected = mode(raw)
    if selected != "defaults":
        return {k: v for k, v in raw.items() if k != "_dk"}
    machine_path = (Path(home) if home is not None else Path.home()) / ".dk" / f"{name}.yaml"
    machine = yaml.safe_load(machine_path.read_text()) or {} if machine_path.is_file() else {}
    layers = [packaged(name)]
    if cache:
        layers.append(cache_projection(name, path, raw, home=home, project_root=project_root))
    return merge(name, [*layers, machine, raw])[0]


def cache_projection(name, path, raw, *, home=None, project_root=None):
    from .openrouter_cache import projection, read_snapshot
    from .lanes import merge_rosters

    if read_snapshot(home) is None:
        return {}
    root = Path(project_root) if project_root is not None else Path(path).parent.parent
    model_path = root / ".dk/models.yaml"
    if name == "models":
        machine_path = (Path(home) if home is not None else Path.home()) / ".dk/models.yaml"
        machine = yaml.safe_load(machine_path.read_text()) or {} if machine_path.is_file() else {}
        models = merge("models", [packaged("models"), machine, raw])[0]
    else:
        models = read("models", model_path, home=home, cache=False) if model_path.is_file() else {}
    config_path = root / ".dk/config.yaml"
    config = yaml.safe_load(config_path.read_text()) or {} if config_path.is_file() else {}
    block = config.get("distributor") or {}
    dist_path = root / block.get("config_path", ".dk/distributor.yaml")
    dist = yaml.safe_load(dist_path.read_text()) or {} if dist_path.is_file() else {}
    if name == "prices":
        roster, _ = merge_rosters(models.get("models"), dist.get("models"))
        rows = dict(models.get("models", {}))
        for alias, body in roster.items():
            rows[alias] = {**rows.get(alias, {}), "dkd": body}
        models = {"models": rows}
    return projection(name, models, dist.get("providers"), home=home)
