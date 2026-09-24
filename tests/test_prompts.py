"""The pack picker — parsing, re-prompting, and the panel.

Pack selection used to be one `typer.prompt` whose failure mode was `raise typer.Exit(1)`:
mistype a slug and the whole `dkify init` died, having done nothing. The parsing is pure and
the prompting takes its read function as an argument, so all of this is testable without a TTY.
"""

import io

import pytest
from rich.console import Console

from dkify.scaffold.prompts import (
    Choice,
    PromptAborted,
    SelectionError,
    badges,
    build_choices,
    install_plan,
    parse_selection,
    render_install_plan,
    scripted,
    select_many,
    summarize,
)

CHOICES = [
    Choice(key="cf", summary="Bank sync", n_commands=8),
    Choice(key="ci", summary="Customer intelligence", n_commands=13),
    Choice(key="gtm", summary="Growth model", n_commands=14),
    Choice(key="kw", summary="Knowledge work", n_commands=8),
    Choice(key="pitch", summary="Investor materials", n_commands=10),
]


def _cap() -> Console:
    return Console(file=io.StringIO(), width=100, no_color=True)


# ---------- parsing ----------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("", []),
        ("   ", []),
        ("none", []),
        ("-", []),
        ("cf", ["cf"]),
        ("cf,gtm", ["cf", "gtm"]),
        ("cf gtm", ["cf", "gtm"]),          # whitespace separates too
        ("CF, GTM", ["cf", "gtm"]),          # case-insensitive
        ("1", ["cf"]),
        ("1,3", ["cf", "gtm"]),
        ("1-3", ["cf", "ci", "gtm"]),
        ("3-1", ["cf", "ci", "gtm"]),        # either direction
        ("all", ["cf", "ci", "gtm", "kw", "pitch"]),
        ("*", ["cf", "ci", "gtm", "kw", "pitch"]),
        ("1,cf,1", ["cf"]),                  # de-duplicated
        ("gtm,cf", ["cf", "gtm"]),           # re-ordered into registry order
        ("5,1", ["cf", "pitch"]),
    ],
)
def test_parse_selection(raw, expected):
    assert parse_selection(raw, CHOICES) == expected


@pytest.mark.parametrize(
    "raw,fragment",
    [
        ("nope", "not a pack"),
        ("0", "out of range"),
        ("9", "out of range"),
        ("1-9", "out of range"),
        ("all,cf", "already selects everything"),
        ("none,cf", "cannot be combined"),
    ],
)
def test_bad_input_raises_a_fixable_message(raw, fragment):
    with pytest.raises(SelectionError) as e:
        parse_selection(raw, CHOICES)
    assert fragment in str(e.value)


def test_an_unknown_slug_suggests_the_near_miss():
    with pytest.raises(SelectionError) as e:
        parse_selection("gtn", CHOICES)
    assert "gtm" in str(e.value)


def test_the_error_lists_what_is_available():
    with pytest.raises(SelectionError) as e:
        parse_selection("zzz", CHOICES)
    for c in CHOICES:
        assert c.key in str(e.value)


def test_a_slug_is_matched_before_being_read_as_a_range():
    """A pack whose slug looks like `1-2` must resolve as itself, not as a range."""
    odd = [*CHOICES, Choice(key="1-2", summary="oddly named", n_commands=1)]
    assert parse_selection("1-2", odd) == ["1-2"]


def test_a_manifest_name_is_accepted_as_well_as_its_slug():
    choices = [Choice(key="corp", summary="x", meta={"name": "corporate-finance"})]
    assert parse_selection("corporate-finance", choices) == ["corp"]


# ---------- the loop ----------


def test_a_typo_re_prompts_instead_of_dying():
    """THE DEFECT. A mistyped slug used to end `dkify init` outright."""
    read = scripted("nope", "cf,gtm")
    assert select_many(CHOICES, read=read, out=_cap()) == ["cf", "gtm"]


def test_the_table_is_reprinted_after_the_first_error():
    """The error message has usually pushed the table off the screen."""
    out = _cap()
    select_many(CHOICES, read=scripted("nope", "cf"), out=out)
    text = out.file.getvalue()
    assert text.count("pitch") >= 2  # once in the first table, once in the reprint


def test_attempts_are_bounded():
    with pytest.raises(PromptAborted):
        select_many(CHOICES, read=scripted("a", "b", "c", "d"), out=_cap(), attempts=3)


def test_eof_aborts_immediately():
    """This is what CI hits; it must not spin through its attempts."""
    with pytest.raises(PromptAborted):
        select_many(CHOICES, read=scripted(), out=_cap())


def test_non_interactive_never_prompts():
    calls = []

    def read(_p):
        calls.append(_p)
        return "cf"

    with pytest.raises(PromptAborted):
        select_many(CHOICES, read=read, out=_cap(), interactive=False)
    assert calls == []


