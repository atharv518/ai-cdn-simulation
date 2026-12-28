"""Exercise actual Flask routes in two virtual regions without network traffic."""
from collections import Counter
import json
import os
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest
import requests

from modules.telemetry import Telemetry
from services.edge import app as edge
from services.orchestrator import app as orchestrator
from services.origin import app as origin

INTERNAL = {"Authorization": "Bearer test-service"}
ADMIN = {"Authorization": "Bearer test-admin"}


@pytest.fixture
def cluster(monkeypatch):
    monkeypatch.setenv("ADMIN_API_TOKEN", "test-admin")
    monkeypatch.setenv("INTERNAL_SERVICE_TOKEN", "test-service")
    monkeypatch.setenv("FAILURE_THRESHOLD", "1")
    monkeypatch.setenv("RECOVERY_THRESHOLD", "1")
    monkeypatch.setenv("PROBE_INTERVAL_S", "60")
    monkeypatch.delenv("GCS_BUCKET_NAME", raising=False)
    monkeypatch.setenv("ORIGIN_DELAY_MS", "0")
    nodes = {"virtual": {"label": "Virtual", "deployment_type": "simulated"}}
    clients = {}
    for region in ("a", "b"):
        monkeypatch.setenv("REGION", region)
        base = f"https://origin-{region}.test"
        monkeypatch.setenv("ORIGIN_URL", base)
        nodes[region] = {"label": region.upper(), "deployment_type": "deployed",
                         "location": {"latitude": 0, "longitude": 0 if region == "a" else 30},
                         "origin_url": base, "edge_url": f"https://edge-{region}.test"}
        clients[f"origin-{region}.test"] = origin.create_app().test_client()
        clients[f"edge-{region}.test"] = edge.create_app().test_client()
    monkeypatch.setenv("REGION", "a")
    monkeypatch.setenv("REGIONS_JSON", json.dumps(nodes))
    calls = Counter()
    offline = set()

    def dispatch(method, url, *, timeout, allow_redirects, **kwargs):
        parsed = urlsplit(url)
        assert timeout > 0 and not allow_redirects
        calls[parsed.netloc, parsed.path] += 1
        if parsed.netloc in offline:
            raise requests.Timeout()
        res = clients[parsed.netloc].open(parsed.path, method=method, **kwargs)
        return SimpleNamespace(status_code=res.status_code, json=res.get_json)

    monkeypatch.setattr(requests, "get", lambda url, **kw: dispatch("GET", url, **kw))
    monkeypatch.setattr(requests, "post", lambda url, **kw: dispatch("POST", url, **kw))
    store = Mock()
    store.read.return_value = None
    api = orchestrator.create_app(telemetry=Telemetry(store)).test_client()
    return SimpleNamespace(api=api, edge=clients["edge-a.test"], origin=clients["origin-a.test"],
                           calls=calls, offline=offline, store=store)


def test_delivery_cache_and_invalidation(cluster):
    api = cluster.api
    first = api.get("/content/demo").json
    assert first["cache"] == "miss" and first["source"] == "generated"
    assert first["routing"]["selected_region"] == "a"
    assert api.get("/content/demo").json["cache"] == "hit"
    assert cluster.calls["origin-a.test", "/origin/content/demo"] == 1
    stats = cluster.edge.get("/edge/stats").json
    assert (stats["hits"], stats["misses"], stats["occupancy"]) == (1, 1, 1)
    assert api.get("/api/metrics").json["cache_hits"] == 1
    assert api.post("/api/cache/invalidate", json={"region": "a", "object_id": "demo"},
                    headers=ADMIN).json["removed"] == 1
    assert api.get("/content/demo").json["cache"] == "miss"
    assert cluster.calls["origin-a.test", "/origin/content/demo"] == 2


