from flask import Flask
import requests

from modules.config import integer, required
from modules.validation import InvalidInput


def service(name):
    app = Flask(name)
    app.config.update(
        MAX_CONTENT_LENGTH=16_384,
        REGION=required("REGION"),
        INTERNAL_SERVICE_TOKEN=required("INTERNAL_SERVICE_TOKEN"),
        UPSTREAM_TIMEOUT_S=integer("UPSTREAM_TIMEOUT_S", 15, 1, 45),
    )

    @app.get("/health")
    def health():
        return {"service": name, "region": app.config["REGION"], "status": "ok"}

    @app.errorhandler(InvalidInput)
    def invalid(error):
        return {"error": "invalid_input", "field": error.field, "message": str(error)}, 400

    @app.errorhandler(413)
    def too_large(_error):
        return {"error": "payload_too_large"}, 413

    return app


def fetch(url, timeout):
    try:
        response = requests.get(url, timeout=timeout, allow_redirects=False)
        if response.status_code == 404:
            return {"error": "not_found"}, 404
        if response.status_code == 413:
            return {"error": "object_too_large"}, 413
        if response.status_code == 200:
            data = response.json()
            if isinstance(data, dict):
                return data, 200
    except requests.Timeout:
        return {"error": "upstream_timeout"}, 504
    except (requests.RequestException, ValueError):
        pass
    return {"error": "upstream_failed"}, 502
