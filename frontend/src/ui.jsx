import { useId, lazy, Suspense } from "react";
import { label } from "./services/api";
import { LockKeyhole } from "lucide-react";
export function Panel({ title, tools, children, className = "", sub }) {
  return (
    <section className={"panel " + className}>
      {title && (
        <div className="row panelhead">
          <div>
            <h2>{title}</h2>
            {sub && <small>{sub}</small>}
          </div>
          {tools}
        </div>
      )}
      {children}
    </section>
  );
}
export function Tag({ children, tone = "" }) {
  return <span className={"tag " + tone}>{children}</span>;
}
export function Empty({ children }) {
  return <div className="empty">{children}</div>;
}
export function Locked({ open }) {
  return (
    <div className="notice row">
      <span>Connect an admin session to manage this area.</span>
      <button onClick={open}>
        <LockKeyhole /> Admin access
      </button>
    </div>
  );
}
export function Table({ heads, rows, empty = "No records yet" }) {
  return rows.length ? (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {heads.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              {r.map((x, j) => (
                <td key={j}>{x ?? "—"}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ) : (
    <Empty>{empty}</Empty>
  );
}
export function Select({ title, value, options, onChange, ...rest }) {
  return (
    <label>
      {title}
      <select
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value)}
        {...rest}
      >
        {options.map((x) =>
          Array.isArray(x) ? (
            <option key={x[0]} value={x[0]}>
              {x[1]}
            </option>
          ) : (
            <option key={x} value={x}>
              {label(x)}
            </option>
          ),
        )}
      </select>
    </label>
  );
}
export function Numeric({
  title,
  value,
  onChange,
  min = 0,
  max = 100,
  step = "any",
}) {
  return (
    <label>
      {title}
      <input
        type="number"
        required
        value={value ?? ""}
        min={min}
        max={max}
        step={step}
        onChange={(e) =>
          onChange(e.target.value === "" ? "" : Number(e.target.value))
        }
      />
    </label>
  );
}
const Plot = lazy(() => import("./Chart"));
export function Chart(props) {
  return (
    <Suspense fallback={<Empty>Loading chart...</Empty>}>
      <Plot {...props} />
    </Suspense>
  );
}
export function Kpi({
  title,
  value,
  icon: Icon,
  color = "blue",
  hint,
  series = [],
}) {
  const id = useId();
  const values = series.filter((x) => x != null);
  const low = Math.min(...values),
    span = Math.max(...values) - low || 1;
  const points = values
    .map(
      (v, i) =>
        (i * 100) / (values.length - 1 || 1) +
        "," +
        (33 - ((v - low) * 29) / span),
    )
    .join(" ");
  return (
    <div className={"kpi " + color}>
      <div className="flex items-center gap-2">
        <span className="symbol">{Icon && <Icon />}</span>
        {title}
      </div>
      <strong>{value}</strong>
      {hint && <small>{hint}</small>}
      {values.length > 1 && (
        <svg className="spark" viewBox="0 0 100 40" preserveAspectRatio="none">
          <defs>
            <linearGradient id={id} x2="0" y2="1">
              <stop stopColor="currentColor" stopOpacity=".24" />
              <stop offset="100%" stopColor="currentColor" stopOpacity="0" />
            </linearGradient>
          </defs>
          <polygon
            points={"0,40 " + points + " 100,40"}
            fill={"url(#" + id + ")"}
          />
          <polyline
            points={points}
            stroke="currentColor"
            fill="none"
            strokeWidth="2"
            strokeLinejoin="round"
          />
        </svg>
      )}
    </div>
  );
}
