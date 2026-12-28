import { useState } from "react";
import { Play, Square, RotateCcw, Save } from "lucide-react";
import { Panel, Tag, Numeric, Select, Locked, Kpi, Table } from "./ui";
import { sim, weights, label, fmt, pct } from "./services/api";
import { Weights } from "./Operations";
const controls = {
  Network: [
    ["latency_ms", 0, 500],
    ["bandwidth_mbps", 1, 100],
    ["packet_loss_pct", 0, 10],
    ["jitter_ms", 0, 100],
    ["timeout_s", 1, 15],
  ],
  Traffic: [
    ["rps", 1, 500, 1],
    ["concurrent_users", 1, 1000, 1],
    ["request_size_bytes", 1, 100000000, 1],
    ["content_size_mb", 1, 100],
    ["burst_multiplier", 1, 10],
  ],
  Cache: [
    ["ttl_s", 10, 600, 1],
    ["capacity", 10, 1000, 1],
    ["initial_state", ["cold", "warm"]],
  ],
  Server: [
    ["cpu_load_pct", 10, 100],
    ["availability", ["online", "offline"]],
    ["processing_delay_ms", 0, 2000],
    ["origin_delay_ms", 0, 5000, 1],
  ],
  Routing: [
    ["algorithm", ["traditional", "ai_assisted"]],
    ["failover_mode", ["auto", "manual"]],
    ["failure_threshold", 1, 20, 1],
    ["recovery_threshold", 1, 20, 1],
  ],
};
function Result({ result: r }) {
  return (
    <Panel
      title={label(r.scenario) + " · " + r.samples + " samples"}
      tools={<Tag tone="blue">Simulated · {r.status}</Tag>}
    >
      <div className="kpis">
        {[
          ["P95 latency", fmt(r.p95_latency_ms, " ms")],
          ["Throughput", fmt(r.throughput_rps, " rps")],
          ["Cache hit ratio", pct(r.cache_hit_ratio)],
          ["Failure rate", pct(r.failure_rate)],
        ].map(([t, v]) => (
          <Kpi key={t} title={t} value={v} />
        ))}
      </div>
      <Table
        heads={[
          "Successful",
          "Timeout",
          "Offline",
          "Packet loss drop",
          "Cache hits",
          "Misses",
        ]}
        rows={[
          [
            r.successful,
            r.failures.timeout,
            r.failures.offline,
            r.failures.packet_loss_drop,
            r.cache_hits,
            r.cache_misses,
          ],
        ]}
      />
      <p>
        Served by ·{" "}
        {Object.entries(r.served_by)
          .map(([k, v]) => k + " × " + v)
          .join(" / ") || "No deliveries"}
      </p>
    </Panel>
  );
}
export default function Lab({ admin, open, data, edges, act }) {
  const base = { ...data.config?.defaults, weights },
    current = { ...base, ...data.config?.config };
  const presets = data.scenarios.scenarios,
    profiles = data.profiles?.profiles || {};
  const [scenario, choose] = useState("normal"),
    [form, set] = useState(current),
    [name, rename] = useState(""),
    [result, show] = useState(),
    [busy, run] = useState(false);
  const update = (k, v) => set({ ...form, [k]: v });
  function preset(id) {
    choose(id);
    set({ ...base, ...presets.find((s) => s.id === id).config });
    show(null);
  }
  async function submit(e) {
    e.preventDefault();
    const task = e.nativeEvent.submitter?.value;
    if (task === "save") {
      await act(() => sim("profiles", { name, config: form }), "Profile saved");
      return;
    }
    if (task === "apply") {
      await act(
        () => sim("config", form),
        "Active config updated. Routing settings also affect live requests.",
      );
      return;
    }
    run(true);
    show(null);
    show(await act(() => sim("run", { scenario, config: form })));
    run(false);
  }
  return (
    <>
      {!admin && <Locked open={open} />}
      <Panel
        title="Experiment setup"
        tools={
          <Tag tone={busy ? "blue" : ""}>
            {busy
              ? "Running"
              : result?.status || data.config?.run?.status || "Ready"}
          </Tag>
        }
      >
        <div className="line">
          <Select
            title="Scenario"
            value={scenario}
            onChange={preset}
            options={presets.map((s) => [s.id, s.name])}
          />
          <Select
            disabled={!admin}
            title="Load saved settings"
            value=""
            options={["", ...Object.keys(profiles)].map((k) => [
              k,
              k || "Select profile",
            ])}
            onChange={(k) => {
              if (k) {
                rename(k);
                choose("normal");
                set({ ...base, ...profiles[k] });
                show(null);
              }
            }}
          />
        </div>
        {!admin && (
          <p>
            {presets.find((s) => s.id === scenario)?.name} · 200 virtual
            requests. Connect to edit parameters and run this scenario.
          </p>
        )}
      </Panel>
      {admin && (
        <form className="stack" onSubmit={submit}>
          <div className="actions runbar">
            <button value="run" className="primary" disabled={busy}>
              <Play />
              Run simulation
            </button>
            <button
              type="button"
              disabled={!busy && data.config.run?.status !== "running"}
              onClick={() =>
                act(
                  () => sim("stop"),
                  (r) => label(r.status),
                )
              }
            >
              <Square />
              Stop
            </button>
            <button value="apply" disabled={busy}>
              Apply to live config
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={async () => {
                if (
                  await act(
                    () => sim("reset"),
                    "Configuration and overrides reset",
                  )
                ) {
                  preset("normal");
                  rename("");
                }
              }}
            >
              <RotateCcw />
              Reset
            </button>
          </div>
          {result && <Result result={result} />}
          <Panel
            title="Experiment settings"
            sub="Selecting a scenario loads its defaults. Individual settings can then be adjusted."
          >
            {Object.entries(controls).map(([group, fields]) => (
              <fieldset key={group}>
                <legend>{group}</legend>
                <div className="fields">
                  {fields.map(([k, min, max, step]) =>
                    Array.isArray(min) ? (
                      <Select
                        key={k}
                        title={label(k)}
                        value={form[k]}
                        options={min}
                        onChange={(v) => update(k, v)}
                      />
                    ) : (
                      <Numeric
                        key={k}
                        title={label(k)}
                        min={min}
                        max={max}
                        step={step}
                        value={form[k]}
                        onChange={(v) => update(k, v)}
                      />
                    ),
                  )}
                  {group === "Cache" && (
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={form.invalidate}
                        onChange={(e) => update("invalidate", e.target.checked)}
                      />
                      Invalidate halfway
                    </label>
                  )}
                  {group === "Routing" && (
                    <Select
                      title="Preferred region"
                      value={form.preferred_region}
                      options={edges.map((n) => n.region)}
                      onChange={(v) => update("preferred_region", v)}
                    />
                  )}
                </div>
              </fieldset>
            ))}
            {form.algorithm === "ai_assisted" && (
              <fieldset>
                <legend>Routing weights</legend>
                <Weights
                  value={form.weights}
                  onChange={(v) => update("weights", v)}
                />
              </fieldset>
            )}
            <div className="line">
              <label>
                Profile name
                <input
                  maxLength="64"
                  placeholder="e.g. Evening load"
                  value={name}
                  onChange={(e) => rename(e.target.value)}
                />
              </label>
              <button value="save" disabled={!name.trim() || busy}>
                <Save />
                Save profile
              </button>
            </div>
            <p>
              Profiles save parameter values. Choose fault schedules separately.
              Apply to live config also updates routing for subsequent content
              requests.
            </p>
          </Panel>
        </form>
      )}
    </>
  );
}
