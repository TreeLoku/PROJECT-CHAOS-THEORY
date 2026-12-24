import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Schema } from "../../api/client.ts";
import { WorldClock } from "../clock.ts";
import type { CityState, Resident } from "../data.ts";
import { createCity } from "../layout/map.ts";
import { actions, getFlight, getView } from "../store.ts";
import { ceoActivity, residentActivity } from "./facts.ts";
import { Hud, setCameraSource, setMinimapSource } from "./Hud.tsx";
import { find, searchIndex } from "./search.ts";

/** Day 3, 10:00. */
const TICK = 58;
const food = { id: 1, name: "Food & dining", key: "food" };

const status: Schema<"WorldStatus"> = {
  id: 1, name: "Novara", status: "paused", current_tick: TICK, day: 3, hour: 10, speed: 1, next_tick_at: null, step_requests: 0,
  last_error: null, worker_heartbeat: null, worker_alive: true, last_closed_day: 2,
};
const region = (id: number, key: string, name: string): Schema<"RegionOut"> => ({
  id, key, name, city: `${name} City`, description: "", population: 2, population_share: 0.5, income_index: 1, rent_index: 1, unemployment: 0,
  companies: 1, properties: 2, properties_leased: 1,
});
const property = (id: number, change: Partial<Schema<"CityProperty">> = {}): Schema<"CityProperty"> => ({
  id, region_id: 1, kind: "studio", name: `Studio ${id}, Cinder Street`, capacity: 5, daily_rent: "35.39", company_id: null, leased_day: null,
  last_company: null, vacated_day: null, staff: 0, ...change,
});
const company = (id: number, name: string, ceo: string, change: Partial<Schema<"CityCompany">> = {}): Schema<"CityCompany"> => ({
  id, name, status: "active", ceo_id: id, ceo_name: ceo, established: true, home_property_id: id, production_property_id: id, focus_market: food,
  headcount: 4, valuation: "10029.43", revenue_7d: "6275.60", profit_7d: "-116.33", founded_day: 1, closed_day: null, produced_today: 9,
  stock_units: 72, sold_today: 92, products: [{ id: 7, name: "Core Harvest Box", market: food, price: "13.45", stock: 55, sold_today: 45 }], ...change,
});
const ceo = (id: number, name: string, change: Partial<Schema<"CityCeo">> = {}): Schema<"CityCeo"> => ({
  id, name, company_id: id, status: "idle", home_region_id: 1, objective: "Own the largest company.",
  latest_decision: { day: 3, type: "efficiency", summary: "We make less.", source: "mock" }, mood: null, mood_event: null, visits: [], mind: null, ...change,
});
const visit = (id: number, at: number, change: Partial<Schema<"Visit">> = {}): Schema<"Visit"> => ({
  id, kind: "bank", place: "bank", start_tick: 48 + at, end_tick: 49 + at, purpose: `Purpose ${id}.`, status: "planned", outcome: null, other_ceo_id: null, ...change,
});

const base: CityState = {
  tick: TICK, day: 3, hour: 10, population: 4, employed: 3, unemployed: 1, active_companies: 1,
  regions: [region(1, "solhaven", "Solhaven Coast"), region(2, "ironvale", "Ironvale")],
  properties: [property(1, { company_id: 1, staff: 3 }), property(2, { last_company: { id: 2, name: "Datum House" }, vacated_day: 2 }), property(3)],
  companies: [
    company(1, "Velocita", "Marcus"),
    company(2, "Datum House", "Sophia", { status: "bankrupt", closed_day: 2, home_property_id: null, production_property_id: null, products: [] }),
  ],
  suppliers: [{ id: 1, name: "Cargill", resource: "Grain", region_id: 2, sold_today: 90 }],
  brands: [{ id: 1, name: "Lidl", market: food, units_sold_today: 87 }],
  ceos: [ceo(1, "Marcus"), ceo(2, "Sophia")],
  purchases: [
    { tick: TICK, customer_id: 3, place: "property:1", company_id: 1, amount: "13.45", items: [{ product_id: 7, product: "Core Harvest Box", quantity: 1 }] },
    { tick: TICK - 1, customer_id: 1, place: "arcade:1", company_id: null, amount: "5.00", items: [] },
  ],
  deliveries: [{ id: 90, tick: 54, supplier_id: 1, company_id: 1, place: "property:1", resource: "Grain", quantity: 90, amount: "171.90" }],
  effects: [{ id: 5, kind: "interest_rate", title: "The bank raises its rate", region_id: null, market_id: null, end_day: 6 }],
};
const resident = (id: number, change: Partial<Resident> = {}): Resident => ({
  id, name: `Person ${id}`, segment: "value", region_id: 1, employer: "company", company_id: 1, role: "production", salary: "76.99",
  workplace: "property:1", shift_start: 6, shift_end: 15, shopping_hour: 16, ...change,
});
const jobless = { employer: null, company_id: null, role: null, salary: null, workplace: null, shift_start: null, shift_end: null } as const;
const residents = [resident(1), resident(2, { shift_start: 12, shift_end: 21 }), resident(3), resident(4, jobless)];

