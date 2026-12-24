import { useState, type ReactNode } from "react";
import { useParams, useSearchParams } from "react-router";
import { ApiError, type Schema } from "../api/client.ts";
import { useApi, useFeed } from "../api/hooks.ts";
import { NONE, count, decimal, hour, euros, percent, price, relative, words } from "../lib/format.ts";
import { CeoLink, Change, Choice, CompanyLink, Meter, RangeChoice, Signed, Status, TextLink, WorldLink } from "../ui/bits.tsx";
import { SERIES, Shares, TimeChart } from "../ui/charts.tsx";
import { EventList } from "../ui/history.tsx";
import { Empty, Facts, Figures, LoadOlder, Loaded, Page, Pane, Panes } from "../ui/layout.tsx";
import { Table, type Column } from "../ui/table.tsx";
import { Closure, isClosed } from "./Companies.tsx";
import { OFFER } from "./Marketplace.tsx";

type Detail = Schema<"CompanyDetail">;
type Day = Schema<"FinanceDay">;
type Product = Schema<"ProductOut">;
type Employee = Schema<"EmployeeOut">;
type Payment = Schema<"TransactionOut">;

const TABS = [
  { value: "performance", label: "Performance" },
  { value: "financials", label: "Financials" },
  { value: "products", label: "Products" },
  { value: "operations", label: "Staff and supply" },
  { value: "partners", label: "Owners and partners" },
  { value: "activity", label: "Events and payments" },
] as const;
type Tab = (typeof TABS)[number]["value"];

interface Range {
  days: number;
  setDays: (days: number) => void;
}

const marketPath = (key: string) => `/marketplace?market=${encodeURIComponent(key)}`;
const useFinancials = (id: number, days: number) => useApi<Schema<"FinancialsOut">>("day", `/companies/${id}/financials`, { days });

/* Headline */

function Headline({ company: c }: { company: Detail }) {
  const week = useFinancials(c.id, 8);
  const closed = isClosed(c);
  const first = week.data?.days[0];
  const last = week.data?.days.at(-1);
  const span = first && last ? last.day - first.day : 0;
  const allTime = [
    { label: "Revenue, all time", value: euros(c.revenue_total) },
    { label: "Profit, all time", value: <Signed value={c.profit_total}>{euros(c.profit_total)}</Signed> },
  ];
  const running = [
    { label: "Cash", value: euros(c.cash) },
    { label: "Revenue, 7 days", value: euros(c.revenue_7d), detail: `${euros(c.revenue_total)} all time` },
    { label: "Profit, 7 days", value: <Signed value={c.profit_7d}>{euros(c.profit_7d)}</Signed>, detail: `${euros(c.profit_total)} all time` },
    { label: "Market share", value: percent(c.market_share), detail: "of the markets it sells in" },
    { label: "Staff", value: count(c.headcount) },
    { label: "Products on sale", value: count(c.active_products), detail: `${count(c.units_sold)} units sold` },
  ];
  return (
    <div className="grid gap-px border-t border-line bg-line xl:grid-cols-[17rem_1fr]">
      <div className="bg-ground px-4 py-3 md:px-6 xl:border-b xl:border-line">
        {closed ? (
          <>
            <p className="narrow text-sm text-muted">Status</p>
            <p className="mt-0.5 text-lg font-semibold"><Closure company={c} /></p>
          </>
        ) : (
          <>
            <p className="narrow text-sm text-muted">Valuation</p>
            <p className="wide text-2xl font-semibold">{euros(c.valuation)}</p>
            {first && last && span > 0 && (
              <p className="narrow text-sm text-muted">
                <Change value={relative(last.valuation, first.valuation)} /> in {span} {span === 1 ? "day" : "days"}
              </p>
            )}
          </>
        )}
      </div>
      <Figures columns={closed ? "grid-cols-2" : "grid-cols-2 sm:grid-cols-3 lg:grid-cols-6"} items={closed ? allTime : running} />
    </div>
  );
}

/* Performance */

