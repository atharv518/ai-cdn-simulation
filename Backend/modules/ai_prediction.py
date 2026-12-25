"""Load only the trusted model bundle shipped with the Orchestrator."""
import hashlib
import json
import logging
from pathlib import Path

import joblib
import numpy as np
import sklearn

ARTIFACTS = Path(__file__).resolve().parents[1] / "ai" / "artifacts"
FEATURES = ("latency_ms", "bandwidth_mbps", "packet_loss_pct", "jitter_ms",
            "cpu_load_pct", "concurrent_users", "content_size_mb", "cache_hit",
            "origin_delay_ms", "distance_km")
DERIVED = ("nominal_transfer_ms", "miss_delay_ms")
METRICS = ("response_ms", "packet_loss_pct", "rps", "cpu_load_pct", "cache_hit_ratio")


def predictors(rows):
    """Use decimal MB. Both derived quantities are available before dispatch."""
    latency, bandwidth, loss, jitter, cpu, users, size, hit, delay, distance = rows.T
    return np.column_stack((rows, 8000 * size / bandwidth, (1 - hit) * delay))


def anomaly_inputs(scaled):
    # Emphasize isolated spikes too. For hit ratio, a decrease is adverse.
    adverse = np.maximum(scaled * [1, 1, 1, 1, -1], 0)
    # Use the largest adverse deviation so normal metrics cannot mask a spike.
    return adverse.max(axis=1, keepdims=True)


class Models:
    def __init__(self, directory=ARTIFACTS):
        self.status = "not_loaded"
        self.metadata = {}
        try:
            metadata = json.loads((directory / "model_metadata.json").read_text(encoding="utf8"))
            path = directory / "models.joblib"
            if (metadata["sklearn_version"] != sklearn.__version__
                    or metadata["features"] != list(FEATURES + DERIVED)
                    or metadata["anomaly_metrics"] != list(METRICS)
                    or hashlib.sha256(path.read_bytes()).hexdigest() != metadata["sha256"]):
                raise ValueError("Model bundle or feature schema mismatch")
            bundle = joblib.load(path)
            self.regressor = bundle["regressor"]
            self.scaler = bundle["scaler"]
            self.detector = bundle["detector"]
            self.metadata = metadata
            self.status = "loaded"
        except Exception:
            logging.getLogger(__name__).warning("AI bundle unavailable, using traditional routing",
                                                exc_info=True)

    def predict(self, records):
        rows = np.array([[row[k] for k in FEATURES] for row in records], dtype=float)
        return self.regressor.predict(predictors(rows)).tolist()
