import { Quaternion, Vector3, type BufferGeometry } from "three";
import { HeadMaker, neckWidth, SLOT } from "./head.ts";
import type { Look, Outer } from "./looks.ts";
import { MeshBuilder, mix, profile, ringPoint, smooth, type Paint, type Ring, type WeightFn, type Weights } from "./mesh.ts";
import { ANKLE, B, joints, SHIN, THIGH, type Build } from "./rig.ts";

const PI = Math.PI;

/** The trunk without clothes: half widths by height. Clothes are laid over it with a little room. */
export function trunk(b: Build): (y: number) => Ring {
  const ring = (y: number, z: number, x: number, front: number, back: number, square = 2.3): Ring => ({ at: [0, y, z], x, front, back, square });
  const [c, w, h, s] = [b.chest, b.waist, b.hips, b.shoulders];
  return profile([
    ring(0.80, 0, 0.158 * h, 0.092 * h, 0.108 * h), ring(0.88, 0, 0.168 * h, 0.098 * h + b.belly * 0.3, 0.118 * h), ring(0.96, 0, 0.163 * h, 0.1 * mix(h, w, 0.5) + b.belly * 0.75, 0.11 * h),
    ring(1.07, 0, 0.148 * w, 0.098 * w + b.belly, 0.086 * w), ring(1.18, -0.002, 0.153 * mix(w, c, 0.6), 0.108 * mix(w, c, 0.6) + b.belly * 0.75, 0.096 * c),
    ring(1.3, -0.006, 0.172 * mix(c, s, 0.4), 0.12 * c + b.belly * 0.2, 0.11 * c, 2.5), ring(1.385, -0.01, 0.176 * s, 0.102 * c, 0.108 * c, 2.6), ring(1.43, -0.013, 0.162 * s, 0.081 * c, 0.093 * c, 2.4),
    ring(1.462, -0.014, 0.118 * s, 0.065, 0.076, 2.1), ring(1.49, -0.012, 0.071, 0.058, 0.062, 2), ring(1.52, -0.009, 0.06, 0.056, 0.058, 2),
  ]);
}

const legShare = (y: number) => smooth(0.95, 0.7, y) * 0.92;

/** Skirts and coats follow the hips above and swing with both legs below. */
export const trunkWeights: WeightFn = (p) => {
  const spine = smooth(0.98, 1.11, p.y);
  const chest = smooth(1.14, 1.29, p.y);
  const neck = smooth(1.465, 1.53, p.y);
  const legs = legShare(p.y);
  const shins = smooth(0.56, 0.36, p.y) * 0.75;
  const left = smooth(-0.11, 0.11, p.x);
  return [
    [B.hips, (1 - spine) * (1 - legs)], [B.spine, spine * (1 - chest)], [B.chest, chest * (1 - neck)], [B.neck, neck],
    [B.thighL, legs * left * (1 - shins)], [B.thighR, legs * (1 - left) * (1 - shins)], [B.shinL, legs * left * shins], [B.shinR, legs * (1 - left) * shins],
  ].sort((a, b) => (b[1] as number) - (a[1] as number)) as unknown as Weights;
};

interface Side {
  s: 1 | -1;
  arm: number;
  fore: number;
  hand: number;
  thigh: number;
  shin: number;
  foot: number;
  shoulder: Vector3;
  elbow: Vector3;
  wrist: Vector3;
  hip: Vector3;
}

export class BodyMaker {
  private readonly mesh: MeshBuilder;
  private readonly base: (y: number) => Ring;
  private readonly sides: Side[];
  private readonly head: HeadMaker;

  constructor(private readonly look: Look, private readonly fine = true, mesh?: MeshBuilder) {
    this.mesh = mesh ?? new MeshBuilder(fine ? 1 : 0.42);
    this.base = trunk(look.build);
    const at = joints(look.build);
    const j = (i: number) => at[i] as Vector3;
    this.sides = [
      { s: 1, arm: B.armL, fore: B.foreL, hand: B.handL, thigh: B.thighL, shin: B.shinL, foot: B.footL, shoulder: j(B.armL), elbow: j(B.foreL), wrist: j(B.handL), hip: j(B.thighL) },
      { s: -1, arm: B.armR, fore: B.foreR, hand: B.handR, thigh: B.thighR, shin: B.shinR, foot: B.footR, shoulder: j(B.armR), elbow: j(B.foreR), wrist: j(B.handR), hip: j(B.thighR) },
    ];
    this.head = new HeadMaker(this.mesh, look, fine);
  }

  build(): BufferGeometry {
    this.head.build();
    this.top();
    this.lower();
    if (this.look.vest) this.shell({ color: this.look.vest, hem: 0.93, neckline: 0.42, open: 0.0, button: 1.27, sleeves: "none", lapel: "none", buttons: "#2d343b" }, 0.007);
    if (this.look.outer) this.outer(this.look.outer);
    if (this.look.tie) this.tie(this.look.tie);
    for (const side of this.sides) {
      this.arm(side);
      this.hand(side);
      this.shoe(side);
    }
    this.extras();
    this.head.extras();
    return this.mesh.build();
  }