def test_preselected_short_circuits():
    assert select_many(CHOICES, read=scripted(), out=_cap(), preselected=["gtm"]) == ["gtm"]


def test_blank_means_no_packs():
    assert select_many(CHOICES, read=scripted(""), out=_cap()) == []


# ---------- summaries and badges ----------


def test_an_authored_summary_wins():
    assert summarize({"summary": "short and clear", "description": "long thing."}) == "short and clear"


def test_the_fallback_takes_the_first_sentence():
    assert summarize({"description": "First bit. Second bit."}) == "First bit."


def test_a_long_summary_truncates_on_a_word_boundary():
    """Mid-word truncation reads as corruption rather than elision."""
    got = summarize({"summary": "alpha beta gamma delta epsilon zeta eta theta iota"}, width=20)
    assert got.endswith("…")
    assert "…" not in got[:-1]
    assert got[:-1].strip().split()[-1] in {"alpha", "beta", "gamma", "delta"}


def test_badges_name_every_requirement_kind():
    got = badges(
        {"requires": {"services": ["postgres"], "mcp": ["hubspot"], "env": ["A", "B"], "consumes": ["gtm"]}}
    )
    assert "svc:postgres" in got
    assert "mcp:hubspot" in got
    assert "env:2" in got
    assert "needs:gtm" in got


def test_build_choices_marks_installed_packs():
    registry = {"cf": {"slug": "cf", "description": "x."}, "gtm": {"slug": "gtm", "description": "y."}}
    choices = {c.key: c for c in build_choices(registry, {"gtm"})}
    assert choices["gtm"].installed is True
    assert choices["cf"].installed is False


# ---------- the install plan ----------


def test_the_plan_aggregates_requirements_across_the_selection(tmp_path):
    manifests = [
        {"slug": "gtm", "commands": [1, 2], "requires": {"services": ["postgres", "metabase"], "env": ["A"]}},
        {"slug": "cf", "commands": [1], "requires": {"env": ["B", "C"]}},
    ]
    plan = install_plan(
        manifests, project_root=tmp_path, project_name="proj", agents=["claude"]
    )
    assert plan.services == ("postgres", "metabase")
    assert [v for v, _ in plan.env_vars] == ["A", "B", "C"]
    assert plan.commands == 3
    assert any("provision proj gtm" in f for f in plan.followups)
    assert any("services up" in f for f in plan.followups)


def test_the_plan_flags_an_unmet_consumes(tmp_path):
    """`requires.consumes` was declared by pitch and read by nothing.

    A pack that reads another's ledger produces nothing useful without it, and finding that
    out at the first command is the expensive way to learn it.
    """
    plan = install_plan(
        [{"slug": "pitch", "requires": {"consumes": ["gtm"]}}],
        project_root=tmp_path,
        project_name="proj",
        agents=["claude"],
    )
    assert plan.missing_consumes == (("pitch", "gtm"),)


def test_an_unmet_consumes_is_satisfied_by_an_already_installed_pack(tmp_path):
    plan = install_plan(
        [{"slug": "pitch", "requires": {"consumes": ["gtm"]}}],
        project_root=tmp_path,
        project_name="proj",
        agents=["claude"],
        installed={"gtm"},
    )
    assert plan.missing_consumes == ()


def test_the_plan_names_the_agent_config_an_mcp_server_lands_in(tmp_path):
    plan = install_plan(
        [{"slug": "gtm", "requires": {"mcp": ["hubspot"]}}],
        project_root=tmp_path,
        project_name="proj",
        agents=["claude", "goose"],
    )
    paths = {path for _logical, _agent, path in plan.mcp}
    assert ".mcp.json" in paths                  # claude
    assert ".goose/extensions.yaml" in paths     # goose


def test_rendering_the_plan_states_the_consumes_warning(tmp_path):
    out = _cap()
    plan = install_plan(
        [{"slug": "pitch", "requires": {"consumes": ["gtm"]}}],
        project_root=tmp_path,
        project_name="proj",
        agents=["claude"],
    )
    render_install_plan(plan, out=out)
    text = out.file.getvalue()
    assert "pitch" in text and "gtm" in text


def test_a_blank_answer_at_the_real_prompt_means_none(monkeypatch):
    """Backport of #328. The prompt offers "blank for none", but with no default click
    re-asked on an empty answer before `parse_selection` saw it, so interactive init that
    took every default looped on `packs:` until EOF. Drives the REAL reader (read=None)."""
    import typer
    from typer.testing import CliRunner

    app = typer.Typer()

    @app.command()
    def pick() -> None:
        typer.echo(repr(select_many(CHOICES, out=_cap())))

    result = CliRunner().invoke(app, [], input="\n")
    assert result.exit_code == 0, result.output
    assert "[]" in result.output
    assert result.output.count("packs") == 1
