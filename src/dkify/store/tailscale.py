"""Wrap `tailscale serve` so this repo's store is reachable on the tailnet."""

from __future__ import annotations

import shutil
import subprocess


class TailscaleError(RuntimeError):
    pass


def tailscale_bin() -> str | None:
    return shutil.which("tailscale")


def serve_background(port: int) -> None:
    binary = tailscale_bin()
    if not binary:
        raise TailscaleError(
            "tailscale CLI not found — install Tailscale, then `dkify store serve --tailscale`"
        )
    result = subprocess.run(
        [binary, "serve", "--bg", str(port)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise TailscaleError(result.stderr.strip() or result.stdout.strip() or "tailscale serve failed")
