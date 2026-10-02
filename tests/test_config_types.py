"""The field types — what a `.dk` config value is allowed to be (T015).

FR-002 names the vocabulary: `command-id`, `path`, `agent-id`, `model-alias`,
`duration`, `bool`, `enum`. Each test below is about the *failure* a type
prevents, because a type that only accepts good input is a type nobody needs:
the point of declaring one is that the first typo is loud.

`command-id` gets the most coverage. It is the type this feature exists for
(D102), and it is the only one with two distinct non-success outcomes — a dotted
value is accepted-and-reported, a misspelled one is refused.
"""

import pytest

from dkify.config.types import (
    AgentId,
    Bool,
    CommandId,
    Context,
    Duration,
    Enum,
    Field,
    FieldError,
    Int,
    Mapping,
    ModelAlias,
    Opaque,
    PathField,
    Sequence,
    Str,
    UNUSABLE,
    Where,
    TYPES,
)

WHERE = Where(".dk/pipelines/auto.yaml", "phases[0].command", line=10)


@pytest.fixture
def ctx():
    """A context with stated vocabularies, so no test depends on the machine."""
    return Context(
        commands=("dk-specify", "dk-plan", "dk-tasks", "dk-analyze"),
        agents=("claude", "codex", "goose"),
        model_aliases=("impl-mid", "impl-premium", "docs-cheap"),
    )


# ---------- the declared vocabulary ----------

def test_every_type_the_spec_names_exists():
    """FR-002 is a list; this asserts the list is the implementation's.

    Without it, "the registry supports `duration`" is a claim in a markdown file
    that nothing checks — which is the exact failure mode 009 exists to fix,
    reproduced one level up.
    """
    assert set(TYPES) >= {
        "command-id", "path", "agent-id", "model-alias", "duration", "bool", "enum",
    }


# ---------- command-id (D102, FR-006) ----------

def test_a_canonical_command_passes_through(ctx):
    assert CommandId().coerce("dk-plan", WHERE, ctx) == "dk-plan"
    assert ctx.deprecations == []


def test_a_dotted_command_is_normalized_and_recorded(ctx):
    """Accepted, because refusing it strands every pre-2.5.1 project."""
    assert CommandId().coerce("dk.plan", WHERE, ctx) == "dk-plan"

    note = ctx.deprecations[0]
    assert (note.old, note.new) == ("dk.plan", "dk-plan")
    # The report has to be findable by hand: file, key and line.
    assert ".dk/pipelines/auto.yaml" in note.message
    assert "phases[0].command" in note.message
    assert ":10" in note.message


def test_a_slash_prefixed_command_is_accepted(ctx):
    """`/dk-plan` is how a human writes it in chat, and is not a mistake."""
    assert CommandId().coerce("/dk-plan", WHERE, ctx) == "dk-plan"


def test_an_unknown_command_is_refused_with_the_closest_match(ctx):
    with pytest.raises(FieldError) as caught:
        CommandId().coerce("dk-speciffy", WHERE, ctx)
    assert caught.value.suggestion == "dk-specify"
    assert "dk-speciffy" in str(caught.value)


def test_a_malformed_command_is_refused(ctx):
    with pytest.raises(FieldError):
        CommandId().coerce("Dk Specify!", WHERE, ctx)


def test_an_empty_catalog_skips_the_membership_check():
    """A wheel with no templates is a broken install, not six unknown commands.

    Reporting "your pipeline names six commands that do not exist" when the real
    problem is that the catalog could not be read points the reader at the wrong
    file, six times.
    """
    assert CommandId().coerce("dk-anything", WHERE, Context(commands=())) == "dk-anything"


# ---------- the other declared types ----------

def test_agent_id_resolves_against_the_integrations(ctx):
    assert AgentId().coerce("claude", WHERE, ctx) == "claude"
    with pytest.raises(FieldError) as caught:
        AgentId().coerce("cluade", WHERE, ctx)
    assert caught.value.suggestion == "claude"


def test_model_alias_resolves_against_models_yaml(ctx):
    assert ModelAlias().coerce("impl-mid", WHERE, ctx) == "impl-mid"
    with pytest.raises(FieldError) as caught:
        ModelAlias().coerce("impl-mod", WHERE, ctx)
    assert caught.value.suggestion == "impl-mid"


@pytest.mark.parametrize(
    "value,seconds",
    [(30, 30), ("30", 30), ("30s", 30), ("5m", 300), ("2h", 7200), ("1d", 86400)],
)
def test_duration_accepts_seconds_and_suffixes(value, seconds, ctx):
    assert Duration().coerce(value, WHERE, ctx) == seconds


@pytest.mark.parametrize("value", ["soon", "5 fortnights", -1, True, None])
def test_duration_refuses_anything_else(value, ctx):
    with pytest.raises(FieldError):
        Duration().coerce(value, WHERE, ctx)


