import { useState } from "react";
import type { Schema } from "../api/client.ts";
import { useApi, useCompanies, useFeed } from "../api/hooks.ts";
import { count, decimal, ncr, percent, relative, weekly } from "../lib/format.ts";
import { Change, CompanyLink, RangeChoice, Signed, Status, TextLink } from "../ui/bits.tsx";
import { SERIES, TimeChart } from "../ui/charts.tsx";
import { EventList } from "../ui/history.tsx";
import { Empty, Figures, Loaded, Page, Pane, Panes } from "../ui/layout.tsx";
import { Table, type Column } from "../ui/table.tsx";

const COLUMNS: Column<Schema<"CompanySummary">>[] = [
  { header: "Company", cell: (c) => <CompanyLink company={c} />, sort: (c) => c.name },
  { header: "CEO", cell: (c) => c.ceo.name, sort: (c) => c.ceo.name },
  { header: "Valuation, NCR", cell: (c) => ncr(c.valuation), sort: (c) => Number(c.valuation), numeric: true },
  { header: "Revenue, 7 days", cell: (c) => ncr(c.revenue_7d), sort: (c) => Number(c.revenue_7d), numeric: true },
  { header: "Profit, 7 days", cell: (c) => <Signed value={c.profit_7d}>{ncr(c.profit_7d)}</Signed>, sort: (c) => Number(c.profit_7d), numeric: true },
  { header: "Market share", cell: (c) => percent(c.market_share), sort: (c) => c.market_share, numeric: true },
  { header: "Status", cell: (c) => <Status value={c.established ? c.status : "waiting"} label={c.established ? undefined : "Not founded"} />, sort: (c) => c.status },
];

function Headline({ overview }: { overview: Schema<"EconomyOverview"> }) {
  const { latest, previous } = overview;
  return (
    <Figures
      columns="grid-cols-2 lg:grid-cols-4"
      items={[
        {
          label: "Company cash", value: ncr(overview.company_capital),
          detail: <>of {ncr(overview.money_supply)} NCR in circulation</>,
        },
        {
          label: "Economic output, last closed day", value: ncr(latest?.gdp),
          detail: latest && previous ? <><Change value={relative(latest.gdp, previous.gdp)} /> on the day before</> : "NCR",
        },
        { label: "Company revenue, all time", value: ncr(overview.cumulative_revenue), detail: latest ? <>{ncr(latest.company_revenue)} on day {latest.day}</> : "NCR" },
        {
          label: "Company profit, all time", value: <Signed value={overview.cumulative_profit}>{ncr(overview.cumulative_profit)}</Signed>,
          detail: latest ? <>{ncr(latest.company_profit)} on day {latest.day}</> : "NCR",
        },
        { label: "Active companies", value: `${overview.active_companies} of ${overview.companies}` },
        { label: "Payments today", value: count(overview.transactions_today), detail: <>worth {ncr(overview.transaction_volume_today)} NCR</> },
        { label: "Unemployment", value: percent(overview.unemployment) },
        {
          label: "Inflation, 7 days", value: percent(latest && weekly(latest.day, latest.inflation)),
          detail: latest && latest.day > 7 ? <>price index {decimal(latest.price_index)}</> : "known from day 8",
        },
      ]}
    />
  );
}

export function Overview() {
  const [days, setDays] = useState(90);
  const overview = useApi<Schema<"EconomyOverview">>("hour", "/economy/overview");
  const history = useApi<Schema<"EconomyHistory">>("day", "/economy/history", { days });
  const companies = useCompanies();
  const news = useFeed<Schema<"NewsOut">>("day", "/news", { limit: 5 });
  const feed = useFeed<Schema<"EventOut">>("hour", "/events", { limit: 16 });
  const major = useFeed<Schema<"EventOut">>("hour", "/events", { limit: 6, major: true });

  return (
    <Page title="Overview">
      <Panes columns="xl:grid-cols-[1fr_26rem]">
        <Pane
          title="Combined value of all companies"
          actions={<RangeChoice value={days} onChange={setDays} />}
        >
          <Loaded query={overview}>
            {(data) => (
              <p className="mb-2 flex flex-wrap items-baseline gap-x-3">
                <span className="wide text-3xl leading-none font-semibold">{ncr(data.company_valuation)}</span>
                <span className="text-muted">
                  NCR{" "}
                  {data.latest && data.previous && (
                    <>
                      <Change value={relative(data.latest.company_valuation, data.previous.company_valuation)} /> on day {data.latest.day}
                    </>
                  )}
                </span>
              </p>
            )}
          </Loaded>
          <Loaded query={history}>
            {(data) => (
              <TimeChart
                label="Combined company valuation per day"
                data={data.days.map((d) => ({ day: d.day, valuation: Number(d.company_valuation) }))}
                series={[{ key: "valuation", name: "Valuation, NCR", color: SERIES[0] }]}
                format={ncr}
                height={250}
              />
            )}
          </Loaded>
        </Pane>
        <Pane title="Major events" actions={<TextLink to="/timeline">Timeline</TextLink>}>
          <Loaded query={major}>
            {() => (major.items.length ? <EventList events={major.items} /> : <Empty>No major events yet.</Empty>)}
          </Loaded>
        </Pane>
      </Panes>
      <Loaded query={overview}>{(data) => <Headline overview={data} />}</Loaded>
      <Panes columns="xl:grid-cols-[1fr_26rem]">
        <div className="grid content-start gap-px bg-line">
          <Pane title="The twelve companies" flush>
            <Loaded query={companies}>
              {(rows) => (
                <Table label="Companies" rows={rows} columns={COLUMNS} rowKey={(c) => c.id} initialSort={{ header: "Valuation, NCR", descending: true }} />
              )}
            </Loaded>
          </Pane>
          <Pane title="Headlines" actions={<TextLink to="/news">News</TextLink>} className="h-full">
            <Loaded query={news}>
              {() =>
                news.items.length ? (
                  <ul className="divide-y divide-line">
                    {news.items.map((n) => (
                      <li key={n.id} className="py-2">
                        <p>{n.headline}</p>
                        <p className="narrow text-sm text-muted">Day {n.day}</p>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <Empty>No news yet. Articles are written when a day closes.</Empty>
                )
              }
            </Loaded>
          </Pane>
        </div>
        <Pane title="Live activity">
          <Loaded query={feed}>
            {() => (feed.items.length ? <EventList events={feed.items} /> : <Empty>Nothing has happened yet.</Empty>)}
          </Loaded>
        </Pane>
      </Panes>
    </Page>
  );
}
