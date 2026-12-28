import { useState, lazy, Suspense } from "react";
import { Link } from "react-router-dom";
import {
  ArrowUpRight,
  ArrowRight,
  ArrowLeftRight,
  Timer,
  Database,
  Activity,
  Send,
  Server,
  Globe2,
  Radio,
  MapPin,
} from "lucide-react";
import { Panel, Tag, Table, Kpi, Chart, Empty } from "./ui";
import { online, kind, fmt, pct, api, time } from "./services/api";
const NetworkMap = lazy(() => import("./Map"));
function World({ nodes, data, full = false }) {
  const selected = data.metrics.samples.at(-1)?.region;
  return (
    <Panel
      className="mapcard"
      title="Global network"
      tools={
        !full && (
          <Link to="/topology">
            View topology <ArrowUpRight />
          </Link>
        )
      }
    >
      <Suspense fallback={<Empty>Loading world map…</Empty>}>
        <NetworkMap
          nodes={nodes}
          gateway={data.topology.gateway}
          selected={selected}
          full={full}
        />
      </Suspense>
      <div className="legend">
        <span>Active edge</span>
        <span>Simulated</span>
        <span>Regional links</span>
        {nodes.some((n) => n.health && !online(n)) && <span>Offline</span>}
      </div>
    </Panel>
  );
}
function Regions({ nodes }) {
  return (
    <Panel
      title="Regional health"
      tools={<Tag>{nodes.length} regions</Tag>}
      className="regions"
    >
      {[...nodes]
        .sort((a, b) => Number(!a.health) - Number(!b.health))
        .map((n) => (
          <div className="region" key={n.region}>
            <div className={"flag " + n.region} aria-hidden="true" />
            <div>
              <b>{n.label}</b>
              <small>{n.region}</small>
            </div>
            <div className="ml-auto text-right">
              {n.health ? (
                <>
                  <Tag tone={online(n) ? "green" : "red"}>
                    {online(n) ? "Healthy" : "Offline"}
                  </Tag>
                  <small>
                    {kind(n)} · {fmt(n.health.edge_probe_ms, " ms")}
                  </small>
                </>
              ) : (
                <Tag>Simulated</Tag>
              )}
            </div>
          </div>
        ))}
    </Panel>
  );
}
function Numbers({ data, edges }) {
  const m = data.metrics,
    s = m.samples;
  const hits = s.map(
    (_, i) =>
      s.slice(0, i + 1).filter((v) => v.cache === "hit").length / (i + 1),
  );
  return (
    <>
      <div className="kpis">
        <Kpi
          title="Total requests"
          icon={ArrowLeftRight}
          value={fmt(m.requests)}
          series={m.activity.map(
            (_, i) =>
              m.requests - m.activity.slice(i + 1).reduce((a, b) => a + b, 0),
          )}
          hint="This instance"
        />
        <Kpi
          title="Avg. latency"
          icon={Timer}
          value={fmt(m.avg_ms, " ms")}
          series={s.map((v) => v.latency)}
          hint={"P95 · " + fmt(m.p95_ms, " ms")}
          color="violet"
        />
        <Kpi
          title="Cache hit ratio"
          icon={Database}
          value={pct(m.requests ? m.cache_hits / m.requests : null)}
          hint={fmt(m.origin_requests) + " origin requests"}
          series={hits}
          color="mint"
        />
        <Kpi
          title="Throughput"
          icon={Activity}
          value={fmt(m.activity.reduce((a, b) => a + b, 0) / 60, " rps", 2)}
          series={m.activity}
          hint="Last 60 seconds"
          color="amber"
        />
      </div>
      <div className="strip">
        <span>
          <Server />
          Active edges{" "}
          <b>
            {edges.filter(online).length} / {edges.length}
          </b>
        </span>
        <span>
          <Globe2 />
          Regional health{" "}
          <b>{pct(edges.filter(online).length / edges.length)}</b>
        </span>
        <span>
          <Activity />
          Failed requests <b>{m.failures}</b>
        </span>
        <span>
          <Radio />
          Gateway <b>{data.topology.orchestrator}</b>
        </span>
      </div>
    </>
  );
}
function Requests({ data }) {
  const samples = data.metrics.samples;
  return (
    <div className="split">
      <Panel
        title="Delivery latency"
        sub="Measured edge time · last 200 successful requests"
        tools={<Tag>ms</Tag>}
      >
        <Chart
          data={samples
            .filter((s) => s.latency != null)
            .map((s) => ({ name: time(s.time), Latency: s.latency }))}
          keys={["Latency"]}
          unit=" ms"
          empty={
            <Link to="/monitor">
              Send a test request <ArrowRight />
            </Link>
          }
        />
      </Panel>
      <Panel
        title="Recent requests"
        tools={
          <Link to="/monitor">
            Monitor <ArrowUpRight />
          </Link>
        }
      >
        <Table
          heads={["Time", "Edge", "Cache", "Latency"]}
          rows={samples
            .slice(-5)
            .reverse()
            .map((s) => [
              time(s.time),
              s.region,
              <Tag tone={s.cache === "hit" ? "green" : ""}>
                {s.cache || s.status}
              </Tag>,
              fmt(s.latency, " ms"),
            ])}
        />
      </Panel>
    </div>
  );
}
export function Overview(props) {
  return (
    <>
      <Numbers {...props} />
      <div className="split">
        <World {...props} />
        <Regions {...props} />
      </div>
      <Requests {...props} />
    </>
  );
}
export function Topology(props) {
  const { data } = props,
    g = data.topology.gateway,
    c = g?.client,
    last = data.metrics.samples.at(-1);
  const local = props.edges.some((n) => n.environment === "local");
  return (
    <>
      <World {...props} full />
      <div className="split">
        <Panel
          title="Routing path"
          tools={<Tag>{local ? "Synthetic location" : "Approximate IP"}</Tag>}
        >
          <p>
            Location is approximate, never GPS. Nearby markers can overlap. Zoom
            in for details.
          </p>
          <Table
            heads={["Stage", "Location", "Detail"]}
            rows={[
              [
                "Client",
                c?.city,
                [c?.latitude, c?.longitude]
                  .filter((x) => x != null)
                  .join(", ") || "Unavailable",
              ],
              [
                "Cloudflare colo",
                g?.colo,
                local ? "Simulated" : "Gateway metadata",
              ],
              [
                "Orchestrator",
                data.topology.orchestrator,
                g?.failover ? "Failed over" : g?.failover_mode,
              ],
              ["Last edge", last?.region, fmt(last?.latency, " ms")],
            ]}
          />
          <p>
            Dashed lines show regional connections. The solid green line appears
            for cross-region delivery. Orange links use approximate client and
            colo positions when known.
          </p>
        </Panel>
        <Regions {...props} />
      </div>
      <Panel title="Regional events">
        <Table
          heads={["Time", "Region", "Change"]}
          rows={(data.events?.events || [])
            .filter((e) => e.collection === "failover_events")
            .map((e) => [time(e.timestamp), e.region, e.event])}
          empty={
            props.admin
              ? "No regional changes"
              : "Connect admin access for event history"
          }
        />
      </Panel>
    </>
  );
}
export function Monitor({ act, data, edges }) {
  const [trace, setTrace] = useState(),
    [key, setKey] = useState("demo"),
    [busy, setBusy] = useState(false);
  async function test(e) {
    e.preventDefault();
    setBusy(true);
    const res = await act(() => api("/content/" + encodeURIComponent(key)));
    setTrace(res);
    setBusy(false);
  }
  return (
    <>
      <Panel title="Trace a request" tools={<Tag tone="blue">Live GET</Tag>}>
        <form onSubmit={test} className="line">
          <label className="grow">
            Object ID
            <input
              value={key}
              onChange={(e) => setKey(e.target.value)}
              required
              pattern="[A-Za-z0-9_\-][A-Za-z0-9_.\-]{0,127}"
            />
          </label>
          <button className="primary" disabled={busy}>
            <Send />
            {busy ? "Sending…" : "Send request"}
          </button>
        </form>
        {trace && (
          <>
            <div className="trail">
              <MapPin />
              {trace.routing.gateway?.colo}
              <ArrowRight />
              {trace.routing.orchestrator_region}
              <ArrowRight />
              {trace.edge_region}
              <Tag tone="green">Cache {trace.cache}</Tag>
            </div>
            <Table
              heads={["Attempt", "HTTP", "Measured edge time", "Algorithm"]}
              rows={trace.routing.attempts.map((a) => [
                a.region,
                a.status,
                fmt(a.measured_edge_request_ms, " ms"),
                trace.routing.algorithm,
              ])}
            />
            <details>
              <summary>Full request trace</summary>
              <pre>{JSON.stringify(trace.routing, null, 2)}</pre>
            </details>
          </>
        )}
      </Panel>
      <div className="pair">
        {edges.map((n) => (
          <Panel
            key={n.region}
            title={n.label}
            tools={
              <Tag tone={online(n) ? "green" : "red"}>
                {online(n) ? "Healthy" : "Offline"}
              </Tag>
            }
          >
            <div className="row">
              <p>Simulated CPU load</p>
              <b>{n.simulated_cpu_pct}%</b>
            </div>
            <progress max="100" value={n.simulated_cpu_pct} />
            <p>
              Measured probes · Edge {fmt(n.health.edge_probe_ms, " ms")} /
              Origin {fmt(n.health.origin_probe_ms, " ms")}
            </p>
          </Panel>
        ))}
      </div>
      <Requests data={data} />
    </>
  );
}
