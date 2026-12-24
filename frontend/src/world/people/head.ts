import { Matrix4, Quaternion, Vector3 } from "three";
import type { HairStyle, Look } from "./looks.ts";
import { mix, profile, ringPoint, smooth, type MeshBuilder, type Paint, type Ring, type WeightFn } from "./mesh.ts";
import { B } from "./rig.ts";

/** Middle of the head in body space, and how much larger than life it is, which makes faces readable from a distance. */
const CENTRE = new Vector3(0, 1.655, 0.008);
const SCALE = 1.14;
const TOP = 0.125;
const EYE = { x: 0.0325, y: 0.008, z: 0.0725 };

export const SLOT = { skin: 0, hair: 1, top: 2, lower: 3, shoes: 4, outer: 5 } as const;

const onHead: WeightFn = () => [[B.head, 1]];
const only = (bone: number): WeightFn => () => [[bone, 1]];

/** Table lookup with smooth steps between the given points. */
function curve(points: readonly (readonly [at: number, value: number])[]): (v: number) => number {
  return (v) => {
    const next = points.findIndex(([at]) => at >= v);
    if (next === 0) return (points[0] as readonly [number, number])[1];
    if (next < 0) return (points.at(-1) as readonly [number, number])[1];
    const [a, b] = [points[next - 1] as readonly [number, number], points[next] as readonly [number, number]];
    return mix(a[1], b[1], smooth(a[0], b[0], v));
  };
}

function skull(jaw: number): (y: number) => Ring {
  const j = mix(0.88, 1.12, jaw);
  const ring = (y: number, x: number, front: number, back: number, square = 2.1): Ring => ({ at: [0, y, 0], x, front, back, square });
  return profile([
    ring(-0.122, 0.012 * j, 0.052, -0.012), ring(-0.118, 0.030 * j, 0.071, 0.002), ring(-0.104, 0.043 * j, 0.081, 0.02, 2.2), ring(-0.078, 0.0565 * j, 0.0835, 0.045, 2.3),
    ring(-0.048, 0.0665 * mix(1, j, 0.6), 0.0855, 0.072, 2.25), ring(-0.012, 0.0735, 0.0845, 0.092), ring(0.012, 0.0755, 0.083, 0.098), ring(0.045, 0.077, 0.0885, 0.1),
    ring(0.075, 0.0725, 0.082, 0.094), ring(0.1, 0.058, 0.064, 0.077, 2), ring(0.114, 0.0405, 0.044, 0.055, 2), ring(0.1205, 0.0265, 0.029, 0.036, 2), ring(0.124, 0.0125, 0.014, 0.017, 2), ring(TOP, 0.002, 0.002, 0.002, 2),
  ]);
}

const DEG = Math.PI / 180;

/** Where the hair starts, as an angle from the crown, by the angle away from the face. */
const HAIRLINES = {
  short: curve([[0, 49], [38, 51], [56, 60], [66, 92], [80, 97], [90, 78], [118, 80], [135, 112], [180, 120]]),
  full: curve([[0, 47], [38, 50], [58, 66], [72, 98], [95, 104], [135, 118], [180, 124]]),
  receding: curve([[0, 46], [24, 38], [42, 40], [58, 56], [68, 90], [80, 95], [90, 78], [118, 80], [135, 112], [180, 120]]),
};

interface Cap {
  line: (angle: number) => number;
  /** Thickness in metres by angle from the front (degrees), share of the way from crown (0) to hairline (1), and side. */
  thick: (angle: number, t: number, side: number) => number;
  strands?: number;
}