  /** A body for the crowd: every hairstyle and garment is in it once, and each person shows some of them. */
  walker(part: Record<"crop" | "long" | "bun" | "bob" | "messy" | "ponytail" | "jacket" | "trousers" | "skirt" | "cardigan", number>): BufferGeometry {
    const { mesh, head } = this;
    const wear = (option: number, make: () => void) => {
      mesh.option = option;
      make();
      mesh.option = 0;
    };
    const sleeve: Outer = { color: "#5a5348", hem: 0.82, neckline: 0.42, open: 0.12, button: 1.08, lapel: "none", sleeves: "full" };
    head.build();
    for (const style of ["crop", "long", "bun", "bob", "messy", "ponytail"] as const) wear(part[style], () => head.hairstyle(style));
    this.top();
    this.wrap(0.85, 0.99, (v) => mix(-0.05, 0.004, smooth(0, 0.5, v)), { color: "#3d4650", slot: SLOT.lower }, 9);
    // Worn over the trousers.
    this.wrap(0.895, 1.1, (v) => mix(0.0125, 0.004, smooth(0.1, 1, v)), { color: "#e9e4d8", slot: SLOT.top }, 9);
    wear(part.jacket, () => this.outer({ ...sleeve, collar: true }));
    wear(part.cardigan, () => this.outer({ ...sleeve, hem: 0.62, open: 0.4, flare: 0.08 }));
    wear(part.skirt, () => this.skirt("skirt", "#3d4650"));
    for (const side of this.sides) {
      this.arm(side, undefined, "shirt");
      for (const option of [part.jacket, part.cardigan]) wear(option, () => this.arm(side, sleeve, "tee", true));
      wear(part.trousers, () => this.leg(side, false, { color: "#3d4650", slot: SLOT.lower }));
      wear(part.skirt, () => this.leg(side, true, { color: "#3d4650", slot: SLOT.lower }));
      this.hand(side);
      this.shoe(side);
    }
    return mesh.build();
  }

  private get skin(): Paint {
    return { color: this.look.skin, slot: SLOT.skin };
  }

  /** The clothed trunk at a height, `ease` metres off the body. Below the hips it falls straight or flares. */
  private cloth(y: number, ease: number, flare = 0): Ring {
    const low = Math.max(0, 0.9 - y);
    const ring = this.base(Math.max(0.86, y));
    const out = ease + low * flare;
    return { at: [0, y, ring.at[2]], x: ring.x + out, front: ring.front + out, back: (ring.back ?? 0) + out, square: ring.square ?? 2 };
  }

  private bust(p: Vector3, angle: number): Vector3 {
    const size = this.look.build.bust;
    if (size === 0) return p;
    const a = Math.abs(angle);
    p.z += size * Math.exp(-(((p.y - 1.295) / 0.062) ** 2)) * Math.exp(-(((a - 0.52) / 0.42) ** 2));
    return p;
  }

  private onTrunk(y: number, angle: number, ease: number, flare = 0): Vector3 {
    return this.bust(ringPoint(this.cloth(y, ease, flare), angle), angle);
  }

  private wrap(low: number, high: number, ease: (v: number) => number, paint: Paint, rows = 18, flare = 0) {
    const { mesh } = this;
    mesh.sheet((u, v) => this.onTrunk(mix(low, high, v), u * PI * 2, ease(v), flare), mesh.segments(40, 12), mesh.segments(rows, 5), paint, trunkWeights, { closed: true });
  }

  private top() {
    const { mesh, look } = this;
    const { kind, color, check } = look.top;
    const paint: Paint = { color, slot: SLOT.top };
    const end = kind === "turtleneck" ? 1.525 : kind === "tee" ? 1.47 : 1.478;
    this.wrap(0.93, end, (v) => 0.004 - 0.0025 * smooth(0.95, 1, v), paint, 22);
    if (kind === "turtleneck") {
      const roll = (y: number, r: number): Ring => ({ at: [0, y, -0.009], x: 0.0535 + r, front: 0.0535 + r });
      mesh.tube([roll(1.486, 0.004), roll(1.49, 0.013), roll(1.51, 0.0145), roll(1.533, 0.0135), roll(1.54, 0.008), roll(1.535, 0.002)], paint, (p) => [[B.neck, smooth(1.47, 1.5, p.y)], [B.chest, smooth(1.5, 1.47, p.y)]], { around: 24, caps: false });
    } else if (kind === "tee") {
      const rim = Array.from({ length: mesh.segments(24, 8) }, (_, i, ) => this.onTrunk(1.472 - 0.012 * Math.max(0, Math.cos((i / mesh.segments(24, 8)) * PI * 2)), (i / mesh.segments(24, 8)) * PI * 2, 0.002));
      mesh.cord(rim, 0.0045, paint, trunkWeights, { closed: true, around: 6 });
    } else {
      this.shirtCollar(paint, kind === "blouse");
    }
    if (check && this.fine) {
      const stripe: Paint = { color: check };
      for (let i = 0; i < 9; i += 1) {
        const y = 0.97 + i * 0.053;
        mesh.sheet((u, v) => this.onTrunk(y + v * 0.009, mix(-PI, PI, u), 0.0052), 40, 1, stripe, trunkWeights, { closed: true });
      }
      for (let i = -3; i <= 3; i += 1) mesh.sheet((u, v) => this.onTrunk(mix(0.95, 1.44, v), i * 0.24 + (u - 0.5) * 0.06, 0.0056), 1, 14, stripe, trunkWeights);
    }
    if ((kind === "shirt" || kind === "blouse") && this.fine) {
      for (let i = 0; i < 6; i += 1) mesh.ball(this.onTrunk(1.42 - i * 0.075, 0, 0.0065), [0.0048, 0.0048, 0.0022], { color: "#d8d2c4" }, trunkWeights, { around: 8 });
    }
  }

  private shirtCollar(paint: Paint, soft: boolean) {
    const { mesh } = this;
    const neck: WeightFn = (p) => [[B.chest, 0.5 + 0.5 * smooth(1.5, 1.47, p.y)], [B.neck, 0.5 * smooth(1.47, 1.5, p.y)]];
    const width = soft ? 0.5 : 0.26;
    const near = neckWidth(this.look) * 1.08 + 0.007;
    for (const s of [1, -1]) {
      // A stand behind the neck and a leaf that folds over it and comes to a point in front.
      mesh.sheet((u, v) => {
        const angle = mix(width * 0.5, PI, u);
        const point = smooth(0.35, 0, u);
        const y = mix(1.507 - 0.02 * point, 1.474 - 0.047 * point, v);
        const r = mix(near + 0.0035, near + 0.017 + 0.012 * point, v);
        return new Vector3(s * Math.sin(angle - 0.28 * point * v) * r, y, -0.011 + Math.cos(angle) * r * mix(0.98, 1.1, v) + 0.006 * point * v);
      }, mesh.segments(14, 6), 4, paint, neck, { flip: s > 0 });
      mesh.sheet((u, v) => {
        const angle = mix(width * 0.5, PI, u);
        const r = mix(near, near + 0.0035, v);
        return new Vector3(s * Math.sin(angle) * r, mix(1.468, 1.507 - 0.02 * smooth(0.35, 0, u), v), -0.011 + Math.cos(angle) * r * 0.98);
      }, mesh.segments(14, 6), 1, paint, neck, { flip: s < 0 });
    }
  }