function Chart({ title, note, days, series, format, axisFormat, zero, height, actions }: {
  title: string;
  note: string;
  days: Day[];
  series: { name: string; value: (day: Day) => number }[];
  format: (value: number) => string;
  axisFormat?: (value: number) => string;
  zero?: boolean;
  height?: number;
  actions?: ReactNode;
}) {
  return (
    <Pane title={title} note={note} actions={actions}>
      <TimeChart
        label={`${title} per day`}
        data={days.map((d) => ({ day: d.day, ...Object.fromEntries(series.map((s) => [s.name, s.value(d)])) }))}
        series={series.map((s, i) => ({ key: s.name, name: s.name, color: SERIES[i] ?? SERIES[0] }))}
        format={format}
        {...(axisFormat && { axisFormat })}
        {...(height && { height })}
        {...(zero && { zero })}
      />
    </Pane>
  );
}

function Profile({ company: c }: { company: Detail }) {
  const scores = [["Reputation", c.reputation], ["Awareness", c.awareness], ["Satisfaction", c.satisfaction], ["Innovation", c.innovation]] as const;
  const goals = c.goals.filter((g): g is string => typeof g === "string");
  return (
    <Pane title="Strategy">
      {c.strategy ? <p className="max-w-prose">{c.strategy}</p> : <Empty>No strategy has been set yet.</Empty>}
      {goals.length > 0 && (
        <>
          <h3 className="mt-4 font-semibold">Goals</h3>
          <ul className="mt-1 max-w-prose list-disc space-y-1 pl-4 marker:text-muted">
            {goals.map((goal) => <li key={goal}>{goal}</li>)}
          </ul>
        </>
      )}
      <h3 className="mt-4 font-semibold">Standing, 0 to 100</h3>
      <dl className="mt-1 space-y-1">
        {scores.map(([label, value]) => (
          <div key={label} className="grid grid-cols-[6rem_1fr] items-center gap-3">
            <dt className="text-muted">{label}</dt>
            <dd><Meter label={label} value={value} /></dd>
          </div>
        ))}
      </dl>
    </Pane>
  );
}

function Performance({ company, days, setDays }: { company: Detail } & Range) {
  const financials = useFinancials(company.id, days);
  const range = <RangeChoice value={days} onChange={setDays} />;
  if (!financials.data) {
    return (
      <Panes columns="xl:grid-cols-[1fr_26rem]">
        <Pane title="Valuation" actions={range}><Loaded query={financials}>{() => null}</Loaded></Pane>
        <Profile company={company} />
      </Panes>
    );
  }
  const rows = financials.data.days;
  return (
    <>
      <Panes columns="xl:grid-cols-[1fr_26rem]">
        <Chart title="Valuation" note="At the end of each day" days={rows} actions={range} height={290} format={euros}
          series={[{ name: "Valuation", value: (d) => Number(d.valuation) }]} />
        <Profile company={company} />
      </Panes>
      <Panes columns="lg:grid-cols-2 2xl:grid-cols-3">
        <Chart title="Revenue and net profit" note="Per day" days={rows} format={euros} zero
          series={[{ name: "Revenue", value: (d) => Number(d.revenue) }, { name: "Net profit", value: (d) => Number(d.net_profit) }]} />
        <Chart title="Cash" note="At the end of each day" days={rows} format={euros} zero
          series={[{ name: "Cash", value: (d) => Number(d.cash) }]} />
        <div className="grid min-w-0 bg-ground lg:max-2xl:col-span-2">
          <Chart title="Market share" note="Share of all spending, established brands included, in the markets where it sold that day" days={rows}
            format={percent} axisFormat={(v) => `${Number((v * 100).toFixed(1))}%`} zero series={[{ name: "Market share", value: (d) => d.market_share }]} />
        </div>
      </Panes>
    </>
  );
}

/* Financials */

interface Line {
  label: string;
  values: (number | null)[];
  total?: boolean;
}

