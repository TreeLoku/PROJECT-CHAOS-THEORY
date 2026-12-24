import { useSearchParams } from "react-router";
import type { Schema } from "../api/client.ts";
import { useApi, useStatus } from "../api/hooks.ts";
import { change, count, decimal, euros, percent, price, relative, words } from "../lib/format.ts";
import { Choice, CompanyLink, Meter, TextLink } from "../ui/bits.tsx";
import { REST, SERIES, Shares, TimeChart } from "../ui/charts.tsx";
import { Empty, Figures, Loaded, Page, Pane, Panes } from "../ui/layout.tsx";
import { Table, type Column } from "../ui/table.tsx";

type Product = Schema<"ProductOut">;
type Market = Schema<"MarketOut">;
type BrandRow = Omit<Schema<"BrandOut">, "price" | "units"> & { price: string | null; units: number | null };

const ALL = "";
const TIERS = [
  { value: ALL, label: "All tiers" },
  { value: "economy", label: "Economy" },
  { value: "standard", label: "Standard" },
  { value: "premium", label: "Premium" },
];

const marketPath = (key: string) => `/marketplace?market=${encodeURIComponent(key)}`;

/** The columns that describe the offer itself, whoever sells it. */
export const OFFER: Column<Product>[] = [
  { header: "Price", cell: (p) => price(p.price), sort: (p) => Number(p.price), numeric: true, className: "min-w-22" },
  {
    header: "Against reference", numeric: true, className: "min-w-24", sort: (p) => relative(p.price, p.reference_price),
    cell: (p) => (
      <>
        {change(relative(p.price, p.reference_price), 0)}
        <span className="narrow block text-sm text-muted">{price(p.reference_price)}</span>
      </>
    ),
  },
  { header: "Quality, 0 to 100", cell: (p) => <Meter label="Quality" value={p.quality} />, sort: (p) => p.quality, numeric: true, className: "min-w-32" },
  {
    header: "Stars out of 5", numeric: true, className: "min-w-26", sort: (p) => p.rating,
    cell: (p) => p.rating === null ? <span className="text-muted">Not rated</span> : (
      <>
        {decimal(p.rating)}
        <span className="narrow block text-sm text-muted">{count(p.rating_count)} {p.rating_count === 1 ? "rating" : "ratings"}</span>
      </>
    ),
  },
  { header: "Sold, all time", cell: (p) => count(p.units_sold), sort: (p) => p.units_sold, numeric: true, className: "min-w-20" },
  { header: "Sold today", cell: (p) => count(p.sold_today), sort: (p) => p.sold_today, numeric: true },
  { header: "In stock", cell: (p) => count(p.stock), sort: (p) => p.stock, numeric: true },
];

const PRODUCT: Column<Product> = {
  header: "Product", sort: (p) => p.name, className: "min-w-44",
  cell: (p) => (
    <>
      {p.name}
      <span className="block text-sm text-muted"><CompanyLink company={p.company} /></span>
    </>
  ),
};
const MARKET: Column<Product> = {
  header: "Market and tier", sort: (p) => p.market.name, className: "min-w-32",
  cell: (p) => <>{p.market.name}<span className="block text-sm text-muted">{words(p.tier)}</span></>,
};
const TIER: Column<Product> = { header: "Tier", sort: (p) => p.tier, cell: (p) => words(p.tier) };

function Competitors({ market }: { market: Market }) {
  if (market.shares.length === 0) return <Empty>No company sold anything here in the last 7 days.</Empty>;
  return (
    <Shares
      label={`Company shares in ${market.name}`}
      items={market.shares.map((s) => ({
        key: s.company.id, name: <CompanyLink company={s.company} />, share: s.share, detail: `${euros(s.revenue)} from ${count(s.units)} units`,
      }))}
    />
  );
}

