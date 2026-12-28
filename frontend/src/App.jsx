import { useState, useEffect, useRef, lazy, Suspense } from "react";
import {
  BrowserRouter,
  NavLink,
  useLocation,
  Navigate,
} from "react-router-dom";
import {
  Layers,
  LayoutDashboard,
  Globe2,
  Activity,
  Route,
  BrainCircuit,
  Database,
  FlaskConical,
  Shuffle,
  ChartColumn,
  History,
  PanelLeft,
  ChevronRight,
  RefreshCw,
  Pause,
  Play,
  ShieldCheck,
  X,
  KeyRound,
  Menu,
  Radio,
} from "lucide-react";
import { api, paths, session, time } from "./services/api";
import { Tag } from "./ui";
import { Overview, Topology, Monitor } from "./Network";
import { Routing, Analytics, Cache, Failover } from "./Operations";
import "./App.css";
const Lab = lazy(() => import("./Lab"));
const Performance = lazy(() =>
  import("./Reports").then((m) => ({ default: m.Performance })),
);
const Log = lazy(() => import("./Reports").then((m) => ({ default: m.Log })));
const pages = [
  [
    "",
    "Overview",
    LayoutDashboard,
    Overview,
    "Network overview",
    "Real-time delivery metrics and regional health.",
    "metrics",
    "Monitor",
  ],
  [
    "topology",
    "Topology",
    Globe2,
    Topology,
    "Network topology",
    "Explore regional connections and gateway selection.",
    "metrics !events",
  ],
  [
    "monitor",
    "Live monitoring",
    Activity,
    Monitor,
    "Live monitoring",
    "Trace a content request across the delivery network.",
    "metrics",
  ],
  [
    "routing",
    "Intelligent routing",
    Route,
    Routing,
    "Intelligent routing",
    "Compare routing decisions without changing live traffic.",
    "!config",
    "Operations",
  ],
  [
    "analytics",
    "AI analytics",
    BrainCircuit,
    Analytics,
    "AI analytics",
    "Model evaluation and recent anomaly detections.",
    "ai alerts metrics",
  ],
  [
    "cache",
    "Cache management",
    Database,
    Cache,
    "Cache management",
    "Inspect and manage per-instance LRU caches.",
    "cache",
  ],
  [
    "failover",
    "Failover",
    Shuffle,
    Failover,
    "Failover management",
    "Control gateway preference and test regional availability.",
    "!pref !events",
  ],
  [
    "lab",
    "Simulation lab",
    FlaskConical,
    Lab,
    "Simulation lab",
    "Run bounded experiments with 200 virtual requests.",
    "scenarios !config !profiles",
    "Experiments",
  ],
  [
    "performance",
    "Performance",
    ChartColumn,
    Performance,
    "Performance analysis",
    "Compare paired experiments with a shared seed.",
    "!config",
  ],
  [
    "history",
    "History",
    History,
    Log,
    "Event & experiment history",
    "Review saved profiles, compare runs and inspect system events.",
    "!runs !profiles !events !pref",
  ],
];
function Auth({ close, admin, change }) {
  const ref = useRef(null);
  const [error, setError] = useState("");
  useEffect(() => {
    ref.current.showModal();
  }, []);
  async function connect(e) {
    e.preventDefault();
    const token = new FormData(e.currentTarget).get("token").trim();
    try {
      await api(paths.config, undefined, token);
      sessionStorage.setItem(session, token);
      change(true);
      close();
    } catch (err) {
      setError(err.message);
    }
  }
  return (
    <dialog ref={ref} onCancel={close} className="drawer">
      <div className="row">
        <h2>Admin access</h2>
        <button aria-label="Close" onClick={close}>
          <X />
        </button>
      </div>
      <p className="my-6">
        The bearer token stays in this tab's session storage. Use the temporary
        token printed by the local launcher.
      </p>
      {admin ? (
        <button
          onClick={() => {
            sessionStorage.removeItem(session);
            change(false);
            close();
          }}
        >
          End admin session
        </button>
      ) : (
        <form onSubmit={connect} className="stack">
          <label>
            Admin token
            <input
              autoFocus
              name="token"
              type="password"
              autoComplete="off"
              required
            />
          </label>
          <button className="primary">
            <KeyRound />
            Connect
          </button>
        </form>
      )}
      {error && <p role="alert">{error}</p>}
    </dialog>
  );
}
function Screen({ page, admin, open, paused, tick, refresh }) {
  const [, , , Page, title, subtitle, feeds] = page;
  const [data, setData] = useState(null),
    [error, setError] = useState(""),
    [msg, setMsg] = useState(null),
    [at, setAt] = useState();
  useEffect(() => {
    let stopped = false,
      timer;
    const controller = new AbortController();
    async function fetchAll() {
      try {
        const keys = [
          "topology",
          ...feeds
            .split(" ")
            .filter((k) => admin || !k.startsWith("!"))
            .map((k) => k.replace("!", "")),
        ];
        const entries = await Promise.all(
          keys.map(async (k) => [
            k,
            await api(paths[k], undefined, undefined, controller.signal),
          ]),
        );
        if (!stopped) {
          setData(Object.fromEntries(entries));
          setError("");
          setAt(new Date());
        }
      } catch (e) {
        if (!stopped) setError(e.message);
      } finally {
        if (!stopped && !paused) timer = setTimeout(fetchAll, 15000);
      }
    }
    fetchAll();
    return () => {
      stopped = true;
      controller.abort();
      clearTimeout(timer);
    };
  }, [feeds, admin, paused, tick]);
  async function act(fn, note) {
    setMsg(null);
    try {
      const value = await fn();
      if (note)
        setMsg({ text: typeof note === "function" ? note(value) : note });
      refresh();
      return value;
    } catch (e) {
      setMsg({ text: e.message, bad: true });
      return null;
    }
  }
  const nodes = data?.topology.regions || [],
    edges = nodes.filter((n) => n.deployment_type === "deployed");
  return (
    <main className="stack">
      <div className="row heading">
        <div>
          <h1>{title}</h1>
          <p>{subtitle}</p>
        </div>
        <div className="flex items-center gap-3">
          <small>{at && "Updated " + time(at)}</small>
          <Tag tone={error ? "red" : paused || !data ? "" : "green"}>
            {error
              ? "Offline"
              : paused
                ? "Paused"
                : data
                  ? "Live"
                  : "Connecting"}
          </Tag>
        </div>
      </div>
      {error && (
        <div className="notice bad" role="alert">
          {error}{" "}
          {data
            ? "Showing last available data."
            : "Check the gateway or admin session."}
        </div>
      )}
      {msg && (
        <div className={"notice row " + (msg.bad ? "bad" : "")} role="status">
          {msg.text}
          <button aria-label="Dismiss" onClick={() => setMsg(null)}>
            <X />
          </button>
        </div>
      )}
      {data ? (
        <Suspense fallback={<p>Loading…</p>}>
          <Page {...{ data, admin, open, act, nodes, edges }} />
        </Suspense>
      ) : (
        !error && <p>Connecting to gateway…</p>
      )}
    </main>
  );
}
function Console() {
  const location = useLocation(),
    page = pages.find((p) => "/" + p[0] === location.pathname);
  const [admin, setAdmin] = useState(() => !!sessionStorage.getItem(session)),
    [drawer, show] = useState(false),
    [paused, pause] = useState(false),
    [tick, setTick] = useState(0),
    [menu, setMenu] = useState(false),
    [compact, shrink] = useState(false);
  const refresh = () => setTick((t) => t + 1);
  if (!page) return <Navigate to="/" replace />;
  return (
    <div
      className={"shell " + (menu ? "menu " : "") + (compact ? "compact" : "")}
    >
      {menu && (
        <button
          className="shade"
          onClick={() => setMenu(false)}
          aria-label="Close navigation"
        />
      )}
      <aside>
        <div className="brand">
          <span>
            <Layers />
          </span>
          <b>Edgeflow</b>
        </div>
        <nav>
          {pages.map(([path, name, Icon, , , , , section]) => (
            <div key={path}>
              {section && <h3>{section}</h3>}
              <NavLink
                end
                title={name}
                to={"/" + path}
                onClick={() => {
                  setMenu(false);
                  window.scrollTo(0, 0);
                }}
              >
                <Icon />
                <span>{name}</span>
              </NavLink>
            </div>
          ))}
        </nav>
        <div className="sidefoot">
          <Radio />
          <div>
            <b>CDN Simulator</b>
            <small>Regional network</small>
          </div>
        </div>
      </aside>
      <div className="workspace">
        <header>
          <button
            className="desktop bare"
            aria-label="Toggle sidebar"
            onClick={() => shrink(!compact)}
          >
            <PanelLeft />
          </button>
          <button
            className="mobile"
            onClick={() => setMenu(true)}
            aria-label="Navigation"
          >
            <Menu />
          </button>
          <span className="crumb">
            Console <ChevronRight />
            <b>{page[1]}</b>
          </span>
          <div className="toolbar">
            <button
              className="bare"
              title={paused ? "Resume polling" : "Pause polling"}
              onClick={() => pause(!paused)}
            >
              {paused ? <Play /> : <Pause />}
              {paused ? "Resume" : "15s"}
            </button>
            <button onClick={refresh} aria-label="Refresh">
              <RefreshCw key={tick} className={tick ? "spin" : ""} />
              <span>Refresh</span>
            </button>
            <button
              className={admin ? "admin" : "primary"}
              onClick={() => show(true)}
            >
              <ShieldCheck />
              {admin ? "Admin" : "Admin access"}
            </button>
          </div>
        </header>
        <Screen
          key={page[0] + admin}
          {...{ page, admin, paused, tick, refresh }}
          open={() => show(true)}
        />
      </div>
      {drawer && (
        <Auth close={() => show(false)} admin={admin} change={setAdmin} />
      )}
    </div>
  );
}
export default function App() {
  return (
    <BrowserRouter>
      <Console />
    </BrowserRouter>
  );
}
