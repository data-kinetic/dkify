"""`extensions:` lets an owner keep its own keys in harness.yaml / plugin.yaml (dk-harnesses:
verbs, schedules, dashboards under extensions.dk). dkify checks the shape and secrets only."""

from pathlib import Path

from dkify import validate

SKILL = "---\nname: onboard\ndescription: Onboard a dataset.\n---\n\nDo it.\n"


def harness(tmp_path: Path, extra: str) -> list:
    root = tmp_path / "harness" / "o2c"
    (root / "skills" / "remind").mkdir(parents=True)
    (root / "skills" / "remind" / "SKILL.md").write_text(SKILL)
    (root / "harness.yaml").write_text(
        "name: o2c\nversion: 0.1.0\nrequires:\n  dkify: \">=3.5,<4\"\n"
        "skills:\n  - verb: remind\n    source: skills/remind/SKILL.md\n" + extra)
    entry, problems = validate.load_harness(root)
    return problems


def test_extensions_pass_through(tmp_path):
    ext = ("extensions:\n  dk:\n    category: o2c\n    classification_ceiling: internal\n"
           "    schedule: [{id: nightly, verb: remind, cron: \"0 7 * * *\"}]\n")
    assert harness(tmp_path, ext) == []


def test_extensions_shape_is_checked(tmp_path):
    problems = harness(tmp_path, "extensions:\n  DK_Bad: {}\n  dk: [1, 2]\n")
    fields = {p.where for p in problems}
    assert "extensions.dk" in fields and any("key #0" in f for f in fields)


def test_no_secret_hides_in_extensions(tmp_path):
    problems = harness(tmp_path, "extensions:\n  dk:\n    token: sk-live-aaaaaaaaaaaaaaaaaaaaaaaa\n")
    assert problems and all("secret" in p.message for p in problems)
