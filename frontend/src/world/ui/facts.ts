/** What can be said about people and places, using only what the simulation has recorded. */
import type { Schema } from "../../api/client.ts";
import { hour, words } from "../../lib/format.ts";
import { dayOf, hourOf } from "../clock.ts";
import type { Hours, PlaceId } from "../contract.ts";
import type { CityState, PeopleState, Resident } from "../data.ts";
import type { City } from "../layout/map.ts";

export type Ceo = Schema<"CityCeo">;
export type Company = Schema<"CityCompany">;
export type Visit = Schema<"Visit">;

export const companyOf = (state: CityState, ceo: Ceo) => state.companies.find((c) => c.id === ceo.company_id);
export const regionName = (state: CityState, id: number) => state.regions.find((r) => r.id === id)?.name ?? "an unknown district";

/** The last hour that is in the books. At high speed the clock on screen can run ahead of them. */
export const bookedHour = (state: CityState, time: Hours) => Math.min(Math.floor(time), state.tick);

export function visitsToday(ceo: Ceo, time: Hours): Visit[] {
  return ceo.visits.filter((v) => dayOf(v.start_tick) === dayOf(time)).sort((a, b) => a.start_tick - b.start_tick);
}

const goesAhead = (visit: Visit) => visit.status !== "cancelled";

export const currentVisit = (ceo: Ceo, time: Hours) =>
  ceo.visits.find((v) => goesAhead(v) && v.start_tick <= time && time < v.end_tick);

export const nextVisit = (ceo: Ceo, time: Hours) => visitsToday(ceo, time).find((v) => goesAhead(v) && v.start_tick > time);

export function ceoActivity(state: CityState, ceo: Ceo, time: Hours): string {
  const company = companyOf(state, ceo);
  if (company?.closed_day != null) return `Company closed on day ${company.closed_day}`;
  if (ceo.status === "thinking") return "Making decisions";
  const now = currentVisit(ceo, time);
  if (now) return now.purpose;
  const next = nextVisit(ceo, time);
  if (next) return `Free until ${hour(Math.floor(hourOf(next.start_tick)))}`;
  return visitsToday(ceo, time).some(goesAhead) ? "No more appointments today" : "No appointments today";
}

/** Where to look for a CEO: at their appointment, else at their company, else at home. */
export function ceoPlace(state: CityState, ceo: Ceo, time: Hours): PlaceId {
  const visit = currentVisit(ceo, time);
  if (visit) return visit.place;
  const home = companyOf(state, ceo)?.home_property_id;
  return home ? `property:${home}` : `home:ceo:${ceo.id}`;
}

export function residentActivity({ city }: PeopleState, person: Resident, time: Hours): string {
  if (city.tick < 0) return "The first day has not started";
  const tick = bookedHour(city, time);
  const h = hourOf(tick);
  const bought = city.purchases.find((p) => p.customer_id === person.id && p.tick === tick);
  if (bought) return bought.place ? `Shopping at ${placeName(city, bought.place)}` : "Shopping";
  if (person.shift_start !== null && person.shift_end !== null && person.shift_start <= h && h < person.shift_end) return "At work";
  if (person.shopping_hour === h) return "Free to shop, but bought nothing this hour";
  return person.employer ? "Off work" : "Not working";
}

const SEGMENTS: Record<string, string> = {
  value: "Watches prices closely", family: "Shops for a family", professional: "Working professional", student: "Student", affluent: "Well off",
};
export const segmentText = (segment: string) => SEGMENTS[segment] ?? words(segment);

export function employerText(state: CityState, person: Resident): string {
  if (person.employer === "government") return "Government of Novara";
  if (person.employer === "general") return "Established brands";
  if (person.employer === "company") return state.companies.find((c) => c.id === person.company_id)?.name ?? "A company";
  return "No employer";
}

/** Reads better in a sentence than "general" or "staff" alone. */
export const jobText = (person: Resident) => (person.role ? words(person.role) : "None");

const split = (id: PlaceId) => {
  const [kind = "", ...rest] = id.split(":");
  return { kind, id: Number(rest[0]), rest };
};

export function placeName(state: CityState, place: PlaceId): string {
  const { kind, id, rest } = split(place);
  switch (kind) {
    case "property": return state.properties.find((p) => p.id === id)?.name ?? "Unknown building";
    case "supplier": return state.suppliers.find((s) => s.id === id)?.name ?? "Unknown supplier";
    case "arcade": return `Arcade, ${regionName(state, id)}`;
    case "park": return `Park in ${regionName(state, id)}`;
    case "bank": return "Bank of Novara";
    case "city_hall": return "City hall";
    case "homes": return `Homes, ${regionName(state, id)}`;
    case "home": return rest[0] === "ceo" ? `Home of ${state.ceos.find((c) => c.id === Number(rest[1]))?.name ?? "a CEO"}` : "Homes";
    default: return "Unnamed place";
  }
}

export type PlaceFacts =
  | { kind: "property"; property: Schema<"CityProperty">; company: Company | undefined }
  | { kind: "supplier"; supplier: Schema<"CitySupplier"> }
  | { kind: "arcade"; region: Schema<"RegionOut"> }
  | { kind: "bank" | "city_hall" | "park" }
  | { kind: "homes"; region: Schema<"RegionOut">; residents: readonly Resident[] };

export function placeFacts({ city: state, residents }: PeopleState, city: City, place: PlaceId): PlaceFacts | null {
  const { kind, id } = split(place);
  if (kind === "property") {
    const property = state.properties.find((p) => p.id === id);
    return property ? { kind, property, company: state.companies.find((c) => c.id === property.company_id) } : null;
  }
  if (kind === "supplier") {
    const supplier = state.suppliers.find((s) => s.id === id);
    return supplier ? { kind, supplier } : null;
  }
  if (kind === "arcade") {
    const region = state.regions.find((r) => r.id === id);
    return region ? { kind, region } : null;
  }
  if (kind === "bank" || kind === "city_hall" || kind === "park") return { kind };
  if (kind !== "home" && kind !== "homes") return null;
  // A single home is one of the flats in a building; the building is what stands in the street.
  const at = city.place(place);
  const region = state.regions.find((r) => r.id === at?.regionId);
  const ids = city.plan.homes.get(place) ?? (at && city.plan.homes.get(at.id)) ?? [...city.plan.homes.values()].find((h) => kind === "home" && h.includes(id));
  if (!region || !ids) return null;
  const living = new Set(ids);
  return { kind: "homes", region, residents: residents.filter((r) => living.has(r.id)) };
}
