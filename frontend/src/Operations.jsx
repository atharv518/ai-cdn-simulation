import { useState } from "react";
import { ArrowRight, Trash2 } from "lucide-react";
import { Tag, Panel, Numeric, Select, Table, Chart, Kpi, Locked } from "./ui";
import {
  api,
  sim,
  paths,
  weights,
  fmt,
  label,
  time,
  online,
} from "./services/api";
export function Weights({ value, onChange }) {
  return (
    <div className="fields">
      {Object.keys(weights).map((k) => (
        <Numeric
          key={k}
          title={label(k)}
          value={value[k] ?? 0}
          onChange={(n) => onChange({ ...value, [k]: n })}
        />
      ))}
    </div>
  );
}
export function Routing({ edges, act, data }) {
  const [algorithm, alg] = useState("ai_assisted"),
    [w, setW] = useState(data.config?.config.weights || weights),
    [region, select] = useState(data.topology.orchestrator),
    [result, set] = useState();
  async function decide(e) {
    e.preventDefault();
    set(
      await act(() =>
        api("/api/routing/decision", {
          algorithm,
          preferred_region: region,
          ...(algorithm === "ai_assisted" ? { weights: w } : {}),
        }),
      ),
    );
  }
  return (
    <>
      <Panel title="Route preview" tools={<Tag>Simulation inputs</Tag>}>
        <form className="stack" onSubmit={decide}>
          <div className="pair">
            <Select
              title="Routing algorithm"
              value={algorithm}
              options={["traditional", "ai_assisted"]}
              onChange={alg}
            />
            <Select
              title="Preferred region"
              value={region}
              options={edges.map((n) => n.region)}
              onChange={select}
            />
          </div>
          {algorithm === "ai_assisted" && (
            <>
              <div className="row">
                <h2>Routing weights</h2>
                <button type="button" onClick={() => setW(weights)}>
                  Default weights
                </button>
              </div>
              <Weights value={w} onChange={setW} />
            </>
          )}
          <div className="row">
            <p>Lower weighted penalty wins. Unhealthy edges are excluded.</p>
            <button className="primary">
              Test decision <ArrowRight />
            </button>
          </div>
        </form>
      </Panel>
      {result && (
        <Panel
          title={result.selected_region || "No healthy edge"}
          sub={"Traditional choice · " + (result.traditional_region || "None")}
          tools={<Tag tone="blue">{label(result.algorithm)}</Tag>}
        >
          <Table
            heads={[
              "Region",
              "Probe · measured",
              "Loss · simulated",
              "Model prediction",
              "Penalty",
            ]}
            rows={result.candidates.map((c) => [
              c.region,
              fmt(c.measured.edge_probe_ms, " ms"),
              fmt(c.simulated.packet_loss_pct, "%"),
              fmt(c.predicted_ms, " ms"),
              fmt(c.score, "", 5),
            ])}
          />
          {result.candidates[0]?.penalties && (
            <Table
              heads={[
                "Weighted penalty",
                ...result.candidates.map((c) => c.region),
              ]}
              rows={Object.keys(result.candidates[0].penalties).map((key) => [
                label(key),
                ...result.candidates.map((c) => fmt(c.penalties[key], "", 5)),
              ])}
            />
          )}
        </Panel>
      )}
    </>
  );
}
export function Analytics({ data }) {
  const [filter, set] = useState("all");
  const m = data.ai.metadata,
    s = data.metrics.samples.filter(
      (s) => s.prediction != null && s.latency != null,
    );
  const importance = Object.entries(m.feature_importances || {}).sort(
    (a, b) => b[1] - a[1],
  );
  return (
    <>
      <Panel
        title="Random Forest"
        tools={<Tag tone="blue">{data.ai.status}</Tag>}
      >
        <p>
          Source · {m.dataset_source} · {fmt(m.train_rows)} training rows ·{" "}
          {fmt(m.test_rows)} held out · Seed {m.seed}
        </p>
      </Panel>
      <div className="kpis">
        {[
          ["MAE", fmt(m.mae_ms, " ms")],
          ["RMSE", fmt(m.rmse_ms, " ms")],
          ["R²", fmt(m.r2, "", 4)],
          ["Median error", fmt(m.median_absolute_error_ms, " ms")],
        ].map(([title, value]) => (
          <Kpi key={title} title={title} value={value} />
        ))}
      </div>
      <div className="pair">
        <Panel title="Feature importance">
          {importance.map(([k, v]) => (
            <div className="importance" key={k}>
              {label(k)}
              <progress value={v} max="1" />
              {fmt(v * 100, "%", 2)}
            </div>
          ))}
        </Panel>
        <Panel
          title="Prediction vs. measured"
          sub="Successful AI-routed deliveries · milliseconds"
        >
          <Chart
            data={s.map((x) => ({
              name: time(x.time),
              Predicted: x.prediction,
              Measured: x.latency,
            }))}
            keys={["Predicted", "Measured"]}
            empty="Apply AI-assisted routing in the lab, then send a live request."
          />
          <p>
            Predictions use simulated inputs. Measurements reflect actual
            service time for the requested object.
          </p>
        </Panel>
      </div>
      <Panel
        title="Isolation Forest anomalies"
        tools={
          <Select
            title="Severity"
            value={filter}
            onChange={set}
            options={["all", "low", "medium", "high", "critical"]}
          />
        }
      >
        <Table
          heads={["Time", "Region", "Severity", "Contributors"]}
          rows={data.alerts.events
            .filter((e) => filter === "all" || filter === e.severity)
            .map((e) => [
              time(e.observed_at),
              e.region,
              <Tag tone="red">{e.severity}</Tag>,
              e.offending_metrics.map(label).join(", "),
            ])}
          empty="No matching anomalies"
        />
      </Panel>
    </>
  );
}
function EdgeCache({ node: n, stats: s, act, admin }) {
  const [key, setKey] = useState("demo");
  function mutate(action, all = false) {
    if (all && !confirm("Clear all cached objects in " + n.label + "?")) return;
    act(
      () =>
        api("/api/cache/" + action, {
          region: n.region,
          ...(all ? {} : { object_id: key }),
        }),
      (r) =>
        action === "warm"
          ? "Object warmed in " + n.label
          : r.removed +
            (r.removed === 1 ? " object" : " objects") +
            " removed from " +
            n.label,
    );
  }
  return (
    <Panel title={n.label} tools={<Tag>{n.region}</Tag>}>
      {!s ? (
        <p>Edge unavailable</p>
      ) : (
        <>
          <div className="row">
            <p>LRU capacity</p>
            <b>
              {s.occupancy} / {s.capacity}
            </b>
          </div>
          <progress value={s.occupancy} max={s.capacity} />
          <Table
            heads={["Hits", "Misses", "Evictions", "Expired", "TTL"]}
            rows={[
              [s.hits, s.misses, s.evictions, s.expirations, s.ttl_s + " s"],
            ]}
          />
          <label>
            Object ID
            <input value={key} onChange={(e) => setKey(e.target.value)} />
          </label>
          <div className="actions">
            <button disabled={!admin || !key} onClick={() => mutate("warm")}>
              Warm object
            </button>
            <button
              disabled={!admin || !key}
              onClick={() => mutate("invalidate")}
            >
              Make cold
            </button>
            <button
              disabled={!admin}
              className="danger"
              onClick={() => mutate("invalidate", true)}
            >
              <Trash2 />
              Clear edge
            </button>
          </div>
          <p>{s.ephemeral_notice}</p>
        </>
      )}
    </Panel>
  );
}
export function Cache(props) {
  return (
    <>
      {!props.admin && <Locked {...props} />}
      <div className="pair">
        {props.edges.map((n) => (
          <EdgeCache
            {...props}
            key={n.region}
            node={n}
            stats={props.data.cache.regions[n.region]?.stats}
          />
        ))}
      </div>
    </>
  );
}
export function Failover({ admin, open, data, edges, act }) {
  const p = data.pref,
    g = data.topology.gateway;
  const [choice, choose] = useState(
    p?.preferred_region || g?.preferred_region || edges[0].region,
  );
  return (
    <>
      {!admin && <Locked open={open} />}
      <Panel
        title="Gateway preference"
        tools={
          <Tag tone="blue">
            {p?.failover_mode || g?.failover_mode || "Unknown"}
          </Tag>
        }
      >
        <p>
          Current Orchestrator · {data.topology.orchestrator} ·{" "}
          {p?.consistency ||
            "KV changes can take around 60 seconds to propagate."}
        </p>
        <div className="line">
          <Select
            title="Primary region"
            value={choice}
            options={edges.map((n) => [n.region, n.label])}
            onChange={choose}
          />
          <button
            className="primary"
            disabled={!admin}
            onClick={() =>
              act(
                () => api(paths.pref, { region: choice }),
                "Manual preference saved",
              )
            }
          >
            Use primary
          </button>
          <button
            disabled={!admin || !p?.preferred_region}
            onClick={() =>
              act(
                () => api("/api/failover/restore", {}),
                "Previous preference restored",
              )
            }
          >
            Restore previous
          </button>
          <button
            disabled={!admin || !p?.preferred_region}
            onClick={() =>
              act(
                () => api("/api/failover/restore", { automatic: true }),
                "Automatic routing restored",
              )
            }
          >
            Automatic
          </button>
        </div>
        <p>
          Secondary · {edges.find((n) => n.region !== choice)?.label}. Only safe
          reads can retry across regions.
        </p>
      </Panel>
      <Panel
        title="Simulate an edge outage"
        sub="Overrides affect live delivery and simulations on this Orchestrator."
      >
        <Table
          heads={["Regional edge", "Health", "Override"]}
          rows={edges.map((n) => [
            n.label,
            <Tag tone={online(n) ? "green" : "red"}>
              {online(n) ? "Healthy" : "Offline"}
            </Tag>,
            <button
              disabled={!admin}
              onClick={() =>
                act(
                  () =>
                    sim(n.simulated_offline ? "recovery" : "failure", {
                      region: n.region,
                    }),
                  "Regional override updated",
                )
              }
            >
              {n.simulated_offline ? "Recover edge" : "Inject failure"}
            </button>,
          ])}
        />
      </Panel>
      <Panel title="Failover history">
        <Table
          heads={["Time", "Event", "Region"]}
          rows={[
            ...(p?.history || []),
            ...(data.events?.events || []).filter(
              (e) => e.collection === "failover_events",
            ),
          ]
            .sort((a, b) => Date.parse(b.timestamp) - Date.parse(a.timestamp))
            .map((e) => [
              time(e.timestamp),
              label(e.action || e.event),
              e.region || e.to || "Automatic",
            ])}
        />
      </Panel>
    </>
  );
}
