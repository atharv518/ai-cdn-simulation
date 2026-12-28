// The regional gateway makes at most two dispatches and never replays a mutation.
const KV_KEY = "routing:v1";
const REGIONS = ["asia-south1", "asia-southeast1"];
const SAFE = new Set(["GET", "HEAD", "OPTIONS"]);
const ALLOWED = [...SAFE, "POST", "PUT", "PATCH", "DELETE"];
const EXPOSE = "X-CDN-Failover, X-Served-Region, X-Preferred-Region, X-Failover-Mode, X-KV-Status";
const PREFERENCE = "/api/failover/preference";
const RESTORE = "/api/failover/restore";
const CONSISTENCY = "KV is eventually consistent. Global propagation can take about 60 seconds or longer.";

function coordinate(value, bound) {
  if (typeof value === "string" && /^-?\d+(\.\d+)?$/.test(value)) value = Number(value);
  return Number.isFinite(value) && Math.abs(value) <= bound ? value : null;
}

function point(location) {
  const lat = coordinate(location?.latitude, 90);
  const lon = coordinate(location?.longitude, 180);
  return lat === null || lon === null ? null : [lat, lon];
}

function configuration(env) {
  const data = JSON.parse(env.REGIONS_JSON);
  const nodes = REGIONS.map(region => {
    const url = new URL(data[region].orchestrator_url);
    const local = url.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
    const location = point(data[region].location);
    if ((!local && url.protocol !== "https:") || url.origin + "/" !== url.href || !location) {
      throw new Error("Invalid regional configuration");
    }
    return {region, origin: url.origin, location};
  });
  const timeout = Number(env.UPSTREAM_TIMEOUT_MS ?? 10000);
  if (!Number.isInteger(timeout) || timeout < 1 || timeout > 60000 || nodes[0].origin === nodes[1].origin) {
    throw new Error("Invalid gateway configuration");
  }
  return {nodes, timeout};
}

// Compare the monotone part of the Haversine distance.
function distance([a, b], [c, d]) {
  const rad = Math.PI / 180;
  return Math.sin((a - c) * rad / 2) ** 2 +
    Math.cos(a * rad) * Math.cos(c * rad) * Math.sin((b - d) * rad / 2) ** 2;
}

function forwarded(request, preferred, mode) {
  const headers = new Headers();
  for (const key of ["Authorization", "Content-Type", "Accept"]) {
    if (request.headers.has(key)) headers.set(key, request.headers.get(key));
  }
  const cf = request.cf ?? {};
  for (const field of ["country", "city", "region", "timezone", "colo"]) {
    const value = cf[field];
    if (typeof value !== "string" || !value.trim() || value.length > 100 || /[\p{C}]/u.test(value)) continue;
    if (field === "country" && !/^[A-Z]{2}$/.test(value)) continue;
    if (field === "colo" && !/^[A-Z]{3}$/.test(value)) continue;
    // HTTP headers are byte strings. Preserve Unicode place names via percent encoding.
    const text = value.trim().replace(/[%\u0080-\u{10ffff}]/gu, ch => encodeURIComponent(ch));
    headers.set(field === "colo" ? "X-CF-Colo" : "X-Client-" + field, text);
  }
  const coords = point(cf);
  if (coords) {
    headers.set("X-Client-Latitude", coords[0]);
    headers.set("X-Client-Longitude", coords[1]);
  }
  headers.set("X-Geo-Accuracy", "approximate-ip");
  headers.set("X-Preferred-Region", preferred);
  headers.set("X-Failover-Mode", mode);
  return headers;
}

function admin(request, env) {
  const secret = env.ADMIN_API_TOKEN;
  const bearer = request.headers.get("Authorization") ?? "";
  if (!secret || !/^Bearer /i.test(bearer) || bearer.length !== secret.length + 7) return false;
  let diff = 0;
  for (let i = 0; i < secret.length; i++) diff |= secret.charCodeAt(i) ^ bearer.charCodeAt(7 + i);
  return diff === 0;
}

async function readState(kv) {
  const value = await kv.get(KV_KEY, "json");
  if (value === null) return {preferred: null, previous: [], history: []};
  if (!(value.preferred === null || REGIONS.includes(value.preferred)) ||
      !Array.isArray(value.previous) || !value.previous.every(r => r === null || REGIONS.includes(r)) ||
      !Array.isArray(value.history)) throw new Error("Invalid preference");
  return value;
}

function stateResponse(state) {
  return Response.json({
    preferred_region: state.preferred, failover_mode: state.preferred ? "manual" : "auto",
    previous_region: state.previous.at(-1) ?? null, history: state.history, consistency: CONSISTENCY,
  });
}

function error(code, status) {
  return Response.json({error: code}, {status});
}

// Bound input before buffering, including chunked bodies without Content-Length.
async function readBody(request) {
  if (!request.body) return null;
  const reader = request.body.getReader();
  const bytes = new Uint8Array(16384);
  let size = 0;
  while (true) {
    const {value, done} = await reader.read();
    if (done) return bytes.slice(0, size);
    if (size + value.length > bytes.length) {
      void reader.cancel().catch(() => {});
      throw new RangeError();
    }
    bytes.set(value, size);
    size += value.length;
  }
}