def test_enum_lists_its_members_and_suggests(ctx):
    on_fail = Enum(("abort", "continue", "retry"))
    assert on_fail.coerce("retry", WHERE, ctx) == "retry"
    with pytest.raises(FieldError) as caught:
        on_fail.coerce("retyr", WHERE, ctx)
    assert caught.value.suggestion == "retry"
    assert "abort, continue, retry" in str(caught.value)


def test_bool_does_not_accept_the_string_true(ctx):
    """In YAML, `"true"` quoted is a string and really is a mistake.

    The environment layer is where `"true"` legitimately means `True`, and
    `resolve._coerce_env` decodes it there — precisely so that this stays an
    error inside a file.
    """
    assert Bool().coerce(True, WHERE, ctx) is True
    with pytest.raises(FieldError):
        Bool().coerce("true", WHERE, ctx)


def test_int_does_not_accept_a_bool(ctx):
    """`bool` is an `int` in Python and is almost never what a config meant."""
    assert Int().coerce(3, WHERE, ctx) == 3
    with pytest.raises(FieldError):
        Int().coerce(True, WHERE, ctx)


def test_path_is_returned_as_declared_not_absolutised(tmp_path, ctx):
    """`upgrade` round-trips these values back into the file.

    A loader that silently absolutised them would rewrite every project-relative
    path into a machine-specific one the first time anything touched the file,
    and the next person to clone the repo would get somebody else's home
    directory in their config.
    """
    ctx.project_root = tmp_path
    assert PathField().coerce(".dk/gates.yaml", WHERE, ctx) == ".dk/gates.yaml"


def test_path_must_exist_is_checked_against_the_project_root(tmp_path, ctx):
    ctx.project_root = tmp_path
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk" / "gates.yaml").write_text("gates: []\n")

    assert PathField(must_exist=True).coerce(".dk/gates.yaml", WHERE, ctx)
    with pytest.raises(FieldError) as caught:
        PathField(must_exist=True).coerce(".dk/absent.yaml", WHERE, ctx)
    assert str(tmp_path) in str(caught.value)


def test_opaque_passes_anything_through(ctx):
    """An explicit declaration that no check applies, not an oversight."""
    blob = {"anything": [1, 2, {"at": "all"}]}
    assert Opaque().coerce(blob, WHERE, ctx) == blob


# ---------- containers (D104 / FR-003) ----------

def test_an_unknown_key_is_an_error_not_silence(ctx):
    """`additionalProperties: false`, matching the manifest's posture."""
    schema = Mapping({"on_fail": Field(Str()), "max_retries": Field(Int())})
    with pytest.raises(FieldError) as caught:
        schema.coerce({"on_fail": "abort", "max_retires": 2}, WHERE, ctx)
    assert caught.value.suggestion == "max_retries"
    assert "is not a declared key" in str(caught.value)


def test_a_missing_required_key_is_named(ctx):
    schema = Mapping({"command": Field(Str(), required=True)})
    with pytest.raises(FieldError) as caught:
        schema.coerce({}, WHERE, ctx)
    assert "command" in str(caught.value)
    assert "required" in str(caught.value)


def test_defaults_fill_in_and_are_reported_as_declared(ctx):
    schema = Mapping({
        "on_fail": Field(Enum(("abort", "continue")), default="abort"),
        "max_retries": Field(Int(), default=0),
    })
    assert schema.coerce({}, WHERE, ctx) == {"on_fail": "abort", "max_retries": 0}


def test_a_mapping_whose_keys_are_data_uses_values(ctx):
    """`orgs:` is keyed by org name — the keys *are* the data (namespace.yaml)."""
    schema = Mapping({}, values=Mapping({"repos": Field(Sequence(Str()), default=[])}))
    out = schema.coerce({"dk": {"repos": ["~/Code/carbon"]}}, WHERE, ctx)
    assert out == {"dk": {"repos": ["~/Code/carbon"]}}


def test_a_sequence_reports_the_offending_index(ctx):
    schema = Sequence(CommandId())
    with pytest.raises(FieldError) as caught:
        schema.coerce(["dk-plan", "dk-speciffy"], Where(".dk/x.yaml", "add"), ctx)
    assert "add[1]" in str(caught.value)


def test_a_sequence_can_require_a_minimum(ctx):
    with pytest.raises(FieldError):
        Sequence(Str(), min_length=1).coerce([], WHERE, ctx)


def test_a_null_mapping_or_sequence_is_empty_not_a_type_error(ctx):
    """`key:` with nothing after it parses as `None` and means "empty"."""
    assert Mapping({}).coerce(None, WHERE, ctx) == {}
    assert Sequence(Str()).coerce(None, WHERE, ctx) == []


# ---------- collecting mode: every problem, not just the first ----------
#
# Phase 2 migrated `tags.yaml` and `models.yaml` onto the registry and deliberately
# left them UNTYPED, recording why at each declaration site: their loaders degrade on
# bad input and `coerce` is fail-fast, so typing them would have swapped one contract
# for another silently. `validate` is the missing half.