function Statement({ label, columns, lines }: { label: string; columns: string[]; lines: Line[] }) {
  return (
    <table aria-label={label} className="w-full border-collapse">
      <thead>
        <tr className="narrow border-b border-line-strong text-right text-sm text-muted">
          <th scope="col" className="pb-1.5 text-left"><span className="sr-only">Item</span></th>
          {columns.map((column, i) => <th key={i} scope="col" className="pb-1.5 pl-4 align-bottom">{column}</th>)}
        </tr>
      </thead>
      <tbody>
        {lines.map((line) => (
          <tr key={line.label} className={`border-b ${line.total ? "border-line-strong font-semibold" : "border-line"}`}>
            <th scope="row" className={`py-1.5 text-left ${line.total ? "font-semibold" : "font-normal"}`}>{line.label}</th>
            {line.values.map((value, i) => (
              <td key={i} className="py-1.5 pl-4 text-right whitespace-nowrap tabular-nums">
                {line.total ? <Signed value={value}>{price(value)}</Signed> : price(value)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

type MoneyField = { [K in keyof Day]: Day[K] extends string ? K : never }[keyof Day];
type Amount = (field: MoneyField) => number;

const DIRECT_COSTS: [string, MoneyField][] = [
  ["Cost of goods", "cost_of_goods"], ["Wages", "wages"], ["Rent", "rent"], ["Marketing", "marketing"], ["Research", "research"],
  ["Other expenses", "other_expenses"],
];
const COSTS: [string, MoneyField][] = [...DIRECT_COSTS, ["Interest", "interest"], ["Taxes", "taxes"]];

const amountOn = (day: Day): Amount => (field) => Number(day[field]);
const amountOver = (days: Day[]): Amount => (field) => days.reduce((sum, d) => sum + Number(d[field]), 0);

const costLine = ([label, field]: [string, MoneyField], amounts: Amount[]): Line => ({ label, values: amounts.map((a) => 0 - a(field)) });

function incomeLines(amounts: Amount[]): Line[] {
  const operating = (a: Amount) => DIRECT_COSTS.reduce((left, [, field]) => left - a(field), a("revenue"));
  return [
    { label: "Revenue", values: amounts.map((a) => a("revenue")) },
    ...DIRECT_COSTS.map((cost) => costLine(cost, amounts)),
    { label: "Operating profit", values: amounts.map(operating), total: true },
    { label: "Other income", values: amounts.map((a) => a("other_income")) },
    costLine(["Interest", "interest"], amounts),
    costLine(["Taxes", "taxes"], amounts),
    { label: "Net profit", values: amounts.map((a) => a("net_profit")), total: true },
  ];
}

const BALANCE: [string, MoneyField, total?: boolean][] = [
  ["Cash", "cash"], ["Inventory", "inventory_value"], ["Investments", "investments_value"], ["Other assets", "other_assets"],
  ["Total assets", "total_assets", true], ["Loans", "loans"], ["Payables", "payables"],
  ["Total liabilities", "total_liabilities", true], ["Equity", "equity", true],
];

const LOANS: Column<Schema<"LoanOut">>[] = [
  { header: "Taken on", cell: (l) => `Day ${l.start_day}` },
  { header: "Borrowed", cell: (l) => euros(l.principal), numeric: true },
  { header: "Still owed", cell: (l) => euros(l.outstanding), numeric: true },
  { header: "Interest per day", cell: (l) => percent(Number(l.daily_rate), 2), numeric: true },
  { header: "Term, days", cell: (l) => count(l.term_days), numeric: true },
  { header: "Missed payments", cell: (l) => count(l.missed_payments), numeric: true },
  { header: "Status", cell: (l) => <Status value={l.status} /> },
];

function Costs({ days }: { days: Day[] }) {
  const amount = amountOver(days);
  const costs = COSTS.map(([label, field]) => ({ label, value: amount(field) })).filter((c) => c.value > 0).sort((a, b) => b.value - a.value);
  const total = costs.reduce((sum, c) => sum + c.value, 0);
  if (total === 0) return <Empty>No costs in this period.</Empty>;
  return (
    <Shares label="Costs by type" items={costs.map((c) => ({ key: c.label, name: `${c.label}, ${euros(c.value)}`, share: c.value / total }))} />
  );
}

function Statements({ company, financials, range }: { company: Detail; financials: Schema<"FinancialsOut">; range: ReactNode }) {
  const rows = financials.days;
  const first = rows[0];
  const last = rows.at(-1);
  if (!first || !last) return <Panes><Pane><Empty>There are no statements yet. The first one is drawn up when a virtual day closes.</Empty></Pane></Panes>;
  // Sampled days cannot be added up. Then only the all-time revenue and profit are known.
  const complete = financials.stride === 1;
  const income = incomeLines(complete ? [amountOn(last), amountOver(rows)] : [amountOn(last)]);
  if (!complete) {
    const known: Record<string, number> = { Revenue: Number(company.revenue_total), "Net profit": Number(company.profit_total) };
    for (const line of income) line.values.push(known[line.label] ?? null);
  }
  return (
    <Panes columns={complete ? "lg:grid-cols-2 xl:grid-cols-[1fr_1fr_20rem]" : "lg:grid-cols-2"}>
      <Pane title="Income statement" actions={range} {...(!complete && { note: "Costs per type are only totalled for ranges up to 1 year." })}>
        <Statement label="Income statement" columns={[`Day ${last.day}`, complete ? `Days ${first.day} to ${last.day}` : "All time"]} lines={income} />
      </Pane>
      <Pane title="Balance sheet">
        <Statement
          label="Balance sheet" columns={[`End of day ${last.day}`, `End of day ${first.day}`]}
          lines={BALANCE.map(([label, field, total = false]) => ({ label, total, values: [Number(last[field]), Number(first[field])] }))}
        />
      </Pane>
      {complete && (
        <Pane title="Where the money went" note={`Share of all costs, days ${first.day} to ${last.day}`} className="lg:max-xl:col-span-2">
          <Costs days={rows} />
        </Pane>
      )}
    </Panes>
  );
}

function Financials({ company, days, setDays }: { company: Detail } & Range) {
  const financials = useFinancials(company.id, days);
  return (
    <>
      {financials.data
        ? <Statements company={company} financials={financials.data} range={<RangeChoice value={days} onChange={setDays} />} />
        : <Panes><Pane><Loaded query={financials}>{() => null}</Loaded></Pane></Panes>}
      <Panes>
        <Pane title="Loans" flush={company.loans.length > 0} {...(company.days_in_arrears > 0 && { note: `Behind on payments for ${company.days_in_arrears} days` })}>
          {company.loans.length > 0 ? <Table label="Loans" rows={company.loans} columns={LOANS} rowKey={(l) => l.id} /> : <Empty>This company has never borrowed from the bank.</Empty>}
        </Pane>
      </Panes>
    </>
  );
}

/* Products */

const OWN_PRODUCT: Column<Product> = {
  header: "Product", sort: (p) => p.name, className: "min-w-48",
  cell: (p) => (
    <>
      {p.name}
      <span className="block text-sm text-muted">
        {words(p.tier)}, <TextLink to={marketPath(p.market.key)}>{p.market.name}</TextLink>
      </span>
    </>
  ),
};
const MISSED: Column<Product> = { header: "Missed sales today", cell: (p) => count(p.unmet_demand), sort: (p) => p.unmet_demand, numeric: true, className: "min-w-24" };
const LAUNCHED: Column<Product> = { header: "Launched", cell: (p) => `Day ${p.launched_day}`, sort: (p) => p.launched_day, numeric: true, className: "min-w-20" };
const ON_SALE = [OWN_PRODUCT, ...OFFER, MISSED, LAUNCHED];
const WITHDRAWN = [OWN_PRODUCT, ...OFFER.filter((c) => c.header !== "Sold today"), LAUNCHED];

function MarketShares({ company }: { company: Detail }) {
  const markets = useApi<Schema<"MarketOut">[]>("day", "/economy/markets");
  return (
    <Pane title="Share per market" note="Of what companies sold in the last 7 days, established brands left out">
      <Loaded query={markets}>
        {(all) => {
          const items = all.flatMap((m) => {
            const own = m.shares.find((s) => s.company.id === company.id);
            return own ? [{ key: m.id, name: <TextLink to={marketPath(m.key)}>{m.name}</TextLink>, share: own.share, detail: `${euros(own.revenue)} from ${count(own.units)} units` }] : [];
          });
          return items.length > 0 ? <Shares label="Share per market" items={items.sort((a, b) => b.share - a.share)} /> : <Empty>It sold nothing in the last 7 days.</Empty>;
        }}
      </Loaded>
    </Pane>
  );
}

function Products({ company }: { company: Detail }) {
  const products = useApi<Product[]>("hour", `/companies/${company.id}/products`);
  const table = (title: string, rows: Product[], columns: Column<Product>[], empty: string) => (
    <Pane title={title} flush={rows.length > 0}>
      {rows.length > 0
        ? <Table label={title} rows={rows} columns={columns} rowKey={(p) => p.id} initialSort={{ header: "Sold, all time", descending: true }} />
        : <Empty>{empty}</Empty>}
    </Pane>
  );
  if (!products.data) return <Panes><Pane><Loaded query={products}>{() => null}</Loaded></Pane></Panes>;
  const old = products.data.filter((p) => p.status !== "active");
  return (
    <>
      <Panes>{table("On sale", products.data.filter((p) => p.status === "active"), ON_SALE, "This company has nothing on sale.")}</Panes>
      <Panes columns="xl:grid-cols-[20rem_1fr]">
        <MarketShares company={company} />
        {table("Discontinued", old, WITHDRAWN, "No product has been discontinued.")}
      </Panes>
    </>
  );
}

/* Staff and supply */

interface Role {
  role: string;
  people: Employee[];
}
const average = (people: Employee[], value: (e: Employee) => number) => people.reduce((sum, e) => sum + value(e), 0) / people.length;
const roleOf = (e: Employee) => (e.role ? words(e.role) : "No role");

const ROLES: Column<Role>[] = [
  { header: "Role", cell: (r) => r.role },
  { header: "People", cell: (r) => count(r.people.length), numeric: true },
  { header: "Average skill", cell: (r) => decimal(average(r.people, (e) => e.skill), 0), numeric: true },
  { header: "Wages per day", cell: (r) => price(r.people.reduce((sum, e) => sum + Number(e.salary), 0)), numeric: true },
];
const PEOPLE: Column<Employee>[] = [
  { header: "Name", cell: (e) => e.name, sort: (e) => e.name, className: "min-w-28" },
  { header: "Role", cell: roleOf, sort: roleOf },
  { header: "Skill, 0 to 100", cell: (e) => <Meter label="Skill" value={e.skill} />, sort: (e) => e.skill, numeric: true, className: "min-w-28" },
  { header: "Productivity", cell: (e) => percent(e.productivity, 0), sort: (e) => e.productivity, numeric: true },
  { header: "Wage per day", cell: (e) => price(e.salary), sort: (e) => Number(e.salary), numeric: true, className: "min-w-28" },
  { header: "Hired", cell: (e) => (e.hired_day === null ? NONE : `Day ${e.hired_day}`), sort: (e) => e.hired_day, numeric: true, className: "min-w-20" },
];

function Staff({ company }: { company: Detail }) {
  const employees = useApi<Employee[]>("hour", `/companies/${company.id}/employees`);
  if (!employees.data) return <Pane title="Staff"><Loaded query={employees}>{() => null}</Loaded></Pane>;
  if (employees.data.length === 0) return <Pane title="Staff"><Empty>Nobody works here{isClosed(company) ? " any more" : " at the moment"}.</Empty></Pane>;
  const roles = [...new Set(employees.data.map(roleOf))].map((role) => ({ role, people: employees.data.filter((e) => roleOf(e) === role) }));
  return (
    <>
      <Pane title="Staff by role" flush><Table label="Staff by role" rows={roles} columns={ROLES} rowKey={(r) => r.role} /></Pane>
      <Pane title="People" flush>
        <Table label="People" rows={employees.data} columns={PEOPLE} rowKey={(e) => e.id} initialSort={{ header: "Wage per day", descending: true }} />
      </Pane>
    </>
  );
}

const PREMISES: Column<Schema<"PropertyOut">>[] = [
  { header: "Address", cell: (p) => p.name, className: "min-w-52" },
  { header: "Type", cell: (p) => words(p.kind) },
  { header: "Region", cell: (p) => p.region, className: "min-w-32" },
  { header: "Workplaces", cell: (p) => (p.capacity > 0 ? count(p.capacity) : "None"), numeric: true },
  { header: "Rent per day", cell: (p) => price(p.daily_rent), numeric: true, className: "min-w-28" },
  { header: "Since", cell: (p) => (p.leased_day === null ? NONE : `Day ${p.leased_day}`), numeric: true, className: "min-w-20" },
];
const CONTRACTS: Column<Schema<"ContractOut">>[] = [
  { header: "Supplier", cell: (c) => c.supplier },
  { header: "Material", cell: (c) => c.resource },
  { header: "Discount", cell: (c) => `${decimal(c.discount_pct)}%`, numeric: true },
  { header: "Units per day", cell: (c) => count(c.daily_volume), numeric: true },
  { header: "Runs", cell: (c) => `Day ${c.start_day} to ${c.end_day}`, numeric: true },
];

function Operations({ company: c }: { company: Detail }) {
  return (
    <>
      <Panes columns="xl:grid-cols-[1fr_2fr] xl:[&>:only-child]:col-span-2"><Staff company={c} /></Panes>
      <Panes>
        <Pane title="Premises" flush={c.properties.length > 0} {...(c.regions.length > 0 && { note: `Sells in ${c.regions.map((r) => r.name).join(", ")}` })}>
          {c.properties.length > 0 ? <Table label="Premises" rows={c.properties} columns={PREMISES} rowKey={(p) => p.id} /> : <Empty>It rents no premises.</Empty>}
        </Pane>
      </Panes>
      <Panes columns="xl:grid-cols-[2fr_1fr]">
        <Pane title="Supplier contracts" flush={c.contracts.length > 0}>
          {c.contracts.length > 0
            ? <Table label="Supplier contracts" rows={c.contracts} columns={CONTRACTS} rowKey={(x) => `${x.supplier}-${x.start_day}`} />
            : <Empty>No contracts are running. Without one, materials are bought at the daily price.</Empty>}
        </Pane>
        <Pane title="Materials in stock">
          {c.materials.length > 0
            ? <Facts items={c.materials.map((m) => [m.resource, `${count(m.quantity)} units, cost ${euros(m.total_cost)}`])} />
            : <Empty>No raw materials in stock.</Empty>}
        </Pane>
      </Panes>
    </>
  );
}

/* Owners and partners */

function Owners({ company: c }: { company: Detail }) {
  if (c.shareholders.length === 0) return <Empty>{isClosed(c) ? "Nobody holds shares since it closed." : "No shares have been issued yet."}</Empty>;
  return (
    <Shares
      label="Owners"
      items={c.shareholders.map((s, i) => {
        const holder = c.relationships.find((r) => r.company.id === s.company_id)?.company;
        return { key: i, name: holder ? <CompanyLink company={holder} /> : `${s.holder}, ${s.kind}`, share: s.percentage, detail: `${count(s.shares)} shares` };
      })}
    />
  );
}

const DEALS: Column<Schema<"InvestmentOut">>[] = [
  { header: "Day", cell: (i) => i.day },
  { header: "Investor", cell: (i) => <CompanyLink company={i.investor} />, className: "min-w-36" },
  { header: "In", cell: (i) => <CompanyLink company={i.target} />, className: "min-w-36" },
  { header: "Type", cell: (i) => words(i.kind) },
  { header: "Paid", cell: (i) => euros(i.amount), numeric: true, className: "min-w-20" },
  { header: "Shares", cell: (i) => count(i.shares), numeric: true },
  { header: "Book value", cell: (i) => euros(i.book_value), numeric: true, className: "min-w-28" },
];
const PARTNERSHIPS: Column<Schema<"PartnershipOut">>[] = [
  { header: "Partner", cell: (p) => <CompanyLink company={p.partner} /> },
  { header: "Type", cell: (p) => words(p.kind) },
  { header: "Runs", cell: (p) => `Day ${p.start_day} to ${p.end_day}`, numeric: true },
];

function Partners({ company: c }: { company: Detail }) {
  return (
    <Panes columns="xl:grid-cols-[24rem_1fr]">
      <Pane title="Owners" {...(c.shareholders.length > 0 && { note: `${count(c.shares_outstanding)} shares` })}><Owners company={c} /></Pane>
      <Pane title="Investments and takeovers" flush={c.investments.length > 0}>
        {c.investments.length > 0
          ? <Table label="Investments and takeovers" rows={c.investments} columns={DEALS} rowKey={(i) => i.id} />
          : <Empty>It has not invested in another company, and no company has invested in it.</Empty>}
      </Pane>
      <Pane title="Trust in other companies" note="0 to 100, shared by both sides. Every pair starts at 50.">
        {c.relationships.length > 0 ? (
          <dl className="space-y-1.5">
            {c.relationships.map((r) => (
              <div key={r.company.id} className="grid grid-cols-[10rem_1fr] items-center gap-3">
                <dt className="truncate"><CompanyLink company={r.company} /></dt>
                <dd><Meter label={`Trust with ${r.company.name}`} value={r.trust} /></dd>
              </div>
            ))}
          </dl>
        ) : (
          <Empty>It has not dealt with another company yet.</Empty>
        )}
      </Pane>
      <Pane title="Partnerships" flush={c.partnerships.length > 0}>
        {c.partnerships.length > 0
          ? <Table label="Partnerships" rows={c.partnerships} columns={PARTNERSHIPS} rowKey={(p) => `${p.partner.id}-${p.kind}-${p.start_day}`} />
          : <Empty>No partnerships are running.</Empty>}
      </Pane>
    </Panes>
  );
}

/* Events and payments */

const KINDS = [
  { value: "", label: "All" },
  { value: "sale", label: "Sales" },
  { value: "materials", label: "Materials" },
  { value: "wages", label: "Wages" },
  { value: "rent", label: "Rent" },
  { value: "marketing", label: "Marketing" },
];

/** A payment names legal entities. When only one side is a company, that side is this company. */
function paymentColumns(company: Detail): Column<Payment>[] {
  const side = (name: string, kind: string, otherKind: string) => (kind === "company" && otherKind !== "company" ? <span className="text-muted">{company.name}</span> : name);
  return [
    { header: "Time", cell: (t) => <>Day {t.day}, {hour(t.tick % 24)}</>, className: "whitespace-nowrap text-muted tabular-nums" },
    {
      header: "For", className: "min-w-36",
      cell: (t) => (
        <>
          {words(t.kind)}
          {t.product && <span className="block text-sm text-muted">{t.quantity !== null && t.quantity > 1 && `${count(t.quantity)} of `}{t.product}</span>}
        </>
      ),
    },
    { header: "Paid by", cell: (t) => side(t.payer, t.payer_kind, t.payee_kind), className: "min-w-28" },
    { header: "Paid to", cell: (t) => side(t.payee, t.payee_kind, t.payer_kind), className: "min-w-28" },
    { header: "Amount", cell: (t) => price(t.amount), numeric: true },
  ];
}

function Activity({ company }: { company: Detail }) {
  const [kind, setKind] = useState("");
  const events = useFeed<Schema<"EventOut">>("hour", "/events", { company_id: company.id, limit: 20 });
  const payments = useFeed<Payment>("hour", "/transactions", { company_id: company.id, limit: 25, kind });
  const other = (ref: Schema<"Ref"> | null) => (ref?.id === company.id ? null : ref);
  return (
    <Panes columns="xl:grid-cols-2">
      <Pane title="Events">
        <Loaded query={events}>
          {() => events.items.length > 0
            ? <EventList detailed events={events.items.map((e) => ({ ...e, company: other(e.company), other_company: other(e.other_company) }))} />
            : <Empty>Nothing has happened at this company yet.</Empty>}
        </Loaded>
        <LoadOlder feed={events} />
      </Pane>
      <Pane title="Payments" actions={<Choice label="Kind of payment" value={kind} options={KINDS} onChange={setKind} />} flush>
        <Loaded query={payments}>
          {() => payments.items.length > 0
            ? <Table compact label="Payments" rows={payments.items} columns={paymentColumns(company)} rowKey={(t) => t.id} />
            : <div className="px-4 md:px-6"><Empty>There are no payments of this kind.</Empty></div>}
        </Loaded>
        <div className="px-4 md:px-6"><LoadOlder feed={payments} /></div>
      </Pane>
    </Panes>
  );
}

/* Page */

function Introduction({ company: c }: { company: Detail }) {
  return (
    <>
      {c.mission && <p>{c.mission}</p>}
      <p className="mt-1 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm">
        <span className="text-ink"><Status value={c.established ? c.status : "waiting"} {...(!c.established && { label: "Not founded" })} /></span>
        <span>{isClosed(c) ? "Was run by" : "Run by"} <CeoLink ceo={c.ceo} /></span>
        {c.home_region && <span>Based in {c.home_region.city}, {c.home_region.name}</span>}
        {c.focus_market && <span>Focus on <TextLink to={marketPath(c.focus_market.key)}>{c.focus_market.name}</TextLink></span>}
        {c.founded_day !== null && <span>Founded on day {c.founded_day}</span>}
      </p>
    </>
  );
}

function Profiled({ company }: { company: Detail }) {
  const [params, setParams] = useSearchParams();
  const [days, setDays] = useState(90);
  const tab: Tab = TABS.find((t) => t.value === params.get("tab"))?.value ?? "performance";
  if (!company.established) {
    return (
      <Page title={company.name} note={<Introduction company={company} />}>
        <Panes>
          <Pane>
            <Empty>{company.ceo.name} has not founded this business yet. It has {euros(company.cash)} to start with. Figures appear here once it opens.</Empty>
          </Pane>
        </Panes>
      </Page>
    );
  }
  return (
    <Page title={company.name} note={<Introduction company={company} />} actions={<WorldLink show="company" id={company.id} />}>
      <Headline company={company} />
      <div className="border-b border-line px-4 pt-3 pb-2 md:px-6">
        <Choice label="Section" value={tab} options={[...TABS]} onChange={(value) => setParams({ tab: value }, { replace: true })} />
      </div>
      {tab === "performance" && <Performance company={company} days={days} setDays={setDays} />}
      {tab === "financials" && <Financials company={company} days={days} setDays={setDays} />}
      {tab === "products" && <Products company={company} />}
      {tab === "operations" && <Operations company={company} />}
      {tab === "partners" && <Partners company={company} />}
      {tab === "activity" && <Activity company={company} />}
    </Page>
  );
}

function CompanyPage({ id }: { id: string }) {
  const company = useApi<Detail>("hour", `/companies/${encodeURIComponent(id)}`);
  if (company.data) return <Profiled company={company.data} />;
  const missing = company.error instanceof ApiError && [404, 422].includes(company.error.status);
  if (missing) {
    return <Page title="Company not found" note={<>There is no company with this address. <TextLink to="/companies">See all companies</TextLink></>}>{null}</Page>;
  }
  return <Page title="Company"><Panes><Pane><Loaded query={company}>{() => null}</Loaded></Pane></Panes></Page>;
}

export function Company() {
  const { id = "" } = useParams();
  // A new company starts fresh, so the previous one's figures never show under its name.
  return <CompanyPage key={id} id={id} />;
}
