# Phase 5 review · Edgeflow CDN dashboard

The ten-page React dashboard runs locally with the Worker, two Orchestrators, two Edges and two Origins. [Start the dashboard](../README.md#run-locally-from-vs-code) with the sample flag to send 24 real requests through the local stack. The sample reuses six object IDs. A clean run normally produces six misses and eighteen hits. Cloud and paid API spend was ₹0.

## Walkthrough

| Page | What to try |
| --- | --- |
| Overview | Check the request count, cache hits, latency, throughput and regional health. Pause 15-second polling or refresh manually. |
| Topology | Select a marker for details. Use Gateway to zoom in and World to reset. Client and colo positions are synthetic in the demo. Frankfurt and Iowa are simulated. Mumbai and Singapore are local services. |
| Live monitoring | Request the same object twice. Inspect each attempted Edge, measured duration and cache outcome. |
| Intelligent routing | Test traditional and AI-assisted choices. Change the weights to see individual penalties. A preview leaves live routing unchanged. |
| AI analytics | Review training provenance, held-out regression errors, feature importance and anomaly severity. For prediction comparisons apply AI-assisted routing in the lab, then send live requests. |
| Cache management | Warm a named object, make it cold or clear one Edge. The cache is per instance and resets on restart. |
| Failover | Switch the primary Orchestrator, restore the previous preference or clear the manual stack with Automatic. Edge failure injection is independent of the gateway preference. |
| Simulation lab | Load a scenario before editing settings. Save or load a parameter profile, run the experiment and check timeout, offline and loss counts. Stop targets an active run. Fast runs often complete before a click. Reset clears active configuration and overrides, preserving profiles and history. |
| Performance | Run six paired comparisons for routing, cache, traffic, bandwidth, packet loss and regional failure. Switch the chart measure. Each pair uses the same seed and real simulator output. |
| History | Select up to four runs for side-by-side comparison. Inspect saved settings and filter the unified request, cache, anomaly, failover and experiment feed. |

## Interpretation and limits

- Overview counters belong to the current Orchestrator instance. Latency summaries use successful Edge timings among its last 200 content requests. Throughput uses a rolling 60-second request count divided by 60. Origin requests count observed cache misses on the content path. Cache management reads separate per-Edge counters.
- Simulation runs use 200 virtual samples. CPU and network assumptions are simulated. Model evaluation comes from the synthetic training dataset. Predictions for modeled transfers and measured local HTTP timings can differ substantially.
- Admin actions require the temporary bearer token. The dashboard stores it only in sessionStorage. Each Orchestrator has independent in-memory settings and history. Switching regions can change the visible records. Stopping the demo clears them.
- Leaflet uses bundled Natural Earth geography to keep the map offline. A local OpenStreetMap tile path is supported but no tile set was supplied or tested. Dashed links illustrate regional connectivity. Approximate colo markers are available for BOM, SIN, FRA and ORD. No live IP lookup, hosted KV, GCP or Cloudflare deployment was used.

## Verification

- 79 Python tests and 32 Worker tests passed, including the new dashboard measurements, authenticated warming and automatic preference reset.
- Frontend lint and production build passed. Headless Chrome exercised ten desktop routes at 1440 × 970 and checked all ten routes for horizontal overflow at 390 × 844. The browser test used the production bundle, restricted page requests to the loopback test origins and checked for uncaught page errors.
- Browser interactions covered polling, sign-in and sign-out, map controls, content traces, routing, cache changes, failover, profile saving and loading, simulation, AI predictions, benchmark comparisons and run history.
- The independent loopback integration test exercised all 12 AI-assisted scenarios, GET failover, recovery and prevention of POST replay. The five-container Docker check passed all 12 scenarios plus maximum load with a 512 MiB limit per container. The slowest of those simulation HTTP calls took 13.56 ms locally. The test reused cached dependency layers. Firestore and optional storage checks used mocks.
- The temporary servers and test containers were stopped. No Phase 6 deployment work was started.
