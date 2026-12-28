"""Run the Worker and two complete regional stacks on ephemeral loopback ports."""
import argparse
from contextlib import ExitStack
import json
import logging
import os
from pathlib import Path
import secrets
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

import requests
from werkzeug.serving import make_server, make_ssl_devcert

from modules.ai_prediction import Models
from modules.telemetry import Telemetry
from services.edge import app as edge
from services.orchestrator import app as orchestrator
from services.origin import app as origin

A, B = "asia-south1", "asia-southeast1"
WORKER = Path(__file__).resolve().parents[2] / "CloudflareWorker" / "tests" / "loopback.mjs"


def start(stack, app, tls=None, port=0):
    host = "127.0.0.1"
    if tls and socket.getaddrinfo("localhost", 0, type=socket.SOCK_STREAM)[0][0] == socket.AF_INET6:
        host = "::1"
    server = make_server(host, port, app, threaded=True, ssl_context=tls)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
    thread.start()
    stack.callback(server.server_close)
    stack.callback(thread.join)
    stack.callback(server.shutdown)
    return server.server_port


def check(url, admin, secondary, restart):
    def call(path, payload=None, expected=200, authorized=False):
        headers = {"Authorization": "Bearer " + admin} if authorized else {}
        result = requests.request("GET" if payload is None else "POST", url + path,
                                  json=payload, headers=headers, timeout=25)
        assert result.status_code == expected, (path, result.status_code, result.text[:200])
        return result

    pref = "/api/failover/preference"
    first = call("/content/gateway").json()
    assert first["origin_region"] == first["edge_region"] == A and first["cache"] == "miss"
    assert call("/content/gateway").json()["cache"] == "hit"
    assert call("/api/ai/predictions").json()["status"] == "loaded"
    assert first["routing"]["gateway"]["client"]["city"] == "Mumbai"
    call(pref, {"region": B}, 401)
    call(pref, {"region": B}, authorized=True)
    for path in ("/api/topology", "/api/servers"):
        gateway = call(path).json()["gateway"]
        assert gateway["preferred_region"] == gateway["orchestrator_region"] == B
        assert gateway["failover_mode"] == "manual" and gateway["colo"] == "BOM"
    assert call("/content/gateway").json()["origin_region"] == B
    call("/api/simulation/run", {}, 401)
    scenarios = call("/api/simulation/scenarios").json()["scenarios"]
    assert len(scenarios) == 12
    for row in scenarios:
        result = call("/api/simulation/run", {"scenario": row["id"],
                      "config": {"algorithm": "ai_assisted"}}, authorized=True).json()
        assert result["status"] == "completed" and result["algorithm"] == "ai_assisted"
    print("Worker -> both Orchestrators -> Edges -> Origins, cache, auth and 12 AI scenarios passed")

    secondary.close()
    fallback = call("/content/outage")
    assert fallback.headers["X-CDN-Failover"] == "true"
    assert fallback.headers["X-Served-Region"] == fallback.json()["edge_region"] == A
    assert fallback.json()["routing"]["gateway"]["preferred_region"] == B
    blocked = call("/api/simulation/config", {"rps": 237}, 502, authorized=True)
    assert blocked.headers["X-CDN-Failover"] == "false"
    restart()
    assert call("/health").json()["region"] == B
    call("/api/failover/restore", {}, authorized=True)
    assert call("/health").json()["region"] == A
    assert call("/api/simulation/config", authorized=True).json()["config"] == {}
    print("Stopped Singapore, verified GET failover and no POST replay, restarted and restored automatic routing")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true", help="Keep the loopback demo open until Ctrl+C")
    parser.add_argument("--dashboard", action="store_true", help="Start the React console and local gateway")
    parser.add_argument("--sample", action="store_true", help="Send 24 real local requests before serving")
    parser.add_argument("--browser-test", action="store_true", help="Exercise the dashboard in headless Chrome")
    args = parser.parse_args()
    if args.browser_test:
        args.dashboard = args.sample = True
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    with ExitStack() as stack:
        folder = stack.enter_context(TemporaryDirectory())
        tls = make_ssl_devcert(str(Path(folder) / "local"), host="localhost")
        admin = secrets.token_urlsafe()
        stack.enter_context(patch.dict(os.environ, INTERNAL_SERVICE_TOKEN=secrets.token_urlsafe(),
                            ADMIN_API_TOKEN=admin, REQUESTS_CA_BUNDLE=tls[0], NO_PROXY="*",
                            GCS_BUCKET_NAME="", FIRESTORE_PROJECT_ID="", ORIGIN_DELAY_MS="0",
                            ENABLE_CLOUD_PROBES="false"))
        nodes = {
            "europe-west3": {"label": "Frankfurt", "deployment_type": "simulated",
                             "location": {"latitude": 50.11, "longitude": 8.68}},
            "us-central1": {"label": "Iowa", "deployment_type": "simulated",
                            "location": {"latitude": 41.26, "longitude": -95.86}},
        }
        for region, city, lat, lon in [(A, "Mumbai", 19.08, 72.88), (B, "Singapore", 1.35, 103.82)]:
            os.environ["REGION"] = region
            origin_port = start(stack, origin.create_app(), tls)
            os.environ["ORIGIN_URL"] = f"https://localhost:{origin_port}"
            edge_port = start(stack, edge.create_app(), tls)
            nodes[region] = {"deployment_type": "deployed", "label": city, "environment": "local",
                             "location": {"latitude": lat, "longitude": lon},
                             "edge_url": f"https://localhost:{edge_port}", "origin_url": os.environ["ORIGIN_URL"]}

        models = Models()
        secondary = stack.enter_context(ExitStack())
        targets = {}
        os.environ["REGIONS_JSON"] = json.dumps(nodes)
        for region in (A, B):
            os.environ["REGION"] = region
            app = orchestrator.create_app(telemetry=Telemetry(), models=models)
            port = start(secondary if region == B else stack, app)
            targets[region] = {"orchestrator_url": f"http://127.0.0.1:{port}", "location": nodes[region]["location"]}

        ui_port = 5173
        if args.browser_test:
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                ui_port = listener.getsockname()[1]
        origin_url = f"http://localhost:{ui_port}"
        env = {"ADMIN_API_TOKEN": admin, "REGIONS_JSON": json.dumps(targets),
               "DEV_ORIGIN": origin_url if args.dashboard else os.getenv("DEV_ORIGIN", origin_url)}
        for key in ("PATH", "SystemRoot", "TEMP", "TMP"):
            if key in os.environ:
                env[key] = os.environ[key]
        worker = stack.enter_context(subprocess.Popen(["node", str(WORKER)], env=env, text=True,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE))
        stack.callback(worker.terminate)
        url = "http://127.0.0.1:" + str(int(worker.stdout.readline()))
        if args.serve or args.dashboard:
            if args.sample:
                for key in "abacbbadedabceafaccfeaba":
                    requests.get(url + "/content/sample-" + key, timeout=25).raise_for_status()
            print("Local demo with synthetic Mumbai geolocation. Press Ctrl+C to stop.")
            if not args.browser_test:
                print("Gateway:", url, "\nTemporary local admin bearer token:", admin, flush=True)
            process = worker
            if args.dashboard:
                frontend = WORKER.parents[2] / "frontend"
                public = {k: v for k, v in env.items() if k in ("PATH", "SystemRoot", "TEMP", "TMP")}
                public["VITE_API_BASE_URL"] = url
                vite = ["node", "node_modules/vite/bin/vite.js"]
                if args.browser_test:
                    output = str(Path(folder) / "dist")
                    subprocess.run([*vite, "build", "--outDir", output], cwd=frontend, env=public, check=True)
                    vite.extend(["preview", "--outDir", output])
                process = stack.enter_context(subprocess.Popen(
                    [*vite, "--port", str(ui_port), "--strictPort"], cwd=frontend, env=public))
                stack.callback(process.terminate)
                if args.browser_test:
                    subprocess.run(["node", "tests/dashboard.mjs"], cwd=frontend, check=True,
                                   env={**os.environ, "DASHBOARD_URL": env["DEV_ORIGIN"],
                                        "TEST_GATEWAY": url}, timeout=150)
                    return
            try:
                process.wait()
            except KeyboardInterrupt:
                pass
        else:
            check(url, admin, secondary, lambda: start(secondary, app, port=port))


if __name__ == "__main__":
    main()
