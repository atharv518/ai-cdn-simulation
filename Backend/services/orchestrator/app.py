import os
from time import monotonic
from urllib.parse import unquote

import requests
from flask import request

from modules.ai_prediction import Models
from modules.anomaly_detection import Monitor
from modules.auth import admin
from modules.config import integer, regions, required
from modules.experiments import register
from modules.failover import Failover
from modules.routing_engine import OPTIONS, decide, location, validate_options
from modules.service import fetch, service
from modules.telemetry import Firestore, Telemetry
from modules.validation import InvalidInput, body, object_id


def create_app(*, telemetry=None, models=None):
    app = service("orchestrator")
    local = app.config["REGION"]
    nodes = regions(local)
    app.config["ADMIN_API_TOKEN"] = required("ADMIN_API_TOKEN")
    if app.config["ADMIN_API_TOKEN"] == app.config["INTERNAL_SERVICE_TOKEN"]:
        raise ValueError("Admin and internal tokens must be distinct")

    if telemetry is None:
        project = os.getenv("FIRESTORE_PROJECT_ID")
        telemetry = Telemetry(Firestore(project) if project else None)
    health = Failover(
        nodes, telemetry, integer("FAILURE_THRESHOLD", 2, 1, 20),
        integer("RECOVERY_THRESHOLD", 2, 1, 20), integer("PROBE_INTERVAL_S", 15, 1, 600),
        integer("PROBE_TIMEOUT_S", 3, 1, 15),
    )
    for node in health.nodes.values():
        if "location" in node:
            location(node["location"])
    if models is None:
        models = Models()
    monitor = Monitor(models, telemetry)

    active_config, offline = register(app, health, telemetry, models)

    def gateway_context():
        # Attribution only. Direct callers can also send headers. Never authorize,
        # change regional health or override the simulation based on these fields.
        headers = request.headers
        preferred = headers.get("X-Preferred-Region")
        mode = headers.get("X-Failover-Mode")
        if preferred not in health.nodes or mode not in ("auto", "manual"):
            return None
        context = {"preferred_region": preferred, "failover_mode": mode,
                   "orchestrator_region": local, "failover": preferred != local,
                   "kv_consistency": "eventual", "propagation_estimate_s": 60}
        if headers.get("X-Geo-Accuracy") != "approximate-ip":
            return context
        client = {"accuracy": "approximate-ip"}
        for key in ("country", "city", "region", "timezone"):
            value = unquote(headers.get("X-Client-" + key, ""))
            if value and len(value) <= 100 and value.isprintable():
                client[key] = value
        try:
            coords = {k: float(headers.get("X-Client-" + k, "")) for k in ("latitude", "longitude")}
            client.update(location(coords))
        except ValueError:
            pass
        colo = headers.get("X-CF-Colo", "")
        context["colo"] = colo if len(colo) == 3 and colo.isascii() and colo.isalpha() else None
        context["client"] = client
        return context

    def route(config):
        health.refresh()
        snapshot = health.snapshot()
        preferred = config.get("preferred_region", local)
        down = offline()
        for region, state in snapshot.items():
            if region in down or (config.get("failover_mode") == "manual" and region != preferred):
                state["healthy"] = False
        return decide(health.nodes, snapshot, config, local, models)

    @app.post("/api/routing/decision")
    def preview():
        inputs = body(*OPTIONS)
        config = validate_options(inputs, health.nodes) if inputs else {}
        return route({**active_config(), **config})

    @app.get("/api/ai/predictions")
    def predictions():
        result = route({**active_config(), "algorithm": "ai_assisted"})
        return {"status": models.status, "metadata": models.metadata, "decision": result}

    @app.get("/api/ai/anomalies")
    def anomalies():
        return {"status": models.status, "scope": "instance", "events": monitor.history()}

    @app.get("/api/servers")
    def servers():
        health.refresh()
        snapshot = health.snapshot()
        down = offline()
        config = active_config()
        return {"gateway": gateway_context(), "servers": [
            {"region": region, "label": node["label"],
             "location": node.get("location"), "environment": node.get("environment"),
             "simulated_cpu_pct": config.get("regional_inputs", {}).get(region, {}).get(
                 "cpu_load_pct", config.get("cpu_load_pct", 40)),
             "deployment_type": node["deployment_type"], "health": snapshot.get(region),
             "simulated_offline": region in down}
            for region, node in nodes.items()
        ]}

    @app.get("/api/metrics")
    def metrics():
        return telemetry.metrics()

    @app.get("/api/topology")
    def topology():
        snapshot = servers()
        return {"orchestrator": local, "regions": snapshot["servers"], "gateway": snapshot["gateway"],
                "links": [{"region": r, "path": ["orchestrator", "edge", "origin"],
                           "deployment_type": n["deployment_type"]} for r, n in nodes.items()]}

    @app.get("/api/cache/stats")
    def cache_stats():
        stats = {}
        for region, node in health.nodes.items():
            data, code = fetch(node["edge_url"] + "/edge/stats", app.config["UPSTREAM_TIMEOUT_S"])
            stats[region] = {"status": code, "stats": data if code == 200 else None}
        return {"regions": stats}

    @app.get("/api/events")
    @admin
    def events():
        return {"scope": "instance", "events": telemetry.events()}

    @app.post("/api/cache/warm")
    @app.post("/api/cache/invalidate")
    @admin
    def invalidate():
        action = request.path.rsplit("/", 1)[1]
        required_fields = ("region", "object_id") if action == "warm" else ("region",)
        data = body("region", "object_id", required=required_fields)
        region = data["region"]
        if not isinstance(region, str) or region not in health.nodes:
            raise InvalidInput("region", "Expected a deployed region")
        payload = {}
        if "object_id" in data:
            payload["object_id"] = object_id(data["object_id"])
        # A mutation is sent once. Never forward the administrator's credentials.
        try:
            response = requests.post(
                nodes[region]["edge_url"] + "/edge/admin/" + action,
                headers={"Authorization": "Bearer " + app.config["INTERNAL_SERVICE_TOKEN"]},
                json=payload, timeout=app.config["UPSTREAM_TIMEOUT_S"], allow_redirects=False,
            )
            if response.status_code == 200:
                telemetry.record("cache_events", {"region": region, "event": action, **payload})
                return response.json()
        except (requests.RequestException, ValueError):
            pass
        return {"error": "invalidation_failed" if action == "invalidate" else "warming_failed"}, 502

    @app.get("/content/<key>")
    def content(key):
        object_id(key)
        trace = route(active_config())
        attempts = []
        result, status = {"error": "no_healthy_region"}, 503
        selected = None
        training = {}
        for candidate in trace["candidates"]:
            region = candidate["region"]
            start = monotonic()
            url = nodes[region]["edge_url"] + "/edge/content/" + key
            result, status = fetch(url, app.config["UPSTREAM_TIMEOUT_S"])
            elapsed = round((monotonic() - start) * 1000, 2)
            attempts.append({"region": region, "status": status, "measured_edge_request_ms": elapsed})
            health.observe(region, status < 500)
            if status == 200:
                selected = region
                observation = monitor.observe(region, elapsed, result.get("cache") == "hit",
                                              candidate["simulated"])
                trace["observation"] = observation
                training = {"features": candidate["features"], "measured_edge_request_ms": elapsed}
            if status < 500:
                break
        excluded = all(c["region"] != trace["preferred_region"] for c in trace["candidates"])
        trace.update(orchestrator_region=local, selected_region=selected, attempts=attempts,
                     failover=selected is not None and (len(attempts) > 1 or excluded))
        telemetry.record("requests", {**trace, **training, "object_id": key, "status": status,
                                      "cache": result.get("cache")})
        # Keep approximate client location out of persistent request telemetry.
        return {**result, "routing": {**trace, "gateway": gateway_context()}}, status

    return app