  private tie({ color, bow }: NonNullable<Look["tie"]>) {
    const { mesh, look } = this;
    const paint: Paint = { color };
    const ease = look.vest ? 0.004 : 0.008;
    if (bow) {
      const centre = this.onTrunk(1.452, 0, 0.014);
      for (const s of [1, -1]) mesh.ball(centre.clone().add(new Vector3(s * 0.027, 0, 0)), [0.026, 0.017, 0.009], paint, trunkWeights, { around: 12, turn: new Quaternion().setFromAxisAngle(new Vector3(0, 0, 1), s * 0.18) });
      mesh.ball(centre, [0.009, 0.011, 0.011], paint, trunkWeights, { around: 10 });
      return;
    }
    mesh.ball(this.onTrunk(1.446, 0, ease + 0.004), [0.0165, 0.017, 0.0105], paint, trunkWeights, { around: 12 });
    const end = look.vest ? 1.2 : 0.99;
    mesh.sheet((u, v) => {
      const y = mix(end, 1.438, v);
      const half = v < 0.07 ? mix(0.002, 0.026, v / 0.07) : mix(0.026, 0.0115, (v - 0.07) / 0.93);
      const angle = Math.atan2(half * (u - 0.5) * 2, 0.11);
      return this.onTrunk(y, angle, ease + 0.0035 * Math.cos((u - 0.5) * PI));
    }, 6, 22, paint, trunkWeights);
  }

  /** Half the angle left open in front at a height. */
  private gap(outer: Outer, y: number): number {
    if (y >= outer.button) return mix(Math.max(0.002, outer.open * 0.8), outer.neckline, smooth(outer.button, 1.45, y) ** 0.8);
    const away = smooth(outer.button, outer.hem, y);
    if (outer.tails) return mix(Math.max(0.002, outer.open), 1.75, smooth(1.02, 0.9, y));
    return Math.max(0.002, outer.open + (outer.lapel === "none" ? 0 : 0.16) * away ** 1.5);
  }

  /** The body of a jacket, coat, cardigan or waistcoat: open in front, with a thickness you can see at its edges. */
  private shell(outer: Outer, ease: number) {
    const { mesh } = this;
    const sleeveless = outer.sleeves === "none";
    const top = 1.476;
    const flare = outer.flare ?? 0.03;
    const paint: Paint = { color: outer.color, slot: SLOT.outer };
    // Tailoring hangs from the shoulders, so it follows the waist only in part.
    const tailored = this.look.build.bust > 0 ? 0.004 : 0.013;
    const fit = (y: number) => ease + 0.004 * smooth(1.2, 1.35, y) + 0.004 * smooth(1.05, 0.9, y) + tailored * Math.exp(-(((y - 1.08) / 0.09) ** 2));
    const columns = mesh.segments(44, 14);
    const rows = mesh.segments(Math.round(20 + (0.85 - outer.hem) * 24), 6);
    const point = (inside: boolean) => (u: number, v: number) => {
      // The first and last steps go around the edge of the cloth instead of along it.
      const lip = v < 0.02 ? 1 : 0;
      const y = mix(outer.hem, top, Math.max(0, (v - 0.02) / 0.98));
      const open = this.gap(outer, y);
      const step = 1 / columns;
      const edge = u < step * 0.5 || u > 1 - step * 0.5;
      const along = Math.min(1, Math.max(0, (u - step) / (1 - 2 * step)));
      const angle = mix(open, PI * 2 - open, along);
      const deep = inside ? fit(y) - 0.006 : edge || lip ? fit(y) - 0.006 : fit(y);
      const fold = outer.hem < 0.7 ? 0.009 * Math.sin(angle * 9) * smooth(0.85, outer.hem, y) : 0;
      const signed = angle > PI ? angle - PI * 2 : angle;
      return this.onTrunk(y, signed, deep + fold, flare);
    };
    mesh.sheet(point(false), columns, rows, paint, trunkWeights);
    if (this.fine || outer.hem < 0.7) mesh.sheet(point(true), mesh.segments(30, 8), mesh.segments(12, 4), { color: outer.lining ?? outer.color }, trunkWeights, { flip: true });
    if (sleeveless && this.fine) {
      for (const side of this.sides) {
        const rim = Array.from({ length: 18 }, (_, i) => {
          const a = (i / 18) * PI * 2;
          return new Vector3(side.shoulder.x * 0.985 - side.s * 0.012 * Math.cos(a), 1.375 + Math.cos(a) * 0.077, -0.01 + Math.sin(a) * 0.066);
        });
        mesh.cord(rim, 0.006, paint, trunkWeights, { closed: true, around: 6 });
      }
    }
    if (outer.buttons && this.fine) {
      const list = outer.double
        ? [0, 1, 2].flatMap((i) => [-0.38, 0.38].map((a) => [outer.button - i * 0.085, a] as const))
        : Array.from({ length: outer.lapel === "none" ? 4 : 2 }, (_, i) => [outer.button - 0.012 - i * (outer.lapel === "none" ? 0.085 : 0.095), this.gap(outer, outer.button - i * 0.095) + 0.09] as const);
      for (const [y, angle] of list) mesh.ball(this.onTrunk(y, angle, fit(y) + 0.002), [0.0085, 0.0085, 0.004], { color: outer.buttons }, trunkWeights, { around: 10 });
    }
    return fit;
  }