const CAPS: Partial<Record<HairStyle, Cap>> = {
  fade: { line: HAIRLINES.short, thick: (a, t) => mix(0.012, 0.0025, smooth(0.35, 0.8, t)) + 0.004 * smooth(50, 0, a) * smooth(1, 0.6, t) },
  crop: { line: HAIRLINES.receding, thick: (a, t) => mix(0.016, 0.006, smooth(0.3, 0.9, t)) + 0.008 * smooth(50, 0, a), strands: 26 },
  slick: { line: HAIRLINES.receding, thick: (a, t) => mix(0.017, 0.008, smooth(0.4, 1, t)) + 0.012 * smooth(70, 10, a) * smooth(1, 0.55, t), strands: 34 },
  messy: { line: HAIRLINES.short, thick: (a, t) => mix(0.026, 0.013, smooth(0.4, 1, t)) + 0.014 * smooth(90, 0, a), strands: 11 },
  wavy: { line: HAIRLINES.full, thick: (a, t, side) => mix(0.022, 0.016, t) + 0.012 * smooth(80, 0, a) * (0.6 + 0.4 * side), strands: 13 },
  bun: { line: HAIRLINES.full, thick: (_a, t) => mix(0.012, 0.006, t), strands: 30 },
  updo: { line: HAIRLINES.full, thick: (_a, t) => mix(0.016, 0.007, t), strands: 24 },
  ponytail: { line: HAIRLINES.full, thick: (_a, t) => mix(0.013, 0.006, t), strands: 30 },
  bob: { line: HAIRLINES.full, thick: (a, t) => mix(0.018, 0.022, t) + 0.006 * smooth(40, 90, a), strands: 22 },
  sidebob: { line: HAIRLINES.full, thick: (a, t, side) => mix(0.02, 0.02, t) + 0.012 * smooth(90, 10, a) * smooth(-0.6, 0.8, side), strands: 20 },
  curls: { line: HAIRLINES.full, thick: (_a, t) => mix(0.026, 0.022, t), strands: 9 },
  long: { line: HAIRLINES.full, thick: (a, t) => mix(0.016, 0.018, t) + 0.004 * smooth(40, 90, a), strands: 24 },
};

/** Half width of the neck, which collars have to fit around. */
export const neckWidth = (look: Look) => 0.054 * mix(0.8, 1.15, smooth(0.85, 1.2, look.build.shoulders)) * mix(0.97, 1.08, look.build.jaw);

export class HeadMaker {
  private readonly shape: (y: number) => Ring;
  private readonly matrix: Matrix4;
  private readonly hair: Paint;
  private readonly skin: Paint;

  constructor(private readonly mesh: MeshBuilder, private readonly look: Look, readonly fine: boolean) {
    this.shape = skull(look.build.jaw);
    const scale = SCALE * look.build.head;
    this.matrix = new Matrix4().makeTranslation(CENTRE).scale(new Vector3(scale, scale, scale));
    this.hair = { color: look.hair.color, slot: SLOT.hair };
    this.skin = { color: look.skin, slot: SLOT.skin };
  }

  private place = (p: Vector3) => p.applyMatrix4(this.matrix);
  private at = (x: number, y: number, z: number) => this.place(new Vector3(x, y, z));
  private get hasHat() {
    return this.look.extras?.some((item) => item === "trilby" || item === "tophat") ?? false;
  }
  private get size() {
    return SCALE * this.look.build.head;
  }

  /** A point on the head, `lift` metres above the skin. Angles in degrees: from the front, and down from the crown. */
  private surface(angle: number, down: number, lift: number): Vector3 {
    const y = TOP * Math.cos(down * DEG);
    const p = ringPoint(this.shape(Math.max(-0.121, y)), angle * DEG);
    const away = p.clone().sub(new Vector3(0, Math.min(p.y, 0.02), -0.005)).normalize();
    return p.addScaledVector(away, lift);
  }

  /** A point on the face at a height, `x` metres from the middle. */
  private face(x: number, y: number, lift: number): Vector3 {
    const ring = this.shape(y);
    const angle = Math.asin(Math.min(0.99, Math.abs(x) / Math.max(ring.x, 1e-3)) ** ((ring.square ?? 2) / 2)) * Math.sign(x);
    return ringPoint(ring, angle, lift);
  }

  build() {
    this.skullAndNeck();
    if (this.fine) this.fineFace();
    else this.simpleFace();
    if (this.look.beard) this.beard(this.look.beard);
    this.hairstyle(this.look.hair.style);
    if (this.look.glasses) this.glasses(this.look.glasses);
  }

