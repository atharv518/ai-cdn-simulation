from modules.auth import internal
from modules.cache_manager import Cache
from modules.config import endpoint, integer, required
from modules.service import fetch, service
from modules.validation import body, object_id


def create_app():
    app = service("edge")
    origin = endpoint(required("ORIGIN_URL"))
    cache = Cache(integer("CACHE_CAPACITY", 100, 10, 1000),
                  integer("CACHE_TTL_S", 60, 10, 600))

    def load(key):
        return fetch(f"{origin}/origin/content/{key}", app.config["UPSTREAM_TIMEOUT_S"])

    @app.get("/edge/content/<key>")
    def content(key):
        data, status, result = cache.resolve(object_id(key), load)
        if status != 200:
            return data, status
        return {**data, "edge_region": app.config["REGION"], "cache": result}

    @app.get("/edge/stats")
    def stats():
        return {"region": app.config["REGION"], **cache.stats()}

    @app.post("/edge/admin/config")
    @internal
    def configure():
        cache.configure(**body("capacity", "ttl_s"))
        return stats()

    @app.post("/edge/admin/warm")
    @internal
    def warm():
        key = object_id(body("object_id", required=("object_id",))["object_id"])
        data, status, _ = cache.resolve(key, load, warm=True)
        return stats() if status == 200 else (data, status)

    @app.post("/edge/admin/invalidate")
    @internal
    def invalidate():
        data = body("object_id")
        key = object_id(data["object_id"]) if "object_id" in data else None
        return {"removed": cache.invalidate(key), **stats()}

    return app
