import { describe, expect, it } from "vitest";
import { along, ceoDay, journeyTime, METRES_PER_HOUR, residentDay, stepAt, type Purchase, type Step } from "./journeys.ts";
import { sampleState } from "./sample.ts";

function wholeDay(steps: readonly Step[], from: number) {
  expect(steps[0]!.start).toBe(from);
  expect(steps.at(-1)!.end).toBe(from + 24);
  let place = steps[0]!.place;
  steps.forEach((step, i) => {
    expect(step.end).toBeGreaterThan(step.start);
    if (i > 0) expect(step.start).toBe(steps[i - 1]!.end);
    if (step.doing === "travel") {
      expect(step.from).toBe(place);
      expect(step.place).not.toBe(place);
    } else if (steps[i - 1]?.doing !== "travel") {
      expect(step.place).toBe(place);
    }
    place = step.place;
  });
}

describe("a resident's day", () => {
  it.each(Array.from({ length: 15 }, (_, i) => 7 + i))("has no gaps and no jumps with the purchases of %i:00", (hour) => {
    const { state, map } = sampleState(200, 3, hour);
    for (const r of state.residents) {
      const own = state.city.purchases.filter((p) => p.customer_id === r.id);
      const steps = residentDay(r, own, state.city.tick, map);
      wholeDay(steps, 48);
      expect(steps[0]!.place).toBe(`home:${r.id}`);
      expect(steps.at(-1)!.place).toBe(`home:${r.id}`);
      const hours = new Set(own.map((p) => p.tick));
      for (const tick of hours) {
        const shop = steps.find((s) => s.doing === "shop" && s.purchase?.tick === tick);
        expect(own.filter((p) => p.tick === tick).map((p) => p.place), `${r.name} at ${tick}`).toContain(shop?.place);
        expect(shop!.start).toBeGreaterThan(tick);
        expect(shop!.end).toBeLessThan(tick + 2);
      }
      expect(steps.filter((s) => s.doing === "shop")).toHaveLength(hours.size);
    }
  });

  it("does not change what was already shown when a purchase arrives, nor when it is no longer reported", () => {
    const { state, map } = sampleState(200, 3, 14);
    for (const p of state.city.purchases) {
      const r = state.residents.find((one) => one.id === p.customer_id)!;
      const own = state.city.purchases.filter((q) => q.customer_id === r.id);
      const plain = residentDay(r, [], p.tick, map);
      const shopping = residentDay(r, own, p.tick, map);
      for (const time of [p.tick + 0.02, p.tick + 1.999]) {
        const [a, b] = [stepAt(plain, time)!, stepAt(shopping, time)!];
        expect(b.place, `${r.name} at ${time}`).toBe(a.place);
      }
    }
  });

  it("is spent at work during the shift", () => {
    const { state, map } = sampleState();
    for (const r of state.residents.filter((one) => one.workplace && one.shift_start !== null)) {
      const steps = residentDay(r, [], 60, map);
      expect(stepAt(steps, 48 + r.shift_start! + 0.01)).toMatchObject({ doing: "work", place: r.workplace });
      expect(stepAt(steps, 48 + r.shift_end! - 0.01)).toMatchObject({ doing: "work", place: r.workplace });
    }
  });
});

