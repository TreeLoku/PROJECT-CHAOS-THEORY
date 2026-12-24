import { BufferAttribute, BufferGeometry, Color, Float32BufferAttribute, Matrix4, Quaternion, Uint16BufferAttribute, Vector3, type ColorRepresentation } from "three";
import type { Triple } from "./rig.ts";

/** Which bones carry a point, as [bone, share] pairs. Shares are normalised; the four largest count. */
export type Weights = readonly (readonly [bone: number, share: number])[];
export type WeightFn = (p: Vector3) => Weights;

/** One ring of a tube: its centre, half widths, and how square it is (2 is an ellipse, more is boxier). */
export interface Ring {
  at: Triple;
  x: number;
  /** Half depth in front and behind. */
  front: number;
  back?: number;
  square?: number;
}

/** What a surface is made of. `slot` lets a crowd colour it per person; `color` is fixed. */
export interface Paint {
  color: ColorRepresentation;
  slot?: number;
}

export const smooth = (a: number, b: number, v: number) => {
  const t = Math.min(1, Math.max(0, (v - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
export const mix = (a: number, b: number, t: number) => a + (b - a) * t;

const spow = (v: number, p: number) => Math.sign(v) * Math.abs(v) ** p;

/** A point on a ring. Angle 0 is the front (+z) and grows towards the person's left (+x). */
export function ringPoint(ring: Ring, angle: number, offset = 0, out = new Vector3()): Vector3 {
  const power = 2 / (ring.square ?? 2);
  const s = spow(Math.sin(angle), power);
  const c = spow(Math.cos(angle), power);
  const depth = c >= 0 ? ring.front : (ring.back ?? ring.front);
  return out.set(ring.at[0] + s * (ring.x + offset), ring.at[1], ring.at[2] + c * (depth + offset));
}

/** Rings between the given ones, along a smooth curve, looked up by height. The given rings go from low to high. */
export function profile(rings: readonly Ring[]): (y: number) => Ring {
  const pick = (i: number) => rings[Math.min(rings.length - 1, Math.max(0, i))] as Ring;
  const spline = (a: number, b: number, c: number, d: number, t: number) =>
    0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t * t * t);
  return (y) => {
    let i = rings.findIndex((ring) => ring.at[1] > y) - 1;
    if (i === -2) i = rings.length - 2;
    i = Math.max(0, i);
    const [a, b, c, d] = [pick(i - 1), pick(i), pick(i + 1), pick(i + 2)];
    const t = Math.min(1, Math.max(0, (y - b.at[1]) / (c.at[1] - b.at[1])));
    const of = (get: (ring: Ring) => number) => spline(get(a), get(b), get(c), get(d), t);
    return {
      at: [of((r) => r.at[0]), y, of((r) => r.at[2])],
      x: Math.max(0, of((r) => r.x)), front: Math.max(0, of((r) => r.front)), back: Math.max(0, of((r) => r.back ?? r.front)),
      square: of((r) => r.square ?? 2),
    };
  };
}

export class MeshBuilder {
  private readonly position: number[] = [];
  private readonly normal: number[] = [];
  private readonly color: number[] = [];
  private readonly slot: number[] = [];
  private readonly variant: number[] = [];
  private readonly bones: number[] = [];
  private readonly shares: number[] = [];
  private readonly index: number[] = [];
  /** Parts added from now on belong to this option, so a crowd can show one hairstyle of many. 0 is always shown. */
  option = 0;
  /** Multiplies how finely round things are cut. */
  constructor(readonly detail = 1) {}

  segments(n: number, least = 3) {
    // Seen from very far, even the least a shape needs up close is too much.
    return Math.max(this.detail < 0.1 ? Math.max(Math.min(least, 3), Math.ceil(least * 0.6)) : least, Math.round(n * this.detail));
  }

  get vertices() {
    return this.position.length / 3;
  }

  /** Adds a part with its own smooth normals, so parts meet with a clean edge. */
  part(points: readonly Vector3[], triangles: readonly number[], paint: Paint, weights: WeightFn, flip = false) {
    const start = this.vertices;
    const normals = points.map(() => new Vector3());
    const ab = new Vector3();
    const ac = new Vector3();
    for (let i = 0; i < triangles.length; i += 3) {
      const [a, b, c] = [triangles[i] as number, triangles[i + (flip ? 2 : 1)] as number, triangles[i + (flip ? 1 : 2)] as number];
      const pa = points[a] as Vector3;
      ab.subVectors(points[b] as Vector3, pa);
      ac.subVectors(points[c] as Vector3, pa);
      ab.cross(ac);
      for (const corner of [a, b, c]) (normals[corner] as Vector3).add(ab);
      this.index.push(start + a, start + b, start + c);
    }
    const color = new Color(paint.color);
    points.forEach((p, i) => {
      const n = (normals[i] as Vector3).normalize();
      this.position.push(p.x, p.y, p.z);
      this.normal.push(n.x, n.y, n.z);
      this.color.push(color.r, color.g, color.b);
      this.slot.push(paint.slot ?? -1);
      this.variant.push(this.option);
      const carried = [...weights(p)].filter(([, share]) => share > 1e-3).sort((a, b) => b[1] - a[1]).slice(0, 4);
      const total = carried.reduce((sum, [, share]) => sum + share, 0) || 1;
      for (let k = 0; k < 4; k += 1) {
        this.bones.push(carried[k]?.[0] ?? 0);
        this.shares.push((carried[k]?.[1] ?? 0) / total);
      }
    });
  }

  /**
   * A grid of points joined into a surface. `at(u, v)` runs from 0 to 1 both ways; u goes around the body towards +x and
   * v goes up.
   */
  sheet(at: (u: number, v: number) => Vector3, columns: number, rows: number, paint: Paint, weights: WeightFn, options: { closed?: boolean; flip?: boolean } = {}) {
    const points: Vector3[] = [];
    const triangles: number[] = [];
    const width = options.closed ? columns : columns + 1;
    for (let v = 0; v <= rows; v += 1) for (let u = 0; u < width; u += 1) points.push(at(u / columns, v / rows));
    for (let v = 0; v < rows; v += 1) {
      for (let u = 0; u < columns; u += 1) {
        const [a, b] = [v * width + u, v * width + ((u + 1) % width)];
        triangles.push(a, b, a + width, b, b + width, a + width);
      }
    }
    this.part(points, triangles, paint, weights, options.flip);
  }

  /** A closed tube through rings, with rounded or flat ends. */
  tube(rings: readonly Ring[], paint: Paint, weights: WeightFn, options: { around?: number; caps?: boolean; matrix?: Matrix4 } = {}) {
    const around = this.segments(options.around ?? 16, 5);
    const points: Vector3[] = [];
    const triangles: number[] = [];
    const place = (p: Vector3) => (options.matrix ? p.applyMatrix4(options.matrix) : p);
    for (const ring of rings) for (let i = 0; i < around; i += 1) points.push(place(ringPoint(ring, (i / around) * Math.PI * 2)));
    for (let r = 0; r < rings.length - 1; r += 1) {
      for (let i = 0; i < around; i += 1) {
        const [a, b] = [r * around + i, r * around + ((i + 1) % around)];
        triangles.push(a, b, a + around, b, b + around, a + around);
      }
    }
    if (options.caps !== false) {
      for (const [ring, up] of [[rings[0], false], [rings.at(-1), true]] as const) {
        const first = up ? (rings.length - 1) * around : 0;
        const centre = points.push(place(new Vector3(...(ring as Ring).at))) - 1;
        for (let i = 0; i < around; i += 1) {
          const [a, b] = [first + i, first + ((i + 1) % around)];
          triangles.push(centre, ...(up ? [a, b] : [b, a]));
        }
      }
    }
    // Rings that run downwards would turn the tube inside out.
    const flip = (rings.at(-1) as Ring).at[1] < (rings[0] as Ring).at[1];
    this.part(points, triangles, paint, weights, flip);
  }

  /** A sphere squashed to `radii`. `cut` leaves out the lowest part, from 0 (whole) to 1. */
  ball(centre: Vector3 | Triple, radii: Triple | number, paint: Paint, weights: WeightFn, options: { around?: number; turn?: Quaternion; cut?: number } = {}) {
    const [rx, ry, rz] = typeof radii === "number" ? [radii, radii, radii] : radii;
    const c = Array.isArray(centre) ? new Vector3(...centre) : centre;
    const around = this.segments(options.around ?? 12, 5);
    const start = (options.cut ?? 0) * Math.PI;
    this.sheet((u, v) => {
      const polar = Math.PI - start - (Math.PI - start) * v;
      const angle = u * Math.PI * 2;
      const p = new Vector3(Math.sin(polar) * Math.sin(angle) * rx, Math.cos(polar) * ry, Math.sin(polar) * Math.cos(angle) * rz);
      if (options.turn) p.applyQuaternion(options.turn);
      return p.add(c);
    }, around, Math.max(3, Math.ceil(around / 2)), paint, weights, { closed: true });
  }

  /** A round cord through points, thinner towards the ends when `taper` is set. */
  cord(path: readonly Vector3[], radius: number | ((t: number) => number), paint: Paint, weights: WeightFn, options: { around?: number; flat?: number; closed?: boolean } = {}) {
    const around = this.segments(options.around ?? 8, 4);
    const size = typeof radius === "number" ? () => radius : radius;
    const points: Vector3[] = [];
    const triangles: number[] = [];
    const tangent = new Vector3();
    const x = new Vector3(1, 0, 0);
    const z = new Vector3();
    const last = path.length - 1;
    path.forEach((p, i) => {
      const before = path[options.closed ? (i + last) % path.length : Math.max(0, i - 1)] as Vector3;
      const after = path[options.closed ? (i + 1) % path.length : Math.min(last, i + 1)] as Vector3;
      tangent.subVectors(after, before).normalize();
      if (i === 0 && Math.abs(tangent.x) > 0.9) x.set(0, 0, 1);
      z.crossVectors(x, tangent).normalize();
      x.crossVectors(tangent, z).normalize();
      const r = size(i / last);
      for (let k = 0; k < around; k += 1) {
        const a = (k / around) * Math.PI * 2;
        points.push(new Vector3().copy(p).addScaledVector(x, Math.sin(a) * r).addScaledVector(z, Math.cos(a) * r * (options.flat ?? 1)));
      }
    });
    const rings = options.closed ? path.length : last;
    for (let r = 0; r < rings; r += 1) {
      for (let k = 0; k < around; k += 1) {
        const next = ((r + 1) % path.length) * around;
        const [a, b, c, d] = [r * around + k, r * around + ((k + 1) % around), next + k, next + ((k + 1) % around)];
        triangles.push(a, b, c, b, d, c);
      }
    }
    if (!options.closed) {
      for (const [ring, up] of [[0, false], [last, true]] as const) {
        const centre = points.push((path[ring] as Vector3).clone()) - 1;
        for (let k = 0; k < around; k += 1) {
          const [a, b] = [ring * around + k, ring * around + ((k + 1) % around)];
          triangles.push(centre, ...(up ? [a, b] : [b, a]));
        }
      }
    }
    this.part(points, triangles, paint, weights);
  }

  /** A box with softened edges. */
  box(centre: Triple, size: Triple, paint: Paint, weights: WeightFn, turn?: Quaternion, round = 5) {
    const [w, h, d] = [size[0] / 2, size[1] / 2, size[2] / 2];
    const edge = Math.min(w, h, d) * 0.35;
    const matrix = new Matrix4().compose(new Vector3(...centre), turn ?? new Quaternion(), new Vector3(1, 1, 1));
    const ring = (y: number, inset: number): Ring => ({ at: [0, y, 0], x: w - inset, front: d - inset, square: round * 2 });
    this.tube([ring(-h, edge), ring(-h + edge * 0.3, edge * 0.3), ring(-h + edge, 0), ring(h - edge, 0), ring(h - edge * 0.3, edge * 0.3), ring(h, edge)], paint, weights, { around: 24, matrix });
  }

  build(): BufferGeometry {
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", new Float32BufferAttribute(this.position, 3));
    geometry.setAttribute("normal", new Float32BufferAttribute(this.normal, 3));
    geometry.setAttribute("color", new Float32BufferAttribute(this.color, 3));
    geometry.setAttribute("slot", new Float32BufferAttribute(this.slot, 1));
    geometry.setAttribute("variant", new Float32BufferAttribute(this.variant, 1));
    geometry.setAttribute("skinIndex", new Uint16BufferAttribute(this.bones, 4));
    geometry.setAttribute("skinWeight", new Float32BufferAttribute(this.shares, 4));
    geometry.setIndex(new BufferAttribute(new Uint32Array(this.index), 1));
    return geometry;
  }
}
