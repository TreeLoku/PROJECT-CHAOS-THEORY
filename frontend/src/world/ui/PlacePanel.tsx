import type { Schema } from "../../api/client.ts";
import { useApi } from "../../api/hooks.ts";
import { count, euros, hour, price, words } from "../../lib/format.ts";
import { CompanyLink, Signed, Status } from "../../ui/bits.tsx";
import { Facts, Loaded } from "../../ui/layout.tsx";
import { hourOf } from "../clock.ts";
import type { CityState } from "../data.ts";
import { actions } from "../store.ts";
import { regionName, visitsToday, type Company, type PlaceFacts } from "./facts.ts";
import { goToCeo } from "./go.ts";
import type { HudProps } from "./Hud.tsx";
import { Section, ShowButton, Swatch } from "./parts.tsx";
import { readTime } from "./time.ts";

const Text = ({ children }: { children: React.ReactNode }) => <div className="px-3 py-2.5">{children}</div>;

function Vacant({ state, property }: { state: CityState; property: Schema<"CityProperty"> }) {
  const last = property.last_company;
  const closed = last && state.companies.find((c) => c.id === last.id)?.closed_day;
  return (
    <Text>
      <p className="mb-1 text-lg">Vacant</p>
      <Facts items={[["Rent per day", price(property.daily_rent)], ["Room for", `${count(property.capacity)} employees`]]} />
      <p className="mt-2 text-muted">
        {last ? (
          <>
            The last company here was <CompanyLink company={last} />.
            {property.vacated_day !== null && ` It left on day ${property.vacated_day}.`}
            {closed != null && ` The business closed on day ${closed}.`}
          </>
        ) : "No earlier company is recorded."}
      </p>
    </Text>
  );
}

