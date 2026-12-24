import { describe, expect, it } from "vitest";
import { dist } from "./geometry.ts";
import { Navigation } from "./navigation.ts";
import { planCity, type CityFacts, type Lot } from "./plan.ts";

const KEYS = ["solhaven", "kessler", "ironvale", "meridia", "northreach"];
const SHARE = [0.28, 0.18, 0.22, 0.2, 0.12];
const PER_100: Record<string, number> = { studio: 5, workshop: 3, factory: 2, outlet: 5 };

function facts(population: number): CityFacts {
  let id = 0;
  return {
    regions: KEYS.map((key, i) => ({ id: i + 1, key })),
    properties: KEYS.flatMap((_, i) =>
      Object.entries(PER_100).flatMap(([kind, per]) =>
        Array.from({ length: Math.max({ studio: 12, factory: 2 }[kind] ?? 3, Math.round((SHARE[i]! * population * per) / 100)) }, () => ({
          id: ++id, region_id: i + 1, kind,
        })))),
    suppliers: Array.from({ length: 11 }, (_, i) => ({ id: i + 1, region_id: (i % 5) + 1 })),
    residents: Array.from({ length: population }, (_, i) => ({ id: i + 1, region_id: SHARE.findIndex((_, k) => (i + 0.5) / population < SHARE.slice(0, k + 1).reduce((a, b) => a + b)) + 1 })),
  };
}

/** Corners of the ground a building covers, slightly shrunk so that party walls may touch. */
function corners(lot: Lot) {
  const [ox, oz] = [Math.sin(lot.heading), Math.cos(lot.heading)];
  const w = lot.width / 2 - 0.1;
  const at = (s: number, d: number) => [lot.front[0] + oz * s - ox * d, lot.front[1] - ox * s - oz * d] as const;
  return [at(-w, 0.1), at(w, 0.1), at(w, lot.depth - 0.1), at(-w, lot.depth - 0.1)];
}
function overlap(a: Lot, b: Lot): boolean {
  const [p, q] = [corners(a), corners(b)];
  for (const heading of [a.heading, a.heading + Math.PI / 2, b.heading, b.heading + Math.PI / 2]) {
    const axis = [Math.sin(heading), Math.cos(heading)] as const;
    const on = (c: typeof p) => c.map((v) => v[0] * axis[0] + v[1] * axis[1]);
    const [i, j] = [on(p), on(q)];
    if (Math.max(...i) < Math.min(...j) || Math.max(...j) < Math.min(...i)) return false;
  }
  return true;
}

describe.each([60, 600, 4000])("the city plan for %i residents", (population) => {
  const input = facts(population);
  const plan = planCity(input);
  const ids = [...plan.places.keys()];

  it("gives every property, supplier, hall and resident one address", () => {
    for (const p of input.properties) expect(plan.places.get(`property:${p.id}`)?.regionId).toBe(p.region_id);
    for (const s of input.suppliers) expect(plan.places.has(`supplier:${s.id}`)).toBe(true);
    for (const r of input.regions) expect(plan.places.has(`arcade:${r.id}`)).toBe(true);
    for (const r of input.residents) expect(plan.places.get(`home:${r.id}`)?.regionId).toBe(r.region_id);
    expect(plan.places.has("bank") && plan.places.has("city_hall")).toBe(true);
    expect(new Set(plan.lots.map((l) => l.key)).size).toBe(plan.lots.length);
  });

  it("has no two buildings on the same ground", () => {
    for (const cell of plan.cells) {
      const own = plan.lots.filter((l) => l.cell === cell.index);
      own.forEach((a, i) => own.slice(i + 1).forEach((b) => expect(overlap(a, b), `${a.key} and ${b.key}`).toBe(false)));
    }
  });

  it("is the same every time", () => {
    expect(planCity(facts(population)).lots).toEqual(plan.lots);
  });

  it("connects every pair of places without jumps", () => {
    const ways = new Navigation(plan);
    for (let i = 0; i < 300; i += 1) {
      const [from, to] = [ids[(i * 37) % ids.length]!, ids[(i * 101 + 5) % ids.length]!];
      const route = ways.route(from, to)!;
      expect(route.length).toBeLessThan(5000);
      expect(dist(route.legs[0]!.points[0]!, plan.places.get(from)!.door.at)).toBeLessThan(0.01);
      expect(dist(route.legs.at(-1)!.points.at(-1)!, plan.places.get(to)!.door.at)).toBeLessThan(0.01);
      for (const leg of route.legs) for (const p of leg.points) expect(p.every(Number.isFinite)).toBe(true);
      expect(ways.route(from, to)).toBe(route);
    }
  });

  it("keeps vehicles on the street and walkers off the water", () => {
    const ways = new Navigation(plan);
    const shops = ids.filter((id) => id.startsWith("property"));
    for (let i = 0; i + 1 < Math.min(120, shops.length); i += 1) {
      for (const p of [...ways.drive(shops[i]!, shops[i + 1]!)!, ...ways.walk(shops[i]!, shops[i + 1]!)!]) {
        for (const cell of plan.cells.filter((c) => c.use === "canal")) {
          const [nw, ne, se, sw] = cell.build;
          const inside = p[0] > Math.max(nw[0], sw[0]) && p[0] < Math.min(ne[0], se[0]) && p[1] > Math.max(nw[1], ne[1]) && p[1] < Math.min(sw[1], se[1]);
          expect(inside).toBe(false);
        }
      }
    }
  });
});

describe("the default city", () => {
  it("is compact enough to walk within a district", () => {
    const plan = planCity(facts(600));
    const ways = new Navigation(plan);
    for (const region of [1, 2, 3, 4, 5]) {
      const lengths = plan.lots.filter((l) => l.regionId === region && l.kind !== "garden").map((l) => ways.route(l.key, `arcade:${region}`)!.length).sort((a, b) => a - b);
      expect(lengths[Math.floor(lengths.length / 2)]!).toBeLessThan(200);
    }
  });
});
