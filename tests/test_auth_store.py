"""The credential store's file mode — 003-credential-consolidation NFR-002 / SC-003.

SC-003 specifies the shape of this test, not just its subject: *"proven by a test that
pre-creates it at 0644 and asserts the mode after a write."* That wording is deliberate.
A test that only writes to a fresh path passes against the broken implementation too,
because a brand-new file created under a restrictive umask happens to come out 0600 —
so the check succeeds for a reason unrelated to what it is checking.
"""

from __future__ import annotations

import os
import stat
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dkify import auth


@pytest.fixture()
def store(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "credentials.json"
    monkeypatch.setenv("DK_CREDENTIALS", str(path))
    # `load()` prefers the environment, which would mask the stored profile entirely.
    for name in ("DK_API_TOKEN", "DK_ORG_ID", "DK_API_BASE", "DK_SUBJECT"):
        monkeypatch.delenv(name, raising=False)
    return path


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_save_leaves_the_file_owner_only(store):
    auth.save(auth.Credential(org_id="org_1", token="ak_secret"))
    assert mode_of(store) == 0o600


def test_a_pre_existing_0644_file_is_narrowed_by_the_write(store):
    # SC-003's literal wording. This is the case that fails against write-then-chmod on a
    # filesystem that preserves the destination's permissions.
    store.write_text("{}")
    os.chmod(store, 0o644)
    assert mode_of(store) == 0o644

    auth.save(auth.Credential(org_id="org_1", token="ak_secret"))
    assert mode_of(store) == 0o600


def test_a_permissive_umask_cannot_widen_the_file(store):
    previous = os.umask(0)
    try:
        auth.save(auth.Credential(org_id="org_1", token="ak_secret"))
    finally:
        os.umask(previous)
    assert mode_of(store) == 0o600


def test_the_token_never_touches_disk_at_a_readable_mode(store, monkeypatch):
    """The defect itself — and the only test here that can see it.

    Every other assertion in this file checks the FINAL mode, and write-then-chmod ends
    at 0600 too. They pass against the broken implementation. The bug was never the end
    state; it was the window between `write_text` and `chmod`, during which the token
    existed at whatever the umask allowed.

    So watch the disk instead of the outcome. `os.chmod` is the moment the window would
    close, so at every chmod call this records the mode of any file that ALREADY holds
    the secret. Under write-then-chmod that is the destination at 0644. Under the fix the
    only file carrying the secret was chmod'd before a single byte went into it, so
    nothing readable is ever observed.
    """
    secret = "ak_WINDOWPROBE"
    exposed: list[tuple[str, str]] = []
    real_chmod = os.chmod

    def watching_chmod(path, mode, *args, **kwargs):
        for candidate in Path(store).parent.iterdir():
            try:
                if secret in candidate.read_text():
                    found = stat.S_IMODE(candidate.stat().st_mode)
                    if found & 0o077:  # readable or writable by group/other
                        exposed.append((candidate.name, oct(found)))
            except (OSError, UnicodeDecodeError):
                continue
        return real_chmod(path, mode, *args, **kwargs)

    monkeypatch.setattr(os, "chmod", watching_chmod)
    previous = os.umask(0)
    try:
        auth.save(auth.Credential(org_id="org_1", token=secret))
    finally:
        os.umask(previous)

    assert exposed == [], f"the token was on disk at a readable mode: {exposed}"


def test_forget_also_writes_securely(store):
    # `forget` still leaves every OTHER profile's token in the file, so a logout must not
    # be the one write that leaves them readable.
    auth.save(auth.Credential(org_id="org_1", token="ak_one"), profile="one")
    auth.save(auth.Credential(org_id="org_2", token="ak_two"), profile="two")
    os.chmod(store, 0o644)

    assert auth.forget("one") is True
    assert mode_of(store) == 0o600
    assert auth.load("two") is not None


def test_forgetting_an_absent_profile_changes_nothing(store):
    auth.save(auth.Credential(org_id="org_1", token="ak_one"), profile="one")
    assert auth.forget("nope") is False
    assert auth.load("one") is not None


def test_no_temp_file_is_left_beside_the_store(store):
    auth.save(auth.Credential(org_id="org_1", token="ak_secret"))
    leftovers = [p.name for p in store.parent.iterdir() if p.name != store.name]
    assert leftovers == []


def test_a_round_trip_preserves_every_field(store):
    when = datetime(2027, 1, 1, tzinfo=UTC)
    auth.save(
        auth.Credential(
            org_id="org_1", token="ak_secret", api_base="https://api.example",
            subject="user_1", label="laptop", expires_at=when,
        )
    )
    loaded = auth.load()
    assert loaded is not None
    assert (loaded.org_id, loaded.token, loaded.subject, loaded.label) == (
        "org_1", "ak_secret", "user_1", "laptop",
    )
    assert loaded.expires_at == when


def test_saving_one_profile_does_not_disturb_another(store):
    auth.save(auth.Credential(org_id="org_1", token="ak_one"), profile="one")
    auth.save(auth.Credential(org_id="org_2", token="ak_two"), profile="two")
    assert auth.load("one").token == "ak_one"  # type: ignore[union-attr]
    assert auth.load("two").token == "ak_two"  # type: ignore[union-attr]


def test_the_stored_file_is_the_only_thing_that_holds_the_token(store):
    # [NOLOG]: `redacted()` is what `auth status` prints, and it is the guard against a
    # token reaching a bug report. The last four characters are deliberate — enough to
    # tell two credentials apart, not enough to use.
    credential = auth.Credential(org_id="org_1", token="ak_ABCDEFGH1234")
    printed = credential.redacted()
    assert "ak_ABCDEFGH1234" not in str(printed)
    assert printed["token"] == "…1234"
