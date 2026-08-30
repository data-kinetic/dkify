# gog — the Gmail CLI transport (read + label/archive).
#
# The gog binary is the pinned Gmail connector (D009 / D019: verified against the
# live v0.35 binary). This module owns the argv shape so every caller speaks the
# same, correct contract:
#
#   gog gmail messages search <query> --account A --max N --json [--readonly]
#   gog gmail messages modify <id> --account A --add L --remove R [--dry-run]
#
# Read operations are ALWAYS read-only (--readonly is unconditional for reads);
# mutations (modify) require an explicit `dry_run=False` opt-in and the caller
# still goes through the harness write gate.
import json
import shutil
import subprocess
from pathlib import Path


def _find_bin() -> str:
    return shutil.which("gog") or "gog"


def _run(argv: list[str], *, timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise GogError("gog binary not found on PATH")
    except subprocess.TimeoutExpired:
        raise GogError("gog call timed out")


class GogError(RuntimeError):
    """A categorised gog transport failure."""


class Gog:
    """Thin, deterministic wrapper around the gog Gmail CLI."""

    def __init__(self, bin: str | None = None, account: str = "nick@datakinetic.com"):
        self._bin = bin or _find_bin()
        self._account = account

    # -- read (always readonly) ------------------------------------------

    def search(self, query: str, *, limit: int = 25, readonly: bool = True) -> list[dict]:
        """Search Gmail. Read-only: --readonly is unconditional for reads."""
        argv = [self._bin, "gmail", "messages", "search", query,
                "--account", self._account, "--max", str(limit), "--json", "--readonly"]
        proc = _run(argv)
        if proc.returncode != 0:
            raise GogError(f"gog search failed rc={proc.returncode}: {proc.stderr.strip()[:200]}")
        try:
            return json.loads(proc.stdout).get("messages", [])
        except json.JSONDecodeError:
            raise GogError("unparseable gog search output")

    def is_archived(self, message_id: str) -> bool:
        """End-state check: is the message no longer in INBOX?

        The live v0.35 binary has NO `messages get` — only search + modify.
        We search for the message in INBOX: found => still in INBOX (not archived);
        absent => archived. Fail-closed on error.
        """
        try:
            in_inbox = bool(self.search(f"in:inbox id:{message_id}", limit=1))
        except GogError:
            return False
        return not in_inbox

    # -- mutate (explicit dry_run=False opt-in) --------------------------

    def modify(self, message_id: str, *, add: list[str] | None = None,
               remove: list[str] | None = None, dry_run: bool = True) -> int:
        """Apply/remove labels. Mutation requires the caller to pass dry_run=False."""
        argv = [self._bin, "gmail", "messages", "modify", message_id,
                "--account", self._account]
        if add:
            argv += ["--add", ",".join(add)]
        if remove:
            argv += ["--remove", ",".join(remove)]
        if dry_run:
            argv.append("--dry-run")
        return _run(argv).returncode


def client(cfg: dict | None = None) -> Gog:
    cfg = cfg or {}
    return Gog(bin=cfg.get("bin"), account=cfg.get("account") or "nick@datakinetic.com")