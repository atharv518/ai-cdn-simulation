"""Exercise built images over TLS on an isolated Docker network, without host ports."""
import json
import secrets
import subprocess
from contextlib import ExitStack


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def image(service):
    return f"ai-cdn-{service}:phase1"


# Werkzeug generates a short-lived test identity for each host. Trust only
# those certificates inside these throwaway containers.
CERTS = """
from pathlib import Path
from werkzeug.serving import make_ssl_devcert

certs = []
for host in ('origin-a', 'edge-a', 'origin-b', 'edge-b', 'api'):
    cert, key = make_ssl_devcert('/tls/' + host, host=host)
    certs.append(Path(cert).read_text())
    Path(key).chmod(0o444)
Path('/tls/trust.pem').write_text(''.join(certs))
"""

CHECK_STORE = """
from unittest.mock import patch
from google.auth.credentials import AnonymousCredentials
from google.cloud import firestore
from google.cloud.firestore_v1.types import CommitResponse, WriteResult
from modules.telemetry import COLLECTIONS, Firestore, Telemetry

store = Firestore('test-only')
store._client = firestore.Client(project='test-only', credentials=AnonymousCredentials())
telemetry = Telemetry(store)
with patch.object(store.client()._firestore_api, 'commit') as commit:
    commit.return_value = CommitResponse(write_results=[WriteResult()])
    assert telemetry.set_state('active_config', {'preferred_region': 'a'})
    for collection in COLLECTIONS:
        assert telemetry.record(collection, {'status': 200, 'cache': 'hit'})
        writes = commit.call_args.kwargs['request']['writes']
        assert '/' + collection + '/' in writes[0].update.name
        assert any(t.field_path == 'timestamp' for t in writes[0].update_transforms)
        if collection == 'requests':
            assert writes[1].update.name.endswith('/edge_metrics/metrics_summary')
            assert commit.call_args.kwargs['timeout'] == 0.5
print('Firestore SDK serialized all eight collections with a mocked commit')
"""

CHECK = """
import os, requests, sys, time

expected = sys.argv[1]
for attempt in range(12):
    try:
        res = requests.get('https://api:8443/content/test.txt', timeout=6)
        data = res.json()
        if data.get('edge_region') == expected:
            break
    except requests.RequestException:
        pass
    time.sleep(1)
else:
    raise RuntimeError('Did not reach edge ' + expected)
assert data['origin_region'] == expected and data['source'] == 'generated', data
assert data['routing']['failover'] == (expected != 'a'), data
assert data['cache'] == 'miss', data
assert requests.get('https://api:8443/content/test.txt', timeout=6).json()['cache'] == 'hit'
url = 'https://api:8443/api/cache/invalidate'
assert requests.post(url, json={'region':expected}, timeout=6).status_code == 401
headers = {'Authorization': 'Bearer ' + os.environ['ADMIN_API_TOKEN']}
result = requests.post(url, json={'region':expected}, headers=headers, timeout=6)
assert result.json()['removed'] == 1, result.text
print('Passed for region', expected, data['routing'])
"""


def run():
    name = "cdn-test-" + secrets.token_hex(6)
    secret = secrets.token_urlsafe()
    with ExitStack() as cleanup:
        docker("network", "create", "--internal", name)
        cleanup.callback(docker, "network", "rm", name)
        docker("volume", "create", name)
        cleanup.callback(docker, "volume", "rm", name)
        docker("run", "--rm", "--network", "none", "--user", "0:0", "-v", name + ":/tls",
               image("orchestrator"), "python", "-c", CERTS)

        def start(host, service, region, **env):
            env.update(
                REGION=region, PORT="8443", INTERNAL_SERVICE_TOKEN=secret,
                REQUESTS_CA_BUNDLE="/tls/trust.pem", NO_PROXY="*",
                GUNICORN_CMD_ARGS=f"--certfile=/tls/{host}.crt --keyfile=/tls/{host}.key",
            )
            flags = [arg for k, v in env.items() for arg in ("-e", f"{k}={v}")]
            cid = docker("run", "-d", "--network", name, "--network-alias", host,
                         "-v", name + ":/tls:ro", *flags, image(service))
            cleanup.callback(docker, "rm", "-f", cid)
            return cid

        nodes = {}
        edges = {}
        for region in ("a", "b"):
            origin = f"https://origin-{region}:8443"
            start(f"origin-{region}", "origin", region)
            edges[region] = start(f"edge-{region}", "edge", region, ORIGIN_URL=origin)
            nodes[region] = {"deployment_type": "deployed", "label": region,
                             "origin_url": origin, "edge_url": f"https://edge-{region}:8443"}
        api = start("api", "orchestrator", "a", ADMIN_API_TOKEN=secrets.token_urlsafe(),
                    REGIONS_JSON=json.dumps(nodes), PROBE_INTERVAL_S="1",
                    FAILURE_THRESHOLD="1", RECOVERY_THRESHOLD="1")
        try:
            print(docker("exec", api, "python", "-c", CHECK_STORE))
            print(docker("exec", api, "python", "-c", CHECK, "a"))
            docker("stop", "-t", "2", edges["a"])
            print(docker("exec", api, "python", "-c", CHECK, "b"))
            docker("start", edges["a"])
            print(docker("exec", api, "python", "-c", CHECK, "a"))
        except subprocess.CalledProcessError:
            print(docker("logs", api))
            raise


if __name__ == "__main__":
    run()
