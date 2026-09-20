"""Re-rendering a tasks.md checkbox changes one byte and no others (T052, FR-017).

WHY THIS FILE EXISTS AT ALL. Phase 5 makes `dkify implement` write the checkbox as
part of completing a task, so the render runs on every transition rather than when
somebody asks for it. A helper that normalises spacing while it ticks a box would
turn each run into a diff across the whole file — noise in every review, and a
`git blame` that says the tool touched lines nobody edited.

The fixture is deliberately UGLY. A file that is already tidy cannot tell a
byte-preserving renderer from a reformatting one; they agree on it exactly.
"""

from __future__ import annotations

from dkify.store.work import file_sha, line_sha, render_mark

#: Every shape the renderer must leave alone, in one string. Tabs, CRLF, ragged
#: indentation, doubled spaces inside the marker, trailing whitespace, an uppercase
#: mark, and prose that contains a `- [` without being a task.
FIXTURE = (
    "# Tasks\r\n"
    "\r\n"
    "- [ ] T001 plain\n"
    "-   [ ]  T002   ragged   spacing   \n"
    "    - [x] T003 indented, already done\n"
    "\t- [ ]\tT004 tab-separated\t\n"
    "- [X] T005 uppercase mark\n"
    "- [ ] T006 mentions `- [ ] T999` inside a sentence\n"
    "Some prose with - [ ] in it that is not a task line.\n"
    "- [ ] T007 trailing spaces   \n"
)


def _lines():
    return FIXTURE.splitlines(keepends=True)


def test_ticking_a_box_changes_exactly_one_byte():
    """The claim, stated as arithmetic rather than as a vibe."""
    for original in _lines():
        for done in (True, False):
            rendered = render_mark(original, done)
            assert len(rendered) == len(original), original
            differing = [i for i, (a, b) in enumerate(zip(original, rendered)) if a != b]
            assert len(differing) <= 1, (original, differing)


def test_ragged_spacing_survives_a_tick():
    line = "-   [ ]  T002   ragged   spacing   \n"
    assert render_mark(line, True) == "-   [x]  T002   ragged   spacing   \n"


def test_indentation_and_tabs_survive():
    assert render_mark("    - [x] T003 x\n", False) == "    - [ ] T003 x\n"
    assert render_mark("\t- [ ]\tT004 x\t\n", True) == "\t- [x]\tT004 x\t\n"


def test_crlf_is_not_rewritten():
    """A file checked out on Windows must not become a whole-file diff."""
    assert render_mark("- [ ] T001 plain\r\n", True) == "- [x] T001 plain\r\n"


def test_a_line_already_in_the_wanted_state_is_returned_untouched():
    """Including an uppercase `X` somebody typed on purpose.

    Rewriting a byte to the same meaning is still a write, and the point of this
    helper is that it does not make those.
    """
    line = "- [X] T005 uppercase mark\n"
    assert render_mark(line, True) is line, "unchanged means the same object, not a copy"


def test_a_non_task_line_is_never_touched():
    """Prose containing `- [ ]` is prose. Matching it would corrupt the document."""
    prose = "Some prose with - [ ] in it that is not a task line.\n"
    assert render_mark(prose, True) == prose
    assert render_mark("# Tasks\r\n", True) == "# Tasks\r\n"


def test_a_task_line_quoting_another_task_marks_its_own_box():
    """`- [ ] T006 mentions \\`- [ ] T999\\`` — the first marker is the real one."""
    line = "- [ ] T006 mentions `- [ ] T999` inside a sentence\n"
    assert render_mark(line, True) == "- [x] T006 mentions `- [ ] T999` inside a sentence\n"


def test_rendering_the_whole_fixture_only_moves_the_marks():
    """The property that matters in aggregate: re-render everything, and the file
    differs only where a mark differs."""
    rendered = "".join(render_mark(line, True) for line in _lines())
    assert len(rendered) == len(FIXTURE)
    assert rendered.replace("[x]", "[ ]").replace("[X]", "[ ]") == \
        FIXTURE.replace("[x]", "[ ]").replace("[X]", "[ ]")


def test_a_round_trip_returns_the_original_bytes():
    """Tick then untick is identity for a line that started unticked."""
    line = "-   [ ]  T002   ragged   spacing   \n"
    assert render_mark(render_mark(line, True), False) == line


# ---------- the hashes T055 locates a hand edit with ----------

def test_a_line_hash_covers_the_whole_line_not_just_the_fields_we_parse():
    """A retitle without a checkbox change is still a change.

    Hashing only the parsed fields would report "no change" for it, which is the
    silent disagreement Phase 5 exists to end.
    """
    before = "- [ ] T001 plain\n"
    after = "- [ ] T001 plain, with a better description\n"
    assert line_sha(before) != line_sha(after)


def test_a_file_hash_moves_when_any_line_does():
    assert file_sha(FIXTURE) != file_sha(FIXTURE.replace("T001 plain", "T001 renamed"))


def test_the_hashes_are_stable_across_calls():
    assert line_sha("- [ ] T001\n") == line_sha("- [ ] T001\n")
