import { useState } from "react";
import type { Schema } from "../api/client.ts";
import { useApi } from "../api/hooks.ts";
import { change, count, decimal, ncr, percent, price, relative } from "../lib/format.ts";
import { Change, Choice, CompanyLink, Meter, RangeChoice } from "../ui/bits.tsx";
import { SERIES, Shares, TimeChart, type Point, type Series } from "../ui/charts.tsx";
import { Empty, Facts, Figures, Loaded, Page, Pane, Panes } from "../ui/layout.tsx";
import { Table, type Column } from "../ui/table.tsx";

type Snapshot = Schema<"SnapshotOut">;
type Market = Schema<"MarketOut">;
type Resource = Schema<"ResourceOut">;
type Region = Schema<"RegionOut">;

/** Growth and inflation compare with seven days earlier. Before day 8 the API stores a zero in their place. */
const weekly = (day: number, value: number) => (day > 7 ? value : null);

const otherCash = (s: Snapshot) => Number(s.money_supply) - Number(s.household_cash) - Number(s.company_cash) - Number(s.government_cash);

const points = (days: Snapshot[], read: (s: Snapshot) => Record<string, number | null>): Point[] =>
  days.map((s) => ({ ...read(s), day: s.day }));

function Output({ latest, previous, days }: { latest: Snapshot | null; previous: Snapshot | null; days: Snapshot[] }) {
  return (
    <Pane title="Economic output per day" note="Everything households spend, plus the wages the government pays. NCR.">
      {latest && (
        <p className="mb-2 flex flex-wrap items-baseline gap-x-3">
          <span className="wide text-3xl leading-none font-semibold">{ncr(latest.gdp)}</span>
          <span className="text-muted">
            on day {latest.day}
            {previous && <>, <Change value={relative(latest.gdp, previous.gdp)} /> on the day before</>}
          </span>
        </p>
      )}
      <TimeChart
        label="Economic output per day"
        data={points(days, (s) => ({ gdp: Number(s.gdp) }))}
        series={[{ key: "gdp", name: "Output, NCR", color: SERIES[0] }]}
        format={ncr}
        height={250}
      />
    </Pane>
  );
}

function Holders({ latest }: { latest: Snapshot | null }) {
  if (!latest) return <Pane title="Who holds the money"><Empty>Known once the first virtual day closes.</Empty></Pane>;
  const supply = Number(latest.money_supply);
  const holders = [
    { name: "Households", cash: Number(latest.household_cash) },
    { name: "Companies", cash: Number(latest.company_cash) },
    { name: "Government", cash: Number(latest.government_cash) },
    { name: "Everyone else", cash: otherCash(latest) },
  ];
  return (
    <Pane title="Who holds the money" note={`Cash at the close of day ${latest.day}`}>
      <Shares label="Cash by holder" items={holders.map((h) => ({ key: h.name, name: `${h.name}, ${ncr(h.cash)} NCR`, share: h.cash / supply }))} />
      <div className="mt-5">
        <Facts
          items={[
            ["Total supply, NCR", count(supply)],
            ["Company loans outstanding, NCR", ncr(latest.outstanding_loans)],
          ]}
        />
      </div>
      <p className="mt-3 text-sm text-muted">The total supply is constant. Everyone else means the incumbents, suppliers, founders and the Bank of Novara.</p>
    </Pane>
  );
}

function Headline({ latest, previous }: { latest: Snapshot; previous: Snapshot | null }) {
  const before = (key: "consumer_spending" | "transactions" | "confidence" | "average_wage") =>
    previous ? <><Change value={relative(latest[key], previous[key])} /> on the day before</> : undefined;
  return (
    <Figures
      columns="grid-cols-2 lg:grid-cols-4"
      items={[
        { label: "Growth, 7 days", value: <Change value={weekly(latest.day, latest.growth)} />, detail: latest.day > 7 ? "economic output" : "known from day 8" },
        { label: "Inflation, 7 days", value: percent(weekly(latest.day, latest.inflation)), detail: <>price index {decimal(latest.price_index)}</> },
        { label: "Unemployment", value: percent(latest.unemployment), detail: "of all workers" },
        { label: "Consumer confidence", value: decimal(latest.confidence, 2), detail: before("confidence") },
        { label: "Consumer spending, NCR", value: ncr(latest.consumer_spending), detail: before("consumer_spending") },
        { label: "Payments made", value: count(latest.transactions), detail: before("transactions") },
        { label: "Average daily wage, NCR", value: price(latest.average_wage), detail: before("average_wage") },
        { label: "Active companies", value: latest.active_companies, detail: <>{ncr(latest.company_revenue)} NCR in sales</> },
      ]}
    />
  );
}