function MarketFigures({ market }: { market: Market }) {
  const { latest } = market;
  const total = latest ? Number(latest.company_revenue) + Number(latest.incumbent_revenue) : 0;
  const part = (revenue: string) => (total > 0 ? `${percent(Number(revenue) / total)} of sales` : "No sales");
  const day = latest ? `, day ${latest.day}` : "";
  return (
    <Figures
      columns="grid-cols-2 lg:grid-cols-4"
      items={[
        {
          label: `Average price${day}`, value: price(latest?.average_price),
          detail: latest ? `${change(relative(latest.average_price, market.reference_price))} on the reference price of ${price(market.reference_price)}` : "After the first closed day",
        },
        { label: `Company sales${day}`, value: euros(latest?.company_revenue), detail: latest && part(latest.company_revenue) },
        { label: `Established brand sales${day}`, value: euros(latest?.incumbent_revenue), detail: latest && part(latest.incumbent_revenue) },
        { label: "Demand", value: percent(market.demand_index, 0), detail: "100% is normal demand" },
      ]}
    />
  );
}

const BRANDS: Column<BrandRow>[] = [
  { header: "Brand", cell: (b) => b.name, sort: (b) => b.name },
  { header: "Price now", cell: (b) => price(b.price), sort: (b) => (b.price === null ? null : Number(b.price)), numeric: true },
  { header: "Units, 7 days", cell: (b) => count(b.units), sort: (b) => b.units, numeric: true },
  { header: "Sales, 7 days", cell: (b) => euros(b.revenue), sort: (b) => Number(b.revenue), numeric: true },
];

/** What the established competitors sold. Markets that a company opened, and older worlds, only have unnamed ones. */
export function brandRows(market: Pick<Market, "brands" | "other_brands_revenue">): BrandRow[] {
  const others = { id: 0, name: "Other established brands", price: null, units: null, revenue: market.other_brands_revenue };
  return Number(others.revenue) > 0 || market.brands.length === 0 ? [...market.brands, others] : market.brands;
}

function Brands({ market }: { market: Market }) {
  return (
    <Pane
      title="Established brands" flush
      note={market.brands.length > 0 ? "Real names, made-up prices and sales. Last 7 closed days, including sales tax." : "Last 7 closed days, including sales tax."}
    >
      <Table label={`Established brands in ${market.name}`} rows={brandRows(market)} columns={BRANDS} rowKey={(b) => b.id} />
    </Pane>
  );
}

function MarketDetail({ market }: { market: Market }) {
  return (
    <>
      <MarketFigures market={market} />
      <Panes columns="lg:grid-cols-2 xl:grid-cols-[22rem_1fr_1fr]">
        <Pane title="Competitors" note="Share of company sales, last 7 days" className="lg:max-xl:col-span-2">
          <Competitors market={market} />
        </Pane>
        <Pane title="Company and brand sales" note="Per day">
          <TimeChart
            label={`Sales in ${market.name} per day`}
            data={market.history.map((d) => ({ day: d.day, companies: Number(d.company_revenue), incumbents: Number(d.incumbent_revenue) }))}
            series={[
              { key: "companies", name: "Companies", color: SERIES[0] },
              { key: "incumbents", name: "Established brands", color: SERIES[1] },
            ]}
            format={euros} zero
          />
        </Pane>
        <Pane title="Average price" note="Established brands included">
          <TimeChart
            label={`Average price in ${market.name} per day`}
            data={market.history.map((d) => ({ day: d.day, price: Number(d.average_price), reference: Number(market.reference_price) }))}
            series={[
              { key: "reference", name: "Reference price", color: REST },
              { key: "price", name: "Average price", color: SERIES[0] },
            ]}
            format={price} zero
          />
        </Pane>
      </Panes>
      <Panes><Brands market={market} /></Panes>
    </>
  );
}