  private skullAndNeck() {
    const { mesh, look, skin } = this;
    const rows = mesh.segments(20, 9);
    const rings: Ring[] = [];
    for (let i = 0; i <= rows; i += 1) rings.push(this.shape(-0.122 + (TOP + 0.122) * (0.5 - 0.5 * Math.cos((i / rows) * Math.PI))));
    mesh.tube(rings, skin, onHead, { around: 32, matrix: this.matrix });
    const thick = neckWidth(look);
    mesh.tube([
      { at: [0, 1.44, -0.012], x: thick * 1.35, front: thick * 1.1 }, { at: [0, 1.48, -0.01], x: thick * 1.08, front: thick },
      { at: [0, 1.53, -0.004], x: thick, front: thick * 0.98 }, { at: [0, 1.585, 0.0], x: thick * 1.02, front: thick * 1.05 },
    ], skin, (p) => {
      const up = smooth(1.5, 1.57, p.y);
      const low = smooth(1.49, 1.45, p.y);
      return [[B.head, up], [B.chest, low], [B.neck, Math.max(0, 1 - up - low)]];
    }, { around: 18, caps: false });
    for (const s of [1, -1]) {
      const turn = new Quaternion().setFromAxisAngle(new Vector3(0, 1, 0), s * 0.35);
      mesh.ball(this.at(s * 0.0765, -0.004, -0.012), [0.0075 * this.size, 0.0285 * this.size, 0.0165 * this.size], skin, onHead, { around: 10, turn });
      if (this.fine) mesh.ball(this.at(s * 0.0815, -0.002, -0.009), [0.0045 * this.size, 0.018 * this.size, 0.009 * this.size], { color: this.shade(0.8) }, onHead, { around: 8, turn });
    }
  }

  private shade(factor: number): string {
    const n = Number.parseInt(this.look.skin.slice(1), 16);
    const part = (shift: number, extra = 1) => Math.round(((n >> shift) & 255) * factor * extra);
    return `rgb(${part(16, 1.04)}, ${part(8)}, ${part(0)})`;
  }

  private nose() {
    const wide = mix(1.08, 1, this.look.build.jaw * 0.5);
    const rings: Ring[] = ([[-0.0325, 0.006, 0.004], [-0.0305, 0.0125, 0.012], [-0.0255, 0.0135, 0.0195], [-0.018, 0.0105, 0.0195], [-0.004, 0.0072, 0.0125], [0.012, 0.0062, 0.0065], [0.026, 0.0065, 0.002]] as const)
      .map(([y, x, out]) => ({ at: [0, y, this.shape(y).front - 0.012] as [number, number, number], x: x * wide, front: 0.012 + out, back: 0.004, square: 2 }));
    this.mesh.tube(rings, this.skin, onHead, { around: 12, matrix: this.matrix });
  }

  /** Eyes that can blink, brows and a mouth that can move. Only for people seen from close by. */
  private fineFace() {
    const { mesh, look } = this;
    const k = this.size;
    this.nose();
    const eyelid = this.shade(0.9);
    for (const s of [1, -1]) {
      const eye = this.at(s * EYE.x, EYE.y, EYE.z);
      const near = (x: number, y: number, z: number) => new Vector3(x * k, y * k, z * k).add(eye);
      mesh.ball(eye, [0.0168 * k, 0.0132 * k, 0.0115 * k], { color: "#f7f3ec" }, onHead, { around: 16 });
      mesh.ball(near(-s * 0.001, 0, 0.0066), [0.0088 * k, 0.0094 * k, 0.0056 * k], { color: look.eyes }, onHead, { around: 14 });
      mesh.ball(near(-s * 0.001, 0, 0.0098), [0.0044 * k, 0.0048 * k, 0.0029 * k], { color: "#0b0908" }, onHead, { around: 10 });
      mesh.ball(near(s * 0.0022, 0.0032, 0.0122), 0.0015 * k, { color: "#ffffff" }, onHead, { around: 6 });
      // The upper lid is a shell around the eye: open it sits above, and `lids` turns it down over the eye.
      const lid = mesh.segments(14, 8);
      const shell = (radius: number, from: number, to: number) => (u: number, v: number) => {
        const across = (u - 0.5) * Math.PI;
        const down = mix(from, to, v);
        return near(Math.sin(across) * 0.0172 * radius, Math.cos(across) * Math.sin(down) * 0.0136 * radius, Math.cos(across) * Math.cos(down) * 0.0134 * radius);
      };
      mesh.sheet(shell(1.05, 0.66, 1.75), lid, 6, { color: eyelid, slot: SLOT.skin }, (p) => [[B.lids, smooth(eye.z - 0.002, eye.z + 0.005, p.z)], [B.head, smooth(eye.z + 0.005, eye.z - 0.002, p.z)]]);
      // The lash line gives the eye its outline.
      const lash = Array.from({ length: 9 }, (_, i) => shell(1.07, 0.64, 0.64)(0.06 + (i / 8) * 0.88, 0));
      mesh.cord(lash, (look.build.bust > 0 ? 0.0017 : 0.0011) * k, { color: "#1c1412" }, only(B.lids), { around: 5 });
      this.brow(s);
      if ((look.age ?? 0) > 0.4) {
        const line = [0, 1, 2, 3].map((i) => this.place(this.face(s * (0.025 + i * 0.0045), -0.028 - i * 0.0075, 0.0004)));
        mesh.cord(line, (t) => 0.0013 * k * Math.sin(mix(0.3, 2.8, t)), { color: this.shade(0.8) }, onHead, { around: 4 });
      }
    }
    this.mouth();
  }

