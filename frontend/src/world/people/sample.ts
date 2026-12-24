/** A small invented city for tests: enough facts to fill a day, none of them from a real world. */
import type { CityState, Resident } from "../data.ts";
import { createCity } from "../layout/map.ts";
import { trait, type Ceo, type Purchase, type Visit } from "./journeys.ts";
import { CEO_LOOKS } from "./looks.ts";

const KEYS = ["solhaven", "kessler", "ironvale", "meridia", "northreach"];
const KINDS = ["studio", "studio", "studio", "workshop", "factory", "outlet", "outlet", "outlet"];

export function sampleState(residentCount = 200, day = 3, hour = 12) {
  const tick = (day - 1) * 24 + hour;
  const regions = KEYS.map((key, i) => ({ id: i + 1, key, name: key, city: key }));
  const properties = regions.flatMap((r, i) => Array.from({ length: 24 }, (_, n) => ({
    id: i * 24 + n + 1, region_id: r.id, kind: KINDS[n % KINDS.length]!, name: `Building ${i * 24 + n + 1}`, company_id: n < 3 ? ((i * 3 + n) % 12) + 1 : null, staff: 4,
  })));
  const names = Object.keys(CEO_LOOKS);
  const companies = names.map((name, i) => ({
    id: i + 1, name: `${name} & Co`, ceo_id: i + 1, ceo_name: name, status: "active", established: true, home_property_id: properties.find((p) => p.company_id === i + 1)!.id,
    focus_market: { id: 1, key: "food", name: "Food" }, headcount: 5, valuation: "12000.00", revenue_7d: "4200.00", profit_7d: "-310.00",
  }));
  const suppliers = Array.from({ length: 6 }, (_, i) => ({ id: i + 1, name: "Supplier", resource: "Metals", region_id: (i % 5) + 1, sold_today: 0 }));
  const residents = Array.from({ length: residentCount }, (_, i): Resident => {
    const id = i + 1;
    const employed = trait(id, 11) < 0.85;
    const company = trait(id, 12) < 0.4 ? companies[Math.floor(trait(id, 13) * 12)]! : null;
    const region = Math.floor(trait(id, 14) * 5) + 1;
    const [start, end] = [[6, 15], [8, 17], [11, 20], [12, 21], [7, 15]][Math.floor(trait(id, 15) * 5)] as [number, number];
    return {
      id, name: `Resident ${id}`, segment: "family", region_id: region, employer: employed ? (company ? "company" : "general") : null, company_id: employed ? (company?.id ?? null) : null,
      role: employed ? "sales" : null, salary: employed ? "88.00" : null, workplace: employed ? (company ? `property:${company.home_property_id}` : `arcade:${region}`) : null,
      shift_start: employed ? start : null, shift_end: employed ? end : null, shopping_hour: 8 + Math.floor(trait(id, 16) * 14),
    } as Resident;
  });
  let visit = 0;
  const at = (d: number, h: number) => (d - 1) * 24 + h;
  const plan = (kind: string, place: string, start: number, other: number | null, purpose: string): Visit => ({
    id: (visit += 1), kind, place, start_tick: at(day, start), end_tick: at(day, start + 1), other_ceo_id: other, purpose, outcome: null, status: "planned",
  });
  const ceos = names.map((name, i): Ceo => {
    const id = i + 1;
    const rival = ((i + 4) % 12) + 1;
    const visits = [plan("supplier", `supplier:${(i % 6) + 1}`, 9 + (i % 2), null, "Negotiates the price of metals")];
    if (i % 3 === 0) visits.push(plan("meeting", `property:${companies[rival - 1]!.home_property_id}`, 12, rival, "Proposes a partnership"));
    visits.push(plan("bank", i % 2 ? "bank" : "city_hall", 15, null, "Asks for a loan"));
    return {
      id, name, company_id: id, home_region_id: properties.find((p) => p.id === companies[i]!.home_property_id)!.region_id, status: "idle", objective: "Grow", visits,
      latest_decision: { day, type: "supplier_deal", summary: "Lower costs with a supply contract.", source: "mock" },
      mood: i === 0 ? "good" : i === 3 ? "bad" : null,
      mood_event: i === 0 || i === 3 ? { id: 1, kind: "milestone", tick: tick - 1, title: "A record day" } : null,
    } as Ceo;
  });
  // A meeting stands in the diary of both, as one and the same visit.
  for (const guest of ceos) {
    for (const v of guest.visits) {
      const host = ceos.find((c) => c.id === v.other_ceo_id);
      if (host && !host.visits.some((h) => h.id === v.id)) host.visits = [...host.visits, { ...v, other_ceo_id: guest.id }].sort((a, b) => a.start_tick - b.start_tick);
    }
  }
  const purchases = residents.filter((r) => r.shopping_hour === hour || r.shopping_hour === hour - 1).flatMap((r): Purchase[] => {
    const shops = [`arcade:${r.region_id}`, `property:${companies[r.id % 12]!.home_property_id}`].slice(0, 1 + (r.id % 2));
    return shops.map((place) => ({ tick: at(day, r.shopping_hour), customer_id: r.id, place, company_id: place.startsWith("arcade") ? null : 1, amount: "18.40", items: [] }));
  });
  const city = {
    tick, day, hour, population: residentCount, employed: 1, unemployed: 0, active_companies: 12, regions, properties, companies, suppliers, brands: [], ceos, purchases, deliveries: [], effects: [],
  } as unknown as CityState;
  return { state: { city, residents }, map: createCity({ ...city, residents }, ceos) };
}
