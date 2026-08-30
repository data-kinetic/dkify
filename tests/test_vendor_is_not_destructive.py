"""Vendoring reports what it is about to destroy instead of destroying it silently.

**The defect this pins, with a casualty.** `vendor_runtime_base` does `shutil.rmtree(dst)` then
`copytree(src, dst)`. Anything a project added under `.dk/runtime-base/` and did not upstream
is gone on the next `dkify pack add` or `dkify upgrade`, with no diff, no warning and a zero
exit — and it goes at the moment the operator is least suspicious, because they ran an upgrade.

It has already happened. In dk-ops, `dk_runtime/connectors/hubspot.py` (527 lines, imported by
four modules) disappeared from a clean working tree mid-session. It was logged as blocker B001
against spec 002 with the cause recorded as "likely a dkify upgrade" and restored with
`git checkout`. On 2026-08-10 the mechanism was confirmed: that file, plus 105 lines of
`SyncResult` / `advance_cursor_if` / `CursorNotAdvanced` in `connectors/__init__.py`, existed in
the project and not in this template. A vendor would have deleted both, again.

Git made B001 recoverable. That is luck about *where* the file lived, not a property of the
tool: `.dk-*/data/` is gitignored in every project on this harness, and an untracked file under
a vendored tree would simply cease to exist.

**Why not just skip deleting.** Because then a file removed upstream on purpose lingers forever
and the vendored tree slowly stops being the thing this template describes. The tool cannot
decide which of those two cases it is looking at — the project can. So it reports and stops,
and the operator either upstreams the file or passes `--force` having read what goes.
"""

from __future__ import annotations

import pytest

from dkify.packs import RuntimeBaseDivergence, vendor_runtime_base


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "proj"
    (root / ".dk").mkdir(parents=True)
    return root


def _vendored(root):
    return root / ".dk" / "runtime-base" / "dk_runtime"


def test_the_first_vendor_into_an_empty_project_just_works(project):
    """Nothing to lose, nothing to report. The common path must not grow a prompt."""
    vendor_runtime_base(project)

    assert (_vendored(project) / "config.py").is_file()


def test_re_vendoring_an_unchanged_tree_is_a_no_op(project):
    """An upgrade that changes nothing must not start warning about nothing."""
    vendor_runtime_base(project)
    vendor_runtime_base(project)

    assert (_vendored(project) / "config.py").is_file()


def test_a_file_the_template_does_not_carry_stops_the_vendor(project):
    """The B001 case exactly: a module added in the project, never upstreamed."""
    vendor_runtime_base(project)
    orphan = _vendored(project) / "connectors" / "salesforce.py"
    orphan.write_text("# 500 lines of transport nobody upstreamed\n")

    with pytest.raises(RuntimeBaseDivergence) as e:
        vendor_runtime_base(project)

    assert orphan.is_file(), "the file was deleted by the call that was supposed to refuse"
    assert "salesforce.py" in str(e.value), f"the refusal must name what it found: {e.value}"


def test_the_refusal_names_every_orphan_not_just_the_first(project):
    """An operator who fixes the one file named and re-runs must not be shown a second one."""
    vendor_runtime_base(project)
    for name in ("alpha.py", "beta.py"):
        (_vendored(project) / "connectors" / name).write_text("# local\n")

    with pytest.raises(RuntimeBaseDivergence) as e:
        vendor_runtime_base(project)

    assert "alpha.py" in str(e.value) and "beta.py" in str(e.value)


def test_force_vendors_anyway(project):
    """The escape hatch. Deleting local work is a legitimate thing to want — it just has to be
    a decision someone made, not a side effect of running an upgrade."""
    vendor_runtime_base(project)
    orphan = _vendored(project) / "connectors" / "salesforce.py"
    orphan.write_text("# local\n")

    vendor_runtime_base(project, force=True)

    assert not orphan.exists()
    assert (_vendored(project) / "config.py").is_file()


def test_a_modified_file_the_template_also_carries_is_not_an_orphan(project):
    """Only ABSENCE from the template is unrecoverable. An edit to a file the template ships is
    overwritten by a vendor, which is what a vendor is for — flagging it too would make the
    check fire on every upgrade and get it switched off."""
    vendor_runtime_base(project)
    (_vendored(project) / "config.py").write_text("# locally edited\n")

    vendor_runtime_base(project)

    assert "locally edited" not in (_vendored(project) / "config.py").read_text()


def test_pycache_is_not_reported_as_local_work(project):
    """Byte-code is not work. Reporting it would make the refusal fire after any test run."""
    vendor_runtime_base(project)
    cache = _vendored(project) / "__pycache__"
    cache.mkdir(exist_ok=True)
    (cache / "config.cpython-312.pyc").write_bytes(b"\x00")

    vendor_runtime_base(project)

    assert (_vendored(project) / "config.py").is_file()


# ─── the two modules that were nearly lost ───────────────────────────────────