  private brow(s: number) {
    const heavy = this.look.brow ?? 1;
    const path = Array.from({ length: 7 }, (_, i) => {
      const t = i / 6;
      return this.place(this.face(s * mix(0.0135, 0.0525, t), 0.0305 + 0.0085 * Math.sin(t * 2.2) - 0.002 * t, 0.0015));
    });
    this.mesh.cord(path, (t) => 0.0043 * heavy * this.size * mix(1, 0.35, t), this.hairDark(), only(s > 0 ? B.browL : B.browR), { around: 6, flat: 0.55 });
  }

  private hairDark(): Paint {
    const { style, color } = this.look.hair;
    return { color: style === "sidebob" ? "#5b2a3e" : style === "bob" ? "#8f8d8d" : color, slot: SLOT.hair };
  }

  private mouth() {
    const { mesh, look } = this;
    const lips: Paint = { color: look.lips ?? this.shade(0.78) };
    const half = look.build.bust > 0 ? 0.0215 : 0.0235;
    const y = -0.0575;
    const weights = (lower: boolean): WeightFn => (p) => {
      const x = (p.x / this.size) / half;
      const corner = smooth(0.35, 1, Math.abs(x));
      const middle = 1 - corner;
      return [[x > 0 ? B.smileL : B.smileR, corner], [lower ? B.jaw : B.head, middle]];
    };
    const lip = (lower: boolean) => (u: number, v: number) => {
      const x = mix(-half, half, u);
      const shape = Math.cos((u - 0.5) * Math.PI) ** 0.75;
      const dip = lower ? 0 : -0.0013 * Math.exp(-(((u - 0.5) / 0.09) ** 2));
      const tall = (lower ? 0.0078 : 0.0058) * shape + dip * shape;
      const lift = 0.0008 + 0.0034 * Math.sin(v * Math.PI) * shape;
      return this.place(this.face(x, y + (lower ? -tall * (1 - v) : tall * v), lift));
    };
    // Behind the lips: dark, then a row of teeth that shows when the mouth opens.
    mesh.sheet((u, v) => this.place(this.face(mix(-half, half, u) * 0.94, y + mix(-0.0015, 0.0015, v), 0.0006)), 10, 2, { color: "#3c1416" }, (p) => {
      const low = p.y < this.at(0, y, 0).y;
      return weights(low)(p);
    });
    mesh.sheet((u, v) => this.place(this.face(mix(-half, half, u) * 0.72, y + mix(-0.0008, 0.0016, v), 0.0011)), 8, 1, { color: "#f3ece2" }, weights(false));
    mesh.sheet(lip(false), 14, 4, lips, weights(false));
    mesh.sheet(lip(true), 14, 4, lips, weights(true));
  }

