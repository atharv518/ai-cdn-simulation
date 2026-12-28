const root = import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, "") || "";
export const session = "edgeflow.admin";
export async function api(
  path,
  body,
  token = sessionStorage.getItem(session),
  signal,
) {
  const headers = {};
  if (token) headers.Authorization = "Bearer " + token;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const res = await fetch(root + path, {
    headers,
    signal,
    method: body === undefined ? "GET" : "POST",
    body: JSON.stringify(body),
    redirect: "error",
    cache: "no-store",
  });
  const data = await res.json().catch(() => null);
  if (!res.ok || !data)
    throw new Error(
      res.status === 401
        ? "Admin access required. Check your session token."
        : data?.message
          ? data.field + " · " + data.message
          : data?.error?.replaceAll("_", " ") ||
            "Gateway unavailable. Start the local dashboard launcher.",
    );
  return data;
}
export const paths = {
  metrics: "/api/metrics",
  topology: "/api/topology",
  ai: "/api/ai/predictions",
  alerts: "/api/ai/anomalies",
  cache: "/api/cache/stats",
  scenarios: "/api/simulation/scenarios",
  config: "/api/simulation/config",
  profiles: "/api/simulation/profiles",
  runs: "/api/simulation/history",
  events: "/api/events",
  pref: "/api/failover/preference",
};
export const sim = (name, data = {}) => api("/api/simulation/" + name, data);
export const weights = {
  prediction: 30,
  latency: 15,
  packet_loss: 10,
  health: 10,
  load: 10,
  bandwidth: 8,
  cache: 7,
  jitter: 5,
  distance: 5,
};
const display = {
  ai_assisted: "AI-assisted",
  rps: "Requests / s",
  ttl_s: "TTL (s)",
  cpu_load_pct: "CPU load (%)",
  packet_loss_pct: "Packet loss (%)",
  bandwidth_mbps: "Bandwidth (Mbps)",
  latency_ms: "Latency (ms)",
  content_size_mb: "Content size (MB)",
  jitter_ms: "Jitter (ms)",
  timeout_s: "Timeout (s)",
  request_size_bytes: "Request size (bytes)",
  origin_delay_ms: "Origin delay (ms)",
  processing_delay_ms: "Processing delay (ms)",
};
export const label = (s) =>
  Object.hasOwn(display, s)
    ? display[s]
    : String(s ?? "—")
        .replaceAll("_", " ")
        .replace(/^./, (v) => v.toUpperCase());
export const fmt = (n, unit = "", digits = 1) =>
  n == null
    ? "—"
    : Number(n).toLocaleString("en-US", { maximumFractionDigits: digits }) +
      unit;
export const pct = (n) => (n == null ? "—" : fmt(n * 100, "%"));
export const time = (s) => (s ? new Date(s).toLocaleTimeString("en-GB") : "—");
export const online = (n) => !!n.health?.healthy && !n.simulated_offline;
export const kind = (n) =>
  n.deployment_type === "simulated"
    ? "Simulated"
    : n.environment === "local"
      ? "Local"
      : n.environment === "gcp"
        ? "GCP"
        : "Deployed";
