"""The `.dk/make/` build system — one entrypoint, one interpreter, one registry.

WHY THE GENERATOR SHIPS A BUILD FILE AT ALL. It did not, and the deployment that grew one
recorded exactly what that cost. Paraphrasing its own comments:

  * `make test` was one pack's target, defined under the bare name `test`. Six other trees had
    suites and none of them ran. Somebody ran `make test`, watched one suite pass, and reported
    the work verified. A green light covering a seventh of the evidence does not fail — it
    reassures.
  * Pack files arrive through a glob include, so the second pack to define `test:` would have
    won it outright. Make resolves duplicate recipes by keeping the last one read and *warning*,
    exit code 0. A warning on stderr, in a repo whose agents read the exit code, is a suite that
    stops running while the build stays green.
  * The interpreter was named once per pack at the top of a single 231-line file, so packs that
    never got a line ran under another pack's venv via a hand-typed PYTHONPATH.

The design that answers all three: `common.mk` holds the one interpreter and the `dk-pack`
registry macro; one `<slug>.mk` per pack registers itself and owns its targets; `suites.mk` —
included last, by name — builds `test-<slug>` and the `test` aggregate from the completed
registry, and carries two guards (`lint-make`, `lint-suites`) that turn both silent failures
into build failures.

WHAT THIS MODULE OWNS. `common.mk` and `suites.mk` are generated: dkify wrote them and should
be able to improve them. The root `Makefile` is generated but only when dkify wrote it — a
project with its own Makefile keeps it. Per-pack `<slug>.mk` is seeded once and then the
pack's: the file says "add your targets here", so refreshing it would delete them.
"""

from __future__ import annotations

from pathlib import Path

SCAFFOLD_MAKE_DIR = "scaffold-make"

#: Refreshed by `dkify upgrade`, because dkify owns their contents.
GENERATED = ("common.mk", "suites.mk")

#: How we know a root `Makefile` is ours to update. A project that had its own Makefile before
#: dkify arrived must keep it — overwriting someone's build entrypoint because they happened to
#: run an upgrade is not a trade anyone agreed to.
MAKEFILE_MARKER = "include .dk/make/common.mk"


def render(text: str, *, project_name: str) -> str:
    """`{{PROJECT}}` substitution. The same `{{}}` convention `dk_runtime.report` already uses."""
    return text.replace("{{PROJECT}}", project_name)


def pack_mk(
    slug: str,
    runtime_rel: str,
    services: list[str] | None = None,
    *,
    has_tests: bool = True,
    noun: str = "pack",
) -> str:
    """The registration file for one suite-carrying tree.

    Generated from the manifest rather than shipped per pack, because six of seven real pack
    files are this one line — and a stub shipped in the template tree is a file someone has to
    remember to add when they author a pack, which is precisely the omission `lint-suites`
    exists to catch.

    `noun` only spells the prose. It exists because the same file registers the vendored
    `.dk/distributor/` and `.dk/plane/` trees, and a header reading "distributor pack" sends
    whoever opens it looking for a `templates/packs/distributor/` that does not exist.
    """
    svc = " ".join(services or [])
    third = f",{svc}" if svc else ""
    # A pack with no tests/ directory gets the file but not the registration.
    #
    # `dk-pack` registers a SUITE. Registering a runtime that has no tests makes `make test`
    # run pytest over an empty tree, which exits 5 ("no tests collected") and fails the
    # aggregate — so a pack that simply has not been given tests yet reads as a broken one, and
    # the summary that is supposed to tell you which suites ran becomes noise you learn to
    # ignore. The file is still written, because it is also where the pack's own make targets
    # live; uncomment the call when the suite exists. `lint-suites` covers the other direction:
    # a tests/ directory that nothing runs is a hard failure.
    call = f"$(call dk-pack,{slug},{runtime_rel}{third})"
    registration = call if has_tests else (
        f"# No tests/ directory yet, so there is no suite to register. Uncomment when there is:\n"
        f"# {call}"
    )
    return f"""\
# {slug} {noun}.
#
# Registration, and anywhere you want {slug}'s own make targets. The interpreter is $(PY) from
# common.mk — never a venv path spelled here, or the "one interpreter for every suite" claim
# stops being true the first time someone reads this file for an example.
#
# Namespace new targets (`{slug}-report`, not `report`): `lint-make` fails the build when two
# .dk/make files define the same target, because make itself would only warn and silently run
# one of them.
#
# The third argument to dk-pack is the services this {noun} declares, which is where
# `make provision` gets its slug list. It comes from the manifest; do not edit it by hand.

{registration}
"""


