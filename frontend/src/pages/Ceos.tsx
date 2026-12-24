import type { Schema } from "../api/client.ts";
import { useApi } from "../api/hooks.ts";
import { count, decimal, euros } from "../lib/format.ts";
import { CeoLink, CompanyLink, Meter, Signed, Status, WorldLink } from "../ui/bits.tsx";
import { Empty, Loaded, Page, Pane, Panes } from "../ui/layout.tsx";
import { Table, type Column } from "../ui/table.tsx";

type Row = Schema<"CeoSummary">;

/** A measured result from -1 to 1. */
export function Score({ value }: { value: number | null | undefined }) {
  const text = decimal(value, 2);
  const rounded = Number((value ?? 0).toFixed(2));
  const tone = rounded > 0 ? "text-up" : rounded < 0 ? "text-down" : "text-muted";
  return <span className={`tabular-nums ${tone}`}>{rounded > 0 ? `+${text}` : text}</span>;
}

const COLUMNS: Column<Row>[] = [
  {
    header: "CEO", sort: (c) => c.name, className: "sm:min-w-56",
    cell: (c) => (
      <>
        <CeoLink ceo={c} />
        <span className="narrow ml-3 hidden text-sm text-muted sm:inline">{c.archetype}</span>
      </>
    ),
  },
  { header: "Risk tolerance", cell: (c) => <Meter label="Risk tolerance" value={c.risk_tolerance} />, sort: (c) => c.risk_tolerance, numeric: true, className: "min-w-32" },
  { header: "Financial discipline", cell: (c) => <Meter label="Financial discipline" value={c.financial_discipline} />, sort: (c) => c.financial_discipline, numeric: true, className: "min-w-32" },
  { header: "Competitiveness", cell: (c) => <Meter label="Competitiveness" value={c.competitiveness} />, sort: (c) => c.competitiveness, numeric: true, className: "min-w-32" },
  { header: "Innovation", cell: (c) => <Meter label="Innovation" value={c.innovation} />, sort: (c) => c.innovation, numeric: true, className: "min-w-32" },
  { header: "Decisions", cell: (c) => count(c.decisions), sort: (c) => c.decisions, numeric: true },
  { header: "Average outcome", cell: (c) => <Score value={c.average_outcome} />, sort: (c) => c.average_outcome, numeric: true },
  { header: "Now", cell: (c) => <Status value={c.agent_status} />, sort: (c) => c.agent_status },
];

function CompanyState({ company }: { company: Schema<"CompanySummary"> }) {
  if (!company.established) return <p className="text-sm text-muted">Has not founded a company yet.</p>;
  if (company.closed_day !== null) {
    return (
      <p className="text-sm text-muted">
        <CompanyLink company={company} />{" "}
        {company.acquired_by ? <>was acquired by <CompanyLink company={company.acquired_by} /></> : "closed"} on day {company.closed_day}.
      </p>
    );
  }
  return (
    <div className="text-sm">
      <p className="flex flex-wrap justify-between gap-x-4">
        <CompanyLink company={company} />
        <Status value={company.status} />
      </p>
      <p className="narrow mt-1 flex flex-wrap gap-x-4 text-muted tabular-nums">
        <span>Valuation {euros(company.valuation)}</span>
        <span>
          Profit, 7 days <Signed value={company.profit_7d}>{euros(company.profit_7d)}</Signed>
        </span>
      </p>
    </div>
  );
}

function Profile({ ceo }: { ceo: Row }) {
  return (
    <article className="flex min-w-0 flex-col bg-ground px-4 py-4 md:px-6">
      <h3 className="text-lg font-semibold">
        <CeoLink ceo={ceo} />
      </h3>
      <p className="text-sm text-muted sm:hidden">{ceo.archetype}</p>
      <p className="mt-1 max-w-prose">{ceo.personality}</p>
      <p className="mt-1 mb-4 text-sm"><WorldLink show="ceo" id={ceo.id} /></p>
      <div className="mt-auto">
        <CompanyState company={ceo.company} />
      </div>
    </article>
  );
}

function thinkingNote(ceos: Row[]): string | undefined {
  const names = ceos.filter((c) => c.agent_status === "thinking").map((c) => c.name);
  return names.length ? `Deciding now: ${names.join(", ")}.` : undefined;
}

export function Ceos() {
  const ceos = useApi<Row[]>("hour", "/ceos");
  return (
    <Page title="CEOs" note={thinkingNote(ceos.data ?? [])}>
      <Panes>
        <Pane title="How bold, how careful" note="Traits run from 0 to 100 and never change. Outcomes run from −1 to 1. Sort by any column." flush>
          <Loaded query={ceos}>
            {(rows) => (
              <Table compact label="CEO traits and results" rows={rows} columns={COLUMNS} rowKey={(c) => c.id} initialSort={{ header: "Risk tolerance", descending: true }} />
            )}
          </Loaded>
        </Pane>
        {ceos.data && (
          <section className="bg-ground pt-4">
            <h2 className="mb-3 px-4 text-lg font-semibold md:px-6">Personalities and their companies</h2>
            {ceos.data.length === 0 && <div className="px-4 md:px-6"><Empty>There are no CEOs in this world.</Empty></div>}
            <div className="grid grid-cols-1 gap-px border-t border-line bg-line md:grid-cols-2 xl:grid-cols-3">
              {ceos.data.map((c) => <Profile key={c.id} ceo={c} />)}
            </div>
          </section>
        )}
      </Panes>
    </Page>
  );
}
