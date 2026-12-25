"""Health-filtered geographic and AI-assisted routing."""
from math import asin, cos, radians, sin, sqrt

from modules.validation import InvalidInput, number, validate_config


WEIGHTS = {"latency": 15, "bandwidth": 8, "packet_loss": 10, "jitter": 5, "health": 10,
           "load": 10, "cache": 7, "distance": 5, "prediction": 30}
DEFAULTS = {"bandwidth_mbps": 50, "packet_loss_pct": 0, "jitter_ms": 0, "cpu_load_pct": 40,
            "concurrent_users": 10, "content_size_mb": 1, "cache_hit": False,
            "origin_delay_ms": 0}
OPTIONS = ("preferred_region", "algorithm", "weights", "client_location", "regional_inputs")


def location(point):
    if not isinstance(point, dict) or set(point) != {"latitude", "longitude"}:
        raise InvalidInput("location", "Expected latitude and longitude")
    number("latitude", point["latitude"], -90, 90)
    number("longitude", point["longitude"], -180, 180)
    return point


def haversine(a, b):
    lat1, lat2 = radians(a["latitude"]), radians(b["latitude"])
    lon_delta = radians(b["longitude"] - a["longitude"])
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin(lon_delta / 2) ** 2
    return 12742 * asin(sqrt(min(1, h)))


def validate_options(data, nodes):
    if not isinstance(data, dict) or not data or data.keys() - set(OPTIONS):
        raise InvalidInput("routing", "Expected routing configuration")
    basic = {k: v for k, v in data.items() if k in ("preferred_region", "algorithm", "weights")}
    if basic:
        validate_config(basic, nodes)
    if "client_location" in data:
        location(data["client_location"])
        if any("location" not in node for node in nodes.values()):
            raise InvalidInput("client_location", "Configure locations for all deployed regions")
    inputs = data.get("regional_inputs", {})
    if not isinstance(inputs, dict) or inputs.keys() - nodes.keys():
        raise InvalidInput("regional_inputs", "Expected deployed region names")
    for settings in inputs.values():
        if not isinstance(settings, dict) or settings.keys() - (DEFAULTS.keys() | {"latency_ms"}):
            raise InvalidInput("regional_inputs", "Unknown network or server field")
        if type(settings.get("cache_hit", False)) is not bool:
            raise InvalidInput("cache_hit", "Expected a boolean")
        numeric = {k: v for k, v in settings.items() if k != "cache_hit"}
        if numeric:
            validate_config(numeric)
    return data


def score(candidate, weights):
    features = candidate["features"]
    measured = candidate["measured"]
    # Values are penalties. Each component is bounded to [0, 1].
    penalties = {
        "latency": min(features["latency_ms"] / 500, 1),
        "bandwidth": (100 - features["bandwidth_mbps"]) / 99,
        "packet_loss": features["packet_loss_pct"] / 10,
        "jitter": features["jitter_ms"] / 100,
        "health": min(1, measured["failures"] / 2),
        "load": features["cpu_load_pct"] / 100,
        "cache": int(not features["cache_hit"]),
        "distance": features["distance_km"] / 20016,
        "prediction": candidate["predicted_ms"] / (candidate["predicted_ms"] + 500),
    }
    total = sum(weights.values())
    return {factor: penalties[factor] * (weight / total) for factor, weight in weights.items()}


def decide(nodes, snapshot, config, local, models):
    preferred = config.get("preferred_region", local)
    requested = config.get("algorithm", "traditional")
    algorithm = requested if models.status == "loaded" else "traditional"
    weights = config.get("weights", WEIGHTS)
    client = config.get("client_location")
    candidates = []
    for region, node in nodes.items():
        state = snapshot[region]
        if not state["healthy"]:
            continue
        measured = {key: state[key] for key in ("edge_probe_ms", "origin_probe_ms", "failures",
                                                "edge_ok", "origin_ok")}
        simulated = {**DEFAULTS, **config.get("regional_inputs", {}).get(region, {})}
        if state["edge_probe_ms"] is None and "latency_ms" not in simulated:
            simulated["latency_ms"] = 50
        distance = haversine(client, node["location"]) if client else None
        features = {"latency_ms": measured["edge_probe_ms"], **simulated,
                    "distance_km": distance if distance is not None else 0}
        candidates.append({"region": region, "measured": measured, "simulated": simulated,
                           "distance_km": distance, "features": features})

    candidates.sort(key=lambda c: (c["distance_km"] or 0, c["region"] != preferred))
    baseline = candidates[0]["region"] if candidates else None
    if candidates and algorithm == "ai_assisted":
        predictions = models.predict([c["features"] for c in candidates])
        for candidate, prediction in zip(candidates, predictions):
            candidate["predicted_ms"] = prediction
            candidate["penalties"] = score(candidate, weights)
            candidate["score"] = sum(candidate["penalties"].values())
        candidates.sort(key=lambda c: c["score"])
    return {"algorithm": algorithm, "requested_algorithm": requested, "model_status": models.status,
            "preferred_region": preferred, "traditional_region": baseline,
            "selected_region": candidates[0]["region"] if candidates else None,
            "candidates": candidates}
