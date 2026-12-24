/** Where vehicles are. Deliveries follow the books; other traffic follows how many people are on their way to or from work. */
import type { CityState, Resident } from "../data.ts";
import { dist, lengthOf, randomFor } from "../layout/geometry.ts";
import type { City } from "../layout/map.ts";
import type { Hours, Point } from "../contract.ts";

export interface Position {
  x: number;
  z: number;
  heading: number;
}

/** The point at a distance along a way. */
export function along(points: readonly Point[], metres: number): Position {
  let left = Math.max(0, metres);
  for (let i = 1; i < points.length; i += 1) {
    const [a, b] = [points[i - 1]!, points[i]!];
    const d = dist(a, b);
    if (left <= d || i === points.length - 1) {
      const t = d ? Math.min(1, left / d) : 0;
      return { x: a[0] + (b[0] - a[0]) * t, z: a[1] + (b[1] - a[1]) * t, heading: Math.atan2(b[0] - a[0], b[1] - a[1]) };
    }
    left -= d;
  }
  const p = points[0] ?? [0, 0];
  return { x: p[0], z: p[1], heading: 0 };
}

export type Delivery = CityState["deliveries"][number];
export interface Van {
  delivery: Delivery;
  there: readonly Point[];
  back: readonly Point[];
  length: number;
  returning: number;
  start: Hours;
}
export const DRIVE = 0.62;
export const UNLOAD = 0.3;

/** One van per supplier and buyer; goods bought in the same hour travel together. */
export function vansOf(city: CityState, map: City): Van[] {
  const trips = new Map<string, Van>();
  for (const d of city.deliveries) {
    const key = `${d.tick}/${d.supplier_id}/${d.company_id}`;
    if (!d.place || trips.has(key)) continue;
    const [there, back] = [map.drive(`supplier:${d.supplier_id}`, d.place), map.drive(d.place, `supplier:${d.supplier_id}`)];
    if (!there || !back) continue;
    // Not all at once: each leaves within the first minutes of the hour in which it was booked.
    trips.set(key, { delivery: d, there, back, length: lengthOf(there), returning: lengthOf(back), start: d.tick + randomFor("van", key)() * 0.3 });
  }
  return [...trips.values()];
}

/** Position of a van at a moment, or null when it is not on the road. Easing stands for pulling up and braking. */
export function vanAt(van: Van, time: Hours): (Position & { phase: "delivering" | "unloading" | "returning" }) | null {
  const t = time - van.start;
  const ease = (k: number) => k * k * (3 - 2 * k) * 0.35 + k * 0.65;
  if (t < 0 || t > 2 * DRIVE + UNLOAD) return null;
  if (t < DRIVE) return { ...along(van.there, van.length * ease(t / DRIVE)), phase: "delivering" };
  if (t < DRIVE + UNLOAD) return { ...along(van.there, van.length), phase: "unloading" };
  return { ...along(van.back, van.returning * ease((t - DRIVE - UNLOAD) / DRIVE)), phase: "returning" };
}

/** People whose shift begins in the next hour or ended in the last one, as a share of everyone. */
export function commuting(residents: readonly Resident[], hour: number): number {
  if (!residents.length) return 0;
  const near = (a: number | null, b: number) => a !== null && Math.abs(((a - b + 36) % 24) - 12) <= 0.5;
  return residents.filter((r) => near(r.shift_start, hour + 0.5) || near(r.shift_end, hour - 0.5)).length / residents.length;
}
