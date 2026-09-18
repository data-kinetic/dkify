"""Accepted wheel updates with isolated staging and atomic activation. [NOLOG]"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from packaging.version import InvalidVersion, Version

from dkify import release_baseline as baseline


class UpdateError(RuntimeError):
    pass


class UpdateDeferred(UpdateError):
    pass


def home():
    return Path(os.environ.get("DKIFY_UPDATE_HOME", Path.home() / ".local/share/dkify/update")).expanduser()


@contextmanager
def installation_lock(*, shared=False, lock_name="lock"):
    """Managed processes hold a shared lease; promotion requires exclusive access."""
    root = home()
    root.mkdir(parents=True, exist_ok=True)
    with (root / lock_name).open("a") as handle:
        try:
            fcntl.flock(handle, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise UpdateDeferred("A managed run or another update is active; update deferred") from None
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _state():
    path = home() / "state.json"
    if not path.exists():
        return {}
    try:
        state = json.loads(path.read_text())
        if not isinstance(state, dict):
            raise TypeError()
        return state
    except (OSError, ValueError, TypeError):
        raise UpdateError("Update state is unreadable; refusing to replace the installation") from None


def _save(state):
    path = home() / "state.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=2) + "\n")
    temporary.replace(path)


def _run(argv):
    try:
        environment = {key: value for key, value in os.environ.items() if key not in {"PYTHONPATH", "PYTHONHOME"}}
        environment["PYTHONSAFEPATH"] = "1"
        result = subprocess.run([str(x) for x in argv], env=environment, capture_output=True, text=True, timeout=600, check=False)
    except (OSError, subprocess.SubprocessError):
        raise UpdateError("Staged installation command failed; active installation was retained") from None
    if result.returncode:
        # Installer output can contain authenticated index URLs: never echo it.
        raise UpdateError("Staged installation verification failed; active installation was retained")
    return result.stdout


def validate_stable_version(manifest):
    """Certification is necessary but must not opt scheduled updates into previews."""
    try:
        version = Version(manifest["sources"]["dkify"]["version"])
    except (InvalidVersion, KeyError, TypeError):
        raise UpdateError("Accepted update needs a valid stable dkify version") from None
    if version.is_prerelease or version.is_devrelease:
        raise UpdateError("Prerelease and development versions are not stable update targets")
    return version


def _wheel_spec(manifest):
    artifact = manifest.get("artifacts", {}).get("dkify_wheel", {})
    if not isinstance(artifact, dict):
        raise UpdateError("Accepted baseline has no wheel artifact")
    location, digest = artifact.get("url"), artifact.get("sha256")
    if not isinstance(location, str) or not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise UpdateError("Accepted baseline needs artifacts.dkify_wheel.url and sha256")
    parsed = urlsplit(location)
    if parsed.scheme and (parsed.scheme != "https" or parsed.username or parsed.password or parsed.fragment):
        raise UpdateError("Wheel artifact must be a local path or HTTPS URL without credentials")
    filename = Path(parsed.path).name
    if not filename.endswith(".whl"):
        raise UpdateError("Accepted artifact must be a wheel")
    return location, digest.removeprefix("sha256:"), filename


def _download(location, target):
    if urlsplit(location).scheme == "https":
        parsed = urlsplit(location)
        match = re.fullmatch(r"/([^/]+)/([^/]+)/releases/download/([^/]+)/([^/]+)", parsed.path)
        if parsed.hostname == "github.com" and match and shutil.which("gh"):
            owner, repo, tag, filename = match.groups()
            _run(["gh", "release", "download", tag, "--repo", owner + "/" + repo,
                  "--pattern", filename, "--output", str(target)])
            return
        request = urllib.request.Request(location, headers={"User-Agent": "dkify-updater"})
        with urllib.request.urlopen(request, timeout=30) as source, target.open("wb") as dest:
            if urlsplit(source.geturl()).scheme != "https":
                raise UpdateError("Wheel download redirected outside HTTPS")
            shutil.copyfileobj(source, dest)
    else:
        shutil.copyfile(Path(location).expanduser(), target)


def _verify_wheel(path, manifest):
    try:
        with zipfile.ZipFile(path) as archive:
            marker = json.loads(archive.read("dkify/_build.json"))
        expected = manifest["sources"]["dkify"]
        if marker.get("sha") != expected["sha"] or marker.get("version") != expected["version"]:
            raise ValueError()
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        raise UpdateError("Wheel provenance does not match the accepted baseline") from None


def _extras(state, requested):
    extras = list(requested) if requested is not None else state.get("extras", ["runtime"])
    if not isinstance(extras, list) or any(not isinstance(x, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", x) for x in extras):
        raise UpdateError("Invalid installation extras")
    return sorted(set(extras))


def _link(target, link):
    temporary = link.with_name(link.name + ".next")
    temporary.unlink(missing_ok=True)
    temporary.symlink_to(target)
    temporary.replace(link)


def update(manifest, *, check=False, extras=None, launcher=None):
    """Only an explicitly accepted, hash-verified wheel can become the global binary."""
    baseline.validate(manifest)
    validate_stable_version(manifest)
    location, digest, filename = _wheel_spec(manifest)
    state = _state()
    selected = _extras(state, extras)
    expected = manifest["sources"]["dkify"]
    target_id = digest
    report = {"schema": "dk.update.v1", "baseline_id": manifest["id"], "version": expected["version"],
              "sha": expected["sha"], "extras": selected, "status": "available"}
    if check:
        report["status"] = "current" if state.get("digest") == digest and state.get("extras") == selected and (home() / "current/bin/dkify").exists() else "available"
        return report
    launcher = Path(launcher or state.get("launcher") or Path.home() / ".local/bin/dkify").expanduser().absolute()
    with installation_lock(lock_name="update-lock"):
        state = _state()
        selected = _extras(state, extras)
        report["extras"] = selected
        if state.get("digest") == digest and state.get("extras") == selected and (home() / "current/bin/dkify").exists():
            return {**report, "status": "current"}
        # Do not spend on staging while existing managed work is active. New runs
        # can start during staging; promotion checks the shared lease again.
        with installation_lock():
            pass
        from dkify.launcher_ownership import foreign_claims
        foreign = foreign_claims(launcher)
        if foreign:
            owners = ", ".join(sorted({claim.distribution for claim in foreign}))
            raise UpdateError(
                f"Launcher is owned by a foreign uv tool ({owners}); uninstall it before updating dkify"
            )
        envs = home() / "environments"
        envs.mkdir(exist_ok=True)
        # Unique permanent path: moving a venv after pip runs breaks its shebangs.
        stage = Path(tempfile.mkdtemp(prefix=target_id[:12] + "-", dir=envs))
        try:
            with tempfile.TemporaryDirectory(dir=home()) as temporary:
                wheel = Path(temporary) / filename
                _download(location, wheel)
                if hashlib.sha256(wheel.read_bytes()).hexdigest() != digest:
                    raise UpdateError("Wheel hash differs from the accepted baseline")
                _verify_wheel(wheel, manifest)
                _run([sys.executable, "-m", "venv", stage])
                requirement = str(wheel) + ("[" + ",".join(selected) + "]" if selected else "")
                _run([stage / "bin/python", "-m", "pip", "install", requirement])
            _run([stage / "bin/python", "-m", "pip", "check"])
            identity = json.loads(_run([stage / "bin/python", "-c", "import json; from dkify.release_baseline import installed_identity; print(json.dumps(installed_identity()))"]))
            if baseline.compare(manifest, identity)["status"] != "matched":
                raise UpdateError("Staged package identity does not match the accepted baseline")
            _run([stage / "bin/dkify", "--help"])
            _run([stage / "bin/dkify", "agents", "conformance"])
            if "runtime" in selected:
                _run([stage / "bin/python", "-c", "import sqlalchemy, pandas, psycopg2"])
            launcher.parent.mkdir(parents=True, exist_ok=True)
            current = home() / "current"
            previous = str(current.resolve()) if current.is_symlink() else None
            original = state.get("original_launcher")
            if not state and (launcher.exists() or launcher.is_symlink()):
                backup = home() / "original-launcher"
                # A new managed cycle may follow an external installation. Keep
                # that current install, not the backup from the first-ever cycle.
                # After rollback the launcher already points at this backup;
                # copying it onto itself would destroy the only original.
                if launcher.resolve() != backup.resolve() or not backup.exists():
                    temporary_backup = backup.with_name(backup.name + ".next")
                    temporary_backup.unlink(missing_ok=True)
                    if launcher.is_symlink():
                        temporary_backup.symlink_to(launcher.resolve())
                    else:
                        shutil.copy2(launcher, temporary_backup)
                    temporary_backup.replace(backup)
                original = str(backup)
            new_state = {"digest": digest, "extras": selected, "baseline_id": manifest["id"],
                         "launcher": str(launcher), "environment": str(stage), "previous": state or None,
                         "original_launcher": original}
            with installation_lock():
                try:
                    _link(stage, current)
                    _link(current / "bin/dkify", launcher)
                    _save(new_state)
                except OSError:
                    if previous:
                        _link(previous, current)
                    else:
                        if original:
                            _link(original, launcher)
                        else:
                            launcher.unlink(missing_ok=True)
                        current.unlink(missing_ok=True)
                    raise
            return {**report, "status": "updated", "launcher": str(launcher)}
        except Exception:
            # If rollback itself failed, retain the target of any active link.
            # An error must never turn a still-usable activated environment into
            # a dangling launcher by deleting it during cleanup.
            if (home() / "current").resolve() != stage:
                shutil.rmtree(stage, ignore_errors=True)
            raise


def rollback():
    with installation_lock(lock_name="update-lock"):
        return _rollback()


def _rollback():
    with installation_lock():
        state = _state()
        if not state:
            raise UpdateError("No managed update to roll back")
        previous = state.get("previous")
        launcher = Path(state["launcher"])
        managed = home() / "current/bin/dkify"
        if launcher.exists() or launcher.is_symlink():
            try:
                if launcher.resolve() != managed.resolve():
                    raise UpdateError(
                        "Launcher ownership changed outside dkify; rollback refuses to adopt or overwrite it"
                    )
            except OSError as exc:
                raise UpdateError("Launcher ownership cannot be verified") from exc
        if previous:
            environment = Path(previous["environment"])
            if not (environment / "bin/dkify").exists():
                raise UpdateError("Previous environment is unavailable")
            try:
                _link(environment, home() / "current")
                _save(previous)
            except OSError:
                _link(state["environment"], home() / "current")
                raise
        elif state.get("original_launcher"):
            try:
                _link(state["original_launcher"], launcher)
                _save({})
                (home() / "current").unlink(missing_ok=True)
            except OSError:
                _link(home() / "current/bin/dkify", launcher)
                raise
        else:
            raise UpdateError("No previous installation is available")
        return {"schema": "dk.update.v1", "status": "rolled-back"}


def prepare_artifact(manifest, wheel: Path, *, url=None):
    """Attach actual wheel provenance/hash; never create or upgrade acceptance evidence."""
    baseline.validate(manifest)
    validate_stable_version(manifest)
    wheel = Path(wheel).expanduser().resolve()
    _verify_wheel(wheel, manifest)
    artifact = {"url": url or str(wheel), "sha256": "sha256:" + hashlib.sha256(wheel.read_bytes()).hexdigest()}
    enriched = json.loads(json.dumps(manifest))
    enriched.setdefault("artifacts", {})["dkify_wheel"] = artifact
    _wheel_spec(enriched)
    return enriched