  /** Marks that read as a face from a few metres away. */
  private simpleFace() {
    const { mesh } = this;
    const k = this.size;
    mesh.ball(this.at(0, -0.021, 0.0885), [0.0105 * k, 0.017 * k, 0.0145 * k], this.skin, onHead, { around: 6 });
    for (const s of [1, -1]) {
      mesh.ball(this.at(s * EYE.x, EYE.y, 0.0755), [0.0095 * k, 0.0085 * k, 0.005 * k], { color: "#1d1613" }, onHead, { around: 6 });
      mesh.cord([this.place(this.face(s * 0.018, 0.033, 0.002)), this.place(this.face(s * 0.047, 0.034, 0.002))], 0.0036 * k, this.hair, onHead, { around: 4 });
    }
    mesh.cord([this.place(this.face(-0.017, -0.057, 0)), this.place(this.face(0, -0.059, 0.001)), this.place(this.face(0.017, -0.057, 0))], 0.0032 * k, { color: "#9c5a50" }, onHead, { around: 4 });
  }

  private beard(beard: NonNullable<Look["beard"]>) {
    const size = { full: 0.02, trimmed: 0.0075, stubble: 0.0016 }[beard.style];
    const paint: Paint = { color: beard.style === "stubble" ? this.blend(beard.color, 0.42) : beard.color, slot: SLOT.hair };
    // From ear to ear around the jaw; the upper edge drops below the cheeks and passes under the lower lip.
    const upper = curve([[0, -0.0685], [16, -0.0665], [21, -0.05], [30, -0.046], [48, -0.034], [68, -0.012], [84, 0.012]]);
    const lower = beard.style === "full" ? -0.119 : -0.117;
    this.mesh.sheet((u, v) => {
      const angle = mix(-86, 86, u);
      const top = upper(Math.abs(angle));
      const y = mix(lower, top, v);
      const edge = smooth(0, 0.2, v) * smooth(1, 0.82, v) * smooth(86, 70, Math.abs(angle));
      const long = beard.style === "full" ? 0.02 * smooth(60, 0, Math.abs(angle)) * smooth(1, 0.1, v) : 0;
      const strands = 1 + (beard.style === "full" ? 0.12 * Math.sin(angle * 0.9) : 0);
      const p = ringPoint(this.shape(y), angle * DEG, -0.001 + (size * strands + 0.001) * edge + long * edge);
      p.y -= long * 1.4 * (1 - v);
      return this.place(p);
    }, this.mesh.segments(40, 12), this.mesh.segments(12, 5), paint, (p) => [[B.head, 1 - 0.5 * smooth(0.03, 0, Math.abs(p.x))], [B.jaw, 0.5 * smooth(0.03, 0, Math.abs(p.x))]]);
    // The moustache.
    if (beard.style === "stubble") return;
    for (const s of [1, -1]) {
      const path = [0.002, 0.012, 0.022, 0.03].map((x, i) => this.place(this.face(s * x, -0.0435 - [0, 0.0005, 0.005, 0.013][i]!, 0.003)));
      this.mesh.cord(path, (t) => (beard.style === "full" ? 0.0075 : 0.0048) * this.size * mix(1, 0.45, t), paint, onHead, { around: 7, flat: 0.7 });
    }
  }

  private blend(color: string, share: number): string {
    const [a, b] = [this.look.skin, color].map((c) => Number.parseInt(c.slice(1), 16)) as [number, number];
    const part = (shift: number) => Math.round(mix((a >> shift) & 255, (b >> shift) & 255, share));
    return `rgb(${part(16)}, ${part(8)}, ${part(0)})`;
  }

  hairstyle(style: HairStyle) {
    const { mesh, hair } = this;
    const hat = this.hasHat;
    const cap = CAPS[style];
    if (cap) {
      const strands = cap.strands ?? 0;
      mesh.sheet((u, v) => {
        const angle = u * 360 - 180;
        const a = Math.abs(angle);
        const t = 1 - v;
        const line = cap.line(a);
        const groove = strands ? 1 + 0.13 * Math.sin(u * Math.PI * 2 * strands + t * 5) * smooth(0.1, 0.5, t) : 1;
        // The edge turns in to the skin, so hair looks like a volume and not like a helmet.
        // Around the crown every direction must agree, or the hair would come to a point.
        const settled = smooth(0.02, 0.35, t);
        const thick = mix(cap.thick(90, 0, 0), cap.thick(a, t, Math.sin(angle * DEG)), settled) * (hat ? 0.55 : 1);
        const lift = mix(-0.003, thick * groove, Math.sqrt(smooth(1, 0.9, t)));
        return this.place(this.surface(angle, Math.max(0.5, line * t), lift));
      }, mesh.segments(72, 14), mesh.segments(18, 6), hair, onHead);
    }
    this.volume(style);
  }