  private outer(outer: Outer) {
    const { mesh } = this;
    const fit = this.shell(outer, 0.0155);
    const paint: Paint = { color: outer.color, slot: SLOT.outer };
    const flare = outer.flare ?? 0.03;
    const at = (y: number, angle: number, lift: number) => this.onTrunk(y, angle, fit(y) + lift, flare);
    const dark = `#${paint.color.toString().slice(1)}`;
    if (outer.lapel && outer.lapel !== "none") {
      const wide = { notch: 0.36, peak: 0.44, shawl: 0.3 }[outer.lapel];
      for (const s of [1, -1]) {
        mesh.sheet((u, v) => {
          const y = mix(outer.button - 0.01, 1.462, v);
          const from = this.gap(outer, y) - 0.02;
          let w = wide * Math.sin(Math.min(1, v * 1.25 + 0.04) * PI * 0.5);
          if (outer.lapel === "notch" && v > 0.78) w *= v < 0.83 ? 0.72 : 0.9;
          if (outer.lapel === "peak") w *= v > 0.72 && v < 0.84 ? 1.22 : v >= 0.84 ? 0.78 : 1;
          return at(y, s * (from + w * u), 0.0045 * Math.sin(Math.min(1, u * 1.15) * PI) + 0.0025);
        }, mesh.segments(6, 2), mesh.segments(24, 6), outer.lapel === "shawl" || !this.fine ? paint : { color: this.tint(dark, 0.86), slot: SLOT.outer }, trunkWeights, { flip: s < 0 });
      }
      this.coatCollar(this.tint(dark, 0.86), 0.42);
    }
    if (outer.collar) this.coatCollar(outer.color, 0.3);
    if (outer.stripe) {
      mesh.sheet((u, v) => at(1.225 + v * 0.036, mix(-PI, PI, u), 0.0025), 48, 2, { color: outer.stripe }, trunkWeights, { closed: true });
    }
    if (outer.pockets && this.fine) {
      const y = Math.max(outer.hem + 0.05, 0.93);
      for (const s of [1, -1]) {
        mesh.sheet((u, v) => at(y + v * 0.034, s * mix(0.62, 1.12, u), 0.003 * Math.sin(Math.max(0.1, v) * PI * 0.55) + 0.001), 8, 3, { color: this.tint(dark, 0.84) }, trunkWeights, { flip: s < 0 });
      }
    }
    if (outer.color === "#e0a320") {
      for (const s of [1, -1]) mesh.sheet((u, v) => at(1.235 + v * 0.085, s * mix(0.58, 0.98, u), 0.005 * Math.sin(v * PI) + 0.002), 6, 6, { color: this.tint(dark, 0.88) }, trunkWeights, { flip: s < 0 });
    }
    if (this.look.extras?.includes("handkerchief")) {
      mesh.sheet((u, v) => at(1.302 + v * 0.03 * (1 - 0.5 * Math.abs(u - 0.5)), mix(0.72, 0.95, u), 0.004), 4, 2, { color: this.look.accent ?? "#ffffff" }, trunkWeights);
    }
    if (this.look.extras?.includes("badge")) {
      mesh.sheet((u, v) => at(1.275 + v * 0.055, mix(0.66, 0.9, u), 0.0045), 3, 2, { color: "#fbfbfb" }, trunkWeights);
      mesh.sheet((u, v) => at(1.315 + v * 0.012, mix(0.66, 0.9, u), 0.0055), 3, 1, { color: this.look.accent ?? "#333333" }, trunkWeights);
    }
  }

  private coatCollar(color: string, from: number) {
    const { mesh } = this;
    const near = neckWidth(this.look) * 1.08 + 0.007;
    const weights: WeightFn = (p) => [[B.chest, 0.75], [B.neck, 0.25 * smooth(1.47, 1.51, p.y)]];
    mesh.sheet((u, v) => {
      const angle = mix(from, PI * 2 - from, u);
      const side = Math.min(angle, PI * 2 - angle);
      const back = smooth(0.4, 2.4, side);
      const roll = Math.sin(v * PI * 0.5) * mix(0.35, 1, smooth(from, from + 0.5, side));
      const r = mix(near + 0.01, near + 0.036, roll);
      const y = mix(1.497 + 0.012 * back - 0.03 * smooth(from + 0.55, from, side), 1.452 + 0.006 * back, v) + 0.006 * Math.sin(v * PI);
      return new Vector3(Math.sin(angle) * r * 1.08, y, -0.013 + Math.cos(angle) * r);
    }, mesh.segments(28, 9), mesh.segments(5, 2), { color, slot: SLOT.outer }, weights, { flip: true });
  }

  private tint(color: string, factor: number): string {
    const n = Number.parseInt(color.slice(1), 16);
    return `#${[16, 8, 0].map((shift) => Math.round(((n >> shift) & 255) * factor).toString(16).padStart(2, "0")).join("")}`;
  }

