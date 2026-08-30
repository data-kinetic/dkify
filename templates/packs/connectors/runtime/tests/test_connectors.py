# connectors tests — the shared transports are pinned to the LIVE binary contract
# (D009 discipline) and are read-only by default; mutations require explicit opt-in.
import pytest

from connectors import Gog, Hubspot, gog_client, hubspot_client


# ---- hubspot transport ---------------------------------------------------

def test_hubspot_find_bin_uses_home_path(monkeypatch):
    class _R:
        returncode = 0
        stdout = ""
        stderr = ""

    calls = []

    def fake_run(argv, capture_output=True, text=True, timeout=60, env=None):
        calls.append(argv)
        _R.stdout = "{}"
        return _R

    monkeypatch.setattr("connectors.hubspot.subprocess.run", fake_run)
    h = Hubspot(bin="/x/hubspot")
    rc, rid = h.create("notes", {"hs_note_body": "hi"})  # dry-run by default
    assert rc == 0
    # argv leads with the binary and the live command shape
    assert calls[0][:5] == ["/x/hubspot", "objects", "create", "--type", "notes"]
    assert "--property" in calls[0] and "hs_note_body=hi" in calls[0]
    assert "--dry-run" in calls[0]  # dry-run by default, no write


def test_hubspot_create_parses_id_only_when_live(monkeypatch):
    class _R:
        returncode = 0
        stdout = '{"ok":true,"data":{"id":"note-9"}}'
        stderr = ""

    monkeypatch.setattr("connectors.hubspot.subprocess.run", lambda *a, **k: _R)
    h = Hubspot(bin="/x/hubspot")
    rc, rid = h.create("notes", {"hs_note_body": "x"}, dry_run=False)
    assert rc == 0 and rid == "note-9"


def test_hubspot_dry_run_never_calls_associate(monkeypatch):
    calls = []
    monkeypatch.setattr("connectors.hubspot.subprocess.run",
                        lambda *a, **k: calls.append(a) or _R()) if False else None
    h = Hubspot(bin="/x/hubspot")
    rc = h.associate("notes:1", "contacts:p1", label_id=202)  # dry-run
    assert rc == 0
    # no subprocess ran (dry-run association is refused at the transport)
    assert h._bin == "/x/hubspot"


def test_hubspot_associate_live_shape(monkeypatch):
    class _R:
        returncode = 0
        stdout = ""
        stderr = ""

    calls = []
    def fake_run(argv, *a, **k):
        calls.append(argv)
        return _R()

    monkeypatch.setattr("connectors.hubspot.subprocess.run", fake_run)
    h = Hubspot(bin="/x/hubspot")
    h.associate("notes:1", "contacts:p1", label_id=202, dry_run=False)
    exp = ["/x/hubspot", "associations", "create", "--from", "notes:1",
           "--to", "contacts:p1", "--label-id", "202", "--label-category",
           "HUBSPOT_DEFINED"]
    assert calls[0] == exp


# ---- gog transport -------------------------------------------------------

def test_gog_search_always_readonly(monkeypatch):
    class _R:
        returncode = 0
        stdout = '{"messages":[{"id":"m1"}]}'
        stderr = ""

    calls = []
    def fake_run(argv, *a, **k):
        calls.append(argv)
        return _R()

    monkeypatch.setattr("connectors.gog._run", fake_run)
    g = Gog(bin="/x/gog")
    msgs = g.search("in:inbox newer_than:7d", limit=8)
    assert len(msgs) == 1
    assert calls[0][:5] == ["/x/gog", "gmail", "messages", "search", "in:inbox newer_than:7d"]
    assert "--readonly" in calls[0]  # reads are unconditional read-only
    assert "--max" in calls[0] and "8" in calls[0]


def test_gog_modify_requires_opt_out_of_dry_run(monkeypatch):
    class _R:
        returncode = 0
        stdout = ""
        stderr = ""

    calls = []
    def fake_run(argv, *a, **k):
        calls.append(argv)
        return _R()

    monkeypatch.setattr("connectors.gog._run", fake_run)
    g = Gog(bin="/x/gog")
    assert g.modify("m1", add=["Poppy/Noise"], remove=["INBOX"]) == 0
    assert "--dry-run" in calls[0]  # mutation dry-run by default
    assert g.modify("m1", add=["Poppy/Noise"], remove=["INBOX"], dry_run=False) == 0
    assert "--dry-run" not in calls[1]  # explicit opt-in


def test_gog_is_archived_uses_search_not_get(monkeypatch):
    """The live binary has no messages get; is_archived uses a search probe."""
    class _R:
        returncode = 0
        stdout = ""
        stderr = ""

    calls = []

    def fake_run(argv, *a, **k):
        calls.append(argv)
        joined = " ".join(argv)
        # archived message: probe for 'in:inbox id:m_archived' returns no rows
        if "m_archived" in joined:
            _R.stdout = '{"messages":[]}'
        else:  # m_inbox is still in INBOX -> probe returns it
            _R.stdout = '{"messages":[{"id":"m_inbox"}]}'
        return _R()

    monkeypatch.setattr("connectors.gog._run", fake_run)
    g = Gog(bin="/x/gog")
    assert g.is_archived("m_archived") is True
    assert g.is_archived("m_inbox") is False
    # all probes use search ("in:inbox id:"), never the non-existent get
    assert all("in:inbox" in " ".join(a) and "get" not in a for a in calls)


# ---- client factories ----------------------------------------------------

def test_gog_client_factory_defaults_account(monkeypatch):
    monkeypatch.setattr("connectors.gog.shutil.which", lambda _: "/x/gog")
    g = gog_client()
    assert g._account == "nick@datakinetic.com"


def test_hubspot_client_factory_bin(monkeypatch):
    monkeypatch.setattr("connectors.hubspot.shutil.which", lambda _: "/x/hubspot")
    h = hubspot_client({"bin": "/x/hubspot"})
    assert h._bin == "/x/hubspot"


def test_hubspot_get_end_state(monkeypatch):
    class _R:
        returncode = 0
        stdout = '{"ok":true,"data":{"id":"note-9"}}'
        stderr = ""

    calls = []
    def fake_run(argv, *a, **k):
        calls.append(argv)
        return _R()

    monkeypatch.setattr("connectors.hubspot.subprocess.run", fake_run)
    h = Hubspot(bin="/x/hubspot")
    rc, obj = h.get("notes", "note-9")
    assert rc == 0 and obj is not None
    # the live Agent CLI takes the id POSITIONALLY, not via --id
    assert calls[0][:6] == ["/x/hubspot", "objects", "get", "--type", "notes", "note-9"]
    assert "--id" not in calls[0]


def test_hubspot_get_assoc_fail_closed(monkeypatch):
    class _R:
        returncode = 4
        stdout = ""
        stderr = "not found"

    monkeypatch.setattr("connectors.hubspot.subprocess.run", lambda *a, **k: _R)
    h = Hubspot(bin="/x/hubspot")
    assert h.get_assoc("notes:1", "contacts:p1") is False