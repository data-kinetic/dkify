"""#825 reproduction (planning evidence, red on origin/main f87126ed).

The seeded dk.yml already pins the dkify commit (.github/dkify.pin) and accepts `secrets.DKIFY_TOKEN || github.token`
(since a50731d9, 13 Oct, so in 3.8.1). What still fails the report and the hash-locked direction:
- with no DKIFY_TOKEN the checkout silently uses GITHUB_TOKEN, which cannot read the private repo from another
  organisation, and fails as "Repository not found" with nothing naming the secret;
- the actions are pinned by tag, not by commit, and `uv tool install ./.dkify-src` resolves PyYAML and the build
  backend from the index with no hash check (an unpinned network install).
"""

from __future__ import annotations

import re
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[2] / "src" / "dkify" / "share" / "templates" / "github-ci.yml"


def test_every_action_is_pinned_to_a_commit() -> None:
    uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)", TEMPLATE.read_text(), re.M)
    loose = [u for u in uses if not re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", u)]
    assert not loose, loose  # main: actions/checkout@v4 (twice), astral-sh/setup-uv@v6


def test_nothing_is_installed_without_a_hash_or_the_index_switched_off() -> None:
    text = TEMPLATE.read_text()
    assert "uv tool install" not in text  # main: `uv tool install --quiet --python 3.14 ./.dkify-src`
    for line in re.findall(r"pip install[^\n]*", text):
        assert "--require-hashes" in line or "--no-index" in line, line


def test_a_missing_token_is_named_before_the_checkout_fails() -> None:
    text = TEMPLATE.read_text()
    errors = [line for line in text.splitlines() if "::error" in line and "DKIFY_TOKEN" in line]
    assert errors, "no step names DKIFY_TOKEN when data-kinetic/dkify cannot be read"  # main: none


DKIFY_REF = re.compile(r"data-kinetic/dkify(?:\.git)?(?:([@:])(sha256:[0-9a-f]{64}|[A-Za-z0-9._/-]+))?(?![A-Za-z0-9_-])")
IMMUTABLE = re.compile(r"(?:[0-9a-f]{40}|sha256:[0-9a-f]{64})")


def test_every_dkify_reference_before_the_check_is_immutable() -> None:
    """dk-os probe B3 `pinned-install` (packages/harness/src/probes/b3-tags-ci.ts, dkifyRefs), read statically:
    a `${{ }}` expression is empty to the probe, and a step-output ref is resolved by running its step over the
    dkify tree, which has no .github/dkify.pin. Main: `data-kinetic/dkify@${{ steps.pin.outputs.sha }}`."""
    import yaml

    steps = yaml.safe_load(TEMPLATE.read_text())["jobs"]["check"]["steps"]
    before = steps[: next(i for i, s in enumerate(steps) if "dkify check" in (s.get("run") or ""))]
    moving = []
    for s in before:
        w = s.get("with") or {}
        if str(s.get("uses", "")).startswith("actions/checkout@") and w.get("repository") == "data-kinetic/dkify":
            if not IMMUTABLE.fullmatch(str(w.get("ref", ""))):
                moving.append(f"checkout ref {w.get('ref')!r}")
            continue
        text = "\n".join(l for l in str(s.get("run") or "").splitlines() if not l.strip().startswith("#"))
        for m in DKIFY_REF.finditer(re.sub(r"\$\{\{.*?\}\}", "", f"{s.get('uses') or ''}\n{text}")):
            if not (m.group(2) and IMMUTABLE.fullmatch(m.group(2))):
                moving.append(m.group(0))
    assert not moving, moving