def test_warm_cold_and_delay(cluster, monkeypatch):
    sleep = Mock()
    monkeypatch.setattr(origin, "sleep", sleep)
    cluster.origin.post("/origin/admin/config", headers=INTERNAL, json={"origin_delay_ms": 5000})
    res = cluster.edge.post("/edge/admin/warm", headers=INTERNAL, json={"object_id": "item"})
    assert res.json["occupancy"] == 1 and res.json["misses"] == 0
    assert cluster.api.get("/content/item").json["cache"] == "hit"
    sleep.assert_called_once_with(5)
    changed = cluster.edge.post("/edge/admin/config", headers=INTERNAL,
                                json={"ttl_s": 10, "capacity": 10})
    assert changed.json["ttl_s"] == 10 and changed.json["occupancy"] == 0
    assert cluster.api.get("/content/item").json["cache"] == "miss"
    assert cluster.edge.post("/edge/admin/invalidate", headers=INTERNAL, json={}).json["removed"] == 1


@pytest.mark.parametrize("service,path,wrong", [
    ("api", "/api/cache/invalidate", INTERNAL), ("api", "/api/simulation/config", INTERNAL),
    ("edge", "/edge/admin/invalidate", ADMIN), ("edge", "/edge/admin/config", ADMIN),
    ("edge", "/edge/admin/warm", ADMIN), ("origin", "/origin/admin/config", ADMIN),
])
def test_distinct_auth(cluster, service, path, wrong):
    for headers in ({}, wrong):
        assert getattr(cluster, service).post(path, headers=headers, json={}).status_code == 401


def test_startup_checks(cluster, monkeypatch):
    monkeypatch.setenv("ADMIN_API_TOKEN", "test-service")
    with pytest.raises(ValueError):
        orchestrator.create_app()
    monkeypatch.delenv("INTERNAL_SERVICE_TOKEN")
    with pytest.raises(ValueError):
        edge.create_app()


def test_invalid_commands(cluster):
    for data in [{"capacity": True}, {"ttl_s": 9}, {"ttl_s": 10, "x": 1}, [], {}]:
        res = cluster.edge.post("/edge/admin/config", headers=INTERNAL, json=data)
        assert res.status_code == 400 and res.json["error"] == "invalid_input"
    assert cluster.api.get("/content/..").status_code == 400
    assert cluster.edge.post("/edge/admin/invalidate", headers=INTERNAL,
                             json={"object_id": None}).status_code == 400
    assert cluster.api.post("/api/simulation/config", headers=ADMIN,
                            json={"preferred_region": "virtual"}).status_code == 400


def test_preference_and_probes(cluster):
    data = cluster.api.get("/api/servers").json["servers"]
    assert next(n for n in data if n["region"] == "virtual")["health"] is None
    assert all("url" not in str(n) for n in data)
    res = cluster.api.post("/api/simulation/config", headers=ADMIN, json={"preferred_region": "b"})
    assert res.json["scope"] == "shared"
    assert cluster.api.get("/content/a").json["edge_region"] == "b"
    assert cluster.calls["edge-b.test", "/health"] == 1


def test_outage_before_probe_and_total_outage(cluster):
    cluster.offline.add("origin-a.test")
    assert cluster.api.get("/content/x").json["edge_region"] == "b"
    cluster.offline.add("edge-b.test")
    assert cluster.api.get("/content/y").status_code == 504
    assert cluster.api.get("/content/y").status_code == 503


def test_failover_after_probe_and_no_mutation_retries(cluster):
    cluster.api.get("/api/servers")
    cluster.offline.add("edge-a.test")
    trace = cluster.api.get("/content/item").json["routing"]
    assert trace["failover"] and [r["region"] for r in trace["attempts"]] == ["a", "b"]
    assert cluster.api.post("/api/cache/invalidate", headers=ADMIN, json={"region": "a"}).status_code == 502
    assert cluster.calls["edge-a.test", "/edge/admin/invalidate"] == 1
    assert cluster.calls["edge-b.test", "/edge/admin/invalidate"] == 0


