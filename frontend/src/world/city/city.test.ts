import { describe, expect, it } from "vitest";
import { blocked, roofAt } from "../camera/walls.ts";
import type { CityState, Resident } from "../data.ts";
import { dist } from "../layout/geometry.ts";
import { facts } from "../layout/fixture.ts";
import { createCity } from "../layout/map.ts";
import { prosperityOf, shelvesOf, tenantsOf } from "./tenants.ts";
import { along, commuting, DRIVE, UNLOAD, vanAt, vansOf } from "./vehicles.ts";

const input = facts(600);
const map = createCity(input, []);
const outlet = input.properties.find((p) => p.kind === "outlet")!;
const [studio, closed] = input.properties.filter((p) => p.kind === "studio");

const company = {
  id: 1, name: "Middle Path", ceo_name: "Olivia", status: "active", valuation: "31000.00", stock_units: 40, focus_market: { id: 1, name: "Books", key: "books" },
};
const state = {
  companies: [company],
  suppliers: [{ id: 1, name: "Supplier one" }],
  properties: input.properties.map((p) => ({
    ...p, company_id: p === studio || p === outlet ? 1 : null, last_company: p === closed ? { id: 2, name: "Gone Ltd" } : null,
  })),
  deliveries: [
    { id: 1, tick: 318, supplier_id: 1, company_id: 1, place: `property:${outlet.id}`, resource: "Paper", quantity: 5, amount: "1.00" },
    { id: 2, tick: 318, supplier_id: 1, company_id: 1, place: `property:${outlet.id}`, resource: "Ink", quantity: 5, amount: "1.00" },
    { id: 3, tick: 318, supplier_id: 1, company_id: 1, place: null, resource: "Ink", quantity: 5, amount: "1.00" },
  ],
} as unknown as CityState;

describe("buildings follow the books", () => {
  const tenants = tenantsOf(state);
  it("shows the tenant's name and colour, and closes a building whose company is gone", () => {
    expect(tenants.get(`property:${studio!.id}`)).toMatchObject({ label: "Middle Path", vacant: false, prosperity: 2, closed: null });
    expect(tenants.get(`property:${closed!.id}`)).toMatchObject({ vacant: true, closed: "Gone Ltd", label: "" });
    expect(tenants.get("supplier:1")).toMatchObject({ label: "Supplier one" });
  });
  it("grows with the value of the company and fills shelves with its stock", () => {
    expect(["0", "15000", "59999", "60000"].map(prosperityOf)).toEqual([0, 1, 2, 3]);
    expect([0, 1, 30, 31, 60, 900].map(shelvesOf)).toEqual([0, 0.25, 0.5, 0.75, 1, 1]);
  });
});

describe("deliveries", () => {
  const vans = vansOf(state, map);
  const van = vans[0]!;
  it("sends one van per supplier and buyer in the hour of the purchase, and none without an address", () => {
    expect(vans).toHaveLength(1);
    expect(van.start).toBeGreaterThanOrEqual(318);
    expect(van.start).toBeLessThan(318.31);
  });
  it("drives from the supplier to the buyer and back without a jump", () => {
    expect(vanAt(van, van.start - 0.01)).toBeNull();
    expect(vanAt(van, van.start + 2 * DRIVE + UNLOAD + 0.01)).toBeNull();
    const steps = Array.from({ length: 1001 }, (_, i) => vanAt(van, van.start + ((2 * DRIVE + UNLOAD) * i) / 1000.001)!);
    // Turning round at the door may cross to the other lane.
    const step = (3 * Math.max(van.length, van.returning)) / 1000 / DRIVE + 9;
    for (let i = 1; i < steps.length; i += 1) expect(dist([steps[i]!.x, steps[i]!.z], [steps[i - 1]!.x, steps[i - 1]!.z])).toBeLessThan(step);
    const door = map.place(`property:${outlet.id}`)!.door.at;
    const stop = vanAt(van, van.start + DRIVE + UNLOAD / 2)!;
    expect(stop.phase).toBe("unloading");
    expect(dist([stop.x, stop.z], door)).toBeLessThan(40);
    expect(new Set(steps.map((s) => s.phase))).toEqual(new Set(["delivering", "unloading", "returning"]));
  });
});

it("finds points along a way, also beyond its ends", () => {
  const way = [[0, 0], [0, 10], [10, 10]] as const;
  expect(along(way, 5)).toMatchObject({ x: 0, z: 5, heading: 0 });
  expect(along(way, 15)).toMatchObject({ x: 5, z: 10 });
  expect(along(way, 99)).toMatchObject({ x: 10, z: 10 });
  expect(along(way, -5)).toMatchObject({ x: 0, z: 0 });
});

it("counts who is on the way to or from work, also around midnight", () => {
  const people = [{ shift_start: 8, shift_end: 16 }, { shift_start: 0, shift_end: 8 }, { shift_start: null, shift_end: null }, { shift_start: 14, shift_end: 22 }] as unknown as Resident[];
  expect(commuting(people, 7.6)).toBe(0.25);
  expect(commuting(people, 23.6)).toBe(0.25);
  expect(commuting(people, 11)).toBe(0);
  expect(commuting([], 8)).toBe(0);
});

describe("a walking visitor", () => {
  it("can stand at every door but not inside, in the canal or outside the city", () => {
    for (const lot of map.plan.lots.filter((l) => l.kind !== "garden")) {
      const [sin, cos] = [Math.sin(lot.heading), Math.cos(lot.heading)];
      expect(blocked(map.plan, lot.front[0] + sin * 1.2, lot.front[1] + cos * 1.2), lot.key).toBe(false);
      expect(blocked(map.plan, lot.front[0] - sin * (lot.depth / 2), lot.front[1] - cos * (lot.depth / 2)), lot.key).toBe(true);
    }
    const canal = map.plan.cells.find((c) => c.use === "canal")!;
    expect(blocked(map.plan, canal.centre[0], canal.centre[1])).toBe(true);
    expect(blocked(map.plan, 5000, 0)).toBe(true);
  });
  it("flies over roofs", () => {
    const lot = map.plan.lots.find((l) => l.kind === "studio")!;
    expect(roofAt(map.plan, lot.front[0] - Math.sin(lot.heading) * 3, lot.front[1] - Math.cos(lot.heading) * 3)).toBeGreaterThan(5);
    expect(roofAt(map.plan, 5000, 0)).toBe(0);
  });
});
