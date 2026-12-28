import {
  BarChart,
  Bar,
  AreaChart,
  Area,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  Legend,
} from "recharts";
import { useId } from "react";
import { fmt } from "./services/api";
export default function Chart({
  data,
  keys,
  x = "name",
  bar = false,
  height = 215,
  empty = "Waiting for requests",
  unit = "",
}) {
  const id = useId();
  const ChartType = bar ? BarChart : AreaChart;
  if (!data.length) return <div className="empty">{empty}</div>;
  return (
    <ResponsiveContainer width="100%" height={height} minWidth={0}>
      <ChartType
        data={data}
        margin={{ left: -10, right: 14, top: 12, bottom: 4 }}
      >
        <CartesianGrid
          strokeDasharray="4 4"
          vertical={false}
          stroke="#e6ecf4"
        />
        <XAxis
          dataKey={x}
          tickLine={false}
          axisLine={false}
          minTickGap={16}
          fontSize={11}
        />
        <YAxis tickLine={false} axisLine={false} fontSize={11} width={64} />
        <Tooltip
          formatter={(v) => fmt(v, unit, 2)}
          contentStyle={{ borderRadius: 10, fontSize: 12 }}
        />
        {keys.length > 1 && <Legend iconType="circle" iconSize={8} />}
        {keys.map((key, i) => {
          const color = ["#3366ef", "#0cb49a", "#9560ef"][i];
          return bar ? (
            <Bar
              key={key}
              dataKey={key}
              fill={color}
              radius={[5, 5, 0, 0]}
              maxBarSize={64}
              isAnimationActive={false}
            />
          ) : (
            <Area
              key={key}
              dataKey={key}
              type="monotone"
              stroke={color}
              strokeWidth={2.4}
              dot={data.length < 3}
              fill={"url(#" + id + i + ")"}
              isAnimationActive={false}
            />
          );
        })}
        <defs>
          {keys.map((key, i) => (
            <linearGradient key={key} id={id + i} x1="0" y1="0" x2="0" y2="1">
              <stop
                offset="0%"
                stopColor={i ? "#0cb49a" : "#3366ef"}
                stopOpacity=".22"
              />
              <stop offset="100%" stopColor="#fff" stopOpacity="0" />
            </linearGradient>
          ))}
        </defs>
      </ChartType>
    </ResponsiveContainer>
  );
}
