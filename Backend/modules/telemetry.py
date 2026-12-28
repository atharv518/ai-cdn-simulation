"""Bounded Firestore calls with a process-local fallback for outages."""
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from math import ceil
from threading import BoundedSemaphore, Lock
from time import monotonic

COLLECTIONS = {"requests", "edge_metrics", "routing_decisions", "cache_events",
               "anomalies", "failover_events", "simulation_configs", "simulation_runs"}
STATE = {"active_config", "node_overrides", "run_status", "profiles"}


class Firestore:
    def __init__(self, project):
        self.project = project
        self._client = None
        self._lock = Lock()

    def client(self):
        with self._lock:
            if self._client is None:
                from google.cloud import firestore
                self._client = firestore.Client(project=self.project)
            return self._client

    def append(self, collection, data, counts, timeout):
        from google.cloud import firestore
        db = self.client()
        batch = db.batch()
        batch.set(db.collection(collection).document(),
                  {**data, "timestamp": firestore.SERVER_TIMESTAMP})
        if counts:
            increments = {key: firestore.Increment(value) for key, value in counts.items()}
            batch.set(db.collection("edge_metrics").document("metrics_summary"),
                      {**increments, "timestamp": firestore.SERVER_TIMESTAMP}, merge=True)
        batch.commit(timeout=timeout, retry=None)

    def recent(self, collection, limit, timeout):
        query = self.client().collection(collection).order_by(
            "timestamp", direction="DESCENDING").limit(limit)
        return [doc.to_dict() for doc in query.stream(timeout=timeout, retry=None)]

    def write(self, key, data, timeout):
        from google.cloud import firestore
        self.client().collection("simulation_configs").document(key).set(
            {"value": data, "timestamp": firestore.SERVER_TIMESTAMP},
            timeout=timeout, retry=None,
        )

    def read(self, key, timeout):
        doc = self.client().collection("simulation_configs").document(key).get(
            timeout=timeout, retry=None
        )
        return doc.to_dict()["value"] if doc.exists else None


class Telemetry:
    def __init__(self, store=None, clock=monotonic):
        self.store = store
        self._clock = clock
        self._state = {}
        self._events = deque(maxlen=200)
        self._runs = deque(maxlen=100)
        self._samples = deque(maxlen=200)
        self._seconds = Counter()
        self._counts = Counter(requests=0, failures=0, cache_hits=0, origin_requests=0)
        self._lock = Lock()
        self._pool = ThreadPoolExecutor(max_workers=4)
        self._slots = BoundedSemaphore(4)

    def _call(self, method, *args, timeout):
        # Include client/credential initialization in the caller's deadline.
        # Never queue unbounded work behind a stalled database.
        if self.store is None or not self._slots.acquire(blocking=False):
            return False, None
        try:
            future = self._pool.submit(getattr(self.store, method), *args, timeout)
        except Exception:
            self._slots.release()
            return False, None
        future.add_done_callback(lambda _: self._slots.release())
        try:
            return True, future.result(timeout=timeout)
        except Exception:
            return False, None

    def record(self, collection, data):
        if collection not in COLLECTIONS:
            raise ValueError("Unknown collection")
        counts = {}
        if collection == "requests":
            counts = {"requests": 1, "failures": int(data["status"] >= 400),
                      "cache_hits": int(data.get("cache") == "hit")}
        with self._lock:
            self._events.append({**data, "collection": collection,
                                 "timestamp": datetime.now(timezone.utc).isoformat()})
            if collection == "simulation_runs":
                self._runs.append(self._events[-1])
            if collection == "requests":
                second = int(self._clock())
                self._seconds[second] += 1
                for expired in [s for s in self._seconds if s <= second - 60]:
                    del self._seconds[expired]
                self._counts["origin_requests"] += int(data.get("cache") == "miss")
                region = data.get("selected_region")
                prediction = next((c.get("predicted_ms") for c in data.get("candidates", [])
                                   if c["region"] == region), None)
                self._samples.append({"time": self._events[-1]["timestamp"], "region": region,
                                      "latency": data.get("measured_edge_request_ms"),
                                      "prediction": prediction, "cache": data.get("cache"),
                                      "status": data["status"]})
            self._counts.update(counts)
        ok, _ = self._call("append", collection, data, counts,
                           timeout=0.5 if collection == "requests" else 2)
        return ok

    def events(self):
        with self._lock:
            return list(reversed(self._events))[:100]

    def runs(self):
        with self._lock:
            local = list(reversed(self._runs))
        ok, rows = self._call("recent", "simulation_runs", 100, timeout=.5)
        if not ok or not isinstance(rows, list):
            return local
        merged = {row["id"]: row for row in local}
        for row in rows:
            if "id" in row and "started_at" in row:
                merged.setdefault(row["id"], row)
        return sorted(merged.values(), key=lambda row: row["started_at"], reverse=True)[:100]

    def metrics(self):
        with self._lock:
            samples = list(self._samples)
            counts = dict(self._counts)
            now = int(self._clock())
            activity = [self._seconds[s] for s in range(now - 59, now + 1)]
        times = sorted(s["latency"] for s in samples if s["latency"] is not None)
        return {"scope": "instance", **counts, "samples": samples, "activity": activity,
                "avg_ms": sum(times) / len(times) if times else None,
                "p95_ms": times[ceil(.95 * len(times)) - 1] if times else None}

    def set_state(self, key, value):
        if key not in STATE:
            raise ValueError("Unknown state key")
        ok, _ = self._call("write", key, value, timeout=2)
        with self._lock:
            self._state[key] = (self._clock() + 5, deepcopy(value))
        return ok

    def get_state(self, key, default=None):
        if key not in STATE:
            raise ValueError("Unknown state key")
        with self._lock:
            previous = self._state.get(key)
            if previous and self._clock() < previous[0]:
                return deepcopy(previous[1])
        ok, remote = self._call("read", key, timeout=0.5)
        with self._lock:
            if self._state.get(key) is previous:
                local = previous[1] if previous else default
                value = remote if ok and remote is not None else local
                self._state[key] = (self._clock() + 5, deepcopy(value))
            return deepcopy(self._state[key][1])
