"""`dkify app check` against dkav3's conformance corpus (#792, C8): every valid/ case passes, every invalid/ case is
refused with exactly its .expect rule and pointer. The corpus and schema are dkav3's, copied from dk-alchemy-v3
`platform/` (007, pre-release) and re-vendored at the published platform-v1.1.0 (52b0a247). Each case is checked
against the schema of the release it pins, as the corpus README says: a platform-v1.0.0 pin against the packaged
v1.0.0 schema, any other against the platform-v1.1.0 release asset in `releases/`, which dkify adds beside the corpus."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from _entries import env, git, project  # noqa: F401
from dkify import app, cli, paths

CORPUS = Path(__file__).resolve().parents[1] / "fixtures" / "dkav3-conformance"
SCHEMA = json.loads((paths.PACKAGE_SHARE / "contracts" / app.SCHEMA_FILE).read_text())
SCHEMA_V1_1 = CORPUS / "releases" / "platform-v1.1.0" / app.SCHEMA_FILE
SCHEMA_V1_1_SHA256 = "2c9be4e5957da3e8951ee0f5d18c513618334f911f83126a6cd50ff85b38862b"  # platform-v1.1.0 asset
RELEASES = app.release_index(Path("."), str(CORPUS / "releases.json"))


def schema_for(data: bytes) -> dict:
    """The schema of the release a case pins: v1.0.0's for a platform-v1.0.0 pin, else v1.1.0's (also for a case that
    never reaches a pin, such as one that is not TOML)."""
    pin = re.search(rb'^\[platform\]\s*\ntag\s*=\s*"([^"]*)"', data, re.M)
    return SCHEMA if pin and pin[1] == b"platform-v1.0.0" else json.loads(SCHEMA_V1_1.read_text())


def test_the_vendored_schema_is_the_pinned_one():
    assert hashlib.sha256((paths.PACKAGE_SHARE / "contracts" / app.SCHEMA_FILE).read_bytes()).hexdigest() == app.SCHEMA_SHA256
    assert hashlib.sha256(SCHEMA_V1_1.read_bytes()).hexdigest() == SCHEMA_V1_1_SHA256


@pytest.mark.parametrize("case", sorted((CORPUS / "valid").glob("*.toml")), ids=lambda p: p.stem)
def test_every_valid_case_passes(case):
    assert app.check(case.read_bytes(), schema_for(case.read_bytes()), RELEASES) == []


@pytest.mark.parametrize("case", sorted((CORPUS / "invalid").glob("*.toml")), ids=lambda p: p.stem)
def test_every_invalid_case_is_refused_with_its_rule_and_pointer(case):
    expect = json.loads(case.with_suffix(".expect").read_text())
    found = app.check(case.read_bytes(), schema_for(case.read_bytes()), RELEASES)
    assert found and {rule for rule, _, _ in found} == {expect["rule"]}, found
    assert expect["pointer"] in [pointer for _, pointer, _ in found], found


def test_role_identifiers_validate_on_a_v1_1_0_pin_and_are_refused_on_a_v1_0_0_pin():
    """platform-v1.1.0 adds the optional database.needs[].role_identifiers. The same declaration (dk-os's roles) is
    valid pinned to v1.1.0 and refused by schema pinned to v1.0.0, whose schema has no such field."""
    v11 = (CORPUS / "valid" / "dk-os-v1.1.toml").read_bytes()
    assert b'role_identifiers = { runtime = "dkos", owner = "dkos_migrator" }' in v11
    assert app.check(v11, schema_for(v11), RELEASES) == []
    v10 = re.sub(rb'(?m)^tag = "platform-v1.1.0"$', b'tag = "platform-v1.0.0"', v11)
    assert v10 != v11 and schema_for(v10) is SCHEMA
    assert app.check(v10, schema_for(v10), RELEASES) == [
        ("schema", "/database/needs/0/role_identifiers", "is not allowed here")]
    planted = (CORPUS / "invalid" / "schema__role-identifiers-v1-0-0-pin.toml").read_bytes()
    assert app.check(planted, schema_for(v11), RELEASES) == []  # one schema for every case: why per pin is needed


def _v1_1_app(project: Path, tag: str = "platform-v1.1.0", shas: dict[str, str] | None = None) -> bytes:
    """The corpus's dk-os v1.1 app (role_identifiers) written to the project's app.toml, re-pinned to `tag` and, when
    given, to those [platform.sha256] values. No .dk/platform/ is committed."""
    text = (CORPUS / "valid" / "dk-os-v1.1.toml").read_text().replace('tag = "platform-v1.1.0"', f'tag = "{tag}"')
    for name, sha in (shas or {}).items():
        text = re.sub(rf'(?m)^"{re.escape(name)}" = ".*"$', f'"{name}" = "{sha}"', text)
    (project / ".dk" / "app.toml").write_text(text)
    return text.encode()


def _release_index(tmp_path: Path, tag: str, schema: bytes, sums_schema: bytes) -> tuple[Path, dict[str, str]]:
    """A --releases index holding `tag` with `schema` as its schema asset and a SHA256SUMS over `sums_schema`; returns
    the index path and the [platform.sha256] values that match its SHA256SUMS."""
    platform = (CORPUS / "valid" / "dk-os-v1.1.toml").read_text().split('"platform.json" = "')[1].split('"')[0]
    shas = {app.SCHEMA_FILE: hashlib.sha256(sums_schema).hexdigest(), "platform.json": platform}
    sums = "".join(f"{sha}  {name}\n" for name, sha in shas.items())
    index = tmp_path / "index.json"
    index.write_text(json.dumps({"releases": [{"tag_name": tag, "draft": False, "prerelease": False, "assets": {
        "SHA256SUMS": sums, app.SCHEMA_FILE: schema.decode(), "platform.json": '{"channels":{},"schema":"dkav3.platform.v1"}\n'}}]}))
    return index, shas


def test_a_v1_1_0_app_is_accepted_without_committed_assets(project, capsys):
    """US1: a platform-v1.1.0 pin with no .dk/platform/ is checked against the packaged v1.1.0 schema."""
    _v1_1_app(project)
    assert not (project / ".dk" / "platform").exists()
    code, out = cli.main(["app", "check"]), capsys.readouterr().out
    assert code == 0, out
    assert "role_identifiers" not in out and "pin-published not checked" in out


def test_the_same_bytes_pinned_to_v1_0_0_are_still_refused(project, capsys):
    """Control: a v1.0.0 pin never gets the newer field, with or without per-pin schemas."""
    _v1_1_app(project, "platform-v1.0.0")
    assert cli.main(["--json", "app", "check"]) == 1
    result = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert [(f["rule"], f["pointer"]) for f in result["findings"]] == [("schema", "/database/needs/0/role_identifiers")]


def test_an_unpackaged_tag_exits_2_and_says_how_to_pin(project, capsys):
    """US1: platform-v9.9.9 is not a schema dkify packages: exit 2, no schema finding, the message names the tag and the
    two ways out (dkify app pin, upgrade dkify)."""
    _v1_1_app(project, "platform-v9.9.9")
    code, captured = cli.main(["app", "check"]), capsys.readouterr()
    text = captured.out + captured.err
    assert code == 2, text
    assert "platform-v9.9.9" in text and "dkify app pin" in text and "upgrade dkify" in text
    assert "role_identifiers" not in text and "schema  " not in text


def test_a_releases_asset_is_the_schema_after_its_sha256sums_check(project, tmp_path, capsys):
    """US2: --releases lists platform-v9.9.9 with the real v1.1.0 schema, and its SHA256SUMS says so: that asset is the
    schema, so the role_identifiers app is valid."""
    index, shas = _release_index(tmp_path, "platform-v9.9.9", SCHEMA_V1_1.read_bytes(), SCHEMA_V1_1.read_bytes())
    _v1_1_app(project, "platform-v9.9.9", shas)
    code, out = cli.main(["app", "check", "--releases", str(index)]), capsys.readouterr().out
    assert code == 0, out
    assert "role_identifiers" not in out


def test_an_asset_that_misses_its_sha256sums_is_not_used(project, tmp_path, capsys):
    """US2: the same index, but the schema asset is not what its SHA256SUMS lists: it is not used, and an unpackaged tag
    then exits 2 (a finding from some schema would be false either way)."""
    altered = SCHEMA_V1_1.read_bytes().replace(b'"title"', b'"title" ', 1)
    assert altered != SCHEMA_V1_1.read_bytes()
    index, shas = _release_index(tmp_path, "platform-v9.9.9", altered, SCHEMA_V1_1.read_bytes())
    _v1_1_app(project, "platform-v9.9.9", shas)
    code, captured = cli.main(["app", "check", "--releases", str(index)]), capsys.readouterr()
    assert code == 2, captured.out + captured.err
    assert "role_identifiers" not in captured.out + captured.err


def test_a_committed_schema_still_wins(project, capsys):
    """Control: .dk/platform/ holding the v1.0.0 schema decides, whatever the tag: the v1.1.0 app is refused."""
    _pin_platform(project, {"schema": "dkav3.platform.v1", "channels": {}})
    _v1_1_app(project)
    assert cli.main(["--json", "app", "check"]) == 1
    result = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert [(f["rule"], f["pointer"]) for f in result["findings"]] == [("schema", "/database/needs/0/role_identifiers")]
    assert result["schema"].endswith(str(Path(".dk") / "platform" / app.SCHEMA_FILE))


def test_the_corpus_is_whole():
    tomls, expects = {p.stem for p in (CORPUS / "invalid").glob("*.toml")}, {p.stem for p in (CORPUS / "invalid").glob("*.expect")}
    assert tomls == expects and {s.split("__")[0] for s in tomls} == {
        "toml-parse", "schema-major", "schema", "overlay-per-environment", "unique-images", "port-range",
        "secret-names-only", "pin-published"}


def test_a_secret_value_is_never_echoed():
    found = app.check((CORPUS / "invalid" / "secret-names-only__value.toml").read_bytes(), SCHEMA, RELEASES)
    assert found and not any("planted-not-a-secret" in m for _, _, m in found)


def _pin_platform(project: Path, platform: dict) -> str:
    """Commit .dk/platform/ the way the pin updater does: the assets and a SHA256SUMS over them."""
    pinned = project / ".dk" / "platform"
    pinned.mkdir(parents=True, exist_ok=True)
    (pinned / "platform.json").write_text(json.dumps(platform, sort_keys=True))
    (pinned / app.SCHEMA_FILE).write_bytes((paths.PACKAGE_SHARE / "contracts" / app.SCHEMA_FILE).read_bytes())
    (pinned / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((pinned / n).read_bytes()).hexdigest()}  {n}\n"
                                                for n in sorted(app.COVERED)))
    (pinned / "RELEASE").write_text("platform-v1.0.0\n")
    return hashlib.sha256((pinned / "platform.json").read_bytes()).hexdigest()


def test_compat_plan_reads_each_channels_image_for_the_apps_env(project, capsys):
    """C8c: the platform-compat matrix, current required and next a warning, from the verified committed platform.json."""
    env = lambda image: {"cnpg": {"image": image, "major": 18}, "eso": {"stores": ["platform-secrets"]}}
    now, nxt = "ghcr.io/cloudnative-pg/postgresql:18.6@sha256:" + "f" * 64, "ghcr.io/cloudnative-pg/postgresql:18.7@sha256:" + "a" * 64
    (project / ".dk" / "app.toml").write_text((CORPUS / "valid" / "dk-os.toml").read_text())
    assert cli.main(["app", "compat-plan"]) == 2  # nothing pinned yet
    sha = _pin_platform(project, {"schema": "dkav3.platform.v1", "channels": {
        "current": {e: env(now) for e in ("local", "stage", "prd")}, "next": {e: env(nxt) for e in ("local", "stage", "prd")}}})
    capsys.readouterr()
    assert cli.main(["--json", "app", "compat-plan"]) == 0
    plan = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert plan["env"] == "stage" and plan["tag"] == "platform-v1.0.0" and plan["platform_sha256"] == sha
    assert [(c["channel"], c["required"], c["image"], c["major"]) for c in plan["channels"]] == [
        ("current", True, now, 18), ("next", False, nxt, 18)]
    assert plan["commands"]["readiness"] == {"path": "/readyz", "port": 8080}
    (project / ".dk" / "platform" / "platform.json").write_text("{}")  # no longer what SHA256SUMS says
    assert cli.main(["app", "compat-plan"]) == 2


def test_the_platform_compat_template_runs_the_plan_and_starts_postgres_itself():
    import yaml

    wf = yaml.safe_load((paths.PACKAGE_SHARE / "templates" / "platform-compat.yml").read_text())
    steps = {s.get("name"): s for s in wf["jobs"]["compat"]["steps"]}
    assert "dkify --json app compat-plan" in str(wf["jobs"]["plan"]["steps"])
    assert wf["jobs"]["compat"]["continue-on-error"] == "${{ !matrix.channel.required }}"
    assert "services" not in wf["jobs"]["compat"]  # the CNPG image has no entrypoint: started explicitly
    assert "initdb" in steps["Postgres on the platform image"]["run"]


def test_pin_writes_verified_assets_and_only_the_platform_block(project, tmp_path, capsys):
    """C8d: what the pin-updater job runs after downloading a release (dkav3 is private, so the job downloads)."""
    toml = project / ".dk" / "app.toml"
    toml.write_text((CORPUS / "valid" / "dk-os.toml").read_text())
    before = toml.read_text()
    release = tmp_path / "release"
    release.mkdir()
    assets = json.loads((CORPUS / "releases.json").read_text())["releases"][0]["assets"]
    for name, text in assets.items():
        (release / name).write_text(text)
    assert cli.main(["app", "pin", "--tag", "platform-v1.0.1", "--from", str(release)]) == 0
    after = toml.read_text()
    assert 'tag = "platform-v1.0.1"' in after and after.replace("platform-v1.0.1", "platform-v1.0.0") == before
    assert (project / ".dk" / "platform" / "RELEASE").read_text() == "platform-v1.0.1\n"
    assert {p.name for p in (project / ".dk" / "platform").iterdir()} == {"platform.json", app.SCHEMA_FILE, "SHA256SUMS", "RELEASE"}
    (release / "platform.json").write_text("{}")  # not what its SHA256SUMS says: nothing pinned
    toml.write_text(before)
    assert cli.main(["app", "pin", "--tag", "platform-v9.9.9", "--from", str(release)]) == 2 and toml.read_text() == before


def test_the_pin_update_template_uses_the_updater_app_and_never_github_token():
    import yaml

    wf = yaml.safe_load((paths.PACKAGE_SHARE / "templates" / "platform-pin-update.yml").read_text())
    steps = wf["jobs"]["pin"]["steps"]
    assert steps[0]["uses"].startswith("actions/create-github-app-token@") and "DKIFY_UPDATER_PRIVATE_KEY" in str(steps[0])
    run = next(s["run"] for s in steps if s.get("name") == "Pin and open the PR")
    assert "dkify app pin" in run and "dkify app check" in run and "gh pr create" in run
    assert "GITHUB_TOKEN" not in str([s.get("env") for s in steps])


def test_the_cli_reads_committed_platform_assets_and_checks_the_pin_only(project, capsys):
    """The pin updater commits .dk/platform/ (dkav3 is private): app CI checks offline against it."""
    (project / ".dk" / "app.toml").write_text((CORPUS / "valid" / "minimal.toml").read_text())
    assert cli.main(["app", "check"]) == 0 and "pin-published not checked" in capsys.readouterr().out
    pinned = project / ".dk" / "platform"
    pinned.mkdir()
    assets = json.loads((CORPUS / "releases.json").read_text())["releases"][0]["assets"]
    for name, text in assets.items():
        (pinned / name).write_text(text)
    (pinned / "RELEASE").write_text("platform-v1.0.0\n")
    assert cli.main(["app", "check", "--only", "pin"]) == 0
    (project / ".dk" / "app.toml").write_text((CORPUS / "invalid" / "pin-published__sha256-mismatch.toml").read_text())
    assert cli.main(["--json", "app", "check", "--only", "pin"]) == 1
    assert '"rule": "pin-published"' in capsys.readouterr().out


def test_only_pin_needs_no_schema_for_a_published_unpackaged_tag(project, tmp_path, capsys):
    """`--only pin` reports pin-published alone: a tag the index lists but dkify neither packages nor has a verified
    schema asset for still exits 0 there, while the full check cannot choose a schema and exits 2."""
    _v1_1_app(project, "platform-v9.9.9")
    index = tmp_path / "index.json"
    index.write_text(json.dumps({"releases": [{"tag_name": "platform-v9.9.9", "draft": False, "prerelease": False,
                                               "assets": {"SHA256SUMS": ""}}]}))
    assert cli.main(["app", "check", "--only", "pin", "--releases", str(index)]) == 0
    capsys.readouterr()
    code, captured = cli.main(["app", "check", "--releases", str(index)]), capsys.readouterr()
    assert code == 2 and "not a schema this dkify packages" in captured.out + captured.err


def test_a_bare_list_release_index_is_read_and_a_malformed_one_is_a_usage_error(project, tmp_path, capsys):
    """#848: dkav3's recorded index is a list or {"releases": [...]}, assets as text or {"base64": ...}; anything else,
    such as `gh api .../releases` (assets a list of objects), exits 2 with a message, never a traceback."""
    import base64

    (project / ".dk" / "app.toml").write_text((CORPUS / "valid" / "dk-os.toml").read_text())
    rows = json.loads((CORPUS / "releases.json").read_text())["releases"]
    bare, encoded = tmp_path / "bare.json", tmp_path / "encoded.json"
    bare.write_text(json.dumps(rows))
    encoded.write_text(json.dumps([{**r, "assets": {n: {"base64": base64.b64encode(t.encode()).decode()}
                                                     for n, t in r["assets"].items()}} for r in rows]))
    assert app.release_index(project, str(bare)) == RELEASES == app.release_index(project, str(encoded))
    assert cli.main(["app", "check", "--releases", str(bare)]) == 0
    gh = tmp_path / "gh.json"
    for planted in ('[{"tag_name": "platform-v1.0.0", "assets": []}]', '{"releases": 1}', "not json",
                    '[{"tag_name": "platform-v1.0.0", "assets": {"SHA256SUMS": 1}}]'):
        gh.write_text(planted)
        capsys.readouterr()
        assert cli.main(["app", "check", "--releases", str(gh)]) == 2
        assert "Traceback" not in capsys.readouterr().err
    assert cli.main(["app", "check", "--releases", str(tmp_path / "missing.json")]) == 2


def test_the_packaged_schemas_are_their_pinned_ones():
    """FR-002: each PACKAGED entry's bytes are the sha256 the table holds, and v1.1.0 is the corpus's real asset."""
    for tag, (name, sha) in app.PACKAGED.items():
        assert hashlib.sha256((paths.PACKAGE_SHARE / "contracts" / name).read_bytes()).hexdigest() == sha, tag
    assert (paths.PACKAGE_SHARE / "contracts" / app.PACKAGED["platform-v1.1.0"][0]).read_bytes() == SCHEMA_V1_1.read_bytes()
