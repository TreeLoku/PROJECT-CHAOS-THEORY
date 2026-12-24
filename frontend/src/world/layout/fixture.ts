/** City facts for tests, in the proportions of the real simulation. */
import type { CityFacts } from "./plan.ts";

const KEYS = ["solhaven", "kessler", "ironvale", "meridia", "northreach"];
const SHARE = [0.28, 0.18, 0.22, 0.2, 0.12];
const PER_100: Record<string, number> = { studio: 5, workshop: 3, factory: 2, outlet: 5 };

export function facts(population: number): CityFacts {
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