  /** The parts of a hairstyle that stand away from the head. */
  private volume(style: HairStyle) {
    const { mesh, hair } = this;
    const k = this.size;
    const lumps = (count: number, place: (i: number, r: () => number) => [angle: number, down: number, lift: number, size: number]) => {
      let seed = 7;
      const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
      for (let i = 0; i < count; i += 1) {
        const [angle, down, lift, size] = place(i, random);
        const turn = new Quaternion().setFromAxisAngle(new Vector3(random() - 0.5, random() - 0.5, random() - 0.5).normalize(), random() * 3);
        mesh.ball(this.place(this.surface(angle, down, lift)), [size * k, size * k * 0.72, size * k * 1.25], hair, onHead, { around: this.fine ? 13 : 6, turn });
      }
    };
    /** Hair that hangs: it leaves the head at the sides and back and falls to `end`. */
    const curtain = (from: number, end: (a: number) => number, wave: number, flare: number, sideOf: (angle: number) => number = () => 1) => {
      mesh.sheet((u, v) => {
        const angle = mix(from, 360 - from, u);
        const signed = angle > 180 ? angle - 360 : angle;
        const a = Math.abs(signed);
        const t = 1 - v;
        const start = this.surface(signed, 74, 0.014);
        const bottom = end(a) * sideOf(signed);
        const y = mix(start.y, bottom, t);
        const edge = smooth(0, 0.06, u) * smooth(1, 0.94, u);
        const out = 1 + flare * Math.sin(t * Math.PI * 0.9) + wave * Math.sin(t * 13 + u * 22) * t;
        const tuck = smooth(1, 0.9, t);
        const p = new Vector3(start.x * out, y, start.z * out - 0.012 * t);
        p.multiply(new Vector3(mix(0.88, 1, edge * mix(0.7, 1, tuck)), 1, mix(0.9, 1, edge * mix(0.7, 1, tuck))));
        return this.place(p);
      }, mesh.segments(48, 12), mesh.segments(16, 5), hair, (p) => {
        const low = smooth(1.55, 1.36, p.y);
        return [[B.head, 1 - low * 0.75], [B.chest, low * 0.75]];
      });
    };
    switch (style) {
      case "slick":
        break;
      case "messy":
        if (!this.fine) break;
        for (let i = 0; i < 15; i += 1) {
          const angle = ((i * 47) % 200) - 100;
          const down = 12 + ((i * 29) % 40);
          const root = this.place(this.surface(angle, down, 0.012));
          const lean = this.place(this.surface(angle * 0.8 + 14, down + 10, 0.032));
          const tip = this.place(this.surface(angle * 0.7 + 26, down + 24, 0.038));
          mesh.cord([root, lean, tip], (t) => 0.0135 * k * (1 - t * 0.85), hair, onHead, { around: 6, flat: 0.6 });
        }
        break;
      case "wavy":
        if (!this.hasHat) lumps(this.fine ? 12 : 4, (i, r) => [-62 + i * 10.5, 42 - 10 * Math.sin(i), 0.016, 0.019 + r() * 0.006]);
        break;
      case "bun":
        mesh.ball(this.at(0, 0.03, -0.128), [0.042 * k, 0.038 * k, 0.034 * k], hair, onHead, { around: 18 });
        if (this.fine) {
          const loop = Array.from({ length: 16 }, (_, i) => this.at(Math.sin(i / 16 * Math.PI * 2) * 0.028, 0.03 + Math.cos(i / 16 * Math.PI * 2) * 0.026, -0.135));
          mesh.cord(loop, 0.012 * k, hair, onHead, { closed: true, around: 7 });
        }
        break;
      case "updo":
        mesh.ball(this.at(0, 0.128, -0.045), [0.058 * k, 0.052 * k, 0.06 * k], hair, onHead, { around: 18 });
        if (this.fine) {
          for (let i = 0; i < 5; i += 1) {
            const lean = -0.5 + i * 0.25;
            const coil = Array.from({ length: 14 }, (_, n) => {
              const a = (n / 14) * Math.PI * 2;
              return this.at(Math.sin(a) * (0.057 - Math.abs(lean) * 0.03), 0.122 + lean * 0.075, -0.045 + Math.cos(a) * (0.058 - Math.abs(lean) * 0.03));
            });
            mesh.cord(coil, 0.0125 * k, hair, onHead, { closed: true, around: 7 });
          }
        }
        break;
      case "ponytail": {
        const path = [[0.05, -0.1], [0.052, -0.135], [0.0, -0.16], [-0.09, -0.155], [-0.18, -0.14]].map(([y, z]) => this.at(0, y as number, z as number));
        mesh.cord(path, (t) => k * 0.026 * Math.sin(mix(0.7, 2.9, t)), hair, (p) => [[B.head, smooth(1.4, 1.6, p.y)], [B.chest, smooth(1.6, 1.4, p.y)]], { around: 9 });
        break;
      }
      case "bob":
        curtain(74, (a) => mix(-0.092, -0.08, smooth(60, 180, a)), 0, 0.03);
        break;
      case "sidebob":
        curtain(74, (a) => mix(-0.11, -0.07, smooth(60, 180, a)), 0.006, 0.03, (angle) => (angle > 0 ? 1.12 : 0.62));
        break;
      case "long":
        curtain(64, (a) => mix(-0.19, -0.24, smooth(60, 180, a)), 0.02, 0.1);
        break;
      case "curls":
        curtain(62, (a) => mix(-0.2, -0.23, smooth(60, 180, a)), 0.05, 0.3);
        lumps(this.fine ? 58 : 10, (i, r) => {
          const angle = ((i * 137.5) % 300) - 150;
          const front = smooth(70, 0, Math.abs(angle));
          return [angle, mix(8 + r() * 78, 14 + r() * 28, front), 0.016 + r() * 0.009, 0.021 + r() * 0.009];
        });
        if (this.fine) this.ringlets();
        break;
      default:
    }
  }

