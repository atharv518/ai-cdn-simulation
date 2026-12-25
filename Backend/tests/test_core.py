from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

from modules.cache_manager import Cache
from modules.failover import Failover
from modules.telemetry import Telemetry, STATE
from modules.validation import BOUNDS, InvalidInput, validate_config


@pytest.mark.parametrize("field", BOUNDS)
def test_bounds(field):
    low, high, integer = BOUNDS[field]
    for valid in [low, high]:
        validate_config({field: valid})
    for bad in [low - 1, high + 1, True, None, "1", float("nan"), float("inf")]:
        with pytest.raises(InvalidInput):
            validate_config({field: bad})
    if integer:
        with pytest.raises(InvalidInput):
            validate_config({field: low + 0.5})


@pytest.mark.parametrize("config", [
    {}, {"typo": 1}, {"weights": {"latency": 0}}, {"weights": {"foo": 1}},
    {"preferred_region": "unknown"}, {"availability": "ok"}, {"algorithm": []},
])
def test_invalid_config(config):
    with pytest.raises(InvalidInput):
        validate_config(config, ["a"])


def load(key):
    return {"key": key}, 200


def test_lru_expiry_and_invalidation():
    clock = Mock(return_value=0)
    cache = Cache(10, 10, clock)
    for key in range(10):
        cache.resolve(key, load)
    assert cache.resolve(0, load)[2] == "hit"
    cache.resolve(10, load)
    assert cache.stats()["evictions"] == 1
    assert cache.resolve(0, load)[2] == "hit"
    assert cache.resolve(1, load)[2] == "miss"
    assert cache.invalidate(1) == 1
    clock.return_value = 10
    assert cache.stats()["occupancy"] == 0
    assert cache.stats()["expirations"] == 9


def test_inflight_fill_cannot_undo_invalidation():
    cache = Cache(10, 10)

    def delayed(key):
        cache.invalidate(key)
        return load(key)

    cache.resolve("a", delayed)
    assert cache.stats()["occupancy"] == 0


def test_concurrent_cache_is_bounded():
    cache = Cache(10, 10)
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda key: cache.resolve(key % 20, load), range(500)))
    stats = cache.stats()
    assert stats["occupancy"] == 10
    assert stats["hits"] + stats["misses"] == 500


def test_consecutive_health_checks():
    clock = Mock(return_value=0)
    log = Mock()
    regions = {"a": {"deployment_type": "deployed"}, "b": {"deployment_type": "deployed"},
               "c": {"deployment_type": "simulated"}}
    health = Failover(regions, log, 2, 2, 5, 1, clock)
    health.observe("a", False)
    health.observe("a", True)
    health.observe("a", False)
    assert health.candidates("a") == ["a", "b"]
    clock.return_value = 2
    health.observe("a", False)
    assert health.candidates("a") == ["b"]
    health.observe("a", True)
    assert health.candidates("a") == ["b"]
    clock.return_value = 5
    health.observe("a", True)
    assert health.candidates("a") == ["a", "b"]
    state = health.snapshot()["a"]
    assert state["failover_time_ms"] == 2000
    assert state["recovery_time_ms"] == 3000
    assert log.record.call_count == 2


@pytest.mark.parametrize("key", STATE)
def test_shared_state_ttl_and_outage(key):
    clock = Mock(return_value=0)
    store = Mock()
    state = Telemetry(store, clock)
    assert state.set_state(key, {"value": 1})
    store.write.assert_called_once_with(key, {"value": 1}, 2)
    store.read.return_value = {"value": 2}
    clock.return_value = 4
    assert state.get_state(key)["value"] == 1
    store.read.assert_not_called()
    clock.return_value = 5
    assert state.get_state(key)["value"] == 2
    store.read.side_effect = TimeoutError
    clock.return_value = 10
    assert state.get_state(key)["value"] == 2
    store.write.side_effect = TimeoutError
    assert not state.set_state(key, {"value": 3})
    assert state.get_state(key)["value"] == 3
