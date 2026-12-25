import os
from base64 import b64encode
from time import sleep

from modules.auth import internal
from modules.config import integer
from modules.service import service
from modules.validation import body, object_id, validate_config


def create_app():
    app = service("origin")
    app.config["ORIGIN_DELAY_MS"] = integer("ORIGIN_DELAY_MS", 0, 0, 5000)
    bucket_name = os.getenv("GCS_BUCKET_NAME")
    if bucket_name:
        from google.cloud import storage
        from google.api_core.exceptions import NotFound
        bucket = storage.Client().bucket(bucket_name)

    @app.post("/origin/admin/config")
    @internal
    def configure():
        settings = validate_config(body("origin_delay_ms"))
        app.config["ORIGIN_DELAY_MS"] = settings["origin_delay_ms"]
        return settings

    @app.get("/origin/content/<key>")
    def content(key):
        object_id(key)
        delay = app.config["ORIGIN_DELAY_MS"]
        if delay:
            sleep(delay / 1000)
        data = {"object_id": key, "origin_region": app.config["REGION"],
                "simulated_origin_delay_ms": delay}
        if bucket_name:
            # Limit payloads to 16 KiB, including objects read from GCS.
            try:
                payload = bucket.blob(key).download_as_bytes(
                    start=0, end=16384, raw_download=True, retry=None, timeout=5
                )
            except NotFound:
                return {"error": "not_found"}, 404
            except Exception:
                app.logger.warning("Storage read failed")
                return {"error": "storage_unavailable"}, 503
            if len(payload) > 16384:
                return {"error": "object_too_large"}, 413
            return {**data, "source": "gcs", "payload_base64": b64encode(payload).decode()}
        return {**data, "source": "generated", "payload": f"CDN demo object {key}"}

    return app
