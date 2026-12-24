import type { Place, PlaceId, Route, WorldMap } from "../contract.ts";
import { Navigation, resolveCeoHomes } from "./navigation.ts";
import { planCity, type CityFacts, type Plan } from "./plan.ts";

/** Everything that stands still: the plan, and the ways through it. */
export interface City extends WorldMap {
  plan: Plan;
  drive(from: PlaceId, to: PlaceId): ReturnType<Navigation["drive"]>;
}

export function createCity(facts: CityFacts, ceos: readonly { id: number; home_region_id?: number | null }[]): City {
  const plan = planCity(facts);
  const ways = new Navigation(plan);
  const ceoHomes = resolveCeoHomes(plan, ceos);
  const actual = (id: PlaceId) => ceoHomes.get(id) ?? id;
  return {
    plan,
    place: (id): Place | null => plan.places.get(actual(id)) ?? null,
    route: (from, to): Route | null => ways.route(actual(from), actual(to)),
    drive: (from, to) => ways.drive(actual(from), actual(to)),
  };
}
