"""Comparative Traditional vs AI-assisted evaluation runner across all 12 scenarios."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from secrets import token_urlsafe
import sys
from unittest.mock import patch

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from modules.ai_prediction import Models
from modules.telemetry import Telemetry
from services.orchestrator.app import create_app


def _make_nodes():
    return {
        "asia-south1": {
            "label": "Mumbai",
            "deployment_type": "deployed",
            "location": {"latitude": 19.08, "longitude": 72.88},
            "edge_url": "https://edge-mumbai.invalid",
            "origin_url": "https://origin-mumbai.invalid",
        },
        "asia-southeast1": {
            "label": "Singapore",
            "deployment_type": "deployed",
            "location": {"latitude": 1.35, "longitude": 103.82},
            "edge_url": "https://edge-singapore.invalid",
            "origin_url": "https://origin-singapore.invalid",
        },
        "europe-west3": {
            "label": "Frankfurt",
            "deployment_type": "simulated",
            "location": {"latitude": 50.11, "longitude": 8.68},
        },
        "us-central1": {
            "label": "Iowa",
            "deployment_type": "simulated",
            "location": {"latitude": 41.26, "longitude": -95.86},
        },
    }


def _extract_metrics(row):
    return {
        "status": row["status"],
        "samples": row["samples"],
        "successful": row["successful"],
        "avg_latency_ms": row["simulated_latency_ms"],
        "p95_latency_ms": row["p95_latency_ms"],
        "throughput_rps": row["throughput_rps"],
        "cache_hit_ratio": row["cache_hit_ratio"],
        "origin_requests": row["cache_misses"],
        "failure_rate": row["failure_rate"],
        "failures": row["failures"],
        "served_by": row["served_by"],
        "routing_order": row["routing_order"],
        "transitions": row["transitions"],
    }


def evaluate(seed=73):
    """Run paired Traditional vs AI-assisted evaluations across all scenarios."""
    nodes = _make_nodes()
    admin = token_urlsafe()
    internal = token_urlsafe()
    models = Models()
    comparisons = []

    with patch.dict(
        os.environ,
        REGION="asia-south1",
        REGIONS_JSON=json.dumps(nodes),
        ADMIN_API_TOKEN=admin,
        INTERNAL_SERVICE_TOKEN=internal,
        ENABLE_CLOUD_PROBES="false",
    ):
        api = create_app(telemetry=Telemetry(), models=models).test_client()
        headers = {"Authorization": f"Bearer {admin}"}
        scenarios = api.get("/api/simulation/scenarios").json["scenarios"]

        for scenario in scenarios:
            sid = scenario["id"]
            pair = {"scenario": sid, "label": scenario["name"]}
            for algorithm in ("traditional", "ai_assisted"):
                payload = {
                    "scenario": sid,
                    "seed": seed,
                    "config": {
                        "algorithm": algorithm,
                        "client_location": {"latitude": 19.08, "longitude": 72.88},
                    },
                }
                response = api.post("/api/simulation/run", headers=headers, json=payload)
                if response.status_code != 200:
                    raise RuntimeError(f"{sid} ({algorithm}) failed: {response.get_data(as_text=True)}")
                pair[algorithm] = _extract_metrics(response.json)
            comparisons.append(pair)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "simulated",
        "seed": seed,
        "ai_models": {
            "status": models.status,
            "metadata": models.metadata,
        },
        "comparisons": comparisons,
    }


def format_markdown(report):
    """Render a Markdown summary table for the comparative evaluation report."""
    lines = [
        "# Comparative Routing Evaluation Report",
        "",
        f"- **Generated at:** {report['generated_at']}",
        f"- **Workload source:** {report['source']} (in-process Orchestrator simulator, seed `{report['seed']}`)",
        f"- **AI model status:** `{report['ai_models']['status']}`",
    ]
    meta = report["ai_models"].get("metadata") or {}
    if meta:
        anomaly = meta.get("anomaly_evaluation", {})
        lines.extend([
            f"- **Random Forest (held-out synthetic):** MAE `{meta.get('mae_ms', 0):.2f} ms`, "
            f"RMSE `{meta.get('rmse_ms', 0):.2f} ms`, R2 `{meta.get('r2', 0):.4f}`, "
            f"Median AE `{meta.get('median_absolute_error_ms', 0):.2f} ms`",
            f"- **Isolation Forest:** False positive rate `{anomaly.get('false_positive_rate', 0):.4f}`",
        ])
    lines.extend([
        "",
        "## Scenario Comparison (Traditional vs AI-Assisted)",
        "",
        "| Scenario | Trad Avg (ms) | AI Avg (ms) | Trad P95 (ms) | AI P95 (ms) | Trad RPS | AI RPS | Cache Hit % | Fail Rate (Trad / AI) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])

    def fmt(val, suffix=""):
        return "n/a" if val is None else f"{val:.2f}{suffix}"

    for row in report["comparisons"]:
        t = row["traditional"]
        a = row["ai_assisted"]
        hit = f"{(a['cache_hit_ratio'] or 0) * 100:.1f}%"
        lines.append(
            f"| `{row['scenario']}` | {fmt(t['avg_latency_ms'])} | {fmt(a['avg_latency_ms'])} | "
            f"{fmt(t['p95_latency_ms'])} | {fmt(a['p95_latency_ms'])} | "
            f"{fmt(t['throughput_rps'])} | {fmt(a['throughput_rps'])} | {hit} | "
            f"{(t['failure_rate'] or 0) * 100:.1f}% / {(a['failure_rate'] or 0) * 100:.1f}% |"
        )
    lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=73)
    parser.add_argument("--json-out", type=Path, help="Optional path to write JSON evaluation report")
    parser.add_argument("--md-out", type=Path, help="Optional path to write Markdown evaluation summary")
    args = parser.parse_args()

    report = evaluate(seed=args.seed)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(format_markdown(report) + "\n", encoding="utf8")

    print(f"Scenario           | Trad Avg/P95 ms | AI Avg/P95 ms   | Fail (T/A) | Cache Hit")
    print("-" * 82)
    for row in report["comparisons"]:
        t, a = row["traditional"], row["ai_assisted"]
        t_lat = f"{t['avg_latency_ms'] or 0:.1f}/{t['p95_latency_ms'] or 0:.1f}"
        a_lat = f"{a['avg_latency_ms'] or 0:.1f}/{a['p95_latency_ms'] or 0:.1f}"
        fail = f"{(t['failure_rate'] or 0) * 100:.1f}%/{(a['failure_rate'] or 0) * 100:.1f}%"
        hit = f"{(a['cache_hit_ratio'] or 0) * 100:.1f}%"
        print(f"{row['scenario']:18} | {t_lat:15} | {a_lat:15} | {fail:10} | {hit}")


if __name__ == "__main__":
    main()
