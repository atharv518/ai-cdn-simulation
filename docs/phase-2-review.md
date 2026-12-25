# Phase 2 review · AI-assisted routing and monitoring

**Local verification passed.** Phase 2 extends the three services built in Phase 1. The project spent ₹0 on cloud infrastructure and paid APIs during this work.

## Follow one request

1. A client asks the Orchestrator for an object. Phase 1 health checks determine which Edges can serve it.
2. Traditional routing chooses the nearest eligible Edge if the test provides a client location. Otherwise it uses the preferred or local region. AI-assisted routing estimates a response time for every eligible Edge and combines it with the other routing factors.
3. The Orchestrator sends the request to the selected Edge. The same Phase 1 cache serves a hit or fetches the object from Origin. If an upstream server fails, another eligible Edge can serve the GET.
4. The Orchestrator measures the successful request and evaluates traffic for unusual behaviour. An alert records the region, severity and contributing metrics. The monitor reports anomalies independently of the health checks that control failover.

## What training and evaluation mean here

Training gives the model examples to learn from. Evaluation asks it to predict results for a separate set of examples, then compares its answers with the known outcomes. The included models use seed 73. Each model trained on 12,800 synthetic examples and was evaluated on 3,200 held-out examples. The combined bundle occupies 1,573,777 bytes.

**Random Forest regression** combines 50 decision trees to estimate response time in milliseconds. Training covers normal, long-distance, congested and burst traffic. The inputs include latency, bandwidth, packet loss, jitter, CPU, concurrent users, content size, expected cache hit, Origin delay and distance. Two calculated features represent nominal transfer time and delay on a miss. Training uses a logarithmic transformation to reduce the influence of very large transfers.

| Held-out result | Interpretation |
| --- | --- |
| Median absolute error of 67.59 ms | Half the predictions were within roughly 68 ms of their generated targets |
| Mean absolute error of 558.95 ms | A smaller number of large errors raised the average |
| Root mean squared error of 2,704.38 ms | Very large errors carry extra weight here |
| R² of 0.9662 | The model explained about 96.6% of the variation across this synthetic workload |

Object sizes ranged from roughly 1 KB to 100 MB. Transfer time and cache-miss delay accounted for about 93% of the trees' feature importance. The wide target range helps explain the high R² alongside large absolute errors. The current tiny demo objects and the synthetic workload differ. A fair comparison of achieved delivery times needs matched workloads in later experiments.

**Isolation Forest** learns which deviations are unusual from a healthy baseline. A fitted StandardScaler puts the five metrics on a common scale. The detector uses the largest adverse deviation so a single spike can trigger an alert. The original metrics identify the likely contributors. Severity uses the size of the deviation, with boundaries at 3, 5 and 8 standard deviations. Zero requests per second skips detection.

The detector flagged 68 of 3,200 healthy examples (2.125%). Each stress check changed one metric in all 3,200 examples. It detected every injected extreme at 650 ms response time, 8% loss, 350 requests/s, 98% CPU or 10% cache hits. These checks cover specific extreme values. Detection of subtle changes and real cloud traffic remains unverified.

[Saved metrics and feature importances](../Backend/ai/artifacts/model_metadata.json) · [Training code](../Backend/ai/train_models.py)

## Test evidence

- **69 Python tests passed** across both phases. Coverage includes reproducible predictions, geographic routing, weight changes, the idle guard, outage handling, invalid inputs and fallback when the model bundle is missing or damaged.
- **Five Docker containers passed the integration check.** Phase 1 served through A, B and A during an outage and recovery. In a prediction-only test, the model estimated 12,390.53 ms for A and 119.74 ms for B. The Orchestrator chose B, flagged its injected packet loss and served through A when B stopped. Both estimates describe the configured synthetic workload. Actual HTTP timings appear separately in the trace.
- **Cloud access stayed disabled.** The Firestore adapter used mocked commits. Tests exercised extraction of request records and retraining with a mocked data source. The local test containers, network and volume were temporary.

## Try the decision logic

The [README](../README.md) contains the automated commands. A running Orchestrator accepts this example at `POST /api/routing/decision` when its configured region IDs are `a` and `b`.

```json
{
  "algorithm": "ai_assisted",
  "weights": {"prediction": 1},
  "regional_inputs": {
    "a": {"bandwidth_mbps": 1, "origin_delay_ms": 5000},
    "b": {"bandwidth_mbps": 100, "packet_loss_pct": 8}
  }
}
```

The preview reports the traditional choice and the ranked candidates. To apply settings to subsequent content requests, the administrator posts them to `/api/simulation/config` with the admin bearer token. Top-level fields are updated individually. Supplying a new weights or regional inputs object replaces that entire field. Set `algorithm` to `traditional` to return to the default mode.

| Setting or endpoint | Behaviour |
| --- | --- |
| Default AI weights | Prediction 30, latency 15, loss 10, health 10, load 10, bandwidth 8, cache 7, jitter 5, distance 5 |
| Custom weights | Only supplied factors contribute. Weights are normalized. Lower total penalty wins |
| `client_location` | Simulated latitude and longitude. All deployed region entries need locations. The Haversine formula estimates distance. With no client location, distance contributes equally to all candidates |
| `GET /api/ai/predictions` | Shows model status, training metadata and the current AI decision preview |
| `GET /api/ai/anomalies` | Returns up to 100 recent alerts on the current Orchestrator instance |
| Missing or incompatible model | Reports `not_loaded` and serves using traditional routing |

The routing trace exposes measured probes, simulated assumptions and derived predictions. An explicit simulated latency overrides the probe for scoring. Expected cache availability is a simulation input. The returned cache outcome comes from Edge. Routing inputs affect selection, while the Origin and Edge services still control actual delay and caching.

Monitoring uses the measured edge request time and the last ten seconds of successful requests per region on this instance, capped at 5,000 samples. Until ten requests accumulate, the monitor uses the training baseline for cache hit ratio. CPU and packet loss are simulated. A future Firestore training run can use stored request timings with their recorded inputs, including those simulated fields.

## Reproducing the models

The default training command is offline. It replaces the bundle and metadata in `Backend/ai/artifacts`. Use `--output` with a separate directory to keep experimental models separate. Load only trusted joblib files.

The optional `--from-firestore` mode is for a later, approved cloud stage. It requires the Orchestrator dependencies, application credentials and `FIRESTORE_PROJECT_ID`. It reads up to 5,000 recent request documents and requires at least 500 usable measured requests and 100 healthy baseline observations. These reads may be billable.

**Review point** — Phase 3 begins after the team reviews this phase.
