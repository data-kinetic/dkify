"""The pure marketplace formats (spec 016 S1): content hash, index, plugin manifest, lock.

No git and no network here; everything is bytes and parsed YAML. [NOLOG] [VERSN]
"""
from __future__ import annotations

import hashlib

import pytest

from dkify.marketplace.hashing import CONTENT_HASH, content_hash


# ---------- content hash (T002, data-model §10, FR-021) ----------

def test_content_hash_is_the_documented_byte_layout():
    files = [("b.md", b"two"), ("a/x.yaml", b"one\n")]
    expected = hashlib.sha256()
    for rel, data in sorted(files):
        expected.update(rel.encode() + b"\x00" + len(data).to_bytes(8, "big") + data)
    assert content_hash(files) == "sha256:" + expected.hexdigest()
    assert CONTENT_HASH.match(content_hash(files))


def test_content_hash_ignores_input_order():
    assert content_hash([("a", b"1"), ("b", b"2")]) == content_hash([("b", b"2"), ("a", b"1")])


def test_two_trees_that_share_a_naive_serialisation_do_not_collide():
    """D034: without the length field `a`=X, `b`=Y and `a`=X+"b\\0Y" hash the same."""
    two_files = [("a", b"X"), ("b", b"Y")]
    one_file = [("a", b"Xb\x00Y")]
    naive = [b"".join(r.encode() + b"\x00" + d for r, d in sorted(t)) for t in (two_files, one_file)]
    assert naive[0] == naive[1]  # the ambiguity the length field removes
    assert content_hash(two_files) != content_hash(one_file)


def test_content_hash_changes_with_a_rename_or_an_edit():
    base = content_hash([("a.md", b"x")])
    assert content_hash([("b.md", b"x")]) != base
    assert content_hash([("a.md", b"y")]) != base


def test_content_hash_refuses_a_repeated_path():
    with pytest.raises(ValueError, match="duplicate path"):
        content_hash([("a", b"1"), ("a", b"2")])


def test_content_hash_of_nothing_is_the_empty_digest():
    assert content_hash([]) == "sha256:" + hashlib.sha256().hexdigest()