  private arm(side: Side, outer = this.look.outer, kind = this.look.top.kind, sleeveOnly = false) {
    const { mesh, look } = this;
    const { top } = look;
    const { s, shoulder, elbow, wrist } = side;
    const b = look.build;
    const thick = mix(1, b.limbs, 0.8);
    const weights: WeightFn = (p) => {
      const arm = mix(0.35, 1, smooth(shoulder.y + 0.045, shoulder.y - 0.075, p.y));
      const fore = smooth(elbow.y + 0.04, elbow.y - 0.04, p.y);
      const hand = smooth(wrist.y + 0.018, wrist.y - 0.012, p.y);
      return [[B.chest, 1 - arm], [side.arm, arm * (1 - fore)], [side.fore, fore * (1 - hand)], [side.hand, hand]];
    };
    /** A sleeve or bare arm between two heights; `ease` is the room between skin and cloth. */
    const tube = (from: number, to: number, ease: number, paint: Paint, cuff = 0) => {
      const shape = profile([
        [wrist.y - 0.03, 0.0245, 0.0285, 0], [wrist.y, 0.0245, 0.029, 0], [wrist.y + 0.09, 0.034, 0.037, 0], [elbow.y - 0.03, 0.0415, 0.044, 0], [elbow.y + 0.04, 0.0415, 0.0445, 0],
        [elbow.y + 0.13, 0.047, 0.052, 0], [shoulder.y - 0.06, 0.051, 0.061, -0.001], [shoulder.y - 0.015, 0.05, 0.062, -0.006], [shoulder.y + 0.014, 0.044, 0.057, -0.013], [shoulder.y + 0.03, 0.032, 0.044, -0.026], [shoulder.y + 0.038, 0.018, 0.026, -0.038], [shoulder.y + 0.041, 0.003, 0.005, -0.046],
      ].map(([y, x, z, shift]) => ({ at: [shoulder.x + s * (shift as number), y as number, -0.01] as [number, number, number], x: (x as number) * thick, front: (z as number) * thick, square: 2.1 })));
      const rows = mesh.segments(22, 7);
      const rings: Ring[] = [];
      for (let i = 0; i <= rows; i += 1) {
        const y = mix(from, to, i / rows);
        const ring = shape(y);
        const loose = ease * mix(0.45, 1, smooth(shoulder.y + 0.041, shoulder.y + 0.01, y)) + (y < elbow.y ? cuff * smooth(elbow.y, from, y) : 0);
        rings.push({ ...ring, x: ring.x + loose, front: ring.front + loose });
      }
      if (cuff || ease) {
        const first = rings[0] as Ring;
        rings.unshift({ ...first, at: [first.at[0], first.at[1] + 0.012, first.at[2]], x: first.x - 0.007, front: first.front - 0.007 });
      }
      mesh.tube(rings, paint, weights, { around: 18, caps: false });
      return shape;
    };
    const cloth: Paint = { color: top.color, slot: SLOT.top };
    const high = shoulder.y + 0.041;
    const bare = kind === "tee" && (!outer || outer.sleeves === "none");
    if (outer && outer.sleeves !== "none") {
      const paint: Paint = { color: outer.color, slot: SLOT.outer };
      if (outer.sleeves === "full") {
        tube(wrist.y + 0.012, high, sleeveOnly ? 0.0165 : 0.011, paint, 0.004);
        if (sleeveOnly) return;
        if (kind !== "tee") tube(wrist.y - 0.004, wrist.y + 0.05, 0.007, cloth, 0);
      } else {
        const end = elbow.y - 0.075;
        tube(end, high, 0.011, paint, 0.004);
        tube(end - 0.004, end + 0.032, 0.0165, { color: outer.lining ?? outer.color }, 0.002);
        tube(wrist.y - 0.02, end + 0.03, 0, this.skin);
      }
      if (outer.stripe) tube(shoulder.y - 0.17, shoulder.y - 0.135, 0.0135, { color: outer.stripe });
    } else if (bare) {
      tube(elbow.y + 0.07, high, 0.008, cloth, 0);
      tube(wrist.y - 0.02, elbow.y + 0.11, 0, this.skin);
    } else if (outer) {
      // Shirt sleeves rolled up under a waistcoat.
      const end = elbow.y - 0.04;
      tube(end, high, 0.009, cloth, 0.003);
      tube(end - 0.004, end + 0.03, 0.015, { color: this.tint(top.color, 0.9) }, 0);
      if (top.check) for (let i = 0; i < 5; i += 1) tube(elbow.y + 0.02 + i * 0.05, elbow.y + 0.029 + i * 0.05, 0.0102, { color: top.check });
      tube(wrist.y - 0.02, end + 0.03, 0, this.skin);
    } else {
      tube(wrist.y - 0.002, high, 0.008, cloth, 0.004);
    }
    if (look.extras?.includes("watch") && s > 0) {
      const y = wrist.y + 0.004;
      mesh.tube([y - 0.009, y + 0.009].map((h) => ({ at: [shoulder.x, h, -0.01] as [number, number, number], x: 0.0285 * thick, front: 0.0325 * thick })), { color: "#202226" }, weights, { around: 18 });
      mesh.ball([shoulder.x + s * 0.029 * thick, y, -0.01], [0.006, 0.0155, 0.0155], { color: "#c9ccd1" }, weights, { around: 14 });
    }
  }

  private hand(side: Side) {
    const { mesh, look, skin } = this;
    const { s, wrist } = side;
    const k = mix(1, look.build.limbs, 0.6) * (look.build.bust > 0 ? 0.92 : 1);
    const weights: WeightFn = () => [[side.hand, 1]];
    const at = (x: number, y: number, z: number) => new Vector3(wrist.x + s * x * k, wrist.y + y * k, -0.01 + z * k);
    if (!this.fine) {
      mesh.ball(at(-0.004, -0.062, 0.002), [0.017 * k, 0.072 * k, 0.034 * k], skin, weights, { around: 8 });
      mesh.cord([at(-0.004, -0.03, 0.026), at(-0.012, -0.062, 0.043)], 0.0105 * k, skin, weights, { around: 5 });
      return;
    }
    mesh.tube([
      { at: [0, -0.095, 0.002], x: 0.011, front: 0.036, back: 0.034, square: 2.6 }, { at: [0, -0.085, 0.002], x: 0.0145, front: 0.041, back: 0.038, square: 2.6 },
      { at: [0, -0.05, 0.003], x: 0.0165, front: 0.04, back: 0.037, square: 2.5 }, { at: [0, -0.015, 0], x: 0.019, front: 0.031, back: 0.03, square: 2.2 }, { at: [0, 0.012, 0], x: 0.021, front: 0.026, back: 0.026 },
    ].map((r) => ({ at: [wrist.x + s * (r.at[0] as number) * k, wrist.y + (r.at[1] as number) * k, -0.01 + (r.at[2] as number) * k] as [number, number, number], x: r.x * k, front: r.front * k, back: r.back * k, square: r.square ?? 2 })), skin, weights, { around: 16 });
    // Fingers curl a little towards the body, the outer ones more, as a relaxed hand does.
    [[0.03, 0.076, 0.0088], [0.0105, 0.084, 0.0092], [-0.009, 0.078, 0.0088], [-0.0275, 0.062, 0.0078]].forEach(([z, long, r], i) => {
      const curl = 0.012 + i * 0.004;
      const path = [0, 0.35, 0.7, 1].map((t) => at(-curl * t * t * 1.9, -0.086 - (long as number) * t * (1 - 0.08 * t), (z as number) * (1 - 0.1 * t)));
      mesh.cord(path, (t) => (r as number) * k * (t > 0.95 ? 0.72 : 1 - 0.14 * t), skin, weights, { around: 8 });
      mesh.ball(path[3] as Vector3, (r as number) * k * 0.74, skin, weights, { around: 8 });
    });
    const thumb = [at(0, -0.022, 0.022), at(-0.006, -0.05, 0.043), at(-0.012, -0.078, 0.051), at(-0.016, -0.098, 0.05)];
    mesh.cord(thumb, (t) => mix(0.0145, 0.0082, t) * k, skin, weights, { around: 8 });
    mesh.ball(thumb[3] as Vector3, 0.0084 * k, skin, weights, { around: 8 });
  }

