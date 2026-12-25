from functools import wraps
from hmac import compare_digest

from flask import current_app, request


def bearer(secret_name):
    def protect(handler):
        @wraps(handler)
        def authorized(*args, **kwargs):
            scheme, _, token = request.headers.get("Authorization", "").partition(" ")
            expected = current_app.config[secret_name]
            if scheme.lower() != "bearer" or not compare_digest(token.encode(), expected.encode()):
                return {"error": "unauthorized"}, 401, {"WWW-Authenticate": "Bearer"}
            return handler(*args, **kwargs)

        return authorized

    return protect


internal = bearer("INTERNAL_SERVICE_TOKEN")
admin = bearer("ADMIN_API_TOKEN")