beforeEach(() => {
  const answers: Record<string, unknown> = {
    "/auth/session": { admin: false, admin_enabled: true },
    "/events": { items: [], next_before: null },
  };
  vi.stubGlobal("fetch", vi.fn((url: string) => {
    const path = url.replace("/api", "").split("?")[0] ?? "";
    return Promise.resolve(path in answers ? Response.json(answers[path]) : Response.json({ detail: "Not here." }, { status: 404 }));
  }));
});
afterEach(() => {
  cleanup();
  act(actions.reset);
  setMinimapSource(() => []);
  setCameraSource(() => null);
  vi.unstubAllGlobals();
});

function open(change: Partial<CityState> = {}) {
  const state = { city: { ...base, ...change }, residents };
  const city = createCity({ ...state.city, residents }, state.city.ceos);
  const clock = new WorldClock(() => 0);
  clock.sync(status);
  clock.advance();
  const view = render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter><Hud state={state} city={city} clock={clock} status={status} /></MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...view, city, user: userEvent.setup() };
}
const details = () => within(screen.getByRole("complementary", { name: "Details" }));
const select = (...args: Parameters<typeof actions.select>) => act(() => actions.select(...args));

describe("search", () => {
  it("opens with /, moves with the arrows and takes a company to its building", async () => {
    const { user, city } = open();
    await user.keyboard("/");
    const field = screen.getByRole("combobox", { name: /^Search/ });
    expect(document.activeElement).toBe(field);
    await user.keyboard("velo");
    const names = () => screen.getAllByRole("option").map((o) => [o.firstChild?.textContent, o.getAttribute("aria-selected")]);
    expect(names()).toEqual([["Velocita", "true"], ["Marcus", "false"], ["Studio 1, Cinder Street", "false"]]);
    await user.keyboard("{ArrowDown}");
    expect(field.getAttribute("aria-activedescendant")).toBe(screen.getByRole("option", { selected: true }).id);
    await user.keyboard("{ArrowUp}{Enter}");
    expect(getView().selected).toEqual({ type: "place", id: "property:1" });
    expect(getFlight()?.to).toEqual(city.place("property:1")?.centre);
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("flies to the place of a CEO's current visit", async () => {
    const { user, city } = open({ ceos: [ceo(1, "Marcus", { visits: [visit(1, 10)] }), ceo(2, "Sophia")] });
    await user.type(screen.getByRole("combobox", { name: /^Search/ }), "marc{Enter}");
    expect(getView().selected).toEqual({ type: "ceo", id: 1 });
    expect(getFlight()?.to).toEqual(city.place("bank")?.centre);
  });

  it("closes with Escape without touching the selection", async () => {
    const { user } = open();
    select({ type: "place", id: "bank" });
    await user.type(screen.getByRole("combobox", { name: /^Search/ }), "velo{Escape}");
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(getView().selected).toEqual({ type: "place", id: "bank" });
  });

  it("finds suppliers, districts and places, but no residents", () => {
    const index = searchIndex(base);
    expect(find(index, "cargill")[0]?.target).toEqual({ type: "place", id: "supplier:1" });
    expect(find(index, "ironvale")[0]?.target).toEqual({ type: "district", id: 2 });
    expect(find(index, "city hall")[0]?.target).toEqual({ type: "place", id: "city_hall" });
    expect(find(index, "person")).toEqual([]);
  });
});

describe("places", () => {
  it("shows the company behind a building", () => {
    open();
    select({ type: "place", id: "property:1" });
    const text = screen.getByRole("complementary", { name: "Details" }).textContent;
    for (const part of ["Studio 1, Cinder Street", "Studio in Solhaven Coast", "Food & dining", "3 of 5 places", "Core Harvest Box", "€13.45", "€6,276", "−€116", "Active"]) {
      expect(text).toContain(part);
    }
    expect(details().getByRole("link", { name: "Velocita" }).getAttribute("href")).toBe("/companies/1");
  });

  it("tells who left a vacant building, and only if that is recorded", () => {
    open();
    select({ type: "place", id: "property:2" });
    const panel = screen.getByRole("complementary", { name: "Details" });
    expect(panel.textContent).toContain("Vacant");
    expect(panel.textContent).toContain("€35.39");
    expect(panel.textContent).toContain("The last company here was Datum House. It left on day 2. The business closed on day 2.");
    select({ type: "place", id: "property:3" });
    expect(details().getByText("No earlier company is recorded.")).toBeTruthy();
  });

  it("says that the brands in the arcade are not involved", () => {
    open();
    select({ type: "place", id: "arcade:1" });
    expect(details().getAllByText(/not involved/)).toHaveLength(1);
    expect(details().getByText("Lidl")).toBeTruthy();
  });

  it("counts the people of a home without naming them", () => {
    const { city } = open();
    const [key, ids] = [...city.plan.homes].find(([, living]) => living.includes(4)) ?? ["", []];
    select({ type: "place", id: key });
    expect(details().getByText("Residents").nextSibling?.textContent).toBe(String(ids.length));
    expect(details().queryByText(/Person/)).toBeNull();
  });
});

describe("a CEO", () => {
  it("can be followed, watched from another distance and left again", async () => {
    const { user } = open();
    select({ type: "ceo", id: 1 });
    await user.click(details().getByRole("button", { name: "Follow Marcus" }));
    expect(getView()).toMatchObject({ mode: "follow", follow: { id: 1, mode: "close" } });
    await user.click(details().getByRole("button", { name: "Cinematic" }));
    expect(getView().follow).toEqual({ id: 1, mode: "cinematic" });
    select(null);
    expect(details().getByRole("heading", { name: "Marcus" })).toBeTruthy();
    await user.click(details().getByRole("button", { name: "Stop following" }));
    expect(getView().follow).toBeNull();
  });

  it("without visits has no appointments, and rules are called rules", () => {
    open();
    select({ type: "ceo", id: 1 });
    expect(details().getByText("No appointments today")).toBeTruthy();
    expect(details().getByText(/Day 3, decided by built-in rules/)).toBeTruthy();
    expect(details().queryByRole("heading", { name: "Appointments today" })).toBeNull();
  });

  it("follows the appointments of the day", () => {
    const visits = [visit(1, 9, { status: "completed", outcome: "Agreed." }), visit(2, 12), visit(3, 11, { status: "cancelled" }), visit(4, 33)];
    const marcus = ceo(1, "Marcus", { visits });
    expect(ceoActivity(base, marcus, 48 + 9.5)).toBe("Purpose 1.");
    expect(ceoActivity(base, marcus, 48 + 11.5)).toBe("Free until 12:00");
    expect(ceoActivity(base, marcus, 48 + 14)).toBe("No more appointments today");
    expect(ceoActivity(base, ceo(2, "Sophia"), 60)).toBe("Company closed on day 2");
    open({ ceos: [marcus, ceo(2, "Sophia")] });
    select({ type: "ceo", id: 1 });
    expect(details().getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "09:00CompletedPurpose 1.Agreed.", "11:00CancelledPurpose 3.", "12:00PlannedPurpose 2.",
    ]);
  });
});

describe("a resident", () => {
  it("does only what shift and purchases support", () => {
    const at = (person: Resident, h: number, change: Partial<CityState> = {}) =>
      residentActivity({ city: { ...base, tick: 48 + h, ...change }, residents }, person, 48 + h + 0.5);
    expect(at(residents[0]!, 10)).toBe("At work");
    expect(at(residents[1]!, 10)).toBe("Off work");
    expect(at(residents[2]!, 10)).toBe("Shopping at Studio 1, Cinder Street");
    expect(at(residents[0]!, 16)).toBe("Free to shop, but bought nothing this hour");
    expect(at(residents[3]!, 10)).toBe("Not working");
  });

  it("shows the job and nothing about what was bought or where the person lives", () => {
    open();
    select({ type: "resident", id: 3 });
    const text = screen.getByRole("complementary", { name: "Details" }).textContent ?? "";
    expect(text).toContain("Velocita");
    expect(text).toContain("€76.99");
    expect(text).toContain("06:00 to 15:00");
    expect(text).toContain("Watches prices closely");
    expect(text).not.toMatch(/Harvest|13\.45|Solhaven|home/i);
  });
});

it("shows a delivery with its destination", () => {
  open();
  select({ type: "delivery", id: 90 });
  const text = screen.getByRole("complementary", { name: "Details" }).textContent;
  for (const part of ["Cargill", "Grain", "90 units", "€171.90", "Studio 1, Cinder Street", "Day 3, 06:00"]) expect(text).toContain(part);
});

it("undoes following, then the street, then the selection with Escape", async () => {
  const { user } = open();
  act(() => actions.follow(1));
  await user.keyboard("{Escape}");
  expect(getView()).toMatchObject({ mode: "city", follow: null, selected: { type: "ceo", id: 1 } });
  act(() => actions.setMode("street"));
  await user.keyboard("{Escape}");
  expect(getView()).toMatchObject({ mode: "city", selected: { type: "ceo", id: 1 } });
  await user.keyboard("{Escape}");
  expect(getView().selected).toBeNull();
  expect(screen.queryByRole("complementary")).toBeNull();
});

it("counts this hour's purchases, lists events in force and flies to districts", async () => {
  const { user, city } = open();
  expect(screen.getByText("purchases this hour").nextSibling?.textContent).toBe("1");
  expect(screen.getByText("Day 3, 10:30")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Events" }));
  expect(screen.getByText("The bank raises its rate")).toBeTruthy();
  expect(await screen.findByText("No major events yet.")).toBeTruthy();
  await user.click(screen.getByRole("button", { name: "Districts" }));
  await user.click(screen.getByRole("button", { name: /^Ironvale/ }));
  expect(getFlight()).toMatchObject({ to: city.plan.districts.find((d) => d.regionId === 2)?.centre, distance: 160 });
});

it("draws the markers and the camera it is given", () => {
  setMinimapSource(() => [{ x: 3, z: 4, colour: "#d2452f" }]);
  setCameraSource(() => ({ x: 10, z: 20, heading: Math.PI / 2 }));
  const { container } = open();
  expect(container.querySelector("circle[cx='3'][cy='4']")?.getAttribute("fill")).toBe("#d2452f");
  expect(container.querySelector("[transform]")?.getAttribute("transform")).toBe("translate(10 20) rotate(-90)");
});

it("tells how a CEO feels, what they want and where they will be tonight", () => {
  const mind: Schema<"Mind"> = {
    day: 2, mood: "restless", energy: 60, stress: 40, confidence: 50, needs: { security: 50, status: 50, company: 50, novelty: 10, craft: 50 },
    thoughts: ["I need something new."], considered: [], past_goals: [], history: [], experience: {},
    goal: { kind: "ally", label: "Work with Sophia", why: "Together we are stronger", company_id: 2, started_day: 2, due_day: 9, start_value: 0, target_value: 1, value: 0, progress: 0 },
    feelings: [{ company_id: 2, ceo: "Sophia", feeling: 50, label: "friend", why: "We had a good time", day: 2 }],
    today: [{ start_hour: 19, end_hour: 21, activity: "dinner", place: "arcade:1", with_company_id: 2, reason: "Hungry" }],
  };
  open({ ceos: [ceo(1, "Marcus", { mind }), ceo(2, "Sophia")] });
  act(() => actions.select({ type: "ceo", id: 1 }));
  expect(screen.getByText("Feels restless")).toBeTruthy();
  expect(screen.getByText("“I need something new.”")).toBeTruthy();
  expect(screen.getByText("Work with Sophia")).toBeTruthy();
  expect(screen.getByText("Goes out for dinner with Sophia")).toBeTruthy();
});