def test_database_outage_does_not_break_delivery(cluster):
    cluster.store.read.side_effect = cluster.store.append.side_effect = TimeoutError
    assert cluster.api.get("/content/demo").json["cache"] == "miss"
    assert cluster.api.get("/content/demo").json["cache"] == "hit"
    assert cluster.store.append.call_args.args[-1] == 0.5
    assert cluster.api.get("/api/metrics").json["requests"] == 2


def test_stale_shared_preference_defaults_to_local_region(cluster, monkeypatch):
    monkeypatch.setenv("REGION", "b")
    cluster.store.read.return_value = {"preferred_region": "retired"}
    client = orchestrator.create_app(telemetry=Telemetry(cluster.store)).test_client()
    assert client.get("/content/demo").json["edge_region"] == "b"


@pytest.mark.parametrize("code", (404, 413))
def test_content_errors_do_not_retry_or_poison_cache(cluster, monkeypatch, code):
    cluster.api.get("/api/servers")
    with monkeypatch.context() as scoped:
        scoped.setattr(edge, "fetch", lambda *args: ({"error": "object_error"}, code))
        response = cluster.api.get("/content/demo")
        assert response.status_code == code
        assert len(response.json["routing"]["attempts"]) == 1
    assert cluster.api.get("/content/demo").json["cache"] == "miss"


def test_ai_prediction_changes_actual_delivery_and_fails_over(cluster):
    api = cluster.api
    settings = {"algorithm": "ai_assisted", "weights": {"prediction": 1},
                "client_location": {"latitude": 0, "longitude": 1},
                "regional_inputs": {"a": {"bandwidth_mbps": 1, "origin_delay_ms": 5000},
                                    "b": {"bandwidth_mbps": 100, "cache_hit": True}}}
    preview = api.post("/api/routing/decision", json=settings).json
    assert preview["traditional_region"] == "a"
    assert preview["selected_region"] == "b"
    assert api.get("/content/demo").json["edge_region"] == "a"
    assert api.post("/api/simulation/config", headers=ADMIN, json=settings).status_code == 200
    response = api.get("/content/other").json
    assert response["edge_region"] == "b"
    trace = response["routing"]
    assert trace["algorithm"] == "ai_assisted" and not trace["failover"]
    first, second = trace["candidates"]
    assert first["predicted_ms"] < second["predicted_ms"]
    assert first["score"] == first["penalties"]["prediction"]
    assert first["measured"]["edge_probe_ms"] is not None
    assert first["simulated"]["cache_hit"] is True and response["cache"] == "miss"
    stored = cluster.store.append.call_args.args[1]
    assert stored["features"] == first["features"]
    assert stored["measured_edge_request_ms"] == trace["attempts"][0]["measured_edge_request_ms"]
    cluster.offline.add("edge-b.test")
    fallback = api.get("/content/other").json["routing"]
    assert fallback["failover"] and fallback["selected_region"] == "a"
    assert len(api.get("/api/ai/predictions").json["decision"]["candidates"]) == 1


def test_distance_overrides_default_and_weights_change_ranking(cluster):
    request = {"client_location": {"latitude": 0, "longitude": 29},
               "regional_inputs": {"a": {"cpu_load_pct": 20}, "b": {"cpu_load_pct": 90}}}
    preview = cluster.api.post("/api/routing/decision", json=request).json
    assert preview["selected_region"] == "b"
    assert preview["candidates"][0]["distance_km"] == pytest.approx(111.195, abs=0.01)
    request.update(algorithm="ai_assisted", weights={"load": 1})
    assert cluster.api.post("/api/routing/decision", json=request).json["selected_region"] == "a"
    request["weights"] = {"distance": 1}
    assert cluster.api.post("/api/routing/decision", json=request).json["selected_region"] == "b"


def test_live_anomaly_feed_and_outage(cluster):
    cluster.store.append.side_effect = TimeoutError
    config = {"regional_inputs": {"a": {"packet_loss_pct": 9}}}
    cluster.api.post("/api/simulation/config", headers=ADMIN, json=config)
    assert cluster.api.get("/content/sample").status_code == 200
    event = cluster.api.get("/api/ai/anomalies").json["events"][0]
    assert "packet_loss_pct" in event["offending_metrics"]
    assert "packet_loss_pct" in event["simulated_fields"]
    assert event["region"] == "a" and event["severity"] == "critical"
    assert cluster.store.append.call_args_list[0].args[0] == "anomalies"


