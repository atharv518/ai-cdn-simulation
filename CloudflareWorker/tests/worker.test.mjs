import {test} from "node:test";
import assert from "node:assert/strict";
import {gateway} from "../src/index.js";

const A = "asia-south1", B = "asia-southeast1";
const pref = "/api/failover/preference", restore = "/api/failover/restore";
const auth = {Authorization: "Bearer test-admin"};
const singapore = {latitude: "1.35", longitude: "103.8", country: "SG", city: "Singapore",
                   region: "Central", timezone: "Asia/Singapore", colo: "SIN"};

function fixture() {
  const calls = [], writes = [];
  const kv = {
    async get(key, type) {
      assert.equal(type, "json");
      return writes.length ? JSON.parse(writes.at(-1)[1]) : null;
    },
    async put(key, value) { writes.push([key, value]); },
  };
  const env = {
    CDN_ROUTING_KV: kv, ADMIN_API_TOKEN: "test-admin",
    FIREBASE_ORIGIN: "https://dashboard.example", DEV_ORIGIN: "http://localhost:5173",
    REGIONS_JSON: JSON.stringify({
      [A]: {orchestrator_url: "https://a.test", location: {latitude: 19, longitude: 73}},
      [B]: {orchestrator_url: "https://b.test", location: {latitude: 1, longitude: 104}},
    }),
  };
  function run({path = "/health", method = "GET", headers, cf, body, reply} = {}) {
    const request = new Request("https://gateway.test" + path, {method, headers, body});
    request.cf = cf;
    return gateway(request, env, async (url, init) => {
      calls.push({url, ...init});
      return reply ? reply(calls.length, init) : Response.json({ok: true});
    });
  }
  const change = (region, headers = auth) => run({path: region ? pref : restore, method: "POST",
    headers, body: JSON.stringify(region ? {region} : {})});
  return {env, calls, writes, run, change};
}

test("geographic choice, trusted metadata, query and bearer forwarding", async () => {
  const {run, calls, writes} = fixture();
  const response = await run({path: "/api/servers?limit=2", cf: singapore,
    headers: {...auth, "X-Preferred-Region": A, "X-Client-City": "fake", "X-CF-Colo": "ZZZ",
              "X-Failover-Mode": "manual", Cookie: "ignored"}});
  assert.equal(calls[0].url, "https://b.test/api/servers?limit=2");
  const headers = calls[0].headers;
  for (const [key, value] of Object.entries(singapore)) {
    assert.equal(headers.get(key === "colo" ? "X-CF-Colo" : "X-Client-" + key), value);
  }
  assert.equal(headers.get("Authorization"), auth.Authorization);
  assert.equal(headers.get("Cookie"), null);
  assert.equal(headers.get("X-Geo-Accuracy"), "approximate-ip");
  assert.equal(headers.get("X-Failover-Mode"), "auto");
  assert.equal(headers.get("X-Preferred-Region"), B);
  assert.equal(response.headers.get("X-Served-Region"), B);
  assert.equal(response.headers.get("X-CDN-Failover"), "false");
  assert.equal(writes.length, 0);
});

test("malformed or absent geo fields and spoofed headers cannot force a route", async () => {
  const {run, calls} = fixture();
  await run({cf: {latitude: 95, longitude: 103, city: "fake\r\nInjected", colo: "abcd", region: "São Paulo"},
             headers: {"X-Client-Latitude": "1", "X-Client-Country": "SG"}});
  const headers = calls[0].headers;
  for (const name of ["X-Client-Latitude", "X-Client-Longitude", "X-Client-City", "X-CF-Colo", "X-Client-Country"]) {
    assert.equal(headers.has(name), false);
  }
  assert.equal(decodeURIComponent(headers.get("X-Client-Region")), "São Paulo");
  assert.equal(headers.get("X-Preferred-Region"), A);
  await run({cf: {country: "SG"}});
  assert.equal(calls[1].headers.get("X-Preferred-Region"), B);
  await run({cf: {country: "SG", latitude: 18, longitude: 72}});
  assert.equal(calls[2].headers.get("X-Preferred-Region"), A);
});

function failure(kind, init) {
  if (kind === "5xx") return new Response("failed", {status: 503});
  if (kind === "network") throw new TypeError();
  return new Promise((_, reject) => init.signal.addEventListener("abort", () => reject(init.signal.reason)));
}

for (const method of ["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"]) {
  for (const kind of ["5xx", "network", "timeout"]) {
    const retry = ["GET", "HEAD", "OPTIONS"].includes(method);
    test(method + " " + kind + (retry ? " retries once" : " is never replayed"), async () => {
      const {env, run, calls, writes} = fixture();
      env.UPSTREAM_TIMEOUT_MS = "15";
      const body = retry ? undefined : '{"value":1}';
      const response = await run({method, body, reply: (n, init) =>
        n === 1 ? failure(kind, init) : Response.json({ok: true})});
      assert.equal(calls.length, retry ? 2 : 1);
      assert.equal(response.status, retry ? 200 : {network: 502, timeout: 504, "5xx": 503}[kind]);
      assert.equal(response.headers.get("X-CDN-Failover"), String(retry));
      assert.equal(calls.at(-1).headers.get("X-Preferred-Region"), A);
      assert.equal(calls.at(-1).url, retry ? "https://b.test/health" : "https://a.test/health");
      if (method === "HEAD") assert.equal(await response.text(), "");
      if (!retry) assert.equal(new TextDecoder().decode(calls[0].body), body);
      assert.equal(writes.length, 0);
    });
  }
}

