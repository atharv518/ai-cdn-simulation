"""Read only settings relevant to the current service."""
import json
import os
from urllib.parse import urlsplit

from modules.validation import number


def required(key):
    value = os.environ.get(key, "").strip()
    if not value:
        raise ValueError(f"Missing environment variable {key}")
    return value


def integer(key, default, low, high):
    return number(key, int(os.getenv(key, default)), low, high, integer=True)


def endpoint(value):
    url = urlsplit(value)
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or url.path not in ("", "/") or url.query or url.fragment):
        raise ValueError("Expected an HTTPS service base URL")
    return value.rstrip("/")


def regions(local):
    nodes = json.loads(required("REGIONS_JSON"))
    if not isinstance(nodes, dict):
        raise ValueError("Expected a map of regions")
    for name, node in nodes.items():
        if not name or not isinstance(node, dict) or not node.get("label"):
            raise ValueError("Missing regional configuration")
        if node.get("deployment_type") == "deployed":
            for key in ("origin_url", "edge_url"):
                node[key] = endpoint(node.get(key, ""))
        elif node.get("deployment_type") != "simulated":
            raise ValueError("Invalid deployment type")
    if local not in nodes or nodes[local]["deployment_type"] != "deployed":
        raise ValueError("REGION must identify a deployed node")
    return nodes
