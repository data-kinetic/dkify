from dkify import cli


def test_access_extension(monkeypatch):
    monkeypatch.setattr(cli, "extension", lambda _: None)
    assert cli.main(["access", "status"]) == 2
    monkeypatch.setattr(cli, "extension", lambda name: lambda args: int(
        (name, args.action, args.target) != ("access", "status", "example")))
    assert cli.main(["access", "status", "example"]) == 0
