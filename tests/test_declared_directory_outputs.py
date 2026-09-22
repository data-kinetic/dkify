"""A task may declare a DIRECTORY as its output, and must be able to satisfy it.

Regression for a defect found in stryker-apac: `missing` was computed with an exact string
match against the touched file list, so a row declaring `` `apac-readiness/src/components/ui/` ``
could never be satisfied — a directory is never equal to a file path. Three consecutive
component tasks were permanently unverifiable no matter what they wrote, and the rejection
message ("declared output(s) not touched") pointed at the author rather than at the check.

Rows legitimately declare directories when the output is a set of files whose individual names
the row has no business enumerating.
"""

from dkify.pipeline.implement import _declared_satisfied


def test_a_directory_declaration_is_satisfied_by_a_file_beneath_it():
    assert _declared_satisfied("src/components/ui/", ["src/components/ui/table.tsx"])


def test_a_directory_declaration_without_a_trailing_slash_also_works():
    # Rows are written by hand; both spellings occur and both mean the same thing.
    assert _declared_satisfied("src/components/ui", ["src/components/ui/table.tsx"])


def test_a_directory_declaration_is_not_satisfied_by_a_sibling_directory():
    assert not _declared_satisfied("src/components/ui/", ["src/components/provenance/x.tsx"])


def test_a_prefix_does_not_match_a_same_prefixed_sibling_file():
    # `src/a` must not be satisfied by `src/ab.ts` — otherwise a task could claim an output it
    # never wrote, which is the failure mode this whole check exists to prevent.
    assert not _declared_satisfied("src/a", ["src/ab.ts"])


def test_an_exact_file_declaration_still_compares_exactly():
    assert _declared_satisfied("src/a.ts", ["src/a.ts"])
    assert not _declared_satisfied("src/a.ts", ["src/b.ts"])


def test_nothing_touched_satisfies_nothing():
    assert not _declared_satisfied("src/components/ui/", [])