function Products({ company }: { company: Company }) {
  return (
    <Section title="Products">
      {company.products.length ? (
        <table className="w-full tabular-nums">
          <thead className="narrow text-sm text-muted">
            <tr>
              <th scope="col" className="text-left">Name</th>
              <th scope="col" className="pl-2 text-right">Price</th>
              <th scope="col" className="pl-2 text-right">Stock</th>
              <th scope="col" className="pl-2 text-right">Sold today</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {company.products.map((p) => (
              <tr key={p.id} className="align-top">
                <td className="narrow py-1.5">{p.name}</td>
                <td className="py-1.5 pl-2 text-right">{price(p.price)}</td>
                <td className="py-1.5 pl-2 text-right">{count(p.stock)}</td>
                <td className="py-1.5 pl-2 text-right">{count(p.sold_today)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="text-muted">No products yet.</p>
      )}
    </Section>
  );
}

function Leased({ property, company, state: { city: state }, city, clock, status }: HudProps & { property: Schema<"CityProperty">; company: Company }) {
  const ceo = state.ceos.find((c) => c.id === company.ceo_id);
  return (
    <>
      <Text>
        <p className="flex items-baseline gap-2 text-lg"><Swatch ceo={company.ceo_name} /><CompanyLink company={company} /></p>
        <Facts
          items={[
            ["CEO", ceo ? <ShowButton key="c" onClick={() => goToCeo(state, city, ceo, readTime(clock, status))}>{ceo.name}</ShowButton> : company.ceo_name],
            ["Business", company.focus_market?.name ?? "Not chosen yet"],
            ["Status", <Status key="s" value={company.established ? company.status : "waiting"} label={company.established ? undefined : "Not founded"} />],
            ["Employees here", property.capacity ? `${count(property.staff)} of ${count(property.capacity)} places` : count(property.staff)],
            ["Employees in the company", count(company.headcount)],
          ]}
        />
      </Text>
      <Products company={company} />
      <Section title="The company, last 7 days">
        <Facts
          items={[
            ["Revenue", euros(company.revenue_7d)],
            ["Profit", <Signed key="p" value={company.profit_7d}>{euros(company.profit_7d)}</Signed>],
          ]}
        />
      </Section>
    </>
  );
}

function Supplier({ state, supplier }: { state: CityState; supplier: Schema<"CitySupplier"> }) {
  const deliveries = state.deliveries.filter((d) => d.supplier_id === supplier.id);
  return (
    <>
      <Text>
        <Facts items={[["Material", supplier.resource], ["Units sold today", count(supplier.sold_today)], ["Deliveries today", count(deliveries.length)]]} />
        <p className="mt-2 text-sm text-muted">These figures are made up. The real company is not involved.</p>
      </Text>
      {deliveries.length > 0 && (
        <Section title="Deliveries today">
          <ul className="divide-y divide-line">
            {deliveries.map((d) => (
              <li key={d.id} className="flex justify-between gap-3 py-1.5">
                <ShowButton onClick={() => actions.select({ type: "delivery", id: d.id })}>
                  To {state.companies.find((c) => c.id === d.company_id)?.name ?? "a company"}
                </ShowButton>
                <span className="tabular-nums">{count(d.quantity)} units</span>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </>
  );
}

function Arcade({ state: { city: state, residents }, region }: { state: HudProps["state"]; region: Schema<"RegionOut"> }) {
  const id = `arcade:${region.id}`;
  const brands = [...state.brands].sort((a, b) => b.units_sold_today - a.units_sold_today || a.id - b.id);
  return (
    <>
      <Text>
        <p>The established brands sell here to everyone in {region.name}.</p>
        <p className="mt-1 text-sm text-muted">All figures are made up. The real companies are not involved.</p>
        <Facts
          items={[
            ["Purchases here this hour", count(state.purchases.filter((p) => p.place === id && p.tick === state.tick).length)],
            ["Employees", count(residents.filter((r) => r.workplace === id).length)],
          ]}
        />
      </Text>
      <Section title="Units sold today, all districts">
        <Facts items={brands.map((b) => [b.name, count(b.units_sold_today)])} />
      </Section>
    </>
  );
}

function Institution({ kind, state: { city: state, residents }, city, clock, status }: HudProps & { kind: "bank" | "city_hall" }) {
  const overview = useApi<Schema<"EconomyOverview">>("hour", "/economy/overview");
  // The day that is in the books is enough to tell which visits are today's.
  const visits = state.ceos.flatMap((ceo) => visitsToday(ceo, Math.max(0, state.tick)).filter((v) => v.place === kind).map((visit) => ({ ceo, visit })));
  const staff = residents.filter((r) => r.workplace === kind).length;
  const rate = state.effects.filter((e) => e.kind === "interest_rate");
  return (
    <>
      <Text>
        <p>{kind === "bank" ? "Lends money to the companies." : "Seat of the government, which collects taxes and pays its own staff."}</p>
        <Loaded query={overview}>
          {({ latest }) => (
            <Facts
              items={[
                ...(staff ? [["Employees", count(staff)] satisfies [string, string]] : []),
                kind === "bank"
                  ? [latest ? `Outstanding loans, day ${latest.day}` : "Outstanding loans", latest ? euros(latest.outstanding_loans) : "Known after day 1"]
                  : [latest ? `Government cash, day ${latest.day}` : "Government cash", latest ? euros(latest.government_cash) : "Known after day 1"],
              ]}
            />
          )}
        </Loaded>
        {kind === "bank" && rate.map((e) => <p key={e.id} className="mt-2">{e.title}. In force until day {e.end_day}.</p>)}
      </Text>
      <Section title="CEO visits today">
        {visits.length ? (
          <ul className="divide-y divide-line">
            {visits.map(({ ceo, visit }) => (
              <li key={visit.id} className="py-1.5">
                {hour(Math.floor(hourOf(visit.start_tick)))}, <ShowButton onClick={() => goToCeo(state, city, ceo, readTime(clock, status))}>{ceo.name}</ShowButton>: {visit.purpose}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-muted">None planned.</p>
        )}
      </Section>
    </>
  );
}

export function placeKind(state: CityState, facts: PlaceFacts | null): string | null {
  switch (facts?.kind) {
    case "property": return `${words(facts.property.kind)} in ${regionName(state, facts.property.region_id)}`;
    case "supplier": return `Supplier in ${regionName(state, facts.supplier.region_id)}`;
    case "arcade": return "Shopping arcade";
    case "bank": case "city_hall": return "Institution";
    default: return null;
  }
}

/** Everything about one building below its name. */
export function PlacePanel({ facts, ...hud }: HudProps & { facts: PlaceFacts | null }) {
  const state = hud.state.city;
  switch (facts?.kind) {
    case "property":
      return facts.company ? <Leased {...hud} property={facts.property} company={facts.company} /> : <Vacant state={state} property={facts.property} />;
    case "supplier": return <Supplier state={state} supplier={facts.supplier} />;
    case "arcade": return <Arcade state={hud.state} region={facts.region} />;
    case "bank": case "city_hall": return <Institution {...hud} kind={facts.kind} />;
    case "homes":
      return (
        <Text>
          <Facts items={[["Residents", count(facts.residents.length)], ["With a job", count(facts.residents.filter((r) => r.employer).length)]]} />
        </Text>
      );
    case "park": return <Text><p className="text-muted">Here CEOs run in the morning and take a walk in the evening.</p></Text>;
    default: return <Text><p className="text-muted">Nothing is recorded about this place.</p></Text>;
  }
}