const CASH_SERIES: Series[] = [
  { key: "households", name: "Households", color: SERIES[0] },
  { key: "companies", name: "Companies", color: SERIES[1] },
  { key: "government", name: "Government", color: SERIES[2] },
  { key: "other", name: "Everyone else", color: SERIES[3] },
];

interface Measure {
  title: string;
  note?: string;
  read: (s: Snapshot) => number;
  format: (value: number) => string;
  axisFormat?: (value: number) => string;
  reference?: { value: number; label: string };
}

const MEASURES: Measure[] = [
  { title: "Consumer spending", note: "NCR per day", read: (s) => Number(s.consumer_spending), format: ncr },
  { title: "Price index", note: "100 is the reference price of every market", read: (s) => s.price_index, format: (v) => decimal(v), reference: { value: 100, label: "Reference" } },
  { title: "Unemployment", note: "Share of all workers", read: (s) => s.unemployment, format: (v) => percent(v), axisFormat: (v) => percent(v, 0) },
  { title: "Consumer confidence", note: "Scales what households are willing to spend, 1 is neutral", read: (s) => s.confidence, format: (v) => decimal(v, 2), axisFormat: (v) => decimal(v, 2) },
  { title: "Average daily wage", note: "NCR", read: (s) => Number(s.average_wage), format: price },
  { title: "Payments", note: "Number per day", read: (s) => s.transactions, format: count },
];

function MeasureChart({ measure, days }: { measure: Measure; days: Snapshot[] }) {
  return (
    <Pane title={measure.title} note={measure.note}>
      <TimeChart
        label={`${measure.title} per day`}
        data={points(days, (s) => ({ value: measure.read(s) }))}
        series={[{ key: "value", name: measure.title, color: SERIES[0] }]}
        format={measure.format}
        axisFormat={measure.axisFormat}
        reference={measure.reference}
        height={140}
      />
    </Pane>
  );
}

function Loans({ days }: { days: Snapshot[] }) {
  const borrowed = days.some((s) => Number(s.outstanding_loans) > 0);
  return (
    <Pane title="Company loans outstanding" note="NCR">
      {days.length > 0 && !borrowed ? (
        <Empty>No company owed the Bank of Novara anything at the close of any day shown.</Empty>
      ) : (
        <TimeChart
          label="Company loans outstanding per day"
          data={points(days, (s) => ({ loans: Number(s.outstanding_loans) }))}
          series={[{ key: "loans", name: "Loans, NCR", color: SERIES[0] }]}
          format={ncr}
          height={140}
        />
      )}
    </Pane>
  );
}

function History({ days }: { days: Snapshot[] }) {
  return (
    <>
      <Panes columns="lg:grid-cols-2">
        <Pane title="Growth and inflation" note="Change against seven days earlier">
          <TimeChart
            label="Growth and inflation per day"
            data={points(days, (s) => ({ growth: weekly(s.day, s.growth), inflation: weekly(s.day, s.inflation) }))}
            series={[
              { key: "growth", name: "Growth", color: SERIES[0] },
              { key: "inflation", name: "Inflation", color: SERIES[1] },
            ]}
            format={(v) => percent(v)}
            axisFormat={(v) => percent(v, 0)}
            reference={{ value: 0, label: "" }}
          />
        </Pane>
        <Pane title="Cash by holder" note="NCR at the close of each day">
          <TimeChart
            label="Cash by holder per day"
            data={points(days, (s) => ({
              households: Number(s.household_cash), companies: Number(s.company_cash),
              government: Number(s.government_cash), other: otherCash(s),
            }))}
            series={CASH_SERIES}
            format={ncr}
            zero
          />
        </Pane>
      </Panes>
      <Panes columns="lg:grid-cols-3">
        {MEASURES.map((m) => <MeasureChart key={m.title} measure={m} days={days} />)}
      </Panes>
      <Panes><Loans days={days} /></Panes>
    </>
  );
}