  private ringlets() {
    for (let i = 0; i < 18; i += 1) {
      const angle = 66 + (i / 17) * 228;
      const signed = angle > 180 ? angle - 360 : angle;
      const start = this.surface(signed, 70, 0.02);
      const long = 0.2 + 0.05 * Math.sin(i * 2.4);
      const path = Array.from({ length: 16 }, (_, n) => {
        const t = n / 15;
        const out = 1 + 0.28 * Math.sin(t * 2.6);
        return this.place(new Vector3(start.x * out + Math.sin(t * 19 + i) * 0.007, start.y - long * t, start.z * out + Math.cos(t * 19 + i) * 0.007));
      });
      this.mesh.cord(path, (t) => 0.0125 * this.size * mix(1, 0.55, t), this.hair, (p) => {
        const low = smooth(1.55, 1.36, p.y);
        return [[B.head, 1 - low * 0.75], [B.chest, low * 0.75]];
      }, { around: 6 });
    }
  }

  private glasses({ shape, color }: NonNullable<Look["glasses"]>) {
    const { mesh } = this;
    const paint: Paint = { color };
    const k = this.size;
    const z = 0.1005;
    for (const s of [1, -1]) {
      const rim = Array.from({ length: 24 }, (_, i) => {
        const a = (i / 24) * Math.PI * 2;
        const p = shape === "round" ? 1 : 0.45;
        const x = Math.sign(Math.sin(a)) * Math.abs(Math.sin(a)) ** p * (shape === "round" ? 0.0245 : 0.0265);
        const y = Math.sign(Math.cos(a)) * Math.abs(Math.cos(a)) ** p * (shape === "round" ? 0.0235 : 0.0165);
        return this.at(s * 0.0335 + x, EYE.y + y, z - Math.abs(s * 0.0335 + x) * 0.18);
      });
      mesh.cord(rim, 0.0021 * k, paint, onHead, { closed: true, around: 6 });
      mesh.cord([this.at(s * 0.0585, EYE.y + 0.006, z - 0.011), this.at(s * 0.077, EYE.y + 0.006, 0.06), this.at(s * 0.0815, EYE.y + 0.004, -0.012)], 0.0019 * k, paint, onHead, { around: 5 });
    }
    mesh.cord([this.at(-0.0095, EYE.y + 0.005, z), this.at(0, EYE.y + 0.0085, z + 0.003), this.at(0.0095, EYE.y + 0.005, z)], 0.002 * k, paint, onHead, { around: 5 });
  }

