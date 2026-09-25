"""`--shard=i/n` (tests/conftest.py) partitions the suite: every test in exactly one shard.

The slices are packed by measured duration (LPT), so the partition has to hold for any
weights — including none, stale ones, and ones naming tests that no longer exist.
"""

import json

import pytest

from tests.conftest import DURATIONS_FILE, load_durations, shard_select

IDS = [f"tests/test_{m}.py::test_{t}" for m in "abcdefg" for t in range(13)]

#: Skewed on purpose: a few long tests, a long tail of short ones, and some unknown.
WEIGHTS = {nodeid: (40.0 if i % 23 == 0 else 0.05 * (i % 7) + 0.01)
           for i, nodeid in enumerate(IDS) if i % 5}


def _shards(total, durations=None, ids=IDS):
    return [shard_select(ids, i, total, durations) for i in range(1, total + 1)]


@pytest.mark.parametrize("durations", [None, {}, WEIGHTS], ids=["none", "empty", "weighted"])
@pytest.mark.parametrize("total", [1, 2, 3, 5, 6])
def test_the_shards_partition_the_suite(total, durations):
    shards = _shards(total, durations)
    assert set().union(*shards) == set(IDS)
    assert sum(len(s) for s in shards) == len(IDS)


@pytest.mark.parametrize("total", [1, 2, 3, 5])
def test_without_weights_the_shards_balance_by_count(total):
    shards = _shards(total)
    assert max(map(len, shards)) - min(map(len, shards)) <= 1


@pytest.mark.parametrize("total", [2, 3, 5, 6])
def test_weighted_shards_balance_by_time(total):
    """LPT's bound: no slice exceeds another by more than the single longest test."""
    mean = sum(WEIGHTS.values()) / len(WEIGHTS)
    weight = {n: WEIGHTS.get(n, mean) for n in IDS}
    loads = [sum(weight[n] for n in s) for s in _shards(total, WEIGHTS)]
    assert max(loads) - min(loads) <= max(weight.values())


def test_a_long_test_does_not_share_a_shard_with_another_while_one_is_free():
    ids = ["t::long_a", "t::long_b", "t::short_1", "t::short_2"]
    durations = {"t::long_a": 100, "t::long_b": 90, "t::short_1": 1, "t::short_2": 1}
    a, b = _shards(2, durations, ids)
    assert {"t::long_a", "t::long_b"} - a and {"t::long_a", "t::long_b"} - b


def test_an_unknown_test_weighs_the_mean():
    """A new test is neither free (piling onto one shard) nor ruinous."""
    ids = ["t::known_1", "t::known_2", "t::new"]
    durations = {"t::known_1": 10.0, "t::known_2": 30.0}
    # Mean 20: known_2 (30) alone, then new (20) and known_1 (10) share the other shard.
    assert _shards(2, durations, ids) == [{"t::known_2"}, {"t::new", "t::known_1"}]


@pytest.mark.parametrize("durations", [None, WEIGHTS])
def test_a_head_start_moves_work_off_shard_one_without_breaking_the_partition(durations):
    """Shard 1's job also runs the vendored suite; the packing routes around that."""
    plain = _shards(3, durations)
    started = [shard_select(IDS, i, 3, durations, head_start=50.0) for i in (1, 2, 3)]
    assert set().union(*started) == set(IDS)
    assert sum(len(s) for s in started) == len(IDS)
    mean = sum(WEIGHTS.values()) / len(WEIGHTS) if durations else 1.0
    weight = {n: (durations or {}).get(n, mean) for n in IDS}
    assert sum(map(weight.get, started[0])) < sum(map(weight.get, plain[0]))


@pytest.mark.parametrize("durations", [None, WEIGHTS])
def test_a_shard_does_not_depend_on_collection_order(durations):
    assert shard_select(IDS, 2, 3, durations) == shard_select(list(reversed(IDS)), 2, 3, durations)


@pytest.mark.parametrize("index, total", [(0, 3), (4, 3), (1, 0)])
def test_an_out_of_range_shard_is_refused(index, total):
    with pytest.raises(ValueError):
        shard_select(IDS, index, total)


def test_the_committed_weights_are_readable():
    """A corrupt file would silently fall back to count balancing; say so instead."""
    raw = json.loads(DURATIONS_FILE.read_text())
    assert raw and all(isinstance(v, (int, float)) and v >= 0 for v in raw.values())
    assert load_durations() == {k: float(v) for k, v in raw.items()}


def test_an_unreadable_weights_file_means_no_weights(tmp_path):
    bad = tmp_path / "d.json"
    bad.write_text("not json")
    assert load_durations(bad) == {}
    assert load_durations(tmp_path / "missing.json") == {}