def test_missing_models_fall_back_to_traditional(cluster, tmp_path):
    from modules.ai_prediction import Models
    api = orchestrator.create_app(models=Models(tmp_path), telemetry=Telemetry()).test_client()
    api.post("/api/simulation/config", headers=ADMIN, json={"algorithm": "ai_assisted"})
    assert api.get("/api/ai/predictions").json["status"] == "not_loaded"
    response = api.get("/content/demo").json
    assert response["routing"]["algorithm"] == "traditional"
    assert response["routing"]["requested_algorithm"] == "ai_assisted"
    assert response["routing"]["observation"]["status"] == "not_loaded"
    assert "predicted_ms" not in response["routing"]["candidates"][0]


@pytest.mark.parametrize("bad", [
    {"regional_inputs": {"a": {"packet_loss_pct": 11}}},
    {"regional_inputs": {"virtual": {"cache_hit": True}}},
    {"regional_inputs": {"a": {"cache_hit": 1}}},
    {"weights": {"load": 0}}, {"weights": {"fake": 1}},
    {"client_location": {"latitude": -91, "longitude": 0}},
    {"algorithm": "random"},
])
def test_invalid_routing_config(cluster, bad):
    assert cluster.api.post("/api/routing/decision", json=bad).status_code == 400
    assert cluster.api.post("/api/simulation/config", headers=ADMIN, json=bad).status_code == 400

# Phase 3 runs through the same two-region fixture as live content delivery.
LAB = "/api/simulation/"


def test_scenario_library(cluster):
    api = cluster.api
    rows = api.get(LAB + "scenarios").json["scenarios"]
    assert len(rows) == 12
    results = {}
    for row in rows:
        key = row["id"]
        response = api.post(LAB + "run", headers=ADMIN, json={"scenario": key})
        assert response.status_code == 200, response.json
        run = results[key] = response.json
        assert run["successful"] + sum(run["failures"].values()) == run["samples"] == 200
        assert run["measured_cloud_rtt_ms"] == {}
        assert run["source"] == "simulated"
        assert api.get(LAB + "results/" + run["id"], headers=ADMIN).json["scenario"] == key
    assert not cluster.calls
    assert results["normal"]["throughput_rps"] == 20
    for key in ("low_bandwidth", "high_latency", "congestion", "spike", "origin_slowdown"):
        assert results[key]["p95_latency_ms"] > results["normal"]["p95_latency_ms"]
    assert results["high_packet_loss"]["failures"]["packet_loss_drop"] > 0
    assert results["warm_cache"]["cache_hits"] == 200
    assert results["cold_cache"]["cache_misses"] > 0
    for key in ("edge_failure", "outage"):
        assert results[key]["served_by"] == {"b": 198}
    assert results["edge_failure"]["preferred_unavailable_samples"] == {"edge": 200, "origin": 0}
    assert results["outage"]["preferred_unavailable_samples"] == {"edge": 200, "origin": 200}
    assert results["recovery"]["served_by"] == {"a": 98, "b": 100}
    assert len(api.get(LAB + "history", headers=ADMIN).json["runs"]) == 12
    assert api.get(LAB + "results/nope", headers=ADMIN).status_code == 404
    assert api.get("/api/metrics").json["requests"] == 0


