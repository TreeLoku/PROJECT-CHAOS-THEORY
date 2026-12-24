import { useState } from "react";
import type { Schema } from "../api/client.ts";
import { useApi } from "../api/hooks.ts";
import { euros, percent } from "../lib/format.ts";
import { CeoLink, CompanyLink, Meter, RangeChoice, Signed, Status } from "../ui/bits.tsx";
import { REST, SERIES, TimeChart, type Point } from "../ui/charts.tsx";
import { Loaded, Page, Pane, Panes } from "../ui/layout.tsx";
import { Table, type Column } from "../ui/table.tsx";

type Row = Schema<"LeaderboardRow">;

const COLUMNS: Column<Row>[] = [
  { header: "Rank", cell: (_, index) => index + 1, className: "w-12 text-muted tabular-nums" },
  {
    header: "Company", sort: (r) => r.company.name,
    cell: (r) => (
      <>
        <CompanyLink company={r.company} />
        <span className="block text-sm text-muted">
          <CeoLink ceo={r.ceo} />
          {r.company.status !== "active" && <span className="ml-3"><Status value={r.company.status} /></span>}
        </span>
      </>
    ),
  },
  { header: "Valuation", cell: (r) => euros(r.valuation), sort: (r) => Number(r.valuation), numeric: true },
  { header: "Net worth", cell: (r) => <Signed value={r.net_worth}>{euros(r.net_worth)}</Signed>, sort: (r) => Number(r.net_worth), numeric: true },
  { header: "Profit, 7 days", cell: (r) => <Signed value={r.profit_7d}>{euros(r.profit_7d)}</Signed>, sort: (r) => Number(r.profit_7d), numeric: true },
  { header: "Margin, 7 days", cell: (r) => <Signed value={r.margin_7d}>{percent(r.margin_7d)}</Signed>, sort: (r) => r.margin_7d, numeric: true },
  { header: "Market share", cell: (r) => percent(r.market_share), sort: (r) => r.market_share, numeric: true },
  { header: "Satisfaction", cell: (r) => <Meter label="Customer satisfaction" value={r.satisfaction} />, sort: (r) => r.satisfaction, numeric: true },
  { header: "Innovation", cell: (r) => <Meter label="Innovation" value={r.innovation} />, sort: (r) => r.innovation, numeric: true },
  { header: "Stability", cell: (r) => <Meter label="Financial stability" value={r.stability} />, sort: (r) => r.stability, numeric: true },
];

/** One point per day with every company's valuation as its own key. */
export function valuationPoints(points: Schema<"CompanyPoint">[]): Point[] {
  const days = new Map<number, Point>();
  for (const p of points) {
    const point = days.get(p.day) ?? { day: p.day };
    point[p.company_id] = Number(p.valuation);
    days.set(p.day, point);
  }
  return [...days.values()];
}

/** The colour stays with the company while it is picked, whatever else is added or removed. */
type Slots = (number | null)[];

export function togglePick(slots: Slots, id: number): Slots {
  if (slots.includes(id)) return slots.map((s) => (s === id ? null : s));
  const free = slots.indexOf(null);
  return free === -1 ? slots : slots.map((s, i) => (i === free ? id : s));
}

function Race({ rows }: { rows: Row[] }) {
  const [days, setDays] = useState(90);
  const [picked, setPicked] = useState<Slots | null>(null);
  const history = useApi<Schema<"CompanyHistoryOut">>("day", "/companies/history", { days });
  const slots = picked ?? [0, 1, 2].map((i) => rows[i]?.company.id ?? null).concat(null);
  const full = !slots.includes(null);
  // Picked companies are drawn last, on top of the grey ones.
  const ordered = rows.toSorted((a, b) => Number(slots.includes(a.company.id)) - Number(slots.includes(b.company.id)));

  return (
    <Pane title="Valuation over time" note="Pick up to four companies to compare. The others stay grey." actions={<RangeChoice value={days} onChange={setDays} />}>
      <Loaded query={history}>
        {(data) => (
          <TimeChart
            label="Company valuations per day"
            data={valuationPoints(data.points)}
            series={ordered.map((r) => {
              const slot = slots.indexOf(r.company.id);
              return { key: String(r.company.id), name: r.company.name, color: SERIES[slot] ?? REST, quiet: slot === -1 };
            })}
            format={euros}
            height={300}
          />
        )}
      </Loaded>
      <div role="group" aria-label="Companies to compare" className="mt-4 flex flex-wrap gap-2">
        {rows.map((r) => {
          const slot = slots.indexOf(r.company.id);
          return (
            <button
              key={r.company.id}
              type="button"
              aria-pressed={slot !== -1}
              disabled={full && slot === -1}
              onClick={() => setPicked(togglePick(slots, r.company.id))}
              className="flex h-8 items-center gap-2 rounded-xs border border-line px-2.5 text-sm text-muted hover:text-ink disabled:cursor-not-allowed disabled:opacity-45 aria-pressed:border-line-strong aria-pressed:bg-raised aria-pressed:text-ink"
            >
              <span aria-hidden className="h-0.5 w-3" style={{ background: SERIES[slot] ?? REST }} />
              {r.company.name}
            </button>
          );
        })}
      </div>
    </Pane>
  );
}

export function Leaderboard() {
  const board = useApi<Schema<"LeaderboardOut">>("hour", "/leaderboard");
  return (
    <Page
      title="Leaderboard"
      note="Sort by any column to rank on it. Net worth is what a company owns minus what it owes. Stability is half two weeks of cash cover, half ownership of its assets."
    >
      <Panes>
        <Pane flush>
          <Loaded query={board}>
            {(data) => (
              <Table label="Company ranking" rows={data.rows} columns={COLUMNS} rowKey={(r) => r.company.id} initialSort={{ header: "Valuation", descending: true }} />
            )}
          </Loaded>
        </Pane>
        {board.data && <Race rows={board.data.rows} />}
      </Panes>
    </Page>
  );
}
