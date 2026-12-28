"""Exercise built images over TLS on an isolated Docker network, without host ports."""
import json
import secrets
import subprocess
from contextlib import ExitStack


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def image(service):
    version = "phase3" if service == "orchestrator" else "phase1"
    return f"ai-cdn-{service}:{version}"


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
print('Passed for region', expected, 'failover', data['routing']['failover'])
"""

CHECK_AI = """
import os, requests

url = 'https://api:8443'
headers = {'Authorization': 'Bearer ' + os.environ['ADMIN_API_TOKEN']}
assert requests.get(url + '/api/ai/predictions', timeout=8).json()['status'] == 'loaded'
settings = {'algorithm': 'ai_assisted', 'weights': {'prediction': 1},
            'regional_inputs': {'a': {'bandwidth_mbps': 1, 'origin_delay_ms': 5000},
                                'b': {'bandwidth_mbps': 100, 'packet_loss_pct': 8}}}
config = requests.post(url + '/api/simulation/config', headers=headers, json=settings, timeout=8)
config.raise_for_status()
data = requests.get(url + '/content/ai.txt', timeout=8).json()
trace = data['routing']
assert trace['traditional_region'] == 'a' and trace['algorithm'] == 'ai_assisted'
assert trace['selected_region'] == data['edge_region'] == 'b' and not trace['failover']
events = requests.get(url + '/api/ai/anomalies', timeout=8).json()['events']
assert 'packet_loss_pct' in events[0]['offending_metrics']
print('AI picked B over A, simulated packet loss detected, predictions in ms',
      {c['region']: round(c['predicted_ms'], 2) for c in trace['candidates']})
"""

CHECK_FALLBACK = """
import requests
response = requests.get('https://api:8443/content/ai.txt', timeout=15).json()
assert response['edge_region'] == 'a'
assert response['routing']['algorithm'] == 'ai_assisted'
print('AI routing served via A after stopping B')
"""


CHECK_LAB = """
import os, requests, time
base = 'https://api:8443/api/'
headers = {'Authorization': 'Bearer ' + os.environ['ADMIN_API_TOKEN']}

def call(path, data=None):
    response = requests.request('GET' if data is None else 'POST', base + path,
                                headers=headers, json=data, timeout=8)
    response.raise_for_status()
    return response.json()

assert len(call('topology')['regions']) == 2
assert call('cache/stats')['regions']['a']['status'] == 200
lab = 'simulation/'
call(lab + 'reset', {})
call(lab + 'profiles', {'name': 'test', 'config': {'algorithm': 'ai_assisted'}})
assert 'test' in call(lab + 'profiles')['profiles']
scenarios = call(lab + 'scenarios')['scenarios']
assert len(scenarios) == 12
times = []
for scenario in scenarios + [{'id': 'normal'}]:
    args = {'scenario': scenario['id'], 'profile': 'test'}
    if len(times) == 12:
        args['config'] = {'content_size_mb': 100, 'rps': 500, 'concurrent_users': 1000,
                          'burst_multiplier': 10, 'capacity': 1000, 'cpu_load_pct': 100}
    start = time.monotonic()
    result = call(lab + 'run', args)
    times.append(time.monotonic() - start)
    assert result['samples'] == 200 and result['algorithm'] == 'ai_assisted'
    assert result['measured_cloud_rtt_ms'] == {}
    assert call(lab + 'results/' + result['id'])['status'] == 'completed'
assert max(times) < 1.5, times
assert len(call(lab + 'history')['runs']) == 13
assert call(lab + 'stop', {})['status'] == 'idle'
assert call(lab + 'failure', {'region': 'a'})['offline'] == ['a']
assert call('routing/decision', {})['selected_region'] == 'b'
assert call(lab + 'recovery', {'region': 'a'})['offline'] == []
assert call(lab + 'config')['offline'] == []
assert call('events')['events'] and call('metrics')['requests']
print('12 scenarios + maximum load passed, slowest HTTP run (ms)', round(max(times)*1000, 2))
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
            cid = docker("run", "-d", "--memory", "512m", "--network", name, "--network-alias", host,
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
            print(docker("exec", api, "python", "-c", CHECK_LAB))
            print(docker("exec", api, "python", "-c", CHECK_AI))
            docker("stop", "-t", "2", edges["b"])
            print(docker("exec", api, "python", "-c", CHECK_FALLBACK))
        except subprocess.CalledProcessError:
            print(docker("logs", api))
            raise


if __name__ == "__main__":
    run()
