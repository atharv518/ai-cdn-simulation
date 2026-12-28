import { useState } from "react";
import { Panel, Table, Chart, Select, Tag, Locked } from "./ui";
import { sim, label, fmt, pct, time, weights } from "./services/api";
const tests = [
  [
    "Routing",
    "Traditional",
    "AI-assisted",
    "normal",
    { algorithm: "ai_assisted" },
  ],
  ["Cache", "Cold", "Warm", "warm_cache", { initial_state: "warm" }],
  [
    "Load",
    "Normal",
    "Heavy",
    "congestion",
    { rps: 500, concurrent_users: 950, cpu_load_pct: 98 },
  ],
  ["Bandwidth", "Normal", "Low", "low_bandwidth", { bandwidth_mbps: 5 }],
  [
    "Network",
    "Normal",
    "Unstable",
    "high_packet_loss",
    { packet_loss_pct: 10 },
  ],
  ["Availability", "Normal", "Regional failure", "edge_failure", {}],
];
const measures = [
  ["p95_latency_ms", "P95 latency", " ms"],
  ["simulated_latency_ms", "Mean latency", " ms"],
  ["throughput_rps", "Throughput", " rps"],
  ["cache_hit_ratio", "Cache hits", "%"],
  ["failure_rate", "Failure rate", "%"],
];
function Compare({ runs }) {
  return (
    <Table
      heads={["Measure", ...runs.map((r) => r.id.slice(0, 6))]}
      rows={[
        ["Scenario", ...runs.map((r) => label(r.scenario))],
        ["Routing", ...runs.map((r) => label(r.algorithm))],
        ...measures.map(([k, title, unit]) => [
          title,
          ...runs.map((r) => (unit === "%" ? pct(r[k]) : fmt(r[k], unit))),
        ]),
      ]}
    />
  );
}
export function Performance({ data, admin, open, act, edges }) {
  const [pairs, set] = useState([]),
    [busy, progress] = useState(0),
    [metric, select] = useState("p95_latency_ms");
  const unit = measures.find((m) => m[0] === metric)[2];
  async function benchmark() {
    set([]);
    progress(1);
    await act(async () => {
      const base = { ...data.config.defaults, weights, regional_inputs: {} };
      const result = [];
      for (const [title, a, b, scenario, overrides] of tests) {
        const common =
          title === "Routing"
            ? {
                ...base,
                regional_inputs: {
                  [base.preferred_region]: { bandwidth_mbps: 5 },
                  [edges.find((n) => n.region !== base.preferred_region)
                    .region]: { bandwidth_mbps: 80 },
                },
              }
            : base;
        const run = async (s, c) => {
          const row = await sim("run", { scenario: s, config: c, seed: 73 });
          if (row.status !== "completed") throw Error("Benchmark interrupted");
          return row;
        };
        const first = await run(
          title === "Cache" ? "cold_cache" : "normal",
          common,
        );
        const second = await run(scenario, { ...common, ...overrides });
        result.push({ title, a, b, first, second });
        progress(result.length + 1);
        set([...result]);
      }
    }, "Six comparisons saved in experiment history");
    progress(0);
  }
  return (
    <>
      {!admin ? (
        <Locked open={open} />
      ) : (
        <>
          <Panel
            title="Paired benchmarks"
            tools={<Tag tone="blue">Simulated</Tag>}
          >
            <p>
              12 runs · 200 samples each · Seed 73. The routing pair models a 5
              Mbps primary and an 80 Mbps alternative. Active regional outages
              still apply.
            </p>
            <div className="line">
              <Select
                title="Measure"
                value={metric}
                options={measures.map(([k, t]) => [k, t])}
                onChange={select}
              />
              <button className="primary" disabled={!!busy} onClick={benchmark}>
                {busy
                  ? "Running pair " + Math.min(busy, 6) + " of 6"
                  : "Run benchmarks"}
              </button>
            </div>
            <Chart
              height={300}
              unit={unit}
              data={pairs.map((p) => {
                const get = (r) =>
                  r[metric] == null
                    ? null
                    : r[metric] * (unit === "%" ? 100 : 1);
                return {
                  name: p.title,
                  Baseline: get(p.first),
                  Variant: get(p.second),
                };
              })}
              bar
              keys={["Baseline", "Variant"]}
              empty="Run the six comparisons to chart their results."
            />
          </Panel>
          {pairs.length ? (
            pairs.map((p) => (
              <Panel key={p.title} title={p.title + " · " + p.a + " vs " + p.b}>
                <Compare runs={[p.first, p.second]} />
              </Panel>
            ))
          ) : (
            <Panel title="Comparison plan">
              <Table
                heads={["Test", "Baseline", "Variant"]}
                rows={tests.map((t) => t.slice(0, 3))}
              />
            </Panel>
          )}
        </>
      )}
    </>
  );
}
export function Log({ data, admin, open }) {
  const [ids, set] = useState([]),
    [filter, select] = useState("all");
  if (!admin) return <Locked open={open} />;
  const runs = data.runs.runs;
  const events = [
    ...data.events.events,
    ...data.pref.history.map((e) => ({
      ...e,
      collection: "gateway",
      event: e.action,
      region: e.to || "auto",
    })),
  ].sort((a, b) => Date.parse(b.timestamp) - Date.parse(a.timestamp));
  return (
    <>
      <Panel title="Saved profiles">
        {Object.entries(data.profiles.profiles).map(([name, c]) => (
          <details key={name}>
            <summary>{name}</summary>
            <pre>{JSON.stringify(c, null, 2)}</pre>
          </details>
        ))}
        {!Object.keys(data.profiles.profiles).length && (
          <p>Save a profile in Simulation lab to see its settings.</p>
        )}
      </Panel>
      <Panel
        title="Compare experiments"
        tools={<Tag>Simulated</Tag>}
        sub="Select up to four runs. Expand a run ID to inspect settings."
      >
        {ids.length > 0 && (
          <Compare runs={runs.filter((r) => ids.includes(r.id))} />
        )}
        <Table
          heads={[
            "Compare",
            "Run ID",
            "Start",
            "Scenario",
            "Algorithm",
            "Status",
          ]}
          rows={runs.map((r) => [
            <input
              type="checkbox"
              aria-label={"Compare " + r.id}
              checked={ids.includes(r.id)}
              disabled={ids.length >= 4 && !ids.includes(r.id)}
              onChange={(e) =>
                set(
                  e.target.checked
                    ? [...ids, r.id]
                    : ids.filter((x) => x !== r.id),
                )
              }
            />,
            <details>
              <summary>{r.id.slice(0, 6)}</summary>
              <pre>{JSON.stringify(r.config, null, 2)}</pre>
            </details>,
            new Date(r.started_at).toLocaleString(),
            label(r.scenario),
            label(r.algorithm),
            r.status,
          ])}
        />
      </Panel>
      <Panel
        title="Event stream"
        tools={
          <Select
            title="Event type"
            value={filter}
            options={["all", ...new Set(events.map((e) => e.collection))]}
            onChange={select}
          />
        }
      >
        <Table
          heads={["Time", "Type", "Region", "Event"]}
          rows={events
            .filter((e) => filter === "all" || filter === e.collection)
            .map((e) => [
              time(e.timestamp),
              label(e.collection),
              e.region || e.selected_region,
              label(e.event || e.scenario || e.severity || e.object_id),
            ])}
        />
      </Panel>
    </>
  );
}
