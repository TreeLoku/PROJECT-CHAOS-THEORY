/** Small 2D helpers for the street plan. x points east, z points south, as seen from above. */
import type { Point } from "../contract.ts";

export const add = (a: Point, b: Point): Point => [a[0] + b[0], a[1] + b[1]];
export const sub = (a: Point, b: Point): Point => [a[0] - b[0], a[1] - b[1]];
export const scale = (a: Point, k: number): Point => [a[0] * k, a[1] * k];
export const lerp = (a: Point, b: Point, t: number): Point => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
export const dist = (a: Point, b: Point): number => Math.hypot(a[0] - b[0], a[1] - b[1]);
export const unit = (a: Point): Point => scale(a, 1 / (Math.hypot(a[0], a[1]) || 1));
/** Rotation around y that turns +z towards this direction. */
export const heading = (d: Point): number => Math.atan2(d[0], d[1]);

export function lengthOf(points: readonly Point[]): number {
  let total = 0;
  for (let i = 1; i < points.length; i += 1) total += dist(points[i - 1]!, points[i]!);
  return total;
}

/** Corners in the order north-west, north-east, south-east, south-west. */
export type Quad = readonly [Point, Point, Point, Point];
/** One distance per side: north, east, south, west. */
export type Insets = readonly [number, number, number, number];

function meet(p: Point, d: Point, q: Point, e: Point): Point {
  const cross = d[0] * e[1] - d[1] * e[0];
  if (Math.abs(cross) < 1e-9) return q;
  const t = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / cross;
  return add(p, scale(d, t));
}

/** Moves every side inwards by its own distance. */
export function inset(quad: Quad, by: Insets): Quad {
  const lines = quad.map((p, i) => {
    const d = unit(sub(quad[(i + 1) % 4]!, p));
    return { p: add(p, scale([-d[1], d[0]], by[i]!)), d };
  });
  const corner = (i: number) => {
    const before = lines[(i + 3) % 4]!;
    const after = lines[i]!;
    return meet(before.p, before.d, after.p, after.d);
  };
  return [corner(0), corner(1), corner(2), corner(3)];
}

export const centroid = (quad: Quad): Point => scale(quad.reduce<Point>((a, p) => add(a, p), [0, 0]), 0.25);

/** Turns sharp corners into short curves, so that vehicles do not spin on the spot. */
export function rounded(points: readonly Point[], radius: number, steps = 5): Point[] {
  if (points.length < 3) return [...points];
  const out: Point[] = [points[0]!];
  for (let i = 1; i < points.length - 1; i += 1) {
    const [a, b, c] = [points[i - 1]!, points[i]!, points[i + 1]!];
    const r = Math.min(radius, dist(a, b) / 2, dist(b, c) / 2);
    const start = add(b, scale(unit(sub(a, b)), r));
    const end = add(b, scale(unit(sub(c, b)), r));
    for (let s = 0; s <= steps; s += 1) {
      const t = s / steps;
      out.push(lerp(lerp(start, b, t), lerp(b, end, t), t));
    }
  }
  out.push(points[points.length - 1]!);
  return out;
}

/** A repeatable stream of numbers in [0, 1) for one name. Nothing in the world uses Math.random. */
export function randomFor(...name: (string | number)[]): () => number {
  let h = 2166136261;
  for (const c of name.join("/")) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return () => {
    h = (h + 0x6d2b79f5) | 0;
    let t = Math.imul(h ^ (h >>> 15), 1 | h);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
