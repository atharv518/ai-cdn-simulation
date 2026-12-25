"""Rebuild the Phase 2 model bundle. Default training is fully offline."""
import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import joblib
import numpy as np
import sklearn
from sklearn.compose import TransformedTargetRegressor
from sklearn.ensemble import IsolationForest, RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules.ai_prediction import ARTIFACTS, DERIVED, FEATURES, METRICS, anomaly_inputs, predictors


def synthetic(rng, size=16000):
    # Normal, distant, congested and burst workloads.
    regime = rng.choice(4, size=size, p=[0.45, 0.2, 0.2, 0.15])
    distance = rng.uniform(0, 1, size) * np.choose(regime, [3500, 19000, 7500, 7500])
    latency = rng.uniform(5, 110, size) + distance / 110 + rng.uniform(0, 50, size) * (regime == 2)
    bandwidth = rng.uniform(1, 100, size)
    loss = rng.uniform(0, 1, size) * np.choose(regime, [1, 2, 10, 4])
    jitter = rng.uniform(0, 1, size) * np.choose(regime, [12, 40, 100, 60])
    cpu = rng.uniform(10, 75, size)
    busy = regime >= 2
    cpu[busy] = rng.uniform(70, 100, busy.sum())
    users = rng.integers(1, 1001, size)
    mb = np.exp(rng.uniform(np.log(0.001), np.log(100), size))
    hit = rng.random(size) < 0.65
    delay = rng.integers(0, 5001, size)
    rows = np.column_stack((latency, bandwidth, loss, jitter, cpu, users, mb, hit, delay, distance))

    congestion = np.maximum(cpu - 75, 0) ** 2 * (0.2 + users / 800)
    propagation = latency + distance / 200 + rng.normal(0, jitter / 2 + distance / 2000)
    transfer = 8000 * mb / bandwidth * rng.lognormal(0, 0.15 + loss / 100)
    burst = rng.exponential(np.choose(regime, [4, 8, 35, 160]))
    target = (propagation + transfer + congestion + users / 25 + (~hit) * delay)
    target = np.maximum(1, target * (1 + loss / 50) + burst)
    baseline = rng.normal([90, 0.4, 35, 42, 0.8], [30, 0.2, 15, 13, 0.075], (size, 5))
    baseline = np.clip(baseline, [2, 0, 0.1, 10, 0.5], [200, 1.5, 90, 75, 1])
    return rows, target, baseline


def firestore_rows(documents):
    rows, target, baseline = [], [], []
    for document in documents:
        record = document.to_dict()
        if not isinstance(record, dict) or record.get("status") != 200:
            continue
        try:
            features = [float(record["features"][key]) for key in FEATURES]
            observation = record["observation"]
            metrics = [float(observation["metrics"][key]) for key in METRICS]
            elapsed = float(record["measured_edge_request_ms"])
            if not np.isfinite(np.array(features + metrics + [elapsed], dtype=float)).all():
                continue
            if elapsed <= 0 or features[1] <= 0:
                continue
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        rows.append(features)
        target.append(elapsed)
        latency, loss, rps, cpu, hit = metrics
        if (observation.get("cache_baseline_used") is False and 0 < latency <= 200 and 0 <= loss <= 1.5
                and 0 < rps <= 90 and 10 <= cpu <= 75 and 0.5 <= hit <= 1):
            baseline.append(metrics)
    if len(rows) < 500 or len(baseline) < 100:
        raise ValueError("Need 500 valid requests and 100 healthy observations from Phase 2")
    return np.asarray(rows, dtype=float), np.asarray(target), np.asarray(baseline, dtype=float)


def read_firestore():
    from google.cloud import firestore
    client = firestore.Client(project=os.environ["FIRESTORE_PROJECT_ID"])
    query = client.collection("requests").order_by("timestamp", direction="DESCENDING").limit(5000)
    return firestore_rows(query.stream(timeout=30, retry=None))


def evaluate_detector(detector, scaler, healthy):
    def flagged(values):
        inputs = anomaly_inputs(scaler.transform(values))
        return detector.predict(inputs) == -1

    detected = {}
    for index, extreme in enumerate([650, 8, 350, 98, 0.1]):
        injected = healthy.copy()
        injected[:, index] = extreme
        detected[METRICS[index]] = float(flagged(injected).mean())
    return {"healthy_test_rows": len(healthy), "false_positive_rate": float(flagged(healthy).mean()),
            "injected_detection_rates": detected}


def train(directory=ARTIFACTS, seed=73, from_firestore=False):
    data = read_firestore() if from_firestore else synthetic(np.random.default_rng(seed))
    rows, target, baseline = data
    x_train, x_test, y_train, y_test = train_test_split(
        predictors(rows), target, test_size=0.2, random_state=seed
    )
    forest = RandomForestRegressor(n_estimators=50, max_depth=12, max_leaf_nodes=450,
                                   min_samples_leaf=3, random_state=seed)
    regressor = TransformedTargetRegressor(regressor=forest, func=np.log1p, inverse_func=np.expm1)
    regressor.fit(x_train, y_train)
    predictions = regressor.predict(x_test)
    normal_train, normal_test = train_test_split(baseline, test_size=0.2, random_state=seed)
    scaler = StandardScaler().fit(normal_train)
    detector = IsolationForest(n_estimators=90, contamination=0.02, random_state=seed)
    detector.fit(anomaly_inputs(scaler.transform(normal_train)))

    metadata = {
        "dataset_source": "firestore_requests" if from_firestore else "synthetic",
        "trained_at": datetime.now(timezone.utc).isoformat(), "seed": seed,
        "sklearn_version": sklearn.__version__, "features": list(FEATURES + DERIVED),
        "train_rows": len(y_train), "test_rows": len(y_test),
        "mae_ms": mean_absolute_error(y_test, predictions),
        "rmse_ms": root_mean_squared_error(y_test, predictions),
        "r2": r2_score(y_test, predictions),
        "median_absolute_error_ms": float(np.median(abs(y_test - predictions))),
        "feature_importances": dict(zip(FEATURES + DERIVED, regressor.regressor_.feature_importances_)),
        "anomaly_metrics": list(METRICS), "healthy_train_rows": len(normal_train),
        "anomaly_evaluation": evaluate_detector(detector, scaler, normal_test),
    }
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory) as tmp:
        bundle = Path(tmp) / "models.joblib"
        joblib.dump({"regressor": regressor, "scaler": scaler, "detector": detector},
                    bundle, compress=3)
        metadata["bundle_bytes"] = bundle.stat().st_size
        if metadata["bundle_bytes"] >= 2_000_000:
            raise ValueError("Model bundle exceeds 2 MB")
        metadata["sha256"] = hashlib.sha256(bundle.read_bytes()).hexdigest()
        manifest = Path(tmp) / "model_metadata.json"
        manifest.write_text(json.dumps(metadata, indent=2, allow_nan=False) + "\n", encoding="utf8")
        bundle.replace(directory / bundle.name)
        manifest.replace(directory / manifest.name)
    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=73)
    parser.add_argument("--from-firestore", action="store_true",
                        help="Read up to 5000 request documents from FIRESTORE_PROJECT_ID")
    parser.add_argument("--output", type=Path, default=ARTIFACTS)
    args = parser.parse_args()
    print(json.dumps(train(args.output, args.seed, args.from_firestore), indent=2))