describe("a CEO's day", () => {
  const { state, map } = sampleState();
  const days = new Map(state.city.ceos.map((c) => [c.id, ceoDay(c, state.city, state.city.tick, map)]));

  it("has no gaps, and every visit happens on time", () => {
    for (const ceo of state.city.ceos) {
      const steps = days.get(ceo.id)!;
      wholeDay(steps, 48);
      for (const visit of ceo.visits) {
        const there = steps.find((s) => s.visit?.id === visit.id && s.doing !== "travel");
        expect(there).toMatchObject({ place: visit.place, end: visit.end_tick });
        expect(there!.start).toBeLessThan(visit.start_tick + 0.5);
      }
    }
  });

  it("brings both sides of a meeting to the same place", () => {
    for (const guest of state.city.ceos) {
      for (const visit of guest.visits.filter((v) => v.other_ceo_id !== null)) {
        const middle = visit.start_tick + 0.7;
        const [mine, theirs] = [guest.id, visit.other_ceo_id!].map((id) => stepAt(days.get(id)!, middle)!) as [Step, Step];
        expect(mine).toMatchObject({ place: visit.place, other: visit.other_ceo_id });
        expect(theirs).toMatchObject({ place: visit.place, other: guest.id });
        // One of them receives the other, and it is the one whose building it is.
        expect([mine.doing, theirs.doing].sort()).toEqual(["host", "visit"]);
        const owner = state.city.properties.find((p) => `property:${p.id}` === visit.place)!.company_id;
        expect(mine.doing).toBe(owner === guest.company_id ? "host" : "visit");
      }
    }
  });

  it("walks at a natural pace when there is time", () => {
    const paces = [...days.values()].flat().filter((s) => s.doing === "travel").map((s) => journeyTime(map.route(s.from!, s.place)) / (s.end - s.start));
    expect(paces.filter((p) => p < 1.05).length / paces.length).toBeGreaterThan(0.7);
    expect(Math.max(...paces)).toBeLessThan(6);
  });

  it("stays at home without a company building", () => {
    const [ceo] = state.city.ceos;
    const closed = { ...state.city, companies: state.city.companies.map((c) => (c.id === ceo!.company_id ? { ...c, status: "bankrupt" } : c)) };
    const steps = ceoDay({ ...ceo!, visits: [] }, { ...closed, ceos: [] }, 60, map);
    expect(steps).toHaveLength(1);
    expect(steps[0]).toMatchObject({ doing: "home", place: `home:ceo:${ceo!.id}` });
  });
});

it("moves evenly along a route from door to door", () => {
  const { map, state } = sampleState();
  const route = map.route(`home:${state.residents[0]!.id}`, "bank")!;
  const at = { x: 0, z: 0, heading: 0, mode: "walk" as const };
  const first = { ...along(route, 0, at) };
  expect([first.x, first.z]).toEqual([...route.legs[0]!.points[0]!]);
  let before = first;
  for (let i = 1; i <= 400; i += 1) {
    const now = { ...along(route, i / 400, at) };
    if (now.mode === "walk" && before.mode === "walk") expect(Math.hypot(now.x - before.x, now.z - before.z)).toBeLessThan((journeyTime(route) * METRES_PER_HOUR) / 400 + 1e-6 + 4 * Number(route.legs.length > 1));
    before = now;
  }
  const end = route.legs.at(-1)!.points.at(-1)!;
  expect(before.x).toBeCloseTo(end[0]);
  expect(before.z).toBeCloseTo(end[1]);
});

describe("a shopper with a full basket", () => {
  const { state, map } = sampleState(200, 3, 12);
  const pace = (s: Step) => journeyTime(map.route(s.from!, s.place)) * METRES_PER_HOUR / (s.end - s.start) / 60;

  it("goes to one shop when several sales were booked in the same hour, the biggest of them", () => {
    const person = { ...state.residents[0]!, workplace: null, shift_start: null, shift_end: null };
    const sale = (place: string, amount: string): Purchase => ({ tick: 60, customer_id: person.id, place, company_id: null, amount, items: [] });
    const steps = residentDay(person, [sale("arcade:1", "4.00"), sale("property:2", "30.00"), sale("property:4", "9.00")], 60.5, map);
    expect(steps.filter((s) => s.doing === "shop").map((s) => s.place)).toEqual(["property:2"]);
  });

  it("nobody has to run through the city like a car", () => {
    const paces = state.residents.flatMap((r) => residentDay(r, state.city.purchases.filter((p) => p.customer_id === r.id), 60.5, map)).filter((s) => s.doing === "travel").map(pace);
    expect(paces.length).toBeGreaterThan(200);
    expect(Math.max(...paces)).toBeLessThan(3);
  });
});
