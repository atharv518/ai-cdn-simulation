"""Run in the optional GCS Origin image. No credentials or network required."""
import os
from unittest.mock import patch

from google.api_core.exceptions import NotFound, ServiceUnavailable
from google.cloud import storage

from services.origin.app import create_app


def run():
    env = {"REGION": "test", "INTERNAL_SERVICE_TOKEN": "test-only",
           "GCS_BUCKET_NAME": "test-content"}
    with patch.dict(os.environ, env), patch.object(storage, "Client", autospec=True) as client:
        service = create_app().test_client()
        client.return_value.bucket.assert_called_once_with("test-content")
        read = client.return_value.bucket.return_value.blob.return_value.download_as_bytes
        read.return_value = b"abc"
        assert service.get("/origin/content/item").json["payload_base64"] == "YWJj"
        assert read.call_args.kwargs["end"] == 16384
        read.return_value = b"x" * 16385
        assert service.get("/origin/content/item").status_code == 413
        for failure, status in [(NotFound("absent"), 404), (ServiceUnavailable("down"), 503)]:
            read.side_effect = failure
            assert service.get("/origin/content/item").status_code == status
    print("GCS Origin passed using mocked reads")


if __name__ == "__main__":
    run()