def test_profile_and_controls(cluster):
    api = cluster.api

    def run(**config):
        return api.post(LAB + "run", headers=ADMIN, json={"config": config}).json

    config = {"algorithm": "ai_assisted", "weights": {"bandwidth": 1},
              "regional_inputs": {"b": {"bandwidth_mbps": 100}}, "initial_state": "warm"}
    api.post(LAB + "config", headers=ADMIN, json=config)
    assert api.post(LAB + "profiles", headers=ADMIN, json={"name": "fast"}).json["config"] == config
    api.post(LAB + "reset", headers=ADMIN, json={})
    assert api.get(LAB + "config", headers=ADMIN).json["config"] == {}
    assert api.get(LAB + "profiles", headers=ADMIN).json["profiles"]["fast"] == config
    result = api.post(LAB + "run", headers=ADMIN, json={"profile": "fast"}).json
    assert result["served_by"] == {"b": 200}
    assert run(initial_state="warm", invalidate=True)["cache_misses"] > 0
    assert run(capacity=10)["cache_stats"]["a"]["evictions"] > 0
    assert run(rps=1, ttl_s=10)["cache_stats"]["a"]["expirations"] > 0
    assert run(availability="offline")["failures"]["offline"] == 200
    assert run(request_size_bytes=100_000_000)["failures"]["timeout"] == 200
    assert run(content_size_mb=100, bandwidth_mbps=1, timeout_s=1)["p95_latency_ms"] is None
    assert run(jitter_ms=0, ttl_s=600, initial_state="warm", request_size_bytes=1000, cpu_load_pct=50,
               concurrent_users=1, rps=1, processing_delay_ms=0)["simulated_latency_ms"] == 204.16
    assert run(rps=500, burst_multiplier=10, concurrent_users=1000)["offered_peak_rps"] == 5000


def test_live_overrides_and_topology(cluster):
    api = cluster.api
    assert len(api.get("/api/topology").json["links"]) == 3
    api.post(LAB + "failure", headers=ADMIN, json={"region": "a"})
    assert api.get("/content/x").json["edge_region"] == "b"
    api.post(LAB + "config", headers=ADMIN, json={"failover_mode": "manual"})
    assert api.get("/content/x").status_code == 503
    assert api.post(LAB + "run", headers=ADMIN, json={}).json["failures"]["offline"] == 200
    api.post(LAB + "recovery", headers=ADMIN, json={"region": "a"})
    assert api.get("/content/x").json["edge_region"] == "a"
    cluster.offline.add("edge-b.test")
    stats = api.get("/api/cache/stats").json["regions"]
    assert stats["a"]["stats"]["misses"] == 1 and stats["b"]["status"] == 504
    events = api.get("/api/events", headers=ADMIN).json["events"]
    assert any(e.get("event") == "recovery" for e in events)


def test_lab_guards(cluster, monkeypatch):
    monkeypatch.delenv("ENABLE_CLOUD_PROBES", raising=False)
    api = cluster.api
    for path in ("run", "stop", "reset", "profiles", "config", "failure", "recovery"):
        assert api.post(LAB + path, headers=INTERNAL, json={}).status_code == 401
    for args in ({"scenario": []}, {"seed": True}, {"profile": "missing"}, {"probe": True},
                 {"config": {"invalidate": 1}}, {"config": {"bandwidth_mbps": 0}},
                 {"config": {"rps": 501}}, {"config": {"bad": 1}}, {"samples": 99999}):
        assert api.post(LAB + "run", headers=ADMIN, json=args).status_code == 400
    assert not cluster.calls