def install(
    project_root: Path,
    templates_dir: Path,
    *,
    project_name: str,
) -> list[str]:
    """Install `Makefile` + `.dk/make/{common,suites}.mk`. Returns what it created.

    Skip-if-exists here; refreshing is `dkify upgrade`'s job, through the manifest.
    """
    src = templates_dir / SCAFFOLD_MAKE_DIR
    if not src.is_dir():
        return []
    created: list[str] = []

    make_dir = project_root / ".dk" / "make"
    make_dir.mkdir(parents=True, exist_ok=True)
    for name in GENERATED:
        target = make_dir / name
        if target.exists():
            continue
        target.write_text(render((src / name).read_text(), project_name=project_name))
        created.append(str(target.relative_to(project_root)))

    root_makefile = project_root / "Makefile"
    if not root_makefile.exists():
        root_makefile.write_text(render((src / "Makefile").read_text(), project_name=project_name))
        created.append("Makefile")
    elif MAKEFILE_MARKER not in root_makefile.read_text():
        # Someone else's build entrypoint. Say what to add; do not touch it.
        created.append("Makefile (yours — add the three includes to wire up .dk/make/)")

    # Register any vendored tree already on disk. `init` vendors `.dk/distributor/` and
    # `.dk/plane/` before it calls this, so a project created with either feature on leaves here
    # with its suite registered — without which `lint-suites`, now that it globs those two
    # directories, would fail the build on the very first `make test` of a brand-new project.
    # Registering from disk rather than from a flag is also the rule the rest of this module
    # follows: the suite that exists is the suite that runs.
    for slug in VENDORED_SUITES:
        registered = install_vendored(project_root, slug)
        if registered:
            created.append(registered)
    return created


def install_pack(project_root: Path, slug: str, manifest: dict) -> str | None:
    """Register a pack with the build system. No-op when there is no build system."""
    make_dir = project_root / ".dk" / "make"
    if not (make_dir / "common.mk").exists():
        return None
    target = make_dir / f"{slug}.mk"
    if target.exists():
        return None  # seeded once; the pack's own targets live there now

    from dkify.packs import pack_dir

    runtime = pack_dir(project_root, slug) / "runtime"
    if not runtime.is_dir():
        return None
    services = (manifest.get("requires") or {}).get("services") or []
    from dkify import __version__
    from dkify.scaffold import manifest as mf
    from dkify.scaffold.refresh import Artifact, IncompleteSetupError, Status, apply

    art = Artifact(str(target.relative_to(project_root)), "seeded", lambda: pack_mk(
        slug, str(runtime.relative_to(project_root)), services,
        has_tests=(runtime / "tests").is_dir()).encode(),
        "dkify.scaffold.makefiles:pack_mk", owner=f"pack:{slug}")
    m = mf.load(project_root)
    mf.require_writable(m)
    report = apply([art], m, project_root, dkify_version=__version__)
    mf.save(project_root, m, dkify_version=__version__)
    if report.of(Status.BLOCKED):
        raise IncompleteSetupError((o.artifact.rel for o in report.of(Status.BLOCKED)),
                                   retry="the setup command")
    return art.rel if report.wrote_anything else None



#: The vendored trees that carry their own suite, and where they land in a project. Keyed by the
#: make slug, which is also the `.dk/make/<slug>.mk` filename.
#:
#: WHY THEY ARE HERE AT ALL. `.dk/distributor/` ships 27 test modules and `.dk/plane/` ships 18.
#: Both vendor into every project that enables the feature, and until this existed neither had a
#: runner — 45 modules of provider layer, router, gate and sync-engine coverage, landing in a
#: project and sitting inert. `lint-suites`, whose entire job is catching a `tests/` directory
#: with nothing to run it, globbed only `.dk/packs/*/runtime` and `.dk-*/runtime`, so it did not
#: see them either: the guard against silently-unrun suites was itself silent about the two
#: largest. That is the same defect the make system was ported to fix, in the two trees it did
#: not cover.
VENDORED_SUITES = {
    "plane": ".dk/plane",
}


