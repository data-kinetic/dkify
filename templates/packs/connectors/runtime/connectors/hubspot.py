# hubspot — the HubSpot Agent CLI transport.
#
# The HubSpot Agent CLI (`~/.hubspot/bin/hubspot`) is the ONLY HubSpot transport
# this repo family uses (constitution: never a forked REST client). This module
# wraps two verbs the organizer harness needs:
#
#   objects create  --type <T> --property k=v ... [--dry-run]
#   associations create --from <from> --to <to> [--label-id N] [--label-category C]
#
# Auth: the CLI reads HUBSPOT_ACCESS_TOKEN if present, else its own OAuth login.
# The constitution demands HUBSPOT_SERVICE_KEY (never a stale inherited
# HUBSPOT_ACCESS_TOKEN). So we scrub HUBSPOT_ACCESS_TOKEN from the child env
# unless the caller explicitly passes a token we chose (the service key).
import json
import os
import shutil
import subprocess
from pathlib import Path

_BIN = Path.home() / ".hubspot" / "bin" / "hubspot"


class HubspotError(RuntimeError):
    """A categorised HubSpot transport failure."""


def _find_bin() -> str:
    if _BIN.exists():
        return str(_BIN)
    found = shutil.which("hubspot")
    if found:
        return found
    raise HubspotError("HubSpot Agent CLI not found. Install via "
                       "curl -fsSL https://api.hubapi.com/hub/cli/backend/hub-cli/latest/install.sh | sh")


def _env(service_key: str | None = None) -> dict:
    """Child env. Never trust an inherited HUBSPOT_ACCESS_TOKEN (constitution)."""
    env = dict(os.environ)
    env.pop("HUBSPOT_ACCESS_TOKEN", None)
    if service_key:
        env["HUBSPOT_ACCESS_TOKEN"] = service_key
    return env


class Hubspot:
    """Thin, deterministic wrapper around the HubSpot Agent CLI.

    All methods are dry-run-safe: pass dry_run=True (default) and nothing is
    created; the returned rc is the CLI's own --dry-run result.
    """

    def __init__(self, bin: str | None = None, service_key: str | None = None):
        self._bin = bin or _find_bin()
        # service_key resolved by the caller (e.g. from HUBSPOT_SERVICE_KEY env or
        # a pack context); None => CLI's own OAuth login path.
        self._key = service_key

    def _run(self, args: list[str], *, dry_run: bool = True) -> tuple[int, str]:
        argv = [self._bin] + args
        if dry_run:
            argv.append("--dry-run")
        try:
            out = subprocess.run(argv, capture_output=True, text=True, timeout=60,
                                 env=_env(self._key))
            return out.returncode, (out.stdout or out.stderr).strip()
        except FileNotFoundError:
            raise HubspotError(f"hubspot binary not found at {self._bin}")
        except subprocess.TimeoutExpired:
            raise HubspotError("hubspot call timed out")

    # -- objects ---------------------------------------------------------

    def create(self, object_type: str, props: dict, *, dry_run: bool = True) -> tuple[int, str | None]:
        """Create a CRM object (notes/tasks/contacts/...). Returns (rc, id_or_None).

        A dry-run returns rc=0 and no id (the CLI prints intent, not an id).
        """
        args = ["objects", "create", "--type", object_type, "--format", "json"]
        for k, v in props.items():
            args += ["--property", f"{k}={v}"]
        rc, text = self._run(args, dry_run=dry_run)
        rid = None
        if rc == 0 and not dry_run and text:
            try:
                payload = json.loads(text)
                # Accept both the flat `{"id": ...}` shape and the shared
                # transport's `{"data": {"id": ...}}` envelope — the live CLI
                # shape is not readable until authenticated.
                rid = payload.get("id") or (payload.get("data") or {}).get("id")
            except json.JSONDecodeError:
                rid = None
        return rc, rid

    def associate(self, from_spec: str, to_spec: str, label_id: int | None = None,
                  category: str = "HUBSPOT_DEFINED", *, dry_run: bool = True) -> int:
        """Associate a created record to another (e.g. notes:1 -> contacts:2).

        NOTE: the live CLI has no --dry-run for associations; a dry-run here is
        simulated by refusing to run (return 0) — call sites already gate the
        create step, so a dry association never reaches the wire.
        """
        if dry_run:
            return 0
        args = ["associations", "create", "--from", from_spec, "--to", to_spec]
        if label_id is not None:
            args += ["--label-id", str(label_id)]
        args += ["--label-category", category]
        rc, _ = self._run(args, dry_run=False)
        return rc

    def whoami(self) -> dict:
        """Identity + auth state (parsed from `hubspot whoami` JSON)."""
        rc, text = self._run(["whoami"], dry_run=False)
        if rc != 0:
            raise HubspotError(f"hubspot whoami failed: {text[:200]}")
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return {"raw": text}

    # -- read (end-state checks) -----------------------------------------

    def get(self, object_type: str, rid: str) -> tuple[int, dict | None]:
        """Fetch one object by id. Returns (rc, obj_or_None).

        The live Agent CLI takes the id POSITIONALLY (`objects get --type X <id>`),
        not via --id (D009 discipline, verified against the live binary).
        """
        rc, text = self._run(["objects", "get", "--type", object_type,
                              rid, "--format", "json"], dry_run=False)
        if rc != 0:
            return rc, None
        try:
            return rc, json.loads(text)
        except json.JSONDecodeError:
            return rc, None

    def get_assoc(self, from_spec: str, to_spec: str) -> bool:
        """Is there an association between two records? Fail closed."""
        rc, _ = self._run(["associations", "get", "--from", from_spec,
                           "--to", to_spec], dry_run=False)
        return rc == 0


def client(cfg: dict | None = None) -> Hubspot:
    """Build a transport from an optional config block (informational)."""
    cfg = cfg or {}
    return Hubspot(bin=cfg.get("bin"), service_key=cfg.get("service_key"))