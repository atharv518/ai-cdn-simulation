"""Per-region observations from recent successful requests."""
from collections import defaultdict, deque
from datetime import datetime, timezone
from threading import Lock
from time import monotonic

import numpy as np

from modules.ai_prediction import METRICS, anomaly_inputs


def detect(models, metrics):
    if models.status != "loaded":
        return {"status": "not_loaded", "anomaly": False}
    if metrics["rps"] == 0:
        return {"status": "idle", "anomaly": False}
    scaled = models.scaler.transform([[metrics[k] for k in METRICS]])
    inputs = anomaly_inputs(scaled)
    margin = float(models.detector.decision_function(inputs)[0])
    result = {"status": "evaluated", "anomaly": margin < 0, "margin": round(margin, 5)}
    if margin < 0:
        deviations = np.maximum(scaled[0] * [1, 1, 1, 1, -1], 0)
        peak = max(deviations)
        severity = "critical" if peak >= 8 else "high" if peak >= 5 else "medium" if peak >= 3 else "low"
        factors = [key for key, z in zip(METRICS, deviations) if z >= 2 or z == peak]
        result.update(severity=severity, offending_metrics=factors)
    return result


class Monitor:
    def __init__(self, models, telemetry, clock=monotonic):
        self.models = models
        self.telemetry = telemetry
        self.clock = clock
        self.lock = Lock()
        self.recent = defaultdict(lambda: deque(maxlen=5000))
        self.events = deque(maxlen=100)

    def observe(self, region, elapsed, hit, simulated):
        with self.lock:
            now = self.clock()
            samples = self.recent[region]
            while samples and samples[0][0] <= now - 10:
                samples.popleft()
            samples.append((now, hit))
            ratio = sum(value for _, value in samples) / len(samples)
            count = len(samples)
        # A single cold miss cannot establish a cache-hit drop.
        if count < 10 and self.models.status == "loaded":
            ratio = float(self.models.scaler.mean_[METRICS.index("cache_hit_ratio")])
        metrics = {"response_ms": elapsed, "rps": count / 10, "cache_hit_ratio": ratio,
                   "cpu_load_pct": simulated["cpu_load_pct"],
                   "packet_loss_pct": simulated["packet_loss_pct"]}
        result = detect(self.models, metrics)
        observation = {**result, "metrics": metrics, "cache_baseline_used": count < 10,
                       "simulated_fields": ["cpu_load_pct", "packet_loss_pct"]}
        if result["anomaly"]:
            event = {**observation, "region": region, "observed_at": datetime.now(timezone.utc).isoformat()}
            with self.lock:
                self.events.appendleft(event)
            self.telemetry.record("anomalies", event)
        return observation

    def history(self):
        with self.lock:
            return list(self.events)