  private lower() {
    const { mesh, look } = this;
    const { kind, color, stripe, cuff } = look.lower;
    const paint: Paint = { color, slot: SLOT.lower };
    const skirt = kind === "skirt" || kind === "longskirt";
    // The seat of the trousers tucks in between the legs, so no hem shows.
    this.wrap(0.85, 1.035, (v) => mix(-0.05, 0.0065, smooth(0, 0.42, v)), paint, 14);
    if (stripe && this.fine) {
      for (let i = 0; i < 18; i += 1) {
        const a = (i / 18) * PI * 2;
        mesh.sheet((u, v) => this.onTrunk(mix(0.88, 1.02, v), a + (u - 0.5) * 0.16, 0.0082 - 0.022 * smooth(0.3, 0, v)), 2, 8, { color: stripe }, trunkWeights);
      }
    }
    if (look.belt) {
      this.wrap(1.012, 1.04, () => 0.0095, { color: look.belt }, 2);
      if (this.fine) mesh.box([0, 1.026, this.onTrunk(1.026, 0, 0.012).z], [0.036, 0.03, 0.006], { color: "#c8b27a" }, trunkWeights);
    }
    if (kind === "skirt" || kind === "longskirt") this.skirt(kind, color);
    for (const side of this.sides) this.leg(side, skirt, paint, stripe, cuff);
  }

  private skirt(kind: "skirt" | "longskirt", color: string) {
    const { mesh } = this;
    const paint: Paint = { color, slot: SLOT.lower };
    const hem = kind === "skirt" ? 0.5 : 0.24;
    const flare = kind === "skirt" ? 0.015 : 0.11;
    const pleats = kind === "skirt" ? 0 : 0.011;
    const at = (deep: number) => (u: number, v: number) => {
      const y = mix(hem, 1.02, v);
      const a = u * PI * 2;
      return this.onTrunk(y, a, 0.0068 - deep + pleats * Math.sin(a * 14) * smooth(0.95, hem, y), flare);
    };
    mesh.sheet(at(0), mesh.segments(kind === "skirt" ? 40 : 84, 16), mesh.segments(18, 6), paint, trunkWeights, { closed: true });
    mesh.sheet(at(0.005), mesh.segments(30, 12), mesh.segments(8, 3), { color: this.tint(color, 0.6) }, trunkWeights, { closed: true, flip: true });
  }

  private leg(side: Side, bare: boolean, paint: Paint, stripe?: string, cuff?: string) {
    const { mesh, look } = this;
    const { s, hip } = side;
    const b = look.build;
    const thick = b.limbs;
    const knee = ANKLE + SHIN;
    const weights: WeightFn = (p) => {
      const thigh = smooth(0.965, 0.84, p.y);
      const shin = smooth(knee + 0.055, knee - 0.055, p.y);
      const foot = smooth(ANKLE + 0.04, ANKLE - 0.03, p.y) * (bare || look.shoes.kind === "boot" ? 0.7 : 0.35);
      return [[B.hips, 1 - thigh], [side.thigh, thigh * (1 - shin)], [side.shin, shin * (1 - foot)], [side.foot, shin * foot]];
    };
    const wide = look.lower.kind === "wide";
    const c = Math.abs(hip.x);
    const at = (y: number, x: number, z: number, front: number, back: number): Ring => ({ at: [s * x, y, z], x: front * 0.5 + back * 0.5, front, back, square: 2.1 });
    if (bare) {
      const tights: Paint = { color: this.tint(look.skin, 0.93), slot: SLOT.skin };
      mesh.tube([at(0.05, c, -0.005, 0.03, 0.032), at(0.1, c, -0.004, 0.0315, 0.035), at(0.2, c, -0.006, 0.037, 0.048), at(0.32, c, -0.008, 0.046, 0.059), at(0.42, c, -0.004, 0.046, 0.05), at(knee, c, 0.003, 0.05, 0.046), at(0.6, c, 0, 0.062, 0.06)]
        .map((r) => ({ ...r, x: r.x * thick, front: r.front * thick, back: (r.back ?? 0) * thick })), tights, weights, { around: 18, caps: false });
      return;
    }
    const hem = wide ? 0.035 : cuff ? 0.105 : 0.05;
    const shape = profile([
      at(0.03, c, -0.006, wide ? 0.105 : 0.056, wide ? 0.105 : 0.06), at(0.15, c, -0.006, wide ? 0.099 : 0.052, wide ? 0.099 : 0.058), at(0.3, c, -0.006, wide ? 0.09 : 0.054, wide ? 0.09 : 0.063),
      at(knee, c, 0.002, wide ? 0.083 : 0.0605, wide ? 0.08 : 0.057), at(0.64, c * 0.98, 0.001, 0.074, 0.074), at(0.78, c * 0.95, 0, 0.085, 0.088), at(0.86, c * 0.9, -0.002, 0.086, 0.098), at(0.93, c * 0.82, -0.002, 0.075, 0.09),
    ].map((r) => ({ ...r, x: r.x * thick, front: r.front * thick, back: (r.back ?? 0) * thick })));
    const rows = mesh.segments(26, 8);
    const rings: Ring[] = [];
    for (let i = 0; i <= rows; i += 1) rings.push(shape(mix(hem, 0.93, i / rows)));
    const first = rings[0] as Ring;
    rings.unshift({ ...first, at: [first.at[0], first.at[1] + 0.02, first.at[2]], x: first.x - 0.008, front: first.front - 0.008, back: (first.back ?? 0) - 0.008 });
    mesh.tube(rings, paint, weights, { around: 22, caps: false });
    const over = (ring: Ring, lift: number): Ring => ({ ...ring, x: ring.x + lift, front: ring.front + lift, back: (ring.back ?? 0) + lift });
    if (cuff) mesh.tube([over(shape(hem - 0.004), -0.004), over(shape(hem - 0.004), 0.006), over(shape(hem + 0.045), 0.006), over(shape(hem + 0.045), 0)], { color: cuff }, weights, { around: 22, caps: false });
    if (cuff && this.fine) mesh.tube([shape(0.06), shape(0.13)].map((r) => ({ ...r, x: 0.036, front: 0.034, back: 0.04 })), { color: cuff === "#87a2bd" ? "#e0a320" : "#e8832a" }, weights, { around: 14, caps: false });
    if (stripe && this.fine) {
      for (let i = 0; i < 9; i += 1) {
        const a = (i / 9) * PI * 2;
        mesh.sheet((u, v) => ringPoint(shape(mix(hem, 0.9, v)), a + (u - 0.5) * 0.3, 0.0016), 2, 22, { color: stripe }, weights);
      }
    }
  }

