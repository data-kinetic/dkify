"""`--shard=i/n` (tests/conftest.py) partitions the suite: every test in exactly one shard."""

import pytest

from tests.conftest import shard_select

IDS = [f"tests/test_{m}.py::test_{t}" for m in "abcdefg" for t in range(13)]


@pytest.mark.parametrize("total", [1, 2, 3, 5])
def test_the_shards_partition_the_suite(total):
    shards = [shard_select(IDS, i, total) for i in range(1, total + 1)]
    assert set().union(*shards) == set(IDS)
    assert sum(len(s) for s in shards) == len(IDS)
    assert max(map(len, shards)) - min(map(len, shards)) <= 1


def test_a_shard_does_not_depend_on_collection_order():
    assert shard_select(IDS, 2, 3) == shard_select(list(reversed(IDS)), 2, 3)


@pytest.mark.parametrize("index, total", [(0, 3), (4, 3), (1, 0)])
def test_an_out_of_range_shard_is_refused(index, total):
    with pytest.raises(ValueError):
        shard_select(IDS, index, total)
