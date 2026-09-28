"""Layered views through the typed resolver; writes/migrations remain explicit. [NOLOG]"""

from pathlib import Path

from dkify.config.types import ConfigError
from dkify.pipeline.retry_policy import packaged_dkd_module


class LayeredConfigError(ConfigError):
    """Explicit layered documents must never degrade to legacy fallback."""


def shared():
    return packaged_dkd_module("layered")


def packaged(name):
    """Hermetic shipped payload: never reads machine, project or cache state."""
    if name in ("models", "prices"):
        return packaged_dkd_module("layered_io").packaged(name)
    if name == "gates":
        import yaml

        from dkify.scaffold.init import _find_templates_dir

        return yaml.safe_load(
            (_find_templates_dir() / "scaffold/gates.yaml").read_text()
        )
    raise ValueError(f"unknown layered document {name!r}")


def packaged_source(name):
    """Stable source identity for explain; models are a Python table, not YAML."""
    from dkify.pipeline.retry_policy import packaged_dkd_path

    if name == "models":
        return packaged_dkd_path("lanes")
    if name == "prices":
        return packaged_dkd_path("layered_io").parent / "defaults/prices.yaml"
    from dkify.scaffold.init import _find_templates_dir

    return _find_templates_dir() / "scaffold/gates.yaml"


def inputs(name, path, raw, env, project_root=None, *, flags=None, cache=True):
    """Return merged raw data and (layer, path, original-key) field origins.

    Identity-bound cache projections sit immediately after packaged defaults.
    Absent/unmarked project files intentionally bypass machine/default inheritance.
    """
    from dkify.config.resolve import _parse

    if "_dk" not in raw:
        return raw, {}
    try:
        selected = shared().mode(raw)
        if selected == "legacy":
            return raw, {}
        paths = [packaged_source(name)]
        layers = [packaged(name)]
        kinds = ["default"]
        if cache and selected == "defaults" and name in ("models", "prices"):
            cached = cache_projection(name, path, raw, env, flags, project_root)
            if cached:
                paths.append(packaged_dkd_module("openrouter_cache").cache_path(env.get("HOME")))
                layers.append(cached)
                kinds.append("cache")
        home = Path(env.get("HOME", str(Path.home()))) / ".dk" / f"{name}.yaml"
        if selected == "defaults" and home.is_file():
            paths.append(home)
            layers.append(_parse(home))
            kinds.append("machine")
        paths.append(path)
        layers.append(raw)
        kinds.append("file")
        data, origins = shared().merge(name, layers)
    except ValueError as exc:
        raise LayeredConfigError(f"{path}: {exc}") from exc
    return data, {
        key: (
            kinds[index],
            paths[index],
            original,
        )
        for key, (index, original) in origins.items()
    }


def cache_projection(name, path, raw, env, flags, project_root):
    """Bind cache to the final typed selection, without consulting cache recursively."""
    from copy import deepcopy
    from dataclasses import replace

    from dkify.config.registry import entry_for
    from dkify.config.resolve import load

    cache = packaged_dkd_module("openrouter_cache")
    if cache.read_snapshot(env.get("HOME")) is None:
        return {}
    root = Path(project_root) if project_root is not None else path.parent.parent
    options = {"env": env, "flags": flags, "collect": True, "_cache": False}
    models = load(".dk/models.yaml", root, _raw=raw if name == "models" else None,
                  **options).data
    config = load(".dk/config.yaml", root, **options)
    selected = config.get("distributor.config_path", ".dk/distributor.yaml")
    entry = replace(entry_for(".dk/distributor.yaml"), rel=str(selected))
    distributor = load(entry, root, **options)
    # Non-layered documents expose overrides through their resolved view; data
    # intentionally stays the validated file payload for existing callers.
    effective = deepcopy(distributor.data)
    for key, value in distributor.resolved.items():
        if value.layer not in ("env", "flag"):
            continue
        cursor = effective
        parts = key.split(".")
        for part in parts[:-1]:
            if not isinstance(cursor.get(part), dict):
                cursor[part] = {}
            cursor = cursor[part]
        cursor[parts[-1]] = value.value
    return cache.projection(name, models, effective.get("providers"), home=env.get("HOME"),
                            distributor_models=effective.get("models"))


def effective(name, project_root=None, **kwargs):
    """Typed effective document. None selects the current directory as config.load does."""
    from dkify.config import load

    return load(f".dk/{name}.yaml", project_root, **kwargs).data


def diff_from_packaged(name, project_root=None):
    """Value diff only; not safe for migration/ownership decisions by itself."""
    value = effective(name, project_root)
    base = packaged(name)
    if name == "gates":
        from dkify.config.registry import GATES_SCHEMA
        from dkify.config.types import Context, Where

        base = GATES_SCHEMA.coerce(
            base, Where(".dk/gates.yaml", ""), Context(project_root=project_root)
        )
        return shared().gate_difference(value, base)
    delta = shared().difference(value, base)
    rebuilt, _ = shared().merge(name, [base, {"_dk": shared().MARKER, **delta}])
    if rebuilt != value:
        return {"_dk": dict(shared().MARKER, inherit="none"), **value}
    return delta


def gate_edit(root, raw, final):
    """Represent an edited effective sequence without materializing inherited rows.

    Order that a name merge cannot express uses the explicit replacement escape hatch.
    Existing reviewer choices remain in the document in either representation.
    """
    import os
    from copy import deepcopy

    from dkify.config.registry import GATES_SCHEMA
    from dkify.config.types import Context, Where

    if "_dk" not in raw or shared().mode(raw) == "none":
        return {**raw, "gates": final}
    path = Path(root) / ".dk/gates.yaml"
    lower, _ = inputs("gates", path, {"_dk": shared().MARKER}, dict(os.environ))
    lower = GATES_SCHEMA.coerce(
        lower, Where(".dk/gates.yaml", ""), Context(project_root=root)
    )
    base = {row["name"]: row for row in lower["gates"]}
    target = {row["name"]: row for row in final}
    prior = {row["name"]: row for row in raw.get("gates", [])}
    patch = [
        {"name": name, "enabled": False}
        for name, row in prior.items()
        if row.get("enabled") is False and name not in base and name not in target
    ]
    for name in base:
        if name not in target:
            patch.append({"name": name, "enabled": False})
    for row in final:
        name = row["name"]
        delta = shared().difference(row, base.get(name, {}))
        retained = {
            key: deepcopy(value)
            for key, value in prior.get(name, {}).items()
            if key != "enabled" and key in row and value == row[key]
        }
        if delta or retained:
            patch.append({"name": name, **retained, **delta})
    candidate = {**raw, "_dk": dict(shared().MARKER), "gates": patch}
    merged, _ = shared().merge("gates", [lower, candidate])
    if [r["name"] for r in merged["gates"]] != [r["name"] for r in final]:
        return {
            **raw,
            "_dk": dict(shared().MARKER, inherit="none"),
            "gates": final,
            "reviewer": merged.get("reviewer"),
        }
    return candidate