  private shoe(side: Side) {
    const { mesh, look } = this;
    const { kind, color, sole } = look.shoes;
    const x = side.hip.x;
    const k = mix(1, look.build.limbs, 0.5) * (look.build.bust > 0 ? 0.92 : 1);
    const weights: WeightFn = (p) => [[side.foot, 1 - 0.6 * smooth(0.1, 0.16, p.y)], [side.shin, 0.6 * smooth(0.1, 0.16, p.y)]];
    const paint: Paint = { color, slot: SLOT.shoes };
    const heel = kind === "heel" ? 0.045 : 0;
    /** The shoe is cut across its length: each slice has a half width and a height above the sole. */
    const cut = {
      oxford: [[-0.082, 0.022, 0.05], [-0.07, 0.032, 0.066], [-0.035, 0.036, 0.076], [0.01, 0.036, 0.074], [0.05, 0.041, 0.056], [0.1, 0.046, 0.041], [0.145, 0.04, 0.033], [0.175, 0.024, 0.024], [0.186, 0.008, 0.012]],
      trainer: [[-0.088, 0.026, 0.056], [-0.074, 0.037, 0.075], [-0.035, 0.041, 0.083], [0.01, 0.041, 0.083], [0.05, 0.046, 0.066], [0.1, 0.05, 0.05], [0.145, 0.045, 0.043], [0.172, 0.03, 0.033], [0.183, 0.012, 0.016]],
      boot: [[-0.086, 0.028, 0.06], [-0.072, 0.038, 0.08], [-0.035, 0.042, 0.09], [0.01, 0.042, 0.088], [0.05, 0.046, 0.068], [0.1, 0.051, 0.054], [0.145, 0.047, 0.047], [0.175, 0.031, 0.036], [0.187, 0.012, 0.018]],
      heel: [[-0.07, 0.018, 0.03], [-0.06, 0.027, 0.045], [-0.03, 0.029, 0.03], [0.01, 0.028, 0.016], [0.05, 0.034, 0.016], [0.095, 0.037, 0.026], [0.135, 0.029, 0.022], [0.17, 0.014, 0.014], [0.182, 0.004, 0.006]],
    }[kind] as [number, number, number][];
    const [back, toe] = [cut[0] as [number, number, number], cut.at(-1) as [number, number, number]];
    const slices: [number, number, number][] = [[back[0] - 0.003, 0.0005, 0.001], [back[0] - 0.002, back[1] * 0.6, back[2] * 0.6], ...cut, [toe[0] + 0.002, 0.0005, 0.001]];
    const lift = (z: number) => heel * smooth(0.075, -0.045, z);
    const base = kind === "heel" ? 0.006 : kind === "oxford" ? 0.012 : 0.024;
    const around = mesh.segments(16, 7);
    mesh.sheet((u, v) => {
      const i = Math.min(slices.length - 1.001, u * (slices.length - 1));
      const [a, b] = [slices[Math.floor(i)] as [number, number, number], slices[Math.floor(i) + 1] as [number, number, number]];
      const t = i % 1;
      const [z, w, h] = [mix(a[0], b[0], t), mix(a[1], b[1], t), mix(a[2], b[2], t)];
      const turn = v * PI;
      const c = Math.cos(turn);
      return new Vector3(x - Math.sign(c) * Math.abs(c) ** 0.7 * w * k, base + lift(z) + Math.sin(turn) ** 0.75 * h, z * k - 0.004);
    }, this.fine ? 28 : 8, around, paint, weights);
    const under = (h: number, grow: number) => (u: number, v: number) => {
      const i = Math.min(slices.length - 1.001, u * (slices.length - 1));
      const [a, b] = [slices[Math.floor(i)] as [number, number, number], slices[Math.floor(i) + 1] as [number, number, number]];
      const t = i % 1;
      const z = mix(a[0], b[0], t);
      const w = mix(a[1], b[1], t) + grow * smooth(0, 0.006, mix(a[1], b[1], t));
      // Around the edge of the sole: top, side, bottom, side.
      const [sx, sy] = v < 0.25 ? [-1, 1 - v * 4] : v < 0.75 ? [-1 + (v - 0.25) * 4, 0] : [1, (v - 0.75) * 4];
      return new Vector3(x + sx * w * k, lift(z) + sy * h, z * (1 + grow * 6) * k - 0.004);
    };
    mesh.sheet(under(base + 0.004, 0.003), this.fine ? 28 : 8, 8, { color: sole ?? color }, weights, { flip: true });
    if (kind === "heel") mesh.tube([{ at: [x, 0, -0.052], x: 0.0085, front: 0.0085 }, { at: [x, 0.03, -0.054], x: 0.01, front: 0.011 }, { at: [x, 0.058, -0.05], x: 0.021, front: 0.022 }], paint, weights, { around: 12 });
    if (kind === "boot") mesh.tube([[0.07, 0.041, 0.046], [0.12, 0.04, 0.043], [0.19, 0.045, 0.049], [0.215, 0.047, 0.051]].map(([y, w, d]) => ({ at: [x, y as number, -0.012] as [number, number, number], x: (w as number) * k, front: (d as number) * k })), paint, weights, { around: 18 });
    if (kind === "trainer" && this.fine) {
      for (let i = 0; i < 4; i += 1) {
        const z = 0.028 + i * 0.019;
        const y = base + 0.082 - i * 0.0115 - (i > 1 ? 0.003 : 0);
        mesh.cord([new Vector3(x - 0.018, y - 0.007, z), new Vector3(x, y, z + 0.002), new Vector3(x + 0.018, y - 0.007, z)], 0.0028, { color: color === "#f1efe9" ? "#c9c5bb" : "#e9e6df" }, weights, { around: 5 });
      }
    }
  }

