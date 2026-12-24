/** Plain words for what people are doing. Only what the simulation recorded or planned is said. */
import type { PlaceId } from "../contract.ts";
import type { CityState } from "../data.ts";
import type { Outing, Step } from "./journeys.ts";

/** Suppliers and brands carry real names, so a journey never says that somebody deals with one of them by name. */
export function placeName(id: PlaceId, city: CityState): string {
  const [kind, number] = id.split(":");
  if (kind === "home") return number === "ceo" ? `the home of ${nameOfCeo(Number(id.split(":")[2]), city)}` : "home";
  if (id === "bank") return "the Bank of Novara";
  if (id === "city_hall") return "the city hall";
  if (kind === "supplier") {
    const supplier = city.suppliers.find((s) => s.id === Number(number));
    return supplier ? `a supplier of ${supplier.resource.toLowerCase()}` : "a supplier";
  }
  if (kind === "park") return `the park in ${city.regions.find((r) => r.id === Number(number))?.city ?? "town"}`;
  if (kind === "arcade") return `the arcade in ${city.regions.find((r) => r.id === Number(number))?.city ?? "town"}`;
  const property = city.properties.find((p) => p.id === Number(number));
  const tenant = property?.company_id ? city.companies.find((c) => c.id === property.company_id) : undefined;
  if (tenant) return `the ${property!.kind} of ${tenant.name}`;
  return property ? property.name.split(",")[0]! : "an address in town";
}

const nameOfCeo = (id: number | null, city: CityState) => city.ceos.find((c) => c.id === id)?.name ?? "another CEO";

const AT_HOME: Partial<Record<Outing["activity"], string>> = {
  sleep_in: "Sleeping in", papers: "Reading the papers at home", workout: "Working out at home", early_night: "Gone to bed early", hobby: "At home with a hobby",
  read: "Reading a book at home", party: "Throwing a party at home",
};
const OUT: Partial<Record<Outing["activity"], string>> = {
  run: "Running round the park", walk: "Walking in the park", coffee: "Having a coffee", dinner: "Out for dinner", drinks: "Out for drinks", show: "Out for a show", party: "At a party",
};

export function activity(step: Step, city: CityState, now: number): string {
  const place = placeName(step.place, city);
  const late = step.visit && now < step.visit.start_tick && step.doing !== "travel" ? "Waiting: " : "";
  switch (step.doing) {
    case "travel":
      return step.place.startsWith("home:") && !step.outing?.place.startsWith("home:ceo") ? "On the way home" : `On the way to ${place}`;
    case "home":
      return step.outing && step.outing.activity in AT_HOME ? AT_HOME[step.outing.activity]! : "At home";
    case "leisure":
      return `${step.outing ? (OUT[step.outing.activity] ?? "Out") : "Out"}${step.other !== null ? ` with ${nameOfCeo(step.other, city)}` : ""}`;
    case "work":
      if (step.outing) return step.outing.activity === "work_late" ? "Working late" : "At work early";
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
