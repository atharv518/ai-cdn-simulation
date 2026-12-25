"""Demand-driven regional probes and consecutive failure/recovery thresholds."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from threading import Lock
from time import monotonic

from modules.service import fetch


@dataclass
class Health:
    healthy: bool = True
    failures: int = 0
    successes: int = 0
    first_failure: float | None = None
    first_success: float | None = None
    failure_detected_at: str | None = None
    recovered_at: str | None = None
    failover_time_ms: float | None = None
    recovery_time_ms: float | None = None
    edge_probe_ms: float | None = None
    origin_probe_ms: float | None = None
    edge_ok: bool | None = None
    origin_ok: bool | None = None


class Failover:
    def __init__(self, nodes, telemetry, failure_threshold, recovery_threshold,
                 interval, timeout, clock=monotonic):
        self.nodes = {r: n for r, n in nodes.items() if n["deployment_type"] == "deployed"}
        self._health = {r: Health() for r in self.nodes}
        self._clock = clock
        self._telemetry = telemetry
        self._failures = failure_threshold
        self._recoveries = recovery_threshold
        self._interval = interval
        self._timeout = timeout
        self._lock = Lock()
        self._next_probe = 0
        self._probing = False

    def observe(self, region, success, probes=None):
        now = self._clock()
        stamp = datetime.now(timezone.utc).isoformat()
        with self._lock:
            state = self._health[region]
            if probes:
                (state.edge_ok, state.edge_probe_ms), (state.origin_ok, state.origin_probe_ms) = probes
            if success:
                state.failures = 0
                state.first_failure = None
                if state.healthy:
                    return
                if not state.successes:
                    state.first_success = now
                state.successes += 1
                if state.successes < self._recoveries:
                    return
                state.healthy = True
                state.recovered_at = stamp
                state.recovery_time_ms = round((now - state.first_success) * 1000, 2)
                state.first_success = None
                state.successes = 0
            else:
                state.successes = 0
                state.first_success = None
                if not state.failures:
                    state.first_failure = now
                state.failures += 1
                if not state.healthy or state.failures < self._failures:
                    return
                state.healthy = False
                state.failure_detected_at = stamp
                state.failover_time_ms = round((now - state.first_failure) * 1000, 2)
                state.recovered_at = state.recovery_time_ms = None
            event = {"region": region, "event": "recovered" if success else "failed",
                     **asdict(state)}
        self._telemetry.record("failover_events", event)

    def _probe(self, region, kind):
        url = self.nodes[region][f"{kind}_url"]
        start = self._clock()
        data, code = fetch(f"{url}/health", self._timeout)
        elapsed = round((self._clock() - start) * 1000, 2)
        ok = (code == 200 and data.get("status") == "ok"
              and data.get("region") == region and data.get("service") == kind)
        return ok, elapsed

    def refresh(self):
        with self._lock:
            if self._probing or self._clock() < self._next_probe:
                return
            self._probing = True
        try:
            with ThreadPoolExecutor(max_workers=8) as pool:
                pending = {r: [pool.submit(self._probe, r, kind) for kind in ("edge", "origin")]
                           for r in self.nodes}
                for region, futures in pending.items():
                    probes = [future.result() for future in futures]
                    self.observe(region, all(ok for ok, _ in probes), probes)
        finally:
            with self._lock:
                self._next_probe = self._clock() + self._interval
                self._probing = False

    def candidates(self, preferred):
        with self._lock:
            return [r for r in sorted(self.nodes, key=lambda r: r != preferred)
                    if self._health[r].healthy]

    def snapshot(self):
        with self._lock:
            return {r: asdict(state) for r, state in self._health.items()}
