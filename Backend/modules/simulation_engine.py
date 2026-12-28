"""Seeded virtual-time experiments. No payload allocation, network traffic or sleeps."""
from collections import Counter
from math import ceil
from random import Random

from modules.cache_manager import Cache
from modules.failover import Health
from modules.routing_engine import DEFAULTS, OPTIONS, decide, validate_options
from modules.validation import BOUNDS, CHOICES, InvalidInput, validate_config

SAMPLES = 200
FIELDS = BOUNDS.keys() | CHOICES.keys() | set(OPTIONS) | {"invalidate"}
BASE = dict(latency_ms=40, bandwidth_mbps=50, packet_loss_pct=0, jitter_ms=5,
            timeout_s=10, rps=20, concurrent_users=10, request_size_bytes=1024,
            content_size_mb=1, burst_multiplier=1, ttl_s=60, capacity=100,
            initial_state="cold", invalidate=False, cpu_load_pct=40, availability="online",
            processing_delay_ms=5, origin_delay_ms=150, failure_threshold=2,
            recovery_threshold=2, failover_mode="auto", algorithm="traditional")


def validate(data, nodes):
    if not isinstance(data, dict) or not data or data.keys() - FIELDS:
        raise InvalidInput("config", "Expected known simulation settings")
    if type(data.get("invalidate", False)) is not bool:
        raise InvalidInput("invalidate", "Expected a boolean")
    routing = {k: v for k, v in data.items() if k in OPTIONS}
    if routing:
        validate_options(routing, nodes)
    basic = {k: v for k, v in data.items() if k not in OPTIONS and k != "invalidate"}
    if basic:
        validate_config(basic)
    return data


def transfer_ms(size_bytes, bandwidth_mbps):
    return size_bytes * 8 / bandwidth_mbps * .001


def simulate(config, nodes, local, models, scenario, offline, seed, stopped):
    c = {**BASE, "preferred_region": local, **config}
    preferred = c["preferred_region"]
    rng = Random(seed)
    now = 0.0
    caches = {r: Cache(c["capacity"], c["ttl_s"], lambda: now) for r in nodes}
    inputs = {}
    for region, cache in caches.items():
        if c["initial_state"] == "warm":
            for key in range(min(c["capacity"], 64)):
                cache.resolve(key, lambda _: (None, 200), warm=True)
        inputs[region] = {**{k: c[k] for k in DEFAULTS if k in c},
                          "latency_ms": c["latency_ms"], "cache_hit": c["initial_state"] == "warm",
                          **c.get("regional_inputs", {}).get(region, {})}

    # Rank once per experiment. Synthetic health never consults the live probes.
    ranking = decide(nodes, {r: vars(Health()) for r in nodes},
                     {**c, "regional_inputs": inputs}, local, models)
    order = [row["region"] for row in ranking["candidates"]]
    if c["failover_mode"] == "manual":
        order = [preferred]
    failures = Counter(timeout=0, offline=0, packet_loss_drop=0)
    served = Counter()
    latencies = []
    transitions = []
    down = set(offline)
    if c["availability"] == "offline":
        down.update(nodes)
    elapsed = 0
    offered = c["rps"] * c["burst_multiplier"]
    fault = scenario in ("edge_failure", "outage", "recovery")
    unavailable = {"edge": 0, "origin": 0}
    for i in range(SAMPLES):
        if stopped():
            break
        if i == SAMPLES // 2 and c["invalidate"]:
            for cache in caches.values():
                cache.invalidate()
        recovering = scenario == "recovery" and i >= SAMPLES // 2
        edge_down = preferred in offline or c["availability"] == "offline" or (fault and not recovering)
        origin_down = preferred in offline or scenario == "outage"
        unavailable["edge"] += int(edge_down)
        unavailable["origin"] += int(origin_down)
        if fault and i == c["failure_threshold"]:
            down.add(preferred)
            transitions.append({"event": "failed", "region": preferred, "sample": i})
        if recovering and i == SAMPLES // 2 + c["recovery_threshold"] and preferred not in offline:
            if c["availability"] == "online":
                down.discard(preferred)
                transitions.append({"event": "recovered", "region": preferred, "sample": i})

        region = next((r for r in order if r not in down), None)
        now = elapsed
        # Spike is a step change halfway through the same trace.
        rate = c["rps"] if scenario == "spike" and i < SAMPLES // 2 else offered
        elapsed += 1 / rate
        if region is None or (region == preferred and (edge_down or origin_down)):
            failures["offline"] += 1
            continue
        p = inputs[region]
        loss = p["packet_loss_pct"] / 100
        if rng.random() < loss:
            failures["packet_loss_drop"] += 1
            continue
        key = rng.randrange(64)
        bandwidth = p["bandwidth_mbps"]
        transfer = transfer_ms(p["content_size_mb"] * 1_000_000, bandwidth)
        upload = transfer_ms(c["request_size_bytes"], bandwidth)
        network = max(0, p["latency_ms"] + rng.uniform(-p["jitter_ms"], p["jitter_ms"]))
        load = p["cpu_load_pct"] / 100
        processing = (c["processing_delay_ms"] + 2 + 100 * (p["concurrent_users"] / 1000)**2
                      + 30 * (rate / 500)**2) / max(.05, 1 - load)
        base = network + (transfer + upload) / (1 - loss) + processing
        timeout = c["timeout_s"] * 1000
        _, _, outcome = caches[region].resolve(
            key, lambda _: (None, 200 if base + p["origin_delay_ms"] <= timeout else 504))
        duration = base + (p["origin_delay_ms"] if outcome == "miss" else 0)
        if duration > timeout:
            failures["timeout"] += 1
            elapsed += max(0, c["timeout_s"] / p["concurrent_users"] - 1 / rate)
        else:
            latencies.append(duration)
            served[region] += 1
            elapsed += max(0, duration / 1000 / p["concurrent_users"] - 1 / rate)

    stats = {r: cache.stats() for r, cache in caches.items()}
    hits = sum(s["hits"] for s in stats.values())
    misses = sum(s["misses"] for s in stats.values())
    success = len(latencies)
    count = success + sum(failures.values())
    return {
        "status": "completed" if count == SAMPLES else "stopped",
        "samples": count, "successful": success, "failures": dict(failures),
        "failure_rate": sum(failures.values()) / count if count else None,
        "simulated_latency_ms": round(sum(latencies) / success, 3) if success else None,
        "p95_latency_ms": round(sorted(latencies)[ceil(success * .95) - 1], 3) if success else None,
        "offered_peak_rps": offered, "virtual_seconds": round(elapsed, 4),
        "throughput_rps": round(success / elapsed, 3) if elapsed else 0,
        "cache_hits": hits, "cache_misses": misses, "cache_stats": stats,
        "cache_hit_ratio": hits / (hits + misses) if hits + misses else None,
        "served_by": dict(served), "algorithm": ranking["algorithm"],
        "routing_order": order, "transitions": transitions,
        "preferred_unavailable_samples": unavailable,
        "fault_scope": "region" if scenario == "outage" else "edge" if fault else None,
    }
