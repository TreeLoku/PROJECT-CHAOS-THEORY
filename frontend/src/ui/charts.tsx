import { useState } from "react";
import { Area, Bar, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { axis, euroAxis, euros, percent, price } from "../lib/format.ts";
import { Empty } from "./layout.tsx";
import { Table, type Column } from "./table.tsx";

/** Fixed order. A chart never has more than four coloured series; the rest are grey. */
export const SERIES = ["var(--color-s1)", "var(--color-s2)", "var(--color-s3)", "var(--color-s4)"] as const;
export const REST = "var(--color-rest)";

export interface Series {
  key: string;
  name: string;
  color: string;
  kind?: "line" | "area" | "bar";
  /** Background context: thin, and left out of the legend and tooltip. The table still has it. */
  quiet?: boolean;
}

export type Point = { day: number } & Record<string, number | null>;

/** The distance between points, in days. A day that is merely missing does not count as sampling. */
export function stepOf(data: Point[]): number {
  const gaps = data.slice(1).map((p, i) => p.day - (data[i]?.day ?? p.day));
  return gaps.length > 0 ? Math.min(...gaps) : 1;
}

const TICK = { fill: "var(--color-muted)", fontSize: 12 };

/**
 * Values over virtual days on a single axis, with a tooltip and a table of the same figures.
 * `format` writes a value in full; the axis uses `axisFormat`, by default a short form.
 */
export function TimeChart({ label, data, series, format, axisFormat = format === euros || format === price ? euroAxis : axis, height = 220, zero = false, reference }: {
  label: string;
  data: Point[];
  series: Series[];
  format: (value: number) => string;
  axisFormat?: (value: number) => string;
  height?: number;
  /** Start the axis at zero. Always on for bars and areas. */
  zero?: boolean;
  reference?: { value: number; label: string };
}) {
  const [asTable, setAsTable] = useState(false);
  if (data.length === 0) return <Empty>Nothing to plot yet. The first figures appear when a virtual day closes.</Empty>;

  // Long ranges are sampled by the API, which must be visible: a point is one day, not a sum or an average.
  const step = stepOf(data);
  const loud = series.filter((s) => !s.quiet);
  const fromZero = zero || series.some((s) => s.kind === "bar" || s.kind === "area");
  const columns: Column<Point>[] = [
    { header: "Day", cell: (p) => p.day, numeric: true, sort: (p) => p.day },
    ...series.map((s): Column<Point> => ({
      header: s.name, numeric: true, sort: (p) => p[s.key],
      cell: (p) => (typeof p[s.key] === "number" ? format(p[s.key] as number) : "\u2013"),
    })),
  ];

  return (
    <figure aria-label={label}>
      <div className="mb-2 flex min-h-6 flex-wrap items-center justify-between gap-x-6 gap-y-1 text-sm">
        <ul className="flex flex-wrap gap-x-4 gap-y-1">
          {loud.length > 1 &&
            loud.map((s) => (
              <li key={s.key} className="flex items-center gap-1.5">
                <span aria-hidden className="h-0.5 w-3" style={{ background: s.color }} />
                {s.name}
              </li>
            ))}
          {step > 1 && <li className="text-muted">1 in every {step} days shown</li>}
        </ul>
        <button type="button" className="text-muted underline-offset-3 hover:text-ink hover:underline" onClick={() => setAsTable(!asTable)}>
          {asTable ? "Show chart" : "Show table"}
        </button>
      </div>
      {asTable ? (
        <div className="overflow-y-auto" style={{ maxHeight: height }}>
          <Table compact label={label} rows={data.toReversed()} columns={columns} rowKey={(p) => p.day} />
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={height}>
          <ComposedChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: 0 }} accessibilityLayer>
            <CartesianGrid vertical={false} stroke="var(--color-line)" />
            <XAxis dataKey="day" type="number" domain={["dataMin", "dataMax"]} allowDecimals={false} padding={series.some((s) => s.kind === "bar") ? { left: 12, right: 12 } : undefined}
              tick={TICK} tickLine={false} axisLine={{ stroke: "var(--color-line-strong)" }} minTickGap={36} tickFormatter={(day: number) => `Day ${day}`} />
            <YAxis width={52} tick={TICK} tickLine={false} axisLine={false} tickFormatter={axisFormat} tickCount={5}
              domain={fromZero ? [(min: number) => Math.min(0, min), "auto"] : ["auto", "auto"]} />
            <Tooltip isAnimationActive={false} cursor={{ stroke: "var(--color-line-strong)", fill: "var(--color-raised)" }}
              content={({ active, payload, label: day }) => {
                if (!active || !payload?.length) return null;
                const point = payload[0]?.payload as Point;
                return (
                  <div className="border border-line-strong bg-raised px-3 py-2 text-sm shadow-lg shadow-ground">
                    <p className="text-muted">Day {day}</p>
                    {loud.map((s) => (
                      <p key={s.key} className="flex items-center justify-between gap-4">
                        <span className="flex items-center gap-1.5">
                          <span aria-hidden className="h-0.5 w-3" style={{ background: s.color }} />
                          {s.name}
                        </span>
                        <span className="tabular-nums">{typeof point[s.key] === "number" ? format(point[s.key] as number) : "\u2013"}</span>
                      </p>
                    ))}
                  </div>
                );
              }} />
            {fromZero && <ReferenceLine y={0} stroke="var(--color-line-strong)" />}
            {reference && (
              <ReferenceLine y={reference.value} stroke="var(--color-muted)" strokeWidth={1.5} strokeDasharray="6 4" ifOverflow="extendDomain"
                label={{ value: reference.label, position: "insideBottomRight", fill: "var(--color-muted)", fontSize: 12 }} />
            )}
            {series.map((s) => {
              const common = { dataKey: s.key, name: s.name, isAnimationActive: false };
              if (s.kind === "bar") return <Bar key={s.key} {...common} fill={s.color} maxBarSize={16} radius={[2, 2, 0, 0]} />;
              const dot = data.length === 1 ? { r: 4, fill: s.color, strokeWidth: 0 } : false;
              const stroke = { stroke: s.color, strokeWidth: s.quiet ? 1 : 2, dot, activeDot: s.quiet ? false : { r: 4, stroke: "var(--color-ground)", strokeWidth: 2 } };
              if (s.kind === "area") return <Area key={s.key} {...common} {...stroke} type="linear" fill={s.color} fillOpacity={0.1} />;
              return <Line key={s.key} {...common} {...stroke} type="linear" />;
            })}
          </ComposedChart>
        </ResponsiveContainer>
      )}
    </figure>
  );
}

/** Parts of a whole as ranked bars, each with its name and percentage. */
export function Shares({ label, items }: { label: string; items: { key: string | number; name: React.ReactNode; share: number; detail?: string }[] }) {
  return (
    <ul aria-label={label} className="space-y-2">
      {items.map((item) => (
        <li key={item.key} title={item.detail}>
          <span className="flex justify-between gap-4 text-sm">
            <span className="min-w-0 truncate">{item.name}</span>
            <span className="tabular-nums">{percent(item.share)}</span>
          </span>
          <span className="mt-1 block h-1.5 bg-line">
            <span className="block h-full bg-s1" style={{ width: `${Math.min(1, Math.max(0, item.share)) * 100}%` }} />
          </span>
        </li>
      ))}
    </ul>
  );
}
