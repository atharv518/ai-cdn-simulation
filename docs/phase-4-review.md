# Phase 4 review · Local CDN gateway

**The system passed the local checkpoint through Phase 4.** The test used the actual [Worker module](../CloudflareWorker/src/index.js) under Node.js, a memory-backed substitute for Cloudflare KV, and two regional stacks on the same computer. The city names identify simulated geography. No hosted regions were deployed. Cloud and paid API spend was ₹0.

## Follow a request

1. The gateway uses a manual preference when present. Otherwise it compares the approximate client coordinates with the two configured locations using great-circle distance. Without valid coordinates it uses Singapore for country code SG and defaults to Mumbai otherwise.
2. It calls the chosen Orchestrator directly. The default timeout is 10 seconds per attempt. A network error, timeout or HTTP 5xx triggers one attempt in the other region for GET, HEAD or ordinary OPTIONS. A new request tries the preferred region again. Browser preflight is handled locally.
3. POST, PUT, PATCH and DELETE get at most one dispatch. A timeout can leave the outcome uncertain. Check the current state before repeating a mutation. Redirects are blocked and 4xx responses return directly.
4. The Orchestrator independently ranks healthy Edges using the existing routing and simulation settings. The chosen Edge may be in a different region from the Orchestrator. A cache miss goes to that Edge's Origin.

The Worker takes country, city, region, coordinates, timezone and data-centre code from request.cf. It discards caller-supplied location and preference headers, validates coordinate ranges and labels location as approximate IP data. It sends Authorization through to the configured service. The browser origin must exactly match FIREBASE_ORIGIN or DEV_ORIGIN. Requests without Origin still require bearer authentication on protected routes.

Inspect `gateway` in GET /api/topology and GET /api/servers, or `routing.gateway` in GET /content/demo. Gateway metadata identifies the approximate client, Cloudflare colo, preferred region, routing mode and receiving Orchestrator. Direct requests without gateway data return null. The Orchestrator treats this context as descriptive and excludes the location from stored content-request records.

| Response header | Meaning |
| --- | --- |
| X-Preferred-Region | First choice, preserved across a retry |
| X-Failover-Mode | auto for geographic selection, manual for a KV preference |
| X-CDN-Failover | true if a secondary attempt occurred |
| X-Served-Region | Region of the final attempt. Check HTTP status for success |
| X-KV-Status | Reports an unavailable preference store on a degraded read |

## Try manual routing

Start the [interactive local demo](../README.md#run-the-phase-4-gateway-locally) with `--serve`. Use a second PowerShell terminal. Supply the URL without a trailing slash and the temporary demo token printed by the first terminal.

```powershell
$base = Read-Host "Local gateway URL"
$headers = @{ Authorization = "Bearer " + (Read-Host "Temporary demo token") }
Invoke-RestMethod "$base/content/demo"
Invoke-RestMethod "$base/api/failover/preference" -Method Post -Headers $headers -ContentType application/json -Body '{"region":"asia-southeast1"}'
(Invoke-RestMethod "$base/api/topology").gateway
Invoke-RestMethod "$base/api/failover/preference" -Headers $headers
Invoke-RestMethod "$base/api/failover/restore" -Method Post -Headers $headers -ContentType application/json -Body '{}'
(Invoke-RestMethod "$base/api/servers").gateway
```

The synthetic Mumbai client starts in asia-south1. The preference sends subsequent requests to asia-southeast1. Restore returns to the previous preference, eventually returning to geographic routing. The preference endpoint also accepts asia-south1. The last 20 manual changes are available through the authenticated GET. Automatic failovers appear on the response and never write to KV.

Only a changed preference or restore writes to CDN_ROUTING_KV. If a KV read fails, safe requests use automatic routing and mutations return 503. The local substitute applies changes immediately. The implementation plan allows about 60 seconds or longer for global propagation. Concurrent administrative updates can race. The local demo has separate in-memory telemetry and experiment state per Orchestrator. Stopping it clears the demo data.

## Test evidence

- **31 Worker tests passed.** These covered geolocation, header spoofing, CORS, credentials, redirects, manual restore, KV failure, timeouts, network failures, 5xx responses and mutation safety. A seven-second simulated cold start completed on the first attempt.
- **78 backend tests passed.** These include the Phase 1–3 regression suite and gateway attribution, input validation and privacy checks.
- **The loopback integration test passed.** The [demo](../Backend/scripts/gateway_demo.py) ran the Worker and six local services, exercised cache hits and misses and ran all 12 AI-assisted scenarios through the gateway. With Singapore stopped, Mumbai served a GET. A configuration POST returned 502 and Mumbai's configuration stayed unchanged. Restarting Singapore restored delivery there. Restoring the preference then selected Mumbai.
- **The five-container Docker test passed.** It verified TLS delivery, cache invalidation, outage and recovery, AI selection, anomaly detection and all 12 scenarios plus maximum load. The slowest simulation HTTP request in this run took 10.1 ms under a 512 MiB limit per container. This is local turnaround time. The image reused the cached Phase 3 dependencies. Test containers, network and volume were temporary.
- **Frontend lint and production build passed** for the existing React starter. Firestore commits and optional storage reads used mocks.

The [Wrangler configuration](../CloudflareWorker/wrangler.toml) has placeholder URLs and KV ID. Wrangler and the Cloudflare runtime were unavailable locally. Actual Cloudflare metadata, distributed KV behaviour, hosted CORS origins, Cloud Run performance and live cloud persistence remain unverified. The dashboard belongs to Phase 5. Work stops here for review.