interface MarketRow {
  market: Market;
  /** The last closed day. The API also returns today's row, which has no sales in it yet. */
  day: Schema<"MarketDay"> | undefined;
}

const companyShare = ({ day }: MarketRow) => {
  const total = Number(day?.company_revenue) + Number(day?.incumbent_revenue);
  return total > 0 ? Number(day?.company_revenue) / total : null;
};
const premium = ({ market, day }: MarketRow) => relative(day?.average_price, market.reference_price);
/** Concentration means nothing in a market where no company sold anything. */
const concentration = ({ day }: MarketRow) => (Number(day?.company_revenue) > 0 ? (day?.concentration ?? null) : null);

const MARKET_COLUMNS: Column<MarketRow>[] = [
  {
    header: "Market", sort: (r) => r.market.name, className: "min-w-60",
    cell: ({ market }) => (
      <>
        {market.name}
        {market.opened_by && (
          <span className="block text-sm text-muted">
            Opened by <CompanyLink company={market.opened_by} /> on day {market.opened_day}
          </span>
        )}
      </>
    ),
  },
  { header: "Demand index", cell: (r) => decimal(r.day?.demand_index, 2), sort: (r) => r.day?.demand_index, numeric: true },
  { header: "Average price", cell: (r) => price(r.day?.average_price), sort: (r) => Number(r.day?.average_price), numeric: true },
  { header: "Reference price", cell: (r) => price(r.market.reference_price), sort: (r) => Number(r.market.reference_price), numeric: true },
  { header: "Above reference", cell: (r) => percent(premium(r)), sort: premium, numeric: true },
  { header: "Company sales", cell: (r) => ncr(r.day?.company_revenue), sort: (r) => Number(r.day?.company_revenue), numeric: true },
  { header: "Incumbent sales", cell: (r) => ncr(r.day?.incumbent_revenue), sort: (r) => Number(r.day?.incumbent_revenue), numeric: true },
  { header: "Company share", cell: (r) => percent(companyShare(r)), sort: companyShare, numeric: true },
  { header: "Company units", cell: (r) => count(r.day?.units_sold), sort: (r) => r.day?.units_sold, numeric: true },
  { header: "Products on offer", cell: (r) => count(r.day?.products_offered), sort: (r) => r.day?.products_offered, numeric: true },
  {
    header: "Concentration", sort: concentration, numeric: true, className: "min-w-32",
    cell: (r) => {
      const value = concentration(r);
      return value === null ? "\u2013" : <Meter label={`Concentration in ${r.market.name}`} value={value} max={1} digits={2} />;
    },
  },
];

function Markets({ closedDay }: { closedDay: number | undefined }) {
  const markets = useApi<Market[]>("day", "/economy/markets");
  return (
    <Pane
      flush
      title="Markets"
      note={closedDay ? `Day ${closedDay}, sales in NCR including sales tax. Concentration runs from 0, many equal sellers, to 1, a single one, and counts the companies only.` : undefined}
    >
      <Loaded query={markets}>
        {(rows) => (
          <Table
            label="Markets on the last closed day"
            rows={rows.map((market) => ({ market, day: market.history.find((d) => d.day === closedDay) }))}
            columns={MARKET_COLUMNS}
            rowKey={(r) => r.market.id}
            initialSort={{ header: "Company sales", descending: true }}
          />
        )}
      </Loaded>
    </Pane>
  );
}

const fromBase = (r: Resource) => relative(r.price, r.base_price);

const RESOURCE_COLUMNS: Column<Resource>[] = [
  { header: "Resource", cell: (r) => r.name, sort: (r) => r.name },
  { header: "Price now", cell: (r) => price(r.price), sort: (r) => Number(r.price), numeric: true },
  { header: "Base price", cell: (r) => price(r.base_price), sort: (r) => Number(r.base_price), numeric: true },
  { header: "Against base", cell: (r) => change(fromBase(r)), sort: fromBase, numeric: true },
];

