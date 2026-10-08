"""context.without_3x: dkify 3.x blocks leave a Markdown context file, and nothing outside one does."""

from dkify import context

BEGIN = "<!-- dk:generated:begin — edited by dkify; your notes outside this block are preserved -->"
OLD = f"{BEGIN}\nold\n{context.MD_END}"
NEW = f"{context.MD_START}\nnew\n{context.MD_END}"


def test_the_first_3x_block_becomes_the_place_of_the_3_5_one():
    assert context.without_3x(f"A\n{OLD}\nZ\n", place=True) == f"A\n{context.MD_START}{context.MD_END}\nZ\n"
    assert context.without_3x(f"A\n{OLD}\nZ\n") == "A\n\nZ\n"  # CLAUDE.md: 3.5 renders no block there


def test_beside_a_3_5_block_every_3x_block_just_leaves():
    assert context.without_3x(f"A\n{NEW}\nB\n{OLD}\nZ\n", place=True) == f"A\n{NEW}\nB\n\nZ\n"
    assert context.without_3x(f"{OLD}\nB\n{NEW}\n", place=True) == f"\nB\n{NEW}\n"


def test_an_unterminated_3x_marker_takes_nothing_with_it():
    """Planted violation: a bare `.*?` ran from the orphan marker to the 3.5 block's end marker,
    and took the 3.5 block and the notes between them with it."""
    text = f"A\n{BEGIN}\nold, cut short\n\nMINE\n{NEW}\nZ\n"
    assert context.without_3x(text, place=True) == text == context.without_3x(text)


def test_a_file_without_a_3x_block_is_returned_as_it_is():
    for text in ("", "plain\n", f"A\n{NEW}\nZ\n", f"a stray {context.MD_END}\n"):
        assert context.without_3x(text, place=True) == text == context.without_3x(text)