async function manage(request, env, path, body) {
  const restore = path === RESTORE;
  if (request.method !== "POST" && (restore || request.method !== "GET")) return error("method_not_allowed", 405);
  let region, automatic = false;
  if (request.method === "POST") {
    let data;
    try {
      data = body?.length ? JSON.parse(new TextDecoder().decode(body)) : {};
    } catch {
      return error("invalid_json", 400);
    }
    automatic = restore && data?.automatic === true;
    if (!data || typeof data !== "object" || Array.isArray(data) ||
        Object.keys(data).length !== (restore && !automatic ? 0 : 1) || (!restore && !REGIONS.includes(data.region))) {
      return error("invalid_preference", 400);
    }
    region = data.region;
  }
  try {
    const state = await readState(env.CDN_ROUTING_KV);
    if (request.method === "GET") return stateResponse(state);
    const from = state.preferred;
    if (automatic) {
      state.preferred = null;
      state.previous = [];
    } else if (restore) {
      state.preferred = state.previous.pop() ?? null;
    } else {
      if (from === region) return stateResponse(state);
      state.previous = [...state.previous, from].slice(-20);
      state.preferred = region;
    }
    if (from !== state.preferred) {
      const event = {action: restore ? "restore" : "preference", from, to: state.preferred,
                     timestamp: new Date().toISOString()};
      state.history = [event, ...state.history].slice(0, 20);
      await env.CDN_ROUTING_KV.put(KV_KEY, JSON.stringify(state));
    }
    return stateResponse(state);
  } catch {
    return error("kv_unavailable", 503);
  }
}

async function dispatch(target, method, headers, body, timeout, send) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const response = await send(target, {method, headers, body, redirect: "manual", signal: controller.signal});
    const out = new Headers();
    for (const key of ["Content-Type", "WWW-Authenticate", "Retry-After", "Allow"]) {
      if (response.headers.has(key)) out.set(key, response.headers.get(key));
    }
    const empty = method === "HEAD" || [204, 205, 304].includes(response.status);
    return new Response(empty ? null : await response.arrayBuffer(), {status: response.status, headers: out});
  } catch {
    return controller.signal.aborted ? error("upstream_timeout", 504) : error("upstream_failed", 502);
  } finally {
    clearTimeout(timer);
  }
}

async function proxy(request, env, url, body, send) {
  const {nodes, timeout} = configuration(env);
  let preferred = null;
  let kvStatus = "ok";
  try {
    preferred = (await readState(env.CDN_ROUTING_KV)).preferred;
  } catch {
    if (!SAFE.has(request.method)) return error("kv_unavailable", 503);
    kvStatus = "unavailable";
  }
  const mode = preferred ? "manual" : "auto";
  const client = point(request.cf);
  if (preferred) nodes.sort((a, b) => Number(b.region === preferred) - Number(a.region === preferred));
  else if (client) nodes.sort((a, b) => distance(client, a.location) - distance(client, b.location));
  else if (request.cf?.country === "SG") nodes.reverse();

  const headers = forwarded(request, nodes[0].region, mode);
  for (const [i, node] of nodes.entries()) {
    const response = await dispatch(node.origin + url.pathname + url.search, request.method, headers, body, timeout, send);
    if (i === 0 && SAFE.has(request.method) && response.status >= 500) continue;
    // Redirects are neither retries nor a reason to send credentials to another host.
    const redirect = response.status >= 300 && response.status < 400 && response.status !== 304;
    const result = redirect ? error("unexpected_redirect", 502) : response;
    result.headers.set("X-CDN-Failover", String(i > 0));
    result.headers.set("X-Served-Region", node.region);
    result.headers.set("X-Preferred-Region", nodes[0].region);
    result.headers.set("X-Failover-Mode", mode);
    result.headers.set("X-KV-Status", kvStatus);
    return result;
  }
}

async function route(request, env, send) {
  const url = new URL(request.url);
  const method = request.method;
  const origin = request.headers.get("Origin");
  if (origin !== null && (!origin || origin === "null" || ![env.FIREBASE_ORIGIN, env.DEV_ORIGIN].includes(origin))) {
    return error("origin_denied", 403);
  }
  if (!ALLOWED.includes(method)) return error("method_not_allowed", 405);
  if (method === "OPTIONS" && request.headers.has("Access-Control-Request-Method")) {
    const wanted = request.headers.get("Access-Control-Request-Headers") || "";
    if (!origin || !ALLOWED.includes(request.headers.get("Access-Control-Request-Method")) ||
        wanted.split(",").some(k => !["", "authorization", "content-type", "accept"].includes(k.trim().toLowerCase()))) {
      return error("preflight_denied", 403);
    }
    return new Response(null, {status: 204, headers: {
      "Access-Control-Allow-Methods": ALLOWED.join(", "),
      "Access-Control-Allow-Headers": "Authorization, Content-Type, Accept",
    }});
  }
  const management = [PREFERENCE, RESTORE].includes(url.pathname);
  if (management && !admin(request, env)) return error("unauthorized", 401);
  let body;
  try {
    body = await readBody(request);
  } catch (e) {
    return e instanceof RangeError ? error("payload_too_large", 413) : error("invalid_body", 400);
  }
  return management ? manage(request, env, url.pathname, body) : proxy(request, env, url, body, send);
}

export async function gateway(request, env, send = fetch) {
  let response;
  try {
    response = await route(request, env, send);
  } catch {
    response = error("gateway_configuration", 503);
  }
  const origin = request.headers.get("Origin");
  response.headers.set("Vary", "Origin");
  response.headers.set("Cache-Control", "no-store");
  if (origin && origin !== "null" && [env.FIREBASE_ORIGIN, env.DEV_ORIGIN].includes(origin)) {
    response.headers.set("Access-Control-Allow-Origin", origin);
    response.headers.set("Access-Control-Expose-Headers", EXPOSE);
  }
  return request.method === "HEAD" ? new Response(null, response) : response;
}

export default {fetch(request, env) { return gateway(request, env); }};
