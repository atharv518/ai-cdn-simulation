"""Preset overrides. Fault schedules are applied to the preferred region in the engine."""
SCENARIOS = {
    "normal": ("Normal network conditions", {}),
    "low_bandwidth": ("Low bandwidth", {"bandwidth_mbps": 5}),
    "high_latency": ("High latency", {"latency_ms": 450}),
    "high_packet_loss": ("High packet loss", {"packet_loss_pct": 10}),
    "congestion": ("High traffic congestion", {"rps": 500, "concurrent_users": 950,
                                               "cpu_load_pct": 98}),
    "spike": ("Sudden traffic spike", {"burst_multiplier": 10}),
    "cold_cache": ("Cold cache", {"initial_state": "cold"}),
    "warm_cache": ("Warm cache", {"initial_state": "warm"}),
    "origin_slowdown": ("Origin server slowdown", {"origin_delay_ms": 4500,
                                                   "initial_state": "cold"}),
    "edge_failure": ("Regional edge failure", {}),
    "outage": ("Complete regional outage", {}),
    "recovery": ("Recovery after failure", {}),
}
