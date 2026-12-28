"""Run the Phase 3 API in-process with two fictional regions and no external services."""
import json
import os
from secrets import token_urlsafe
from unittest.mock import patch

from modules.telemetry import Telemetry
from services.orchestrator.app import create_app


def main():
    nodes = {r: {"label": r.upper(), "deployment_type": "deployed",
                 "edge_url": f"https://edge-{r}.invalid", "origin_url": f"https://origin-{r}.invalid"}
             for r in ("a", "b")}
    token = token_urlsafe()
    with patch.dict(os.environ, REGION="a", REGIONS_JSON=json.dumps(nodes),
                    ADMIN_API_TOKEN=token, INTERNAL_SERVICE_TOKEN=token_urlsafe(),
                    ENABLE_CLOUD_PROBES="false"):
        api = create_app(telemetry=Telemetry()).test_client()
        print("Simulated only     Success/200    P95 ms   Hits %   Served by")
        for scenario in api.get("/api/simulation/scenarios").json["scenarios"]:
            result = api.post("/api/simulation/run", headers={"Authorization": "Bearer " + token},
                              json={"scenario": scenario["id"]})
            if result.status_code != 200:
                raise RuntimeError(result.get_data(as_text=True))
            row = result.json
            print(f'{row["scenario"]:18} {row["successful"]:11} {row["p95_latency_ms"]:9.2f}'
                  f' {row["cache_hit_ratio"]:8.1%}   {row["served_by"]}')


if __name__ == "__main__":
    main()
