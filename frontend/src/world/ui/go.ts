/** Select something and bring the camera to it. */
import type { Hours, PlaceId } from "../contract.ts";
import type { CityState } from "../data.ts";
import type { City } from "../layout/map.ts";
import { actions } from "../store.ts";
import { ceoPlace, type Ceo, type Company } from "./facts.ts";

const NEAR = 70;
export const DISTRICT = 160;

function fly(city: City, id: PlaceId) {
  const place = city.place(id);
  if (place) actions.flyTo(place.centre, NEAR);
}

export function goToPlace(city: City, id: PlaceId) {
  actions.select({ type: "place", id });
  fly(city, id);
}

export function goToCeo(state: CityState, city: City, ceo: Ceo, time: Hours) {
  actions.select({ type: "ceo", id: ceo.id });
  fly(city, ceoPlace(state, ceo, time));
}

/** A company without a building has no address yet, so its CEO stands in for it. */
export function goToCompany(state: CityState, city: City, company: Company, time: Hours) {
  const ceo = state.ceos.find((c) => c.id === company.ceo_id);
  if (company.home_property_id) goToPlace(city, `property:${company.home_property_id}`);
  else if (ceo) goToCeo(state, city, ceo, time);
}

export function goToDistrict(city: City, regionId: number) {
  const district = city.plan.districts.find((d) => d.regionId === regionId);
  if (district) actions.flyTo(district.centre, DISTRICT);
}