def retire_vendored_suite(project_root: Path, slug: str, dry: bool = False) -> str | None:
    """Retire only dkify's registration, retaining a project's custom targets."""
    if slug != "distributor":
        raise ValueError(f"unsupported retired suite: {slug}")
    from dkify.scaffold.safe_paths import safe_project_path

    target = project_root / ".dk/make" / f"{slug}.mk"
    if not safe_project_path(project_root, target):
        return "kept unsafe path"
    if not target.is_file():
        return None
    current = target.read_bytes()
    pristine = {
        pack_mk(slug, ".dk/distributor", has_tests=has_tests, noun="vendored tree").encode()
        for has_tests in (True, False)
    }
    if current in pristine:
        if not dry:
            target.unlink()
        return "removed"
    lines = current.splitlines(keepends=True)
    registration = f"$(call dk-pack,{slug},.dk/distributor)".encode()
    # Only the exact line dkify contributed is ours to remove. Other suite
    # registrations, comments and recipe text are the project's own content.
    retained = [line for line in lines if line.rstrip(b"\r\n") not in (registration, b"# " + registration)]
    if retained == lines:
        return None
    if not dry:
        target.write_bytes(b"".join(retained))
    return "kept your targets"


def install_vendored(project_root: Path, slug: str, *, dry_run: bool = False) -> str | None:
    """Register a vendored tree (`distributor`, `plane`) with the build system.

    Written by `upgrade` (and `init`) after the tree is vendored, not before: registration
    follows the SUITE, exactly as `install_pack` does. A `dk-pack` call naming a directory that
    is not there fails the whole build at parse time, not just that one target — so a project
    with the distributor switched off must not carry a distributor registration.

    Seeded once, then the project's, for the same reason `<slug>.mk` is: the file is also where
    a project would put its own `distributor-*` targets, and refreshing it would delete them.

    `dry_run=True` answers "would this write?" without writing, so `dkify upgrade --check` — a
    command whose entire value is that running it changes nothing — can still name the file. A
    check that stayed silent here would report a project up to date while `make test` failed on
    `lint-suites`, which is worse than not checking.
    """
    make_dir = project_root / ".dk" / "make"
    if not (make_dir / "common.mk").exists():
        return None  # no build system here
    target = make_dir / f"{slug}.mk"
    if target.exists():
        return None
    rel = VENDORED_SUITES[slug]
    tree = project_root / rel
    if not tree.is_dir():
        return None
    # `has_tests` is not a formality here. `.dk/plane/tests/` and `.dk/distributor/tests/` are
    # both present in the templates today, but a project can be vendored from an older dkify
    # that shipped one without the other, and registering a suite with no tests makes pytest
    # exit 5 and fails the aggregate — a tree that simply has no tests reading as a broken one.
    if not dry_run:
        target.write_text(
            pack_mk(slug, rel, has_tests=(tree / "tests").is_dir(), noun="vendored tree")
        )
    return str(target.relative_to(project_root))


def remove_pack(project_root: Path, slug: str) -> bool:
    """Deregister a pack. A registration pointing at a deleted tree fails the whole build."""
    target = project_root / ".dk" / "make" / f"{slug}.mk"
    if target.exists():
        target.unlink()
        return True
    return False


def registered_suites(project_root: Path) -> list[str]:
    """Slugs currently registered, parsed from the .mk files. A test hook, and doctor's input."""
    make_dir = project_root / ".dk" / "make"
    if not make_dir.is_dir():
        return []
    import re

    out: list[str] = []
    for mk in sorted(make_dir.glob("*.mk")):
        # Line-anchored, so a COMMENTED-OUT call does not read as a registration. A pack
        # awaiting its first suite ships exactly that, and counting it would make `doctor` and
        # `lint-suites` believe a suite is registered when make will never see it.
        for line in mk.read_text().splitlines():
            if line.lstrip().startswith("#"):
                continue
            out += re.findall(r"\$\(call\s+dk-pack,\s*([^,)\s]+)", line)
    return out
