import { useMemo } from "react";
import type { Schema } from "../api/client.ts";
import { useApi } from "../api/hooks.ts";
import { createCity, type City } from "./layout/map.ts";

export type CityState = Schema<"CityOut">;
export type Resident = Schema<"Resident">;

/** What the people in `people/` need to know. */
export interface PeopleState {
  city: CityState;
  residents: readonly Resident[];
}

export function useWorldState() {
  const city = useApi<CityState>("hour", "/city");
  const residents = useApi<Resident[]>("hour", "/city/residents");
  const data = useMemo<PeopleState | null>(
    () => (city.data && residents.data ? { city: city.data, residents: residents.data } : null), [city.data, residents.data]);
  return { data, error: city.error ?? residents.error, retry: () => void Promise.all([city.refetch(), residents.refetch()]) };
}

/** Rebuilt only when an address changes: with a new world, or when a company settles and its CEO moves there. */
export function useCity(state: PeopleState | null): City | null {
  const key = state && JSON.stringify([
    state.city.regions.map((r) => r.id), state.city.properties.map((p) => p.id), state.city.suppliers.map((s) => s.id),
    state.city.ceos.map((c) => c.home_region_id), state.residents.length, state.residents[0]?.id,
  ]);
  // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` stands for every part of the state that is used here
  return useMemo(() => (state ? createCity({ ...state.city, residents: state.residents }, state.city.ceos) : null), [key]);
}
