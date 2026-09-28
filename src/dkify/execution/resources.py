"""ARC process and storage budgets; credentials never come from the control plane. [NOLOG]"""

from dataclasses import dataclass
import errno
import os
from pathlib import Path
import signal


COMMANDS_DIGEST_FILE = Path('/opt/dkify/commands-digest.txt')
TRUST_ENVIRONMENT = {'DK_TRUSTED_COMMANDS_DIGEST', 'DK_EXECUTION_RUNNER_PIN'}


def trusted_commands_digest():
    """Read sealed image metadata, or the operator environment outside an image."""
    if COMMANDS_DIGEST_FILE.is_file():
        return COMMANDS_DIGEST_FILE.read_text().strip()
    return os.environ.get('DK_TRUSTED_COMMANDS_DIGEST', '')


@dataclass(frozen=True)
class Limits:
    max_concurrent: int = 1
    max_storage_bytes: int = 8 * 1024**3
    min_free_bytes: int = 2 * 1024**3
    max_job_bytes: int = 2 * 1024**3
    max_file_bytes: int = 256 * 1024**2
    max_runtime_seconds: int = 3600
    max_files: int = 100000

    def __post_init__(self):
        if any(type(value) is not int or value <= 0 for value in vars(self).values()):
            raise ValueError("ARC resource limits must be positive integers")
        if (
            self.max_file_bytes > self.max_job_bytes
            or self.max_job_bytes > self.max_storage_bytes
        ):
            raise ValueError("File/job/storage limits must be ordered")


def usage(directory):
    total = count = 0

    def unreadable(error):
        # Agent tools create and remove temporary directories during a scan.
        # A vanished descendant has no remaining storage to account for. Keep
        # missing roots, permission errors and other I/O failures fail-closed.
        if (
            error.errno == errno.ENOENT
            and error.filename is not None
            and Path(error.filename) != Path(directory)
        ):
            return
        raise error

    for base, directories, files in os.walk(
        directory, followlinks=False, onerror=unreadable
    ):
        for name in [*directories, *files]:
            try:
                stat = (Path(base) / name).lstat()
                total += max(stat.st_size, stat.st_blocks * 512)
                count += 1
            except FileNotFoundError:
                pass
    return total, count


def storage_available(directory, limits):
    total, count = usage(directory)
    fs = os.statvfs(directory)
    return (
        total < limits.max_storage_bytes
        and count < limits.max_files
        and fs.f_bavail * fs.f_frsize >= limits.min_free_bytes
        and (not fs.f_files or fs.f_favail >= 10000)
    )


def child_environment(directory, credentials):
    if TRUST_ENVIRONMENT.intersection(credentials):
        raise ValueError('Credentials cannot override image trust metadata')
    home = directory / "home"
    temp = directory / "tmp"
    home.mkdir(exist_ok=True, mode=0o700)
    temp.mkdir(exist_ok=True, mode=0o700)
    env = {
        key: os.environ[key]
        for key in (
            "PATH",
            "LANG",
            "LC_ALL",
            "TZ",
            "SSL_CERT_FILE",
            "SSL_CERT_DIR",
            "REQUESTS_CA_BUNDLE",
            "DK_EXECUTION_RUNNER_PIN",
        )
        if key in os.environ
    }
    env.update(
        HOME=str(home),
        TMPDIR=str(temp),
        XDG_CONFIG_HOME=str(home / ".config"),
        XDG_DATA_HOME=str(home / ".local/share"),
        DK_CREDENTIAL_STORE="file",
        DK_CREDENTIALS=str(home / "absent-credentials.json"),
        DK_TELEMETRY="0",
        DKIFY_ISOLATED_EXECUTION="1",
        PYTHONSAFEPATH="1",
        PYTHONPATH=str(Path(__file__).resolve().parents[2]),
    )
    env.update(credentials)
    trusted_digest = trusted_commands_digest()
    if trusted_digest:
        env['DK_TRUSTED_COMMANDS_DIGEST'] = trusted_digest
    # A task can invoke a different reviewer agent. Prepare every installed
    # adapter without accepting more caller-controlled environment variables.
    env.update(GOOSE_MODE="auto", DISABLE_AUTOUPDATER="1")
    if env.get("OPENAI_API_KEY"):
        env["CODEX_API_KEY"] = env["OPENAI_API_KEY"]
    return env


def stop_process(process):
    if process is None:
        return
    # The dedicated subreaper drains detached descendants before it exits.
    # Never SIGKILL this ownership boundary or release capacity while it drains.
    if process.poll() is None:
        try:
            process.send_signal(signal.SIGTERM)
        except ProcessLookupError:
            pass
    process.wait()
