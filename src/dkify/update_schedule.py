"""Explicit per-user updater scheduling; never installed by init/upgrade. [NOLOG]"""

from __future__ import annotations

import os
import platform
import plistlib
import subprocess
from pathlib import Path

from dkify.updater import UpdateError, installation_lock


def _launchd(path: Path, content: str, *, enable: bool) -> None:
    """Reconcile a loaded job without bootstrapping it twice or stopping a no-op."""
    domain = f"gui/{os.getuid()}"
    target = domain + "/com.datakinetic.dkify-update"

    def run(*args):
        return subprocess.run(
            ["launchctl", *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )

    loaded = run("print", target).returncode == 0
    previous = path.read_bytes() if path.exists() else None
    desired = content.encode()
    if enable and loaded and previous == desired:
        return
    # Replacing/unloading a job must not kill an updater halfway through promotion.
    with installation_lock(lock_name="update-lock"):
        if loaded and run("bootout", target).returncode:
            raise UpdateError(
                "Scheduler operation failed; existing launchd schedule was retained"
            )
        if not enable:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(desired)
            if run("bootstrap", domain, str(path)).returncode:
                raise UpdateError(
                    "Scheduler operation failed; restoring the prior launchd schedule"
                )
        except (OSError, subprocess.SubprocessError, UpdateError):
            # A rejected replacement must not leave a new plist paired with old state.
            if previous is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(previous)
                if loaded and run("bootstrap", domain, str(path)).returncode:
                    raise UpdateError(
                        "Scheduler replacement failed; prior plist restored but launchd reload failed"
                    ) from None
            raise


def configure(manifest: str, *, enable=False, disable=False):
    if enable and disable:
        raise UpdateError("Choose enable or disable")
    if not manifest or any(c in manifest for c in ("\n", "\r", "\x00")):
        raise UpdateError("Schedule needs an accepted manifest location")
    if not manifest.startswith("https://"):
        manifest = str(Path(manifest).expanduser().resolve())
    executable = str(Path.home() / ".local/bin/dkify")
    args = [executable, "fleet", "upgrade", "--manifest", manifest]
    system = platform.system()
    if system == "Linux":
        root = Path.home() / ".config/systemd/user"
        service = root / "dkify-update.service"
        timer = root / "dkify-update.timer"

        # systemd performs its own escaping and specifier expansion.
        def quote(value):
            return (
                '"'
                + value.replace("\\", "\\\\")
                .replace('"', '\\"')
                .replace("%", "%%")
                .replace("$", "$$")
                + '"'
            )

        files = {
            service: "[Unit]\nDescription=Update dkify from an accepted baseline\n[Service]\nType=oneshot\nExecStart="
            + " ".join(map(quote, args))
            + "\n",
            timer: "[Unit]\nDescription=Check accepted dkify updates daily\n[Timer]\nOnCalendar=daily\nRandomizedDelaySec=1h\nPersistent=true\n[Install]\nWantedBy=timers.target\n",
        }
        commands = (
            [
                ["systemctl", "--user", "daemon-reload"],
                ["systemctl", "--user", "enable", "--now", timer.name],
            ]
            if enable
            else [["systemctl", "--user", "disable", "--now", timer.name]]
        )
    elif system == "Darwin":
        path = Path.home() / "Library/LaunchAgents/com.datakinetic.dkify-update.plist"
        files = {
            path: plistlib.dumps(
                {
                    "Label": "com.datakinetic.dkify-update",
                    "ProgramArguments": args,
                    "StartInterval": 86400,
                    "RunAtLoad": False,
                }
            ).decode()
        }
        commands = (
            [["launchctl", "bootstrap", f"gui/{os.getuid()}", str(path)]]
            if enable
            else [["launchctl", "bootout", f"gui/{os.getuid()}", str(path)]]
        )
    else:
        raise UpdateError(
            "Automatic scheduling supports Linux systemd and macOS launchd"
        )
    if system == "Darwin" and (enable or disable):
        _launchd(path, files[path], enable=enable)
        return {
            "status": "enabled" if enable else "disabled",
            "files": {str(k): v for k, v in files.items()},
        }
    if enable:
        for path, content in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
    if enable or disable:
        for command in commands:
            result = subprocess.run(
                command, capture_output=True, text=True, check=False, timeout=30
            )
            if result.returncode:
                raise UpdateError(
                    "Scheduler operation failed; inspect the user service manager"
                )
    return {
        "status": "enabled" if enable else "disabled" if disable else "preview",
        "files": {str(k): v for k, v in files.items()},
    }
