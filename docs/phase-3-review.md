# Phase 3 review · Local simulation and experiments

Phase 3 adds a simulation path to the same Python Orchestrator used in Phases 1 and 2. The current React application remains a starter. Use the [offline demo](../README.md#try-all-12-simulations-offline) to compare all 12 scenarios. It creates two fictional regions, A and B, and uses the Flask API without opening a socket.

## Reading the results

Each completed run samples 200 requests for a 64-object working set. The default seed is 73. At the default settings the cold cache served 140 hits, and the warm cache served 200. Their simulated P95 times were 365.08 ms and 216.03 ms respectively. Low bandwidth raised P95 to 1,806.56 ms. The 10% packet loss example dropped 16 requests. Seeded samples can differ from the configured population rates.

An edge failure takes down the preferred Edge. A regional outage also takes down its Origin. Both prevent delivery through the preferred region, so both yield the same delivery counts in this topology. See preferred_unavailable_samples for the difference. With two checks required, the first two requests failed and B served 198. During recovery A came back halfway through the trace, then passed two checks. A served 98 requests and B served 100.

- The [engine](../Backend/modules/simulation_engine.py) uses decimal MB. Transfer time in milliseconds equals bytes × 8 ÷ bandwidth in Mbps × 0.001. The engine adds request upload, latency, bounded jitter, processing and cache-miss delay. Loss is a simplified request drop probability plus a retransmission factor of 1 / (1 − loss) on surviving transfers.
- Virtual time advances by the larger of request spacing and service time divided by concurrent users. Processing includes quadratic traffic and concurrency costs. Throughput is successful samples per virtual second. The spike changes rate halfway through. This approximates concurrency without launching real users or allocating payloads.
- Mean and nearest-rank P95 use successful requests. Cache ratio uses cache lookups. Missing denominators return null. Timeouts do not fill the cache. Each region gets its own LRU with a virtual clock. Setting invalidate to true flushes the simulated caches at sample 100.
- Phase 2 ranks candidates once per run from configured assumptions. The engine then applies the failure schedule. Manual mode pins the preferred region. Thresholds count consecutive simulated samples. Live service probes retain their environment thresholds. Only deployed entries are eligible for routing. Virtual map entries appear in topology.
- Measured cloud RTT is empty by default. The optional probe requires both ENABLE_CLOUD_PROBES=true and a run with probe set to true. It targets configured Mumbai and Singapore Edge health endpoints only. Leave it disabled for local work.

## API guide

All paths in this table start with /api/simulation/. Send a JSON object for each POST. Use the admin bearer token for all these operations except listing scenarios.

| Method and path | Example body or purpose |
| --- | --- |
| GET scenarios | List IDs and preset overrides |
| GET config | Current settings, defaults, offline regions and run status |
| POST config | `{"rps":50,"algorithm":"ai_assisted"}` updates individual fields |
| POST profiles | `{"name":"busy"}` saves current settings. Supply config to save explicit settings |
| GET profiles | List up to 25 named configurations |
| POST run | `{"profile":"busy","scenario":"recovery","seed":73,"config":{"ttl_s":30}}` |
| GET history | Compare up to 100 recent results, newest first |
| GET results/<id> | Retrieve a run from that history by its returned id |
| POST stop | `{}` requests cancellation from a concurrent client on this instance |
| POST failure or recovery | `{"region":"a"}` excludes or restores a region for subsequent live routing and simulations |
| POST reset | `{}` clears active settings, overrides and run status while keeping history and profiles |

A run starts from defaults, then uses a saved profile or the current configuration. Scenario overrides apply next and explicit run settings apply last. The normal preset adds no overrides. Reset before a clean comparison. Per-region inputs take precedence over corresponding global network values. Run-only settings leave live delivery unchanged. Active routing settings still apply to live content. Only one experiment can run per instance. Runs are synchronous and often finish before a second manual command can arrive.

GET /api/topology describes each regional path. GET /api/cache/stats reads live Edge counters and reports individual errors. POST /api/cache/invalidate still requires admin authorization and affects the live Edge. GET /api/events requires admin authorization and returns the latest 100 local events. Existing content, metrics, server, routing and AI endpoints remain available.

Local state lives in memory and clears on restart. With Firestore configured later, state uses a five-second cache and history uses one descending timestamp query limited to 100 documents. Default single-field indexes cover the query. The [index configuration](../deploy/firestore.indexes.json) requires no composite indexes. Cross-instance cancellation and live cloud persistence remain unverified.

## Verification at the Phase 3 checkpoint

- 77 Python tests passed across Phases 1 through 3. Coverage includes invalid input, authorization, seeded runs, TTL, cancellation, manual failover, recovery, history limits and mocked cloud probes.
- Five isolated Docker containers passed the TLS integration check with a 512 MiB limit each. The final run's slowest HTTP experiment took 12.19 ms across all 12 scenarios and one maximum-load case. This measures local API turnaround. Simulated delivery times above describe the modeled workload.
- The maximum-load run used 100 MB, 500 RPS, a 10× burst, 1,000 concurrent users, 100% CPU and 1,000 cache slots. These are model inputs. The test generated no equivalent real traffic.
- Traditional delivery switched A → B → A. AI selected B, detected injected loss and used A after B stopped. The test removed its containers, network and temporary volume. The Orchestrator image used cached Phase 2 dependencies with current code and model assets. No clean dependency download was tested.
- Frontend lint and production build passed. Firestore commits and optional Origin storage reads used mocks. No cloud infrastructure, paid APIs or deployment were used. Local cloud spend was ₹0.

Work stops here for review before Phase 4.
