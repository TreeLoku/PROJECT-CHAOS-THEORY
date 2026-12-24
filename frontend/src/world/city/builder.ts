/** Collects many simple shapes into one mesh, so that a whole city block costs a handful of draw calls. */
import { BufferGeometry, Color, Float32BufferAttribute } from "three";
import type { Point } from "../contract.ts";

/** What switches a surface on in the dark. The share of lit windows per kind follows the hour (materials.ts). */
export const LAMP = { none: 0, home: 1, work: 2, shop: 3, street: 4 } as const;
export type Lamp = keyof typeof LAMP;

export type V3 = readonly [number, number, number];
export type Rgb = readonly [number, number, number];

const colours = new Map<string, Rgb>();
export function rgb(hex: string): Rgb {
  let known = colours.get(hex);
  if (!known) {
    const c = new Color(hex);
    colours.set(hex, (known = [c.r, c.g, c.b]));
  }
  return known;
}
export const tint = (hex: string, by: number): Rgb => {
  const c = rgb(hex);
  return [c[0] * by, c[1] * by, c[2] * by];
};

type Paint = string | Rgb;
const paint = (p: Paint): Rgb => (typeof p === "string" ? rgb(p) : p);

export interface BoxOptions {
  /** Leaves out faces nobody can see. */
  skip?: string;
  lamp?: Lamp;
  /** 0..1, decides at which hour this window goes dark. */
  roll?: number;
}

export class Builder {
  private positions: number[] = [];
  private normals: number[] = [];
  private colors: number[] = [];
  private lamps: number[] = [];
  private uvs: number[] = [];
  private ox = 0;
  private oy = 0;
  private oz = 0;
  private sin = 0;
  private cos = 1;

  /** Everything after this is placed relative to a point on the ground; local +z looks along the heading, +x to its left. */
  at(origin: Point, heading: number, y = 0): this {
    [this.ox, this.oy, this.oz] = [origin[0], y, origin[1]];
    [this.sin, this.cos] = [Math.sin(heading), Math.cos(heading)];
    return this;
  }

  get empty(): boolean {
    return this.positions.length === 0;
  }

  private vertex(p: V3, n: V3, c: Rgb, lamp: number, roll: number, uv: readonly [number, number]) {
    this.positions.push(this.ox + p[0] * this.cos + p[2] * this.sin, this.oy + p[1], this.oz - p[0] * this.sin + p[2] * this.cos);
    this.normals.push(n[0] * this.cos + n[2] * this.sin, n[1], -n[0] * this.sin + n[2] * this.cos);
    this.colors.push(c[0], c[1], c[2]);
    this.lamps.push(lamp, roll);
    this.uvs.push(uv[0], uv[1]);
  }

  /** Corners counter-clockwise as seen from the front. */
  quad(a: V3, b: V3, c: V3, d: V3, colour: Paint, options: BoxOptions & { uv?: readonly [number, number, number, number]; shade?: readonly [number, number, number, number] } = {}): this {
    const u: V3 = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    const v: V3 = [d[0] - a[0], d[1] - a[1], d[2] - a[2]];
    let n: V3 = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
    const l = Math.hypot(...n) || 1;
    n = [n[0] / l, n[1] / l, n[2] / l];
    const base = paint(colour);
    const lamp = LAMP[options.lamp ?? "none"];
    const roll = options.roll ?? 0;
    const [u0, v0, u1, v1] = options.uv ?? [0, 0, 1, 1];
    const corners = [[a, [u0, v0]], [b, [u1, v0]], [c, [u1, v1]], [d, [u0, v1]]] as const;
    for (const i of [0, 1, 2, 0, 2, 3]) {
      const [p, uv] = corners[i]!;
      const k = options.shade?.[i] ?? 1;
      this.vertex(p, n, k === 1 ? base : [base[0] * k, base[1] * k, base[2] * k], lamp, roll, uv);
    }
    return this;
  }

  triangle(a: V3, b: V3, c: V3, colour: Paint): this {
    const u: V3 = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
    const v: V3 = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
    const n: V3 = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
    const l = Math.hypot(...n) || 1;
    for (const p of [a, b, c]) this.vertex(p, [n[0] / l, n[1] / l, n[2] / l], paint(colour), 0, 0, [0, 0]);
    return this;
  }