def test_the_template_carries_the_connectors_dk_ops_depends_on():
    """Backported 2026-08-10. Named individually rather than counted, so dropping one is a
    visible decision and not a silent regression of B001."""
    from dkify.packs import _find_templates_dir

    connectors = _find_templates_dir() / "scaffold-runtime-base" / "dk_runtime" / "connectors"

    assert (connectors / "hubspot.py").is_file()
    text = (connectors / "__init__.py").read_text()
    for name in ("SyncResult", "advance_cursor_if", "CursorNotAdvanced"):
        assert name in text, f"{name} is not in the vendored template — a vendor would remove it"


# ─── the guard, generalised over every vendored tree ─────────────────────────
#
# There are three: `.dk/runtime-base/`, `.dk/distributor/` and `.dk/plane/`. They had three
# different policies — guarded refresh, install-if-absent-and-never-again, and unguarded
# rmtree-then-copy — which is how the guard above came to protect the smallest of the three and
# neither of the two that a bootstrap script builds a venv inside.


def test_every_vendored_tree_the_cli_knows_about_has_a_template():
    """`VENDORED_TREES` is the table the guard is driven from. An entry naming a template
    directory that does not exist is a vendor that silently does nothing — which is precisely
    how `.dk/distributor/` would have gone on being frozen with the new code in place."""
    from dkify.packs import VENDORED_TREES, _find_templates_dir

    templates = _find_templates_dir()
    for tree, (template_rel, _dst) in VENDORED_TREES.items():
        assert (templates / template_rel).is_dir(), f"{tree}: templates/{template_rel}/ missing"


def test_the_vendored_tree_table_agrees_with_the_constants_init_vendors_from():
    """`init.py` names the same two template directories in its own constants, and it is not
    this module's to edit. If the two spellings ever disagree, `init` and `upgrade` vendor from
    different places and a project's tree depends on which command created it."""
    from dkify.scaffold.init import SCAFFOLD_DISTRIBUTOR_DIR, SCAFFOLD_ORCHESTRATE_DIR
    from dkify.packs import VENDORED_TREES

    assert VENDORED_TREES["distributor"][0] == SCAFFOLD_DISTRIBUTOR_DIR
    assert VENDORED_TREES["plane"][0] == SCAFFOLD_ORCHESTRATE_DIR


@pytest.mark.parametrize("tree", ["distributor", "plane"])
def test_a_bootstrapped_venv_survives_a_re_vendor(project, tree):
    """The hazard that only exists for the two trees the guard did not cover.

    `distributor-bootstrap.sh` builds `.dk/distributor/.venv` and `plane-bootstrap.sh` builds
    `.dk/plane/.venv` — INSIDE the tree being vendored. `.dk/plane/`'s vendor was
    `rmtree(dst)` then `copytree`, unconditionally, on every `dkify upgrade`. So an upgrade
    un-bootstrapped the Plane client every time it ran, and the symptom (`plane: command not
    found`, or an import error out of `dkd`) arrives days later pointing at anything but the
    upgrade that caused it.
    """
    from dkify.packs import VENDORED_TREES, vendor_tree

    vendor_tree(tree, project)
    venv_marker = project / VENDORED_TREES[tree][1] / ".venv" / "bin" / "python"
    venv_marker.parent.mkdir(parents=True)
    venv_marker.write_text("#!/bin/sh\n")

    vendor_tree(tree, project)

    assert venv_marker.is_file(), "the bootstrapped venv was deleted by a re-vendor"


@pytest.mark.parametrize("tree", ["distributor", "plane"])
def test_a_file_the_template_does_not_carry_stops_any_vendored_tree(project, tree):
    """The B001 mechanism, checked on the two trees that never had the check. `.dk/plane/` was
    rmtree'd with no orphan test at all, so a locally added sync module went silently."""
    from dkify.packs import VENDORED_TREES, VendoredTreeDivergence, vendor_tree

    vendor_tree(tree, project)
    orphan = project / VENDORED_TREES[tree][1] / "local_patch.py"
    orphan.write_text("# never upstreamed\n")

    with pytest.raises(VendoredTreeDivergence) as e:
        vendor_tree(tree, project)

    assert orphan.is_file(), "the file was deleted by the call that was supposed to refuse"
    assert "local_patch.py" in str(e.value)


def test_a_runtime_base_divergence_is_still_catchable_by_its_old_name(project):
    """`doctor` and `upgrade` catch `RuntimeBaseDivergence` by name around the runtime-base
    vendor. Generalising the guard must not quietly stop those handlers firing — a divergence
    that escapes them ends the whole upgrade in a traceback."""
    from dkify.packs import VendoredTreeDivergence

    vendor_runtime_base(project)
    (_vendored(project) / "connectors" / "salesforce.py").write_text("# local\n")

    with pytest.raises(RuntimeBaseDivergence):
        vendor_runtime_base(project)
    assert issubclass(RuntimeBaseDivergence, VendoredTreeDivergence)