  hat(kind: "trilby" | "tophat", color: string, band: string) {
    const { mesh } = this;
    const lean = new Matrix4().makeRotationFromQuaternion(new Quaternion().setFromAxisAngle(new Vector3(kind === "tophat" ? 0.25 : 1, 0, kind === "tophat" ? -1 : -0.35).normalize(), kind === "tophat" ? 0.2 : -0.13));
    const matrix = this.matrix.clone().multiply(new Matrix4().makeTranslation(0, 0.075, -0.004)).multiply(lean);
    const ring = (y: number, x: number, z: number, square = 2): Ring => ({ at: [0, y, 0], x, front: z, back: z * 1.04, square });
    const brim = kind === "tophat" ? 0.128 : 0.137;
    const curl = kind === "tophat" ? 0.016 : 0.008;
    mesh.sheet((u, v) => {
      const a = u * Math.PI * 2;
      const r = mix(0.086, brim, v);
      return new Vector3(Math.sin(a) * r * 0.95, 0.006 + curl * v * v * Math.abs(Math.sin(a)) - (kind === "trilby" ? 0.014 * v * Math.max(0, Math.cos(a)) : 0), Math.cos(a) * r * 1.08).applyMatrix4(matrix);
    }, 36, 4, { color }, onHead, { closed: true });
    mesh.sheet((u, v) => {
      const a = u * Math.PI * 2;
      const r = mix(0.086, brim, v);
      return new Vector3(Math.sin(a) * r * 0.95, 0.001 + curl * v * v * Math.abs(Math.sin(a)) - (kind === "trilby" ? 0.014 * v * Math.max(0, Math.cos(a)) : 0), Math.cos(a) * r * 1.08).applyMatrix4(matrix);
    }, 36, 4, { color }, onHead, { closed: true, flip: true });
    const crown = kind === "tophat"
      ? [ring(0, 0.087, 0.1), ring(0.05, 0.085, 0.097), ring(0.115, 0.092, 0.103), ring(0.12, 0.09, 0.101), ring(0.121, 0.05, 0.06)]
      : [ring(0, 0.087, 0.1), ring(0.05, 0.081, 0.092), ring(0.078, 0.066, 0.08, 2.2), ring(0.088, 0.045, 0.062, 2.2), ring(0.082, 0.02, 0.04)];
    mesh.tube(crown, { color }, onHead, { around: 30, matrix });
    mesh.tube([ring(0.007, 0.0885, 0.1015), ring(0.03, 0.0878, 0.1005)], { color: band }, onHead, { around: 30, matrix, caps: false });
  }

  extras() {
    const { mesh, look } = this;
    const k = this.size;
    const has = (item: NonNullable<Look["extras"]>[number]) => look.extras?.includes(item) ?? false;
    if (has("trilby")) this.hat("trilby", "#e6d3a6", look.accent ?? "#333333");
    if (has("tophat")) this.hat("tophat", "#1b1b22", look.accent ?? "#333333");
    if (has("earrings")) {
      const gold = look.build.height > 1;
      for (const s of [1, -1]) {
        if (gold) mesh.cord(Array.from({ length: 14 }, (_, i) => this.at(s * 0.083, -0.047 + Math.cos(i / 14 * Math.PI * 2) * 0.016, -0.008 + Math.sin(i / 14 * Math.PI * 2) * 0.016)), 0.0022 * k, { color: "#d7ae4e" }, onHead, { closed: true, around: 5 });
        else mesh.ball(this.at(s * 0.083, -0.034, -0.008), 0.0055 * k, { color: look.extras?.includes("pearls") ? "#f6f1e6" : "#f4c542" }, onHead, { around: 8 });
      }
    }
    if (has("pencil")) mesh.cord([this.at(0.083, 0.02, -0.06), this.at(0.084, 0.03, 0.03)], 0.0036 * k, { color: "#e2a72e" }, onHead, { around: 6 });
  }
}