  private extras() {
    const { mesh, look } = this;
    const has = (item: NonNullable<Look["extras"]>[number]) => look.extras?.includes(item) ?? false;
    const onChest: WeightFn = () => [[B.chest, 1]];
    if (has("headphones")) {
      const band = Array.from({ length: 20 }, (_, i) => {
        const a = mix(0.62, PI * 2 - 0.62, i / 19);
        return new Vector3(Math.sin(a) * 0.092, 1.492 - 0.016 * Math.cos(a), -0.01 + Math.cos(a) * 0.088);
      });
      mesh.cord(band, 0.0075, { color: "#22262b" }, onChest, { around: 8 });
      for (const s of [1, -1]) {
        const turn = new Quaternion().setFromAxisAngle(new Vector3(0, 1, 0), s * 0.5);
        mesh.ball([s * 0.06, 1.462, 0.083], [0.031, 0.034, 0.016], { color: "#22262b" }, onChest, { around: 16, turn });
        mesh.ball([s * 0.065, 1.462, 0.092], [0.02, 0.023, 0.012], { color: look.accent ?? "#ffffff" }, onChest, { around: 14, turn });
      }
    }
    if (has("backpack")) {
      const paint: Paint = { color: "#37506b" };
      const sack = (y: number, x: number, d: number): Ring => ({ at: [0, y, -0.2], x, front: d * 0.7, back: d, square: 3.4 });
      mesh.tube([sack(1.0, 0.1, 0.06), sack(1.015, 0.135, 0.082), sack(1.15, 0.142, 0.092), sack(1.3, 0.136, 0.082), sack(1.39, 0.115, 0.064), sack(1.415, 0.07, 0.036)], paint, onChest, { around: 28 });
      mesh.tube([1.03, 1.05, 1.17, 1.19].map((y, i) => ({ at: [0, y, -0.275] as [number, number, number], x: i % 3 ? 0.1 : 0.088, front: 0.03, back: i % 3 ? 0.035 : 0.024, square: 4 })), { color: "#2b4057" }, onChest, { around: 22 });
      for (const s of [1, -1]) {
        const path = Array.from({ length: 16 }, (_, i) => {
          const t = i / 15;
          const y = t < 0.35 ? mix(1.4, 1.47, t / 0.35) : mix(1.47, 1.1, ((t - 0.35) / 0.65) ** 1.5);
          return ringPoint(this.cloth(y, 0.027), s * (t < 0.35 ? mix(PI - 0.7, 1.2, t / 0.35) : mix(1.2, 0.72, Math.min(1, (t - 0.35) / 0.2)) + 0.75 * smooth(0.62, 1, t)));
        });
        mesh.cord(path, 0.018, { color: "#2b4057" }, onChest, { around: 6, flat: 0.35 });
      }
    }
    if (has("scarf")) {
      const paint: Paint = { color: "#e6b655" };
      const loop = (r: number, y: number, tilt: number) => Array.from({ length: 22 }, (_, i) => {
        const a = (i / 22) * PI * 2;
        return new Vector3(Math.sin(a) * r, y - tilt * Math.cos(a), -0.008 + Math.cos(a) * r * 1.03);
      });
      const soft: WeightFn = (p) => [[B.chest, 0.6 + 0.4 * smooth(1.5, 1.44, p.y)], [B.neck, 0.4 * smooth(1.44, 1.5, p.y)]];
      mesh.cord(loop(0.079, 1.492, 0.012), 0.023, paint, soft, { closed: true, around: 10 });
      mesh.cord(loop(0.09, 1.462, 0.026), 0.024, { color: "#d9a441" }, soft, { closed: true, around: 10 });
      for (const [x, end] of [[0.034, 1.13], [-0.012, 1.2]] as const) {
        const path = Array.from({ length: 10 }, (_, i) => this.onTrunk(mix(1.44, end, i / 9), Math.atan2(x * mix(1, 1.5, i / 9), 0.11), 0.03));
        mesh.cord(path, (t) => mix(0.021, 0.034, t), paint, trunkWeights, { around: 8, flat: 0.35 });
      }
    }
    if (has("pearls")) {
      for (let i = 0; i < 26; i += 1) {
        const a = (i / 26) * PI * 2;
        const front = Math.max(0, Math.cos(a));
        mesh.ball([Math.sin(a) * mix(0.062, 0.068, front), 1.497 - 0.03 * front, -0.01 + Math.cos(a) * mix(0.06, 0.075, front)], 0.0062, { color: "#f6f1e6" }, trunkWeights, { around: 7 });
      }
    }
  }
}

/** Everything from the top of the leg down, used to check the proportions. */
export const LEG = THIGH + SHIN + ANKLE;

export function buildPerson(look: Look, detail = 1): BufferGeometry {
  return new BodyMaker(look, detail > 0.3, new MeshBuilder(detail)).build();
}
