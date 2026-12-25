"""Process-local LRU. Fetch outside the lock and veto stale in-flight fills."""
from collections import OrderedDict
from threading import RLock
from time import monotonic

from modules.validation import validate_config


class Cache:
    def __init__(self, capacity, ttl_s, clock=monotonic):
        self._lock = RLock()
        self._entries = OrderedDict()
        self._clock = clock
        self._generation = 0
        self._hits = self._misses = self._evictions = self._expired = 0
        self.configure(capacity=capacity, ttl_s=ttl_s)

    def _prune(self):
        now = self._clock()
        for key, (expiry, _) in list(self._entries.items()):
            if expiry <= now:
                del self._entries[key]
                self._expired += 1

    def configure(self, **settings):
        validate_config(settings)
        with self._lock:
            self._prune()
            if "ttl_s" in settings:
                self.ttl_s = settings["ttl_s"]
                self.invalidate()
            if "capacity" in settings:
                self.capacity = settings["capacity"]
                self._trim()

    def _trim(self):
        while len(self._entries) > self.capacity:
            self._entries.popitem(last=False)
            self._evictions += 1

    def resolve(self, key, loader, *, warm=False):
        with self._lock:
            if key in self._entries:
                expiry, data = self._entries[key]
                if self._clock() < expiry:
                    self._entries.move_to_end(key)
                    if not warm:
                        self._hits += 1
                    return data, 200, "hit"
                del self._entries[key]
                self._expired += 1
            if not warm:
                self._misses += 1
            generation = self._generation

        data, status = loader(key)
        if status == 200:
            with self._lock:
                if generation == self._generation:
                    if len(self._entries) >= self.capacity:
                        self._prune()
                    self._entries[key] = (self._clock() + self.ttl_s, data)
                    self._entries.move_to_end(key)
                    self._trim()
        return data, status, "miss"

    def invalidate(self, key=None):
        with self._lock:
            self._generation += 1
            if key is None:
                removed = len(self._entries)
                self._entries.clear()
                return removed
            return int(self._entries.pop(key, None) is not None)

    def stats(self):
        with self._lock:
            self._prune()
            return {
                "capacity": self.capacity, "ttl_s": self.ttl_s,
                "occupancy": len(self._entries), "hits": self._hits, "misses": self._misses,
                "evictions": self._evictions, "expirations": self._expired,
                "ephemeral_notice": "Per-instance cache resets on restart or scale-to-zero.",
            }
