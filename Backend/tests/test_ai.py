from types import SimpleNamespace

import numpy as np
import pytest

from ai.train_models import firestore_rows, synthetic, train
from modules.ai_prediction import ARTIFACTS, FEATURES, METRICS, Models
from modules.anomaly_detection import detect


@pytest.fixture(scope="module")
def models():
    return Models()


def test_packaged_bundle(models):
    assert models.status == "loaded"
    assert models.metadata["bundle_bytes"] == (ARTIFACTS / "models.joblib").stat().st_size < 2_000_000
    forest = models.regressor.regressor_
    assert forest.n_estimators == 50 and forest.max_depth == 12
    assert models.metadata["test_rows"] > 0
    assert sum(models.metadata["feature_importances"].values()) == pytest.approx(1)


def test_training_and_new_workload(tmp_path, models):
    metadata = train(tmp_path)
    reloaded = Models(tmp_path)
    assert metadata["dataset_source"] == "synthetic"
    assert metadata["r2"] > 0.75
    assert metadata["anomaly_evaluation"]["false_positive_rate"] < 0.05
    x, y, _ = synthetic(np.random.default_rng(125), 1000)
    records = [dict(zip(FEATURES, row)) for row in x]
    estimates = np.array(reloaded.predict(records))
    # Test seeded reproducibility on the same platform, independently of the shipped model.
    repeat = tmp_path / "repeat"
    train(repeat, seed=metadata["seed"])
    np.testing.assert_allclose(estimates, Models(repeat).predict(records), rtol=1e-5)
    if models.metadata["dataset_source"] == "synthetic" and models.metadata["seed"] == metadata["seed"]:
        # Numerical differences across platforms can change a few tree splits.
        # Bound both the fraction of changed predictions and the worst-case drift.
        packaged = models.predict(records)
        assert np.mean(np.isclose(estimates, packaged, rtol=1e-5)) >= 0.99
        np.testing.assert_allclose(estimates, packaged, rtol=0.01)
    assert estimates.std() > 0 and np.all(estimates > 0)
    assert np.mean(abs(y - estimates)) < np.mean(abs(y - np.median(y)))
    assert np.median(abs(y - estimates)) < 150


def test_corrupt_bundle_is_rejected(tmp_path):
    manifest = (ARTIFACTS / "model_metadata.json").read_text()
    (tmp_path / "model_metadata.json").write_text(manifest)
    (tmp_path / "models.joblib").write_bytes(b"partial bundle")
    assert Models(tmp_path).status == "not_loaded"


@pytest.mark.parametrize("field,value", [
    ("response_ms", 800), ("packet_loss_pct", 6), ("cpu_load_pct", 99),
    ("cache_hit_ratio", 0.1), ("rps", 350),
])
def test_isolated_anomalies_and_idle_guard(models, field, value):
    normal = dict(zip(METRICS, [90, 0.4, 35, 42, 0.8]))
    assert not detect(models, normal)["anomaly"]
    result = detect(models, {**normal, field: value})
    assert result["anomaly"] and result["offending_metrics"] == [field]
    assert result["severity"] in ("low", "medium", "high", "critical")
    assert detect(models, {**normal, field: value, "rps": 0}) == {"status": "idle", "anomaly": False}


def test_firestore_rows_use_measured_target():
    request = {"status": 200, "measured_edge_request_ms": 37, "features": dict.fromkeys(FEATURES, 1),
               "observation": {"metrics": dict(zip(METRICS, [37, 0.1, 20, 40, 0.8])),
                               "cache_baseline_used": False}}
    document = SimpleNamespace(to_dict=lambda: request)
    with pytest.raises(ValueError, match="500 valid"):
        firestore_rows([document])
    rows, target, baseline = firestore_rows([SimpleNamespace(to_dict=dict)] + [document] * 500)
    assert rows.shape == (500, 10)
    assert baseline.shape == (500, 5)
    assert np.all(target == 37)


def test_retrain_from_mocked_request_store(tmp_path, monkeypatch):
    x, y, baseline = synthetic(np.random.default_rng(123), 700)
    monkeypatch.setattr("ai.train_models.read_firestore", lambda: (x, y, baseline))
    metadata = train(tmp_path, from_firestore=True)
    assert metadata["dataset_source"] == "firestore_requests"
    assert metadata["train_rows"] + metadata["test_rows"] == len(y)
    assert Models(tmp_path).status == "loaded"
