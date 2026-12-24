/** Plain words for what people are doing. Only what the simulation recorded or planned is said. */
import type { PlaceId } from "../contract.ts";
import type { CityState } from "../data.ts";
import type { Step } from "./journeys.ts";

/** Suppliers and brands carry real names, so a journey never says that somebody deals with one of them by name. */
export function placeName(id: PlaceId, city: CityState): string {
  const [kind, number] = id.split(":");
  if (kind === "home") return "home";
  if (id === "bank") return "the Bank of Novara";
  if (id === "city_hall") return "the city hall";
  if (kind === "supplier") {
    const supplier = city.suppliers.find((s) => s.id === Number(number));
    return supplier ? `a supplier of ${supplier.resource.toLowerCase()}` : "a supplier";
  }
  if (kind === "arcade") return `the arcade in ${city.regions.find((r) => r.id === Number(number))?.city ?? "town"}`;
  const property = city.properties.find((p) => p.id === Number(number));
  const tenant = property?.company_id ? city.companies.find((c) => c.id === property.company_id) : undefined;
  if (tenant) return `the ${property!.kind} of ${tenant.name}`;
  return property ? property.name.split(",")[0]! : "an address in town";
}

const nameOfCeo = (id: number | null, city: CityState) => city.ceos.find((c) => c.id === id)?.name ?? "another CEO";

export function activity(step: Step, city: CityState, now: number): string {
  const place = placeName(step.place, city);
  const late = step.visit && now < step.visit.start_tick && step.doing !== "travel" ? "Waiting: " : "";
  switch (step.doing) {
    case "travel":
      return step.place.startsWith("home:") ? "On the way home" : `On the way to ${place}`;
    case "home":
      return "At home";
    case "work":
      return step.place.startsWith("property:") ? "At the company" : `At work at ${place}`;
    case "shop":
      return `Shopping at ${place}`;
    case "host":
      return `${late}Receiving ${nameOfCeo(step.other, city)}`;
    case "visit":
      return step.other !== null ? `${late}Meeting ${nameOfCeo(step.other, city)}` : `${late}Visiting ${place}`;
  }
}

/** 9.5 becomes 09:30. */
export function clockTime(time: number): string {
  const minutes = Math.floor((((time % 24) + 24) % 24) * 60 + 1e-6);
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}
