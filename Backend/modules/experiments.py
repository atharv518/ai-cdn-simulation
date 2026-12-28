"""Synchronous experiments with cooperative cancellation and bounded history."""
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone
import os
from threading import Event, Lock
from time import monotonic
from uuid import uuid4

from flask import request

from modules.auth import admin
from modules.scenarios import SCENARIOS
from modules.service import fetch
from modules.simulation_engine import BASE, FIELDS, simulate, validate
from modules.validation import InvalidInput, body, number


def register(app, health, telemetry, models):
    local = app.config["REGION"]
    nodes = health.nodes
    mutation = Lock()
    running = Lock()
    cancel = Event()
    probes = ThreadPoolExecutor(max_workers=2)
    pending = {}

    def active_config():
        saved = telemetry.get_state("active_config", {})
        try:
            return validate(saved, nodes) if saved else {}
        except InvalidInput:
            return {}

    def offline():
        return set(telemetry.get_state("node_overrides", {})).intersection(nodes)

    def name(value):
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= 64:
            raise InvalidInput("name", "Expected a profile name of 1 to 64 characters")
        return value.strip()

    def save(key, value):
        return "shared" if telemetry.set_state(key, value) else "instance"

    @app.get("/api/simulation/config")
    @admin
    def configuration():
        return {"config": active_config(), "defaults": {**BASE, "preferred_region": local},
                "offline": sorted(offline()), "run": telemetry.get_state("run_status", {})}

    @app.post("/api/simulation/config")
    @admin
    def configure():
        changes = validate(body(*FIELDS), nodes)
        with mutation:
            config = {**active_config(), **changes}
            return {"config": config, "scope": save("active_config", config)}

    @app.get("/api/simulation/scenarios")
    def scenarios():
        return {"scenarios": [{"id": key, "name": label, "config": settings}
                              for key, (label, settings) in SCENARIOS.items()]}

    @app.get("/api/simulation/profiles")
    @admin
    def profiles():
        return {"profiles": telemetry.get_state("profiles", {})}

    @app.post("/api/simulation/profiles")
    @admin
    def profile():
        data = body("name", "config", required=("name",))
        key = name(data["name"])
        with mutation:
            saved = telemetry.get_state("profiles", {})
            if key not in saved and len(saved) >= 25:
                raise InvalidInput("name", "At most 25 profiles")
            saved[key] = (validate(data["config"], nodes) if "config" in data
                          else active_config())
            return {"name": key, "config": saved[key], "scope": save("profiles", saved)}

    @app.post("/api/simulation/failure")
    @app.post("/api/simulation/recovery")
    @admin
    def override():
        region = body("region", required=("region",))["region"]
        if not isinstance(region, str) or region not in nodes:
            raise InvalidInput("region", "Expected a deployed region")
        event = request.path.rsplit("/", 1)[1]
        with mutation:
            down = offline()
            if event == "failure":
                down.add(region)
            else:
                down.discard(region)
            scope = save("node_overrides", dict.fromkeys(down, True))
            telemetry.record("failover_events", {"region": region, "simulated": True,
                                                 "event": event})
            return {"offline": sorted(down), "scope": scope}

    @app.post("/api/simulation/reset")
    @admin
    def reset():
        body()
        with mutation:
            if running.locked():
                return {"error": "run_in_progress"}, 409
            scopes = [save(key, {}) for key in ("active_config", "node_overrides", "run_status")]
            return {"status": "reset", "scope": "instance" if "instance" in scopes else "shared"}

    @app.post("/api/simulation/stop")
    @admin
    def stop():
        body()
        with mutation:
            if running.locked():
                cancel.set()
                return {"status": "stop_requested"}
            return {"status": "idle"}

    def probe(region):
        start = monotonic()
        data, code = fetch(nodes[region]["edge_url"] + "/health", .3)
        if code == 200 and data.get("region") == region and data.get("service") == "edge" and data.get("status") == "ok":
            return round((monotonic() - start) * 1000, 3)

    def measure():
        # Only explicit operator opt-in and preconfigured endpoints. Reuse slow in-flight work.
        targets = nodes.keys() & {"asia-south1", "asia-southeast1"}
        for region in targets:
            if region not in pending or pending[region].done():
                pending[region] = probes.submit(probe, region)
        done, _ = wait(pending.values(), timeout=.4)
        return {r: task.result() if task in done else None for r, task in pending.items()}

    @app.post("/api/simulation/run")
    @admin
    def run():
        data = body("scenario", "config", "profile", "seed", "probe")
        scenario = data.get("scenario", "normal")
        if not isinstance(scenario, str) or scenario not in SCENARIOS:
            raise InvalidInput("scenario", "Unknown scenario")
        seed = number("seed", data.get("seed", 73), 0, 2**32 - 1, integer=True)
        if type(data.get("probe", False)) is not bool:
            raise InvalidInput("probe", "Expected a boolean")
        if data.get("probe") and os.getenv("ENABLE_CLOUD_PROBES") != "true":
            raise InvalidInput("probe", "Cloud probes disabled")
        with mutation:
            if running.locked():
                return {"error": "run_in_progress"}, 409
            config = active_config()
            if "profile" in data:
                config = telemetry.get_state("profiles", {}).get(name(data["profile"]))
                if config is None:
                    raise InvalidInput("profile", "Unknown profile")
                if config:
                    validate(config, nodes)
            changes = validate(data["config"], nodes) if "config" in data else {}
            settings = {**BASE, "preferred_region": local, **config, **SCENARIOS[scenario][1], **changes}
            down = offline()
            cancel.clear()
            running.acquire()
        run_id = uuid4().hex
        status = "failed"
        try:
            save("run_status", {"id": run_id, "status": "running"})
            started = datetime.now(timezone.utc).isoformat()
            measured = measure() if data.get("probe") else {}
            result = simulate(settings, nodes, local, models, scenario, down, seed, cancel.is_set)
            row = {"id": run_id, "scenario": scenario, "config": settings, "seed": seed,
                   "started_at": started, "offline": sorted(down), "source": "simulated",
                   "measured_cloud_rtt_ms": measured, **result}
            persisted = telemetry.record("simulation_runs", row)
            status = result["status"]
            return {**row, "scope": "shared" if persisted else "instance"}
        finally:
            with mutation:
                running.release()
                save("run_status", {"id": run_id, "status": status})

    @app.get("/api/simulation/history")
    @admin
    def history():
        return {"runs": telemetry.runs()}

    @app.get("/api/simulation/results/<run_id>")
    @admin
    def results(run_id):
        for row in telemetry.runs():
            if row["id"] == run_id:
                return row
        return {"error": "run_not_found"}, 404

    return active_config, offline