def test_stop_running_experiment(cluster, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from modules import experiments

    entered, resume = Event(), Event()
    original = experiments.simulate

    def paused(*args):
        entered.set()
        assert resume.wait(5)
        return original(*args)

    monkeypatch.setattr(experiments, "simulate", paused)
    api = cluster.api
    with ThreadPoolExecutor(1) as pool:
        response = pool.submit(api.application.test_client().post, LAB + "run", headers=ADMIN, json={})
        assert entered.wait(5)
        try:
            assert api.post(LAB + "run", headers=ADMIN, json={}).status_code == 409
            assert api.post(LAB + "reset", headers=ADMIN, json={}).status_code == 409
            assert api.post(LAB + "stop", headers=ADMIN, json={}).json["status"] == "stop_requested"
        finally:
            resume.set()
        assert response.result().json["status"] == "stopped"
    assert api.post(LAB + "stop", headers=ADMIN, json={}).json["status"] == "idle"


def test_optional_measurement_is_separate_and_mocked(cluster, monkeypatch):
    from modules import experiments
    nodes = json.loads(os.environ["REGIONS_JSON"])
    nodes["asia-south1"] = nodes.pop("b")
    monkeypatch.setenv("REGIONS_JSON", json.dumps(nodes))
    monkeypatch.setenv("ENABLE_CLOUD_PROBES", "true")
    probe = Mock(return_value=({"service": "edge", "status": "ok", "region": "asia-south1"}, 200))
    monkeypatch.setattr(experiments, "fetch", probe)
    api = orchestrator.create_app(telemetry=Telemetry()).test_client()
    plain = api.post(LAB + "run", headers=ADMIN, json={}).json
    paired = api.post(LAB + "run", headers=ADMIN, json={"probe": True}).json
    assert paired["simulated_latency_ms"] == plain["simulated_latency_ms"]
    assert paired["measured_cloud_rtt_ms"]["asia-south1"] >= 0
    probe.assert_called_once_with("https://edge-b.test/health", .3)


def test_bounded_history_and_remote_fallback():
    store = Mock()
    store.recent.return_value = [{"id": "remote", "started_at": "2027"}]
    telemetry = Telemetry(store)
    for i in range(102):
        telemetry.record("simulation_runs", {"id": str(i), "started_at": f"2026-{i:03}"})
    rows = telemetry.runs()
    assert len(rows) == 100 and rows[0]["id"] == "remote"
    store.recent.assert_called_once_with("simulation_runs", 100, .5)
    store.recent.side_effect = TimeoutError
    assert telemetry.runs()[-1]["id"] == "2"


def test_gateway_attribution_does_not_override_routing_or_enter_telemetry(cluster):
    headers = {"X-Preferred-Region": "b", "X-Failover-Mode": "manual",
               "X-Geo-Accuracy": "approximate-ip", "X-Client-City": "S%C3%A3o Paulo",
               "X-Client-Latitude": "1.25", "X-Client-Longitude": "30", "X-CF-Colo": "GRU"}
    api = cluster.api
    assert api.get("/api/topology").json["gateway"] is None
    context = api.get("/api/servers", headers=headers).json["gateway"]
    assert context == api.get("/api/topology", headers=headers).json["gateway"]
    assert context["client"]["city"] == "São Paulo"
    assert context["client"]["latitude"] == 1.25
    assert context["failover"] and context["orchestrator_region"] == "a"
    content = api.get("/content/demo", headers=headers).json
    assert content["routing"]["gateway"] == context and content["edge_region"] == "a"
    assert "gateway" not in cluster.store.append.call_args.args[1]
    assert api.get("/api/simulation/config", headers=headers).status_code == 401
    headers["X-Client-Latitude"] = "nan"
    assert "latitude" not in api.get("/api/servers", headers=headers).json["gateway"]["client"]
    headers["X-Preferred-Region"] = "virtual"
    assert api.get("/api/servers", headers=headers).json["gateway"] is None


def test_dashboard_metrics_and_cache_warming(cluster):
    api = cluster.api
    command = {"region": "a", "object_id": "dashboard"}
    assert api.post("/api/cache/warm", headers=INTERNAL, json=command).status_code == 401
    assert api.post("/api/cache/warm", headers=ADMIN, json={"region": "a"}).status_code == 400
    assert api.post("/api/cache/warm", headers=ADMIN, json=command).json["occupancy"] == 1
    assert api.get("/content/dashboard").json["cache"] == "hit"
    api.post("/api/simulation/config", headers=ADMIN, json={"algorithm": "ai_assisted"})
    api.get("/content/another")
    metrics = api.get("/api/metrics").json
    assert metrics["requests"] == sum(metrics["activity"]) == 2
    assert metrics["origin_requests"] == metrics["cache_hits"] == 1
    assert metrics["p95_ms"] >= metrics["avg_ms"] >= 0
    assert metrics["samples"][-1]["prediction"] > 0