function Rivals({ markets }: { markets: Market[] }) {
  return (
    <Pane title="Who competes with whom" note="Share of company sales per market, last 7 days">
      <ul className="divide-y divide-line">
        {markets.map((m) => (
          <li key={m.id} className="py-2.5 first:pt-0">
            <TextLink to={marketPath(m.key)}>{m.name}</TextLink>
            {m.shares.length > 0 ? (
              <ul className="mt-1 text-sm text-muted">
                {m.shares.map((s) => (
                  <li key={s.company.id} className="flex justify-between gap-4">
                    <span className="min-w-0 truncate">{s.company.name}</span>
                    <span className="tabular-nums">{percent(s.share, 0)}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-1 text-sm text-muted">Only established brands sold here</p>
            )}
          </li>
        ))}
      </ul>
    </Pane>
  );
}

function Products({ products, market, tier }: { products: Product[]; market: Market | undefined; tier: string }) {
  const rows = products.filter((p) => (!market || p.market.key === market.key) && (!tier || p.tier === tier));
  const sellers = new Set(rows.map((p) => p.company.id)).size;
  return (
    <Pane
      title={market ? `Products in ${market.name}` : "Products on sale"}
      note={rows.length > 0 && `${rows.length} ${rows.length === 1 ? "product" : "products"} from ${sellers} ${sellers === 1 ? "company" : "companies"}`}
      flush
    >
      {rows.length > 0 ? (
        <Table
          label="Products on sale" rows={rows} rowKey={(p) => p.id}
          columns={[PRODUCT, market ? TIER : MARKET, ...OFFER]}
          initialSort={{ header: "Sold, all time", descending: true }}
        />
      ) : (
        <div className="px-4 md:px-6">
          <Empty>No company sells {tier ? `${tier} products` : "products"} {market ? "in this market" : "yet"}.</Empty>
        </div>
      )}
    </Pane>
  );
}

function Filters({ markets, market, tier, onChange }: {
  markets: Market[]; market: string; tier: string; onChange: (key: "market" | "tier", value: string) => void;
}) {
  return (
    <div className="space-y-1 border-y border-line px-4 py-3 md:px-6">
      <Choice label="Market" value={market} onChange={(value) => onChange("market", value)}
        options={[{ value: ALL, label: "All markets" }, ...markets.map((m) => ({ value: m.key, label: m.name }))]} />
      <Choice label="Tier" value={tier} options={TIERS} onChange={(value) => onChange("tier", value)} />
    </div>
  );
}

/** The API also returns the day in progress, which has no company sales until it closes. */
function closedDays(market: Market, lastClosed: number): Market {
  const history = market.history.filter((d) => d.day <= lastClosed);
  return { ...market, history, latest: history.at(-1) ?? null };
}

export function Marketplace() {
  const [params, setParams] = useSearchParams();
  const products = useApi<Product[]>("hour", "/marketplace");
  const markets = useApi<Market[]>("day", "/economy/markets");
  const lastClosed = useStatus().data?.last_closed_day ?? 0;
  const found = markets.data?.find((m) => m.key === params.get("market"));
  const market = found && closedDays(found, lastClosed);
  const tier = TIERS.find((t) => t.value === params.get("tier"))?.value ?? ALL;

  const change = (key: "market" | "tier", value: string) =>
    setParams((old) => {
      const next = new URLSearchParams(old);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    }, { replace: true });

  const table = (
    <Loaded query={products}>{(rows) => <Products key={market?.key ?? ALL} products={rows} market={market} tier={tier} />}</Loaded>
  );
  return (
    <Page
      title="Marketplace"
      note={market && (
        <>
          {market.name}: {market.description}
          {market.opened_by && <> Opened by <CompanyLink company={market.opened_by} /> on day {market.opened_day}.</>}
        </>
      )}
    >
      <Filters markets={markets.data ?? []} market={market?.key ?? ALL} tier={tier} onChange={change} />
      {market ? (
        <div>
          <MarketDetail market={market} />
          <Panes>{table}</Panes>
        </div>
      ) : (
        <Panes columns="xl:grid-cols-[1fr_20rem]">
          <div className="min-w-0 bg-ground">{table}</div>
          <Loaded query={markets}>{(rows) => <Rivals markets={rows} />}</Loaded>
        </Panes>
      )}
    </Page>
  );
}
