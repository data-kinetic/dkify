"""#951: a project-owned `dk-` alias is refused with no way to say "this project owns it" — the bare alias ignored the
declared escape that the `dk-` name itself honours."""

from __future__ import annotations

from dkify import validate


def _core(allow: bool) -> validate.CoreNames:
    names = validate.CoreNames({"dk-mega", "dk-plan"})
    names.allow_dk = allow
    return names


def test_a_bare_alias_is_refused_and_names_the_escape() -> None:
    why = validate.reserved_reason("mega", _core(False), harness=True)
    assert why and "bare alias of dk-mega" in why and "marketplace" in why


def test_a_project_that_declares_the_names_owns_the_alias_too() -> None:
    assert validate.reserved_reason("mega", _core(True), harness=True) is None
    assert validate.reserved_reason("dk-mega-extra", _core(True), harness=True) is None  # any dk-* name, not just core
    assert validate.reserved_reason("dk-mega-extra", _core(False), harness=True).startswith("is reserved")


def test_a_core_name_itself_is_never_owned() -> None:
    assert validate.reserved_reason("dk-plan", _core(True), harness=True) == "is a core command"
