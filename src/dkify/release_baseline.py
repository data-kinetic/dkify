"""Compare installed provenance with an explicitly accepted shared release manifest. [NOLOG]"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import urllib.request
from urllib.parse import urlsplit

import dkify
from dkify.config import read_config

SCHEMA = "dk.release-baseline.v1"
REQUIRED_CONTRACTS = {
    "run_sync": "dk.run.sync.v1",
    "task_sequence": "dk.task-sequence.v1",
    "execution_request": "dk.execution.v1",
    "execution_event": "dk.execution.event.v1",
    "execution_result": "dk.execution.result.v1",
}
REQUIRED_ACCEPTANCE = {f"AT{i:02d}" for i in range(1, 16)}
V230_RELEASE = {
    "version": "2.3.0",
    "repository": "https://github.com/data-kinetic/dkify",
    "source_sha": "7d8bddba80529b7e21cec3b29c5e512a1644b786",
    "wheel_name": "dkify-2.3.0-py3-none-any.whl",
    "wheel_sha256": "sha256:ca448d1e7a9b1aa0a1f80fd1f27ace388bcb9e28abf85089cee4a6dc1497e96c",
    "wheel_url": "https://github.com/data-kinetic/dkify/releases/download/v2.3.0/dkify-2.3.0-py3-none-any.whl",
}


class BaselineError(ValueError):
    pass


def _object(value):
    return value if isinstance(value, dict) else {}


def validate_v230_asset(manifest):
    """Bind the accepted 2.3.0 target to the bytes already published on GitHub."""
    source = _object(_object(manifest.get("sources")).get("dkify"))
    artifact = _object(_object(manifest.get("artifacts")).get("dkify_wheel"))
    location = artifact.get("url")
    parsed = urlsplit(location) if isinstance(location, str) else None
    if (source.get("version") != V230_RELEASE["version"]
            or source.get("repository", "").rstrip("/") != V230_RELEASE["repository"]
            or source.get("sha") != V230_RELEASE["source_sha"]
            or location != V230_RELEASE["wheel_url"]
            or parsed is None or Path(parsed.path).name != V230_RELEASE["wheel_name"]
            or artifact.get("sha256") != V230_RELEASE["wheel_sha256"]):
        raise BaselineError("dkify 2.3.0 source and wheel must match the immutable published release")
    return artifact


def validate(manifest):
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA:
        raise BaselineError("Unsupported release baseline schema")
    if manifest.get("status") != "certified":
        raise BaselineError("A candidate baseline cannot be an accepted installation target")
    if not isinstance(manifest.get("id"), str) or not manifest["id"]:
        raise BaselineError("Certified baseline needs an identity")
    for name in ("carbon", "dkify"):
        source = _object(_object(manifest.get("sources")).get(name))
        if (not isinstance(source.get("repository"), str) or not source["repository"]
                or not isinstance(source.get("version"), str) or not source["version"]
                or not isinstance(source.get("sha"), str) or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", source["sha"])
                or not source["sha"].strip("0")):
            raise BaselineError("Certified baseline requires exact source repositories, versions and commit SHAs")
    if manifest["sources"]["dkify"]["version"] == V230_RELEASE["version"]:
        validate_v230_asset(manifest)
    for name in ("api", "runner"):
        digest = _object(_object(manifest.get("images")).get(name)).get("digest")
        if not isinstance(digest, str) or not re.fullmatch(r"(?:[^\s@]+@)?sha256:[0-9a-f]{64}", digest) or not digest.rsplit(":", 1)[-1].strip("0"):
            raise BaselineError("Certified baseline requires immutable API and runner image digests")
    # Schema digests identify RFC8785/JCS canonical JSON, never formatted file bytes.
    for name, version in REQUIRED_CONTRACTS.items():
        contract = _object(_object(manifest.get("contracts")).get(name))
        digest = contract.get("sha256")
        if contract.get("version") != version or not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest) or not digest.removeprefix("sha256:").strip("0"):
            raise BaselineError("Certified baseline requires supported contract versions and exact schema hashes")
    compatibility = _object(manifest.get("compatibility"))
    if (compatibility.get("carbon_api") != "unified-1" or not isinstance(compatibility.get("dkify_contracts"), list)
            or any(not isinstance(item, str) for item in compatibility.get("dkify_contracts", []))
            or not set(REQUIRED_CONTRACTS.values()) <= set(compatibility["dkify_contracts"])):
        raise BaselineError("Baseline compatibility does not include these client contracts")
    acceptance = manifest.get("acceptance")
    if not isinstance(acceptance, list) or any(not isinstance(item, dict) for item in acceptance):
        raise BaselineError("Certified baseline needs acceptance evidence")
    ids = [item.get("id") for item in acceptance]
    if (any(not isinstance(value, str) for value in ids) or len(ids) != len(set(ids))
            or not REQUIRED_ACCEPTANCE <= set(ids)
            or any(item.get("status") != "passed" or not isinstance(item.get("evidence"), list) or not item["evidence"] or not all(item["evidence"]) for item in acceptance)):
        raise BaselineError("All mandatory acceptance scenarios must pass with retained evidence")
    return manifest


def configured_manifest(root):
    return os.environ.get("DK_RELEASE_BASELINE") or _object(read_config(Path(root)).get("fleet")).get("baseline_manifest")


def load(location, *, offline=False):
    if not isinstance(location, str) or not location:
        raise BaselineError("Configure fleet.baseline_manifest or DK_RELEASE_BASELINE, or pass --manifest")
    try:
        parsed = urlsplit(location)
        if parsed.scheme in ("https", "http"):
            if offline:
                raise BaselineError("Offline comparison needs a local accepted manifest")
            if parsed.scheme != "https" or parsed.username or parsed.password or parsed.fragment:
                raise BaselineError("Published baseline URL requires HTTPS without embedded credentials")
            request = urllib.request.Request(location, headers={"User-Agent": f"dkify/{dkify.__version__}"})
            with urllib.request.urlopen(request, timeout=10) as response:
                raw = response.read(2_000_001)
        else:
            raw = Path(location).expanduser().read_bytes()
        if len(raw) > 2_000_000:
            raise BaselineError("Release manifest exceeds the supported size")
        return validate(json.loads(raw))
    except BaselineError:
        raise
    except (OSError, ValueError, TypeError):
        raise BaselineError("Release baseline could not be read or validated") from None


def installed_identity():
    package = Path(dkify.__file__).resolve().parent
    marker = package / "_build.json"
    if marker.is_file() and package.parent.name != "src":
        try:
            data = json.loads(marker.read_text())
            if (not isinstance(data, dict) or data.get("version") != dkify.__version__
                    or not isinstance(data.get("sha"), str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", data["sha"])):
                raise ValueError()
            return {"sha": data["sha"], "version": dkify.__version__, "provenance": "packaged-build", "dirty": False}
        except (OSError, ValueError):
            return {"sha": None, "version": dkify.__version__, "provenance": "invalid-build-marker", "dirty": None}
    root = package.parent.parent
    if package.parent.name == "src" and (root / "pyproject.toml").is_file():
        try:
            sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, check=True, capture_output=True, text=True).stdout.strip()
            dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=normal", "--", "src/dkify", "schemas", "pyproject.toml", "templates"], cwd=root,
                                   check=True, capture_output=True, text=True).stdout.strip()
            if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
                return {"sha": sha, "version": dkify.__version__, "provenance": "editable-source", "dirty": bool(dirty)}
        except (OSError, subprocess.SubprocessError):
            pass
    return {"sha": None, "version": dkify.__version__, "provenance": "unknown", "dirty": None}


def compare(manifest, installed=None):
    manifest = validate(manifest)
    installed = installed if installed is not None else installed_identity()
    expected = manifest["sources"]["dkify"]
    matches = installed.get("sha") == expected["sha"] and installed.get("version") == expected["version"] and installed.get("dirty") is False
    return {"schema": "dk.baseline-check.v1", "baseline_id": manifest["id"], "status": "matched" if matches else "mismatch",
            "installed": installed, "expected": expected, "accepted": True}


def check(root, location=None, *, offline=False):
    try:
        return compare(load(location or configured_manifest(root), offline=offline))
    except BaselineError as exc:
        return {"schema": "dk.baseline-check.v1", "status": "unconfirmed", "accepted": False, "reason": str(exc),
                "installed": installed_identity()}