def _row():
    return Mapping(
        {
            "id": Field(Str(), required=True),
            "severity": Field(Enum(("error", "warn", "info")), default="error"),
            "title": Field(Str(), default=""),
        },
        identity="id",
    )


def _at(key="tags"):
    return Where(".dk/tags.yaml", key)


def test_a_bad_optional_field_falls_back_and_the_entry_survives():
    """A tag whose severity is misspelled is still a tag.

    Refusing it would lose a working check over a typo in its label — which is the
    trade `coerce` forces and the reason these files were never typed.
    """
    out, problems = _row().validate(
        {"id": "NOLOG", "severity": "warnn"}, _at("tags[0]"), Context()
    )
    assert out["id"] == "NOLOG"
    assert out["severity"] == "error", "the declared default, not the bad value"
    assert [p.message for p in problems] == ["'warnn' is not one of error, warn, info"]
    assert problems[0].suggestion == "warn"


def test_an_entry_with_no_identity_is_dropped_not_repaired():
    """Nothing downstream can key on it. A tag with no id is not a damaged tag."""
    out, problems = _row().validate({"severity": "warn"}, _at("tags[0]"), Context())
    assert out is UNUSABLE
    assert "is required and absent" in problems[0].message


def test_one_bad_row_drops_alone():
    """`load_tags(strict=False)`'s promise, in the type system: "a broken tag should
    not make the CLI unusable"."""
    out, problems = Sequence(_row()).validate(
        [{"id": "A"}, {"severity": "warn"}, {"id": "C"}], _at(), Context()
    )
    assert [r["id"] for r in out] == ["A", "C"]
    assert len(problems) == 1


def test_a_problem_is_labelled_by_identity_not_by_index():
    """`tags[NOLOG]` beats `tags[3]`: one you can act on, one you go counting for."""
    _, problems = Sequence(_row()).validate(
        [{"id": "A"}, {"id": "NOLOG", "severity": "nope"}], _at(), Context()
    )
    assert problems[0].where.key == "tags[NOLOG].severity"


def test_a_row_too_broken_to_name_itself_falls_back_to_its_index():
    _, problems = Sequence(_row()).validate([{"severity": "warn"}], _at(), Context())
    assert problems[0].where.key == "tags[0].id"


def test_an_unknown_key_reports_without_discarding_the_entry():
    """D104 is an ERROR fail-fast and a REPORT here.

    Collecting mode is for files already read leniently; discarding a whole entry
    over an unrecognised key is the `models.yaml` failure — a typo taking the good
    data with it.
    """
    out, problems = _row().validate(
        {"id": "NOLOG", "nonsense": 1}, _at("tags[0]"), Context()
    )
    assert out["id"] == "NOLOG"
    assert "is not a declared key" in problems[0].message


def test_collecting_finds_every_problem_where_coerce_finds_one():
    """The distinction the mode exists for."""
    rows = [{"id": "A", "severity": "x"}, {"id": "B", "severity": "y"}]
    _, problems = Sequence(_row()).validate(rows, _at(), Context())
    assert len(problems) == 2

    with pytest.raises(FieldError):
        Sequence(_row()).coerce(rows, _at(), Context())


def test_an_explicit_null_is_still_not_set_in_collecting_mode():
    """The Phase 3 rule survives the second code path rather than being restated in it."""
    out, problems = _row().validate(
        {"id": "NOLOG", "title": None}, _at("tags[0]"), Context()
    )
    assert out["title"] == ""
    assert problems == []


def test_a_scalar_has_nothing_to_collect():
    """The first problem is the only problem, so the default is coerce-with-catch."""
    out, problems = Enum(("a", "b")).validate("z", _at("x"), Context())
    assert out is UNUSABLE
    assert len(problems) == 1

    ok, none = Enum(("a", "b")).validate("a", _at("x"), Context())
    assert ok == "a" and none == []


# ---------- app command IDs (spec 015 FR-009, FR-031) ----------

def test_a_registered_app_id_round_trips_verbatim(tmp_path, monkeypatch):
    from tests.app_harness_fixtures import make_harness

    def refuse(value):
        raise AssertionError(f"normalize_command saw {value!r}")

    make_harness(tmp_path, "dataset")
    monkeypatch.setattr("dkify.command_names.normalize_command", refuse)
    ctx = Context(project_root=tmp_path)
    assert CommandId().coerce("dataset-onboard", WHERE, ctx) == "dataset-onboard"
    assert CommandId().coerce("/dataset-onboard", WHERE, ctx) == "dataset-onboard"
    assert ctx.deprecations == []


def test_an_unregistered_app_shaped_id_is_still_refused(tmp_path):
    with pytest.raises(FieldError):
        CommandId().coerce("dataset-onboard", WHERE, Context(project_root=tmp_path))
