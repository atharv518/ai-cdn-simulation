import os
from time import monotonic

import requests

from modules.auth import admin
from modules.config import integer, regions, required
from modules.failover import Failover
from modules.service import fetch, service
from modules.telemetry import Firestore, Telemetry
from modules.validation import InvalidInput, body, object_id, validate_config


def create_app(*, telemetry=None):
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

    @app.get("/api/servers")
    def servers():
        health.refresh()
        snapshot = health.snapshot()
        return {"servers": [
            {"region": region, "label": node["label"],
             "deployment_type": node["deployment_type"], "health": snapshot.get(region)}
            for region, node in nodes.items()
        ]}

    @app.get("/api/metrics")
    def metrics():
        return telemetry.metrics()

    @app.post("/api/simulation/config")
    @admin
    def configure():
        config = validate_config(body("preferred_region"), health.nodes)
        persisted = telemetry.set_state("active_config", config)
        return {"config": config, "scope": "shared" if persisted else "instance"}

    @app.get("/api/simulation/config")
    @admin
    def configuration():
        return {"config": telemetry.get_state("active_config", {})}

    @app.post("/api/cache/invalidate")
    @admin
    def invalidate():
        data = body("region", "object_id", required=("region",))
        region = data["region"]
        if not isinstance(region, str) or region not in health.nodes:
            raise InvalidInput("region", "Expected a deployed region")
        payload = {}
        if "object_id" in data:
            payload["object_id"] = object_id(data["object_id"])
        # A mutation is sent once. Never forward the administrator's credentials.
        try:
            response = requests.post(
                nodes[region]["edge_url"] + "/edge/admin/invalidate",
                headers={"Authorization": "Bearer " + app.config["INTERNAL_SERVICE_TOKEN"]},
                json=payload, timeout=app.config["UPSTREAM_TIMEOUT_S"], allow_redirects=False,
            )
            if response.status_code == 200:
                return response.json()
        except (requests.RequestException, ValueError):
            pass
        return {"error": "invalidation_failed"}, 502

    @app.get("/content/<key>")
    def content(key):
        object_id(key)
        health.refresh()
        config = telemetry.get_state("active_config", {})
        preferred = config.get("preferred_region") if isinstance(config, dict) else None
        if not isinstance(preferred, str) or preferred not in health.nodes:
            preferred = local
        attempts = []
        result, status = {"error": "no_healthy_region"}, 503
        for region in health.candidates(preferred):
            start = monotonic()
            url = nodes[region]["edge_url"] + "/edge/content/" + key
            result, status = fetch(url, app.config["UPSTREAM_TIMEOUT_S"])
            attempts.append({"region": region, "status": status,
                             "measured_edge_request_ms": round((monotonic() - start) * 1000, 2)})
            health.observe(region, status < 500)
            if status < 500:
                break
        selected = attempts[-1]["region"] if status == 200 else None
        trace = {"orchestrator_region": local, "preferred_region": preferred,
                 "selected_region": selected, "attempts": attempts,
                 "failover": selected is not None and selected != preferred}
        telemetry.record("requests", {**trace, "object_id": key, "status": status,
                                      "cache": result.get("cache")})
        return {**result, "routing": trace}, status

    return app