  /** x and z are the middle, y the underside. Faces: f(ront) b(ack) l(eft, +x) r(ight) t(op) u(nderside). */
  box(x: number, y: number, z: number, w: number, h: number, d: number, colour: Paint, options: BoxOptions = {}): this {
    const [x0, x1, y0, y1, z0, z1] = [x - w / 2, x + w / 2, y, y + h, z - d / 2, z + d / 2];
    const skip = options.skip ?? (y <= 0.001 ? "u" : "");
    // Walls are a little darker near the ground, where less sky reaches them.
    const low = y < 1 && h > 2 ? 0.8 : 1;
    const shade = [low, low, 1, 1] as const;
    const o = { ...options, shade };
    if (!skip.includes("f")) this.quad([x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1], colour, o);
    if (!skip.includes("b")) this.quad([x1, y0, z0], [x0, y0, z0], [x0, y1, z0], [x1, y1, z0], colour, o);
    if (!skip.includes("l")) this.quad([x1, y0, z1], [x1, y0, z0], [x1, y1, z0], [x1, y1, z1], colour, o);
    if (!skip.includes("r")) this.quad([x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0], colour, o);
    if (!skip.includes("t")) this.quad([x0, y1, z1], [x1, y1, z1], [x1, y1, z0], [x0, y1, z0], colour, options);
    if (!skip.includes("u")) this.quad([x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1], colour, options);
    return this;
  }

  cylinder(x: number, y: number, z: number, r0: number, r1: number, h: number, colour: Paint, sides = 10, options: BoxOptions = {}): this {
    const base = paint(colour);
    const lamp = LAMP[options.lamp ?? "none"];
    const ring = (i: number, r: number, yy: number): V3 => [x + Math.sin((i / sides) * 2 * Math.PI) * r, yy, z + Math.cos((i / sides) * 2 * Math.PI) * r];
    const normal = (i: number): V3 => [Math.sin((i / sides) * 2 * Math.PI), 0, Math.cos((i / sides) * 2 * Math.PI)];
    for (let i = 0; i < sides; i += 1) {
      const corners = [[ring(i, r0, y), i], [ring(i + 1, r0, y), i + 1], [ring(i + 1, r1, y + h), i + 1], [ring(i, r1, y + h), i]] as const;
      for (const k of [0, 1, 2, 0, 2, 3]) this.vertex(corners[k]![0], normal(corners[k]![1]), base, lamp, options.roll ?? 0, [0, 0]);
      if (r1 > 0.01) {
        for (const p of [ring(i, r1, y + h), ring(i + 1, r1, y + h), [x, y + h, z] as V3]) this.vertex(p, [0, 1, 0], base, lamp, options.roll ?? 0, [0, 0]);
      }
    }
    return this;
  }

  /** A flat polygon on the ground, in world coordinates (call `at([0, 0], 0)` first). Corners clockwise as seen from above. */
  ground(points: readonly Point[], y: number, colour: Paint): this {
    const [first, ...rest] = points;
    for (let i = 0; i + 1 < rest.length; i += 1) {
      for (const p of [first!, rest[i + 1]!, rest[i]!]) this.vertex([p[0], y, p[1]], [0, 1, 0], paint(colour), 0, 0, [p[0], p[1]]);
    }
    return this;
  }

  /** An upright strip between two points in world coordinates; visible from the left when walking from a to b. */
  wall(a: Point, b: Point, y0: number, y1: number, colour: Paint): this {
    return this.quad([b[0], y0, b[1]], [a[0], y0, a[1]], [a[0], y1, a[1]], [b[0], y1, b[1]], colour);
  }

  build(): BufferGeometry {
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new Float32BufferAttribute(this.positions, 3));
    geometry.setAttribute("normal", new Float32BufferAttribute(this.normals, 3));
    geometry.setAttribute("color", new Float32BufferAttribute(this.colors, 3));
    geometry.setAttribute("lamp", new Float32BufferAttribute(this.lamps, 2));
    geometry.setAttribute("uv", new Float32BufferAttribute(this.uvs, 2));
    geometry.computeBoundingSphere();
    return geometry;
  }
}
