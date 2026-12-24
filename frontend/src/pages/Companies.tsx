import { useState } from "react";
import type { Schema } from "../api/client.ts";
import { useCompanies } from "../api/hooks.ts";
import { count, ncr, percent, words } from "../lib/format.ts";
import { CeoLink, Choice, CompanyLink, Signed, Status, TextLink } from "../ui/bits.tsx";
import { Empty, Loaded, Page, Pane, Panes } from "../ui/layout.tsx";
import { Table, type Column } from "../ui/table.tsx";

type Summary = Schema<"CompanySummary">;

const ORDERS = {
  valuation: { label: "Valuation", key: (c: Summary) => Number(c.valuation) },
  cash: { label: "Cash", key: (c: Summary) => Number(c.cash) },
  revenue: { label: "Revenue", key: (c: Summary) => Number(c.revenue_7d) },
  profit: { label: "Profit", key: (c: Summary) => Number(c.profit_7d) },
  staff: { label: "Staff", key: (c: Summary) => c.headcount },
  products: { label: "Products", key: (c: Summary) => c.active_products },
} as const;
type Order = keyof typeof ORDERS;

export const isClosed = (c: Pick<Summary, "status">) => c.status === "bankrupt" || c.status === "acquired";

/** How and when a company ended. */
export function Closure({ company }: { company: Summary }) {
  const day = company.closed_day === null ? "" : ` on day ${company.closed_day}`;
  if (company.acquired_by) return <>Acquired by <CompanyLink company={company.acquired_by} />{day}</>;
  return <>{words(company.status)}{day}</>;
}

function Business({ company: c, largest }: { company: Summary; largest: number }) {
  const figures = [
    ["Cash", ncr(c.cash)],
    ["Revenue, 7 days", ncr(c.revenue_7d)],
    ["Profit, 7 days", <Signed value={c.profit_7d}>{ncr(c.profit_7d)}</Signed>],
    ["Staff", count(c.headcount)],
    ["Products on sale", count(c.active_products)],
    ["Market share", percent(c.market_share)],
  ] as const;
  return (
    <li className="-mb-px flex min-w-0 flex-col border-r border-b border-line px-4 py-5 md:px-6">
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="min-w-0 text-lg font-semibold"><CompanyLink company={c} /></h2>
        <span className="text-sm"><Status value={c.status} /></span>
      </div>
      <p className="text-sm text-muted">
        Run by <CeoLink ceo={c.ceo} />
        {c.home_region && <> from {c.home_region.name}</>}
      </p>
      <p className="mt-2 max-w-prose">{c.mission}</p>
      {c.focus_market && (
        <p className="mt-1 text-sm text-muted">
          Focus market: <TextLink to={`/marketplace?market=${encodeURIComponent(c.focus_market.key)}`}>{c.focus_market.name}</TextLink>
        </p>
      )}
      <dl className="mt-auto pt-4">
        <dt className="narrow text-sm text-muted">Valuation, NCR</dt>
        <dd>
          <span className="text-xl font-semibold tabular-nums">{ncr(c.valuation)}</span>
          <span aria-hidden className="mt-1 block h-1 bg-line">
            <span className="block h-full bg-ink/70" style={{ width: `${largest > 0 ? (Number(c.valuation) / largest) * 100 : 0}%` }} />
          </span>
        </dd>
      </dl>
      <dl className="mt-3 grid grid-cols-3 gap-x-4 gap-y-2">
        {figures.map(([label, value]) => (
          <div key={label}>
            <dt className="narrow text-sm text-muted">{label}</dt>
            <dd className="tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </li>
  );
}

const CLOSED: Column<Summary>[] = [
  {
    header: "Company", className: "min-w-56",
    cell: (c) => (
      <>
        <CompanyLink company={c} />
        <span className="block max-w-prose text-sm text-muted">{c.mission}</span>
      </>
    ),
  },
  { header: "What happened", cell: (c) => <Closure company={c} />, className: "min-w-44" },
  { header: "Run by", cell: (c) => <CeoLink ceo={c.ceo} /> },
  { header: "In business", cell: (c) => `Day ${count(c.founded_day)} to ${count(c.closed_day)}`, className: "whitespace-nowrap" },
  { header: "Revenue, all time", cell: (c) => ncr(c.revenue_total), numeric: true },
  { header: "Profit, all time", cell: (c) => <Signed value={c.profit_total}>{ncr(c.profit_total)}</Signed>, numeric: true },
];

const WAITING: Column<Summary>[] = [
  { header: "Company", cell: (c) => <CompanyLink company={c} /> },
  { header: "CEO", cell: (c) => <CeoLink ceo={c.ceo} /> },
  { header: "Status", cell: () => <Status value="waiting" label="Not founded" /> },
  { header: "Cash to start with, NCR", cell: (c) => ncr(c.cash), numeric: true },
];

function Directory({ companies, order }: { companies: Summary[]; order: Order }) {
  const waiting = companies.filter((c) => !c.established);
  const closed = companies.filter((c) => c.established && isClosed(c));
  const { key } = ORDERS[order];
  const open = companies.filter((c) => c.established && !isClosed(c)).toSorted((a, b) => key(b) - key(a));
  const largest = Math.max(0, ...open.map((c) => Number(c.valuation)));
  return (
    <>
      {open.length > 0 ? (
        <ul className="grid grid-cols-1 overflow-hidden border-y border-line md:grid-cols-2 xl:grid-cols-3">
          {open.map((c) => <Business key={c.id} company={c} largest={largest} />)}
        </ul>
      ) : (
        <Panes><Pane><Empty>No company is in business.</Empty></Pane></Panes>
      )}
      {(waiting.length > 0 || closed.length > 0) && (
        <Panes>
          {waiting.length > 0 && (
            <Pane title="Not founded yet" note="The CEO has the starting money but has not opened the business." flush>
              <Table label="Companies that are not founded yet" rows={waiting} columns={WAITING} rowKey={(c) => c.id} />
            </Pane>
          )}
          {closed.length > 0 && (
            <Pane title="No longer in business" flush>
              <Table label="Closed companies" rows={closed} columns={CLOSED} rowKey={(c) => c.id} />
            </Pane>
          )}
        </Panes>
      )}
    </>
  );
}

export function Companies() {
  const [order, setOrder] = useState<Order>("valuation");
  const companies = useCompanies();
  const active = companies.data?.filter((c) => c.established && !isClosed(c)).length;
  return (
    <Page
      title="Companies"
      note={companies.data && `${active} of ${companies.data.length} companies are in business. Amounts are in NCR.`}
      actions={
        <div className="flex flex-wrap items-baseline gap-x-4 text-sm">
          <span className="text-muted">Highest first</span>
          <Choice label="Order by" value={order} onChange={setOrder}
            options={(Object.keys(ORDERS) as Order[]).map((value) => ({ value, label: ORDERS[value].label }))} />
        </div>
      }
    >
      {companies.data ? <Directory companies={companies.data} order={order} /> : (
        <Panes><Pane><Loaded query={companies}>{() => null}</Loaded></Pane></Panes>
      )}
    </Page>
  );
}
