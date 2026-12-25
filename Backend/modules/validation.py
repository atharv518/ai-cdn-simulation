"""Shared validation for JSON commands and simulation parameters."""
import re
from math import isfinite

from flask import request
from werkzeug.exceptions import BadRequest


class InvalidInput(ValueError):
    def __init__(self, field, reason):
        super().__init__(reason)
        self.field = field


def number(field, value, low, high, *, integer=False):
    types = (int,) if integer else (int, float)
    if type(value) not in types or not low <= value <= high or not isfinite(value):
        kind = "integer" if integer else "number"
        raise InvalidInput(field, f"Expected a {kind} between {low} and {high}")
    return value


def object_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}", value):
        raise InvalidInput("object_id", "Expected a simple object name of 1 to 128 characters")
    return value


def body(*allowed, required=()):
    try:
        data = request.get_json(silent=False) if request.is_json else None
    except BadRequest:
        data = None
    if not isinstance(data, dict):
        raise InvalidInput("body", "Expected a JSON object")
    for key in data:
        if key not in allowed:
            raise InvalidInput(key, "Unexpected field")
    for key in required:
        if key not in data:
            raise InvalidInput(key, "Required field")
    return data


# Each entry specifies minimum, maximum and whether whole units are required.
BOUNDS = {
    "latency_ms": (0, 500, False), "bandwidth_mbps": (1, 100, False),
    "packet_loss_pct": (0, 10, False), "jitter_ms": (0, 100, False),
    "timeout_s": (1, 15, False), "rps": (1, 500, True),
    "concurrent_users": (1, 1000, True), "request_size_bytes": (1, 100_000_000, True),
    "content_size_mb": (1, 100, False), "burst_multiplier": (1, 10, False),
    "ttl_s": (10, 600, True), "capacity": (10, 1000, True),
    "cpu_load_pct": (10, 100, False), "processing_delay_ms": (0, 2000, False),
    "origin_delay_ms": (0, 5000, True), "failure_threshold": (1, 20, True),
    "recovery_threshold": (1, 20, True),
}
CHOICES = {
    "initial_state": ("cold", "warm"), "availability": ("online", "offline"),
    "algorithm": ("traditional", "ai_assisted"), "failover_mode": ("auto", "manual"),
}
FACTORS = {"latency", "bandwidth", "packet_loss", "jitter", "health", "load",
           "cache", "distance", "prediction"}


def validate_config(data, regions=()):
    if not isinstance(data, dict) or not data:
        raise InvalidInput("config", "Expected a nonempty object")
    for key, value in data.items():
        if key in BOUNDS:
            low, high, integer = BOUNDS[key]
            number(key, value, low, high, integer=integer)
        elif key == "weights":
            if not isinstance(value, dict) or not value or value.keys() - FACTORS:
                raise InvalidInput(key, "Expected known routing factors")
            if not sum(number(k, v, 0, 100) for k, v in value.items()):
                raise InvalidInput(key, "At least one weight must be positive")
        elif key in CHOICES or key == "preferred_region":
            if not isinstance(value, str) or value not in CHOICES.get(key, regions):
                raise InvalidInput(key, "Unsupported selection")
        else:
            raise InvalidInput(key, "Unexpected field")
    return data
