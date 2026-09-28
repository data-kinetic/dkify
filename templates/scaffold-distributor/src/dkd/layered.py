"""Pure, explicit document merging shared with dkify. Standard library only. [NOLOG]

Unmarked project documents are replacements. Only the versioned marker opts in.
Origins map stable field paths to (layer index, original field path); callers own I/O.
"""

from copy import deepcopy

MARKER = {"schema": "dk.layered.v1", "mode": "sparse", "inherit": "defaults"}


def mode(document):
    if "_dk" not in document:
        return "legacy"
    marker = document["_dk"]
    if (
        not isinstance(marker, dict)
        or set(marker) != set(MARKER)
        or marker.get("schema") != MARKER["schema"]
        or marker.get("mode") != "sparse"
        or marker.get("inherit") not in ("defaults", "none")
    ):
        raise ValueError("unsupported _dk layered configuration marker")
    return marker["inherit"]


def fields(value, prefix=""):
    if isinstance(value, dict) and value:
        for key, sub in value.items():
            yield from fields(sub, f"{prefix}.{key}" if prefix else str(key))
    else:
        yield prefix, value


def merge(name, layers):
    """Return effective payload and origins for ordered parsed dictionaries.

    Caller supplies packaged, optional cache/machine, and selected project layers.
    Missing project documents must be handled by the caller's legacy behavior.
    """
    result, origins = {}, {}

    def overlay(target, patch, index, prefix="", source_prefix=""):
        for key, value in patch.items():
            if key == "_dk":
                continue
            dest = f"{prefix}.{key}" if prefix else str(key)
            source = f"{source_prefix}.{key}" if source_prefix else str(key)
            if isinstance(value, dict) and isinstance(target.get(key), dict):
                overlay(target[key], value, index, dest, source)
            else:
                target[key] = deepcopy(value)
                for old in list(origins):
                    if old == dest or old.startswith(dest + "."):
                        del origins[old]
                for leaf, _ in fields(value):
                    origins[dest + ("." + leaf if leaf else "")] = (
                        index,
                        source + ("." + leaf if leaf else ""),
                    )

    for index, document in enumerate(layers):
        selected_mode = mode(document)
        # Legacy semantics apply to the selected document, not a machine override.
        if selected_mode == "none" or (index == len(layers) - 1 and selected_mode == "legacy"):
            result, origins = {}, {}
        patch = {k: v for k, v in document.items() if k != "_dk"}
        if name == "gates" and "gates" in patch:
            rows = patch.pop("gates")
            if not isinstance(rows, list):
                raise ValueError("gates must be a sequence")
            seen = set()
            previous = result.get("gates", [])
            by_name = {row["name"]: deepcopy(row) for row in previous}
            for position, row in enumerate(rows):
                if (
                    not isinstance(row, dict)
                    or not isinstance(row.get("name"), str)
                    or not row["name"]
                    or row["name"] in seen
                ):
                    raise ValueError("Gate names must be nonempty and unique in every layer")
                gate_name = row["name"]
                seen.add(gate_name)
                if "enabled" in row and type(row["enabled"]) is not bool:
                    raise ValueError("gate enabled must be boolean")
                if row.get("enabled") is False:
                    by_name.pop(gate_name, None)
                    for old in list(origins):
                        if old.startswith(f"gates.{gate_name}."):
                            del origins[old]
                    origins[f"gates.{gate_name}.enabled"] = (index, f"gates[{position}].enabled")
                    continue
                origins.pop(f"gates.{gate_name}.enabled", None)
                body = {k: v for k, v in row.items() if k != "enabled"}
                overlay(
                    by_name.setdefault(gate_name, {}),
                    body,
                    index,
                    f"gates.{gate_name}",
                    f"gates[{position}]",
                )
            result["gates"] = list(by_name.values())
            origins["gates"] = (index, "gates")
        overlay(result, patch, index)
    return result, origins


def difference(value, base):
    """Value-only diff, NOT a migration or an ownership inference."""
    out = {}
    for key, item in value.items():
        if key not in base:
            out[key] = deepcopy(item)
        elif isinstance(item, dict) and isinstance(base[key], dict):
            nested = difference(item, base[key])
            if nested:
                out[key] = nested
        elif item != base[key]:
            out[key] = deepcopy(item)
    return out


def gate_difference(value, base):
    """Bounded name diff; replacement when a sparse merge cannot retain order."""
    baseline = {row["name"]: row for row in base.get("gates", [])}
    target = {row["name"]: row for row in value.get("gates", [])}
    rows = [{"name": name, "enabled": False} for name in baseline if name not in target]
    for name, row in target.items():
        delta = difference(row, baseline.get(name, {}))
        if delta:
            rows.append({"name": name, **delta})
    other = difference({k: v for k, v in value.items() if k != "gates"}, base)
    candidate = {**other, "gates": rows, "_dk": MARKER}
    merged, _ = merge("gates", [base, candidate])
    if [r["name"] for r in merged.get("gates", [])] != list(target):
        return {**deepcopy(value), "_dk": dict(MARKER, inherit="none")}
    return {**other, **({"gates": rows} if rows else {})}