test("4xx goes straight back, failures stop after two attempts and the next request can recover", async () => {
  const {run, calls} = fixture();
  assert.equal((await run({reply: () => new Response(null, {status: 429})})).status, 429);
  assert.equal(calls.length, 1);
  assert.equal((await run({reply: () => { throw new Error(); }})).status, 502);
  assert.equal(calls.length, 3);
  assert.equal((await run()).headers.get("X-Served-Region"), A);
});

test("manual override survives GET failover and restore walks back to automatic", async () => {
  const {run, change, calls, writes} = fixture();
  assert.equal((await change(B)).status, 200);
  await change(B);
  assert.equal(writes.length, 1);
  const response = await run({reply: n => new Response(null, {status: n === 1 ? 500 : 200})});
  assert.equal(response.headers.get("X-Served-Region"), A);
  assert.equal(calls[1].headers.get("X-Preferred-Region"), B);
  assert.equal(calls[1].headers.get("X-Failover-Mode"), "manual");
  assert.equal((await run()).headers.get("X-Served-Region"), B);
  assert.equal(writes.length, 1);
  await change(A);
  assert.equal((await change()).status, 200);
  const snapshot = await (await run({path: pref, headers: auth})).json();
  assert.equal(snapshot.preferred_region, B);
  assert.match(snapshot.consistency, /60 seconds/);
  assert.equal(snapshot.history.length, 3);
  assert.equal((await (await change()).json()).failover_mode, "auto");
  assert.equal(writes.length, 4);
});

test("unauthorized, invalid, oversized and missing-secret requests never write or proxy", async () => {
  const {env, change, run, writes, calls} = fixture();
  assert.equal((await change(A, {})).status, 401);
  assert.equal((await change(null, {Authorization: "Bearer test-other"})).status, 401);
  assert.equal((await change("invalid")).status, 400);
  for (const body of ["[]", "null", "{", '{"region":"asia-south1","extra":1}']) {
    assert.equal((await run({method: "POST", headers: auth, path: pref, body})).status, 400);
  }
  assert.equal((await run({method: "POST", body: "a".repeat(16385)})).status, 413);
  delete env.ADMIN_API_TOKEN;
  assert.equal((await change(A)).status, 401);
  assert.equal(writes.length + calls.length, 0);
});

test("KV outage permits degraded reads but blocks writes", async () => {
  const {env, run, change, calls} = fixture();
  env.CDN_ROUTING_KV.get = async () => { throw new Error(); };
  assert.equal((await run()).headers.get("X-KV-Status"), "unavailable");
  assert.equal((await run({method: "POST"})).status, 503);
  assert.equal((await change(B)).status, 503);
  assert.equal(calls.length, 1);
});

test("exact CORS origins, local preflight, untrusted upstream CORS stripped", async () => {
  const {env, run, calls} = fixture();
  for (const Origin of [env.FIREBASE_ORIGIN, env.DEV_ORIGIN]) {
    const res = await run({method: "OPTIONS", headers: {Origin, "Access-Control-Request-Method": "POST",
      "Access-Control-Request-Headers": "authorization, Content-Type"}});
    assert.equal(res.status, 204);
    assert.equal(res.headers.get("Access-Control-Allow-Origin"), Origin);
  }
  for (const Origin of ["null", env.FIREBASE_ORIGIN + ".test", "https://bad.test"]) {
    const res = await run({headers: {Origin}});
    assert.equal(res.status, 403);
    assert.equal(res.headers.has("Access-Control-Allow-Origin"), false);
  }
  assert.equal(calls.length, 0);
  const response = await run({headers: {Origin: env.DEV_ORIGIN}, reply: () =>
    new Response(null, {headers: {"Access-Control-Allow-Origin": "*", "Set-Cookie": "test"}})});
  assert.equal(response.headers.get("Access-Control-Allow-Origin"), env.DEV_ORIGIN);
  assert.match(response.headers.get("Access-Control-Expose-Headers"), /X-Served-Region/);
  assert.equal(response.headers.has("Set-Cookie"), false);
});

test("untrusted paths cannot change host, redirects do not forward tokens", async () => {
  const {env, run, calls} = fixture();
  await run({method: "POST", path: "//external.test/private", headers: auth,
    reply: () => Response.redirect("https://external.test/")});
  assert.equal(calls.length, 1);
  assert.equal(calls[0].redirect, "manual");
  assert.equal(new URL(calls[0].url).hostname, "a.test");
  env.REGIONS_JSON = env.REGIONS_JSON.replace("https://a.test", "http://a.test");
  assert.equal((await run()).status, 503);
  assert.equal(calls.length, 1);
});

test("an unexpected GET redirect is rejected without replay", async () => {
  const {run, calls} = fixture();
  const res = await run({headers: auth, reply: () => Response.redirect("https://external.test")});
  assert.equal(res.status, 502);
  assert.equal(calls.length, 1);
});

test("the default timeout tolerates a seven-second cold start", async () => {
  const {run, calls} = fixture();
  const result = await run({reply: async (_, init) => {
    await new Promise(resolve => setTimeout(resolve, 7000));
    init.signal.throwIfAborted();
    return Response.json({ready: true});
  }});
  assert.equal(result.status, 200);
  assert.equal(calls.length, 1);
});

test("automatic mode clears the manual stack in one authenticated write", async () => {
  const {run, change, writes} = fixture();
  await change(A);
  await change(B);
  const res = await run({path: restore, method: "POST", headers: auth, body: '{"automatic":true}'});
  assert.equal((await res.json()).failover_mode, "auto");
  assert.equal(writes.length, 3);
  assert.equal((await (await change()).json()).preferred_region, null);
});