function Resources({ days }: { days: Snapshot[] }) {
  const resources = useApi<Resource[]>("hour", "/economy/resources");
  const [picked, setPicked] = useState<string | null>(null);
  const list = resources.data ?? [];
  const shown = list.find((r) => r.key === picked) ?? list[0];
  return (
    <Panes columns="xl:grid-cols-[26rem_1fr]">
      <Pane flush title="Resource prices" note="NCR per unit">
        <Loaded query={resources}>
          {(rows) => <Table label="Resource prices" rows={rows} columns={RESOURCE_COLUMNS} rowKey={(r) => r.id} />}
        </Loaded>
      </Pane>
      <Pane title="Price history">
        {shown && (
          <>
            <Choice label="Resource" value={shown.key} options={list.map((r) => ({ value: r.key, label: r.name }))} onChange={setPicked} />
            <div className="mt-3">
              <TimeChart
                label={`${shown.name}, price per day`}
                data={points(days, (s) => ({ price: s.resource_prices[shown.key] === undefined ? null : Number(s.resource_prices[shown.key]) }))}
                series={[{ key: "price", name: `${shown.name}, NCR`, color: SERIES[0] }]}
                format={price}
                axisFormat={price}
                reference={{ value: Number(shown.base_price), label: "Base price" }}
                height={200}
              />
            </div>
          </>
        )}
      </Pane>
    </Panes>
  );
}

const REGION_COLUMNS: Column<Region>[] = [
  {
    header: "Region", sort: (r) => r.name, className: "min-w-64",
    cell: (r) => (
      <>
        {r.name}
        <span className="block text-sm text-muted">{r.city}. {r.description}</span>
      </>
    ),
  },
  { header: "Population", cell: (r) => count(r.population), sort: (r) => r.population, numeric: true },
  { header: "Income index", cell: (r) => decimal(r.income_index, 2), sort: (r) => r.income_index, numeric: true },
  { header: "Rent index", cell: (r) => decimal(r.rent_index, 2), sort: (r) => r.rent_index, numeric: true },
  { header: "Unemployment", cell: (r) => percent(r.unemployment), sort: (r) => r.unemployment, numeric: true },
  { header: "Companies selling", cell: (r) => count(r.companies), sort: (r) => r.companies, numeric: true },
  { header: "Premises leased", cell: (r) => `${count(r.properties_leased)} of ${count(r.properties)}`, sort: (r) => r.properties_leased, numeric: true },
];

export function Economy() {
  const [days, setDays] = useState(90);
  const history = useApi<Schema<"EconomyHistory">>("day", "/economy/history", { days });
  const regions = useApi<Region[]>("day", "/world/regions");
  const snapshots = history.data?.days ?? [];
  // The newest point is always the last closed day, but the one before it is sampled away on long ranges.
  const latest = snapshots.at(-1) ?? null;
  const overview = useApi<Schema<"EconomyOverview">>("day", "/economy/overview");
  const previous = overview.data?.previous ?? null;

  return (
    <Page title="Economy" note="Figures are from the last closed day unless stated otherwise." actions={<RangeChoice value={days} onChange={setDays} />}>
      <Loaded query={history}>
        {() => (
          <>
            <Panes columns="xl:grid-cols-[1fr_26rem]">
              <Output latest={latest} previous={previous} days={snapshots} />
              <Holders latest={latest} />
            </Panes>
            {latest && <Headline latest={latest} previous={previous} />}
            <History days={snapshots} />
          </>
        )}
      </Loaded>
      <Panes><Markets closedDay={latest?.day} /></Panes>
      <Resources days={snapshots} />
      <Panes>
        <Pane flush title="Regions" note="Income and rent are multiples of the national base level.">
          <Loaded query={regions}>
            {(rows) => <Table label="Regions" rows={rows} columns={REGION_COLUMNS} rowKey={(r) => r.id} initialSort={{ header: "Population", descending: true }} />}
          </Loaded>
        </Pane>
      </Panes>
    </Page>
  );
}
