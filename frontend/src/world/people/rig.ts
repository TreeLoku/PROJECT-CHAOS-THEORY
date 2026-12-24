import { Euler, Quaternion, Vector3 } from "three";

/**
 * The skeleton every person shares. At rest a person stands straight with the arms hanging down, faces +z, and every
 * bone is unrotated, so a bone's place in the body is only an offset from its parent. +x is the person's left.
 */
export const BONES = [
  "hips", "spine", "chest", "neck", "head",
  "armL", "foreL", "handL", "armR", "foreR", "handR",
  "thighL", "shinL", "footL", "thighR", "shinR", "footR",
  // The face. Crowds leave these at rest.
  "lids", "browL", "browR", "smileL", "smileR", "jaw",
] as const;
export type Bone = (typeof BONES)[number];
export const BODY_BONES = 17;

export const B = Object.fromEntries(BONES.map((name, i) => [name, i])) as Record<Bone, number>;

export const PARENT: readonly number[] = [
  -1, B.hips, B.spine, B.chest, B.neck,
  B.chest, B.armL, B.foreL, B.chest, B.armR, B.foreR,
  B.hips, B.thighL, B.shinL, B.hips, B.thighR, B.shinR,
  B.head, B.head, B.head, B.head, B.head, B.head,
];

/** Proportions of one body in metres, before `height` scales everything. */
export interface Build {
  height: number;
  /** Multipliers around 1. */
  shoulders: number;
  chest: number;
  waist: number;
  hips: number;
  limbs: number;
  head: number;
  /** Metres added in front. */
  belly: number;
  bust: number;
  /** 0 is a soft chin, 1 a square jaw. */
  jaw: number;
}

export const AVERAGE: Build = {
  height: 1, shoulders: 1, chest: 1, waist: 1, hips: 1, limbs: 1, head: 1, belly: 0, bust: 0, jaw: 0.4,
};

export const THIGH = 0.43;
export const SHIN = 0.42;
export const ANKLE = 0.075;
export const UPPER_ARM = 0.275;
export const FOREARM = 0.25;
export const HIP_Y = ANKLE + THIGH + SHIN;

/** Where each joint is at rest, in body space. */
export function joints(build: Build): Vector3[] {
  const shoulder = 0.178 * build.shoulders;
  const hip = 0.088 * build.hips;
  const eye = 1.662;
  const at: Record<Bone, [number, number, number]> = {
    hips: [0, HIP_Y + 0.03, 0], spine: [0, 1.06, -0.005], chest: [0, 1.22, -0.01], neck: [0, 1.475, -0.012], head: [0, 1.555, 0],
    armL: [shoulder, 1.415, -0.01], foreL: [shoulder, 1.415 - UPPER_ARM, -0.01], handL: [shoulder, 1.415 - UPPER_ARM - FOREARM, -0.01],
    armR: [-shoulder, 1.415, -0.01], foreR: [-shoulder, 1.415 - UPPER_ARM, -0.01], handR: [-shoulder, 1.415 - UPPER_ARM - FOREARM, -0.01],
    thighL: [hip, HIP_Y, 0], shinL: [hip, ANKLE + SHIN, 0], footL: [hip, ANKLE, 0],
    thighR: [-hip, HIP_Y, 0], shinR: [-hip, ANKLE + SHIN, 0], footR: [-hip, ANKLE, 0],
    lids: [0, eye, 0.072], browL: [0.034, eye + 0.03, 0.09], browR: [-0.034, eye + 0.03, 0.09],
    smileL: [0.022, eye - 0.066, 0.09], smileR: [-0.022, eye - 0.066, 0.09], jaw: [0, eye - 0.068, 0.09],
  };
  return BONES.map((name) => new Vector3(...at[name]));
}

/** Rotations of all bones plus the few that also move. This is what poses are solved to and blended in. */
export class Frame {
  readonly rotations = BONES.map(() => new Quaternion());
  readonly root = new Vector3();
  /** Offsets of the face bones: brows, mouth corners and jaw. */
  readonly face = { brow: 0, frown: 0, smile: 0, jaw: 0, lids: 0 };

  copy(other: Frame): this {
    this.rotations.forEach((q, i) => q.copy(other.rotations[i] as Quaternion));
    this.root.copy(other.root);
    Object.assign(this.face, other.face);
    return this;
  }

  /** Moves this frame towards `other` by `share`, 0 to 1. */
  blend(other: Frame, share: number): this {
    this.rotations.forEach((q, i) => q.slerp(other.rotations[i] as Quaternion, share));
    this.root.lerp(other.root, share);
    for (const key of Object.keys(this.face) as (keyof Frame["face"])[]) this.face[key] += (other.face[key] - this.face[key]) * share;
    return this;
  }
}

export type Triple = [number, number, number];

export interface ArmPose {
  /** Joint angles in radians: forward swing, away from the body, turn around its own axis, and elbow bend. */
  swing: number;
  out: number;
  twist: number;
  elbow: number;
  /** When set, the hand goes here instead, in chest space, and `elbowTo` says which way the elbow points. */
  hand: Triple | null;
  elbowTo: Triple;
  wrist: Triple;
}

export interface FootPose {
  /** Ankle in body space, relative to the foot's place when standing. */
  at: Triple;
  pitch: number;
  yaw: number;
}

/** What a body does at one moment, in terms a person can reason about. `solve` turns it into bone rotations. */
export interface Pose {
  hips: Triple;
  hipsTurn: Triple;
  spine: Triple;
  chest: Triple;
  neck: Triple;
  head: Triple;
  arms: [left: ArmPose, right: ArmPose];
  feet: [left: FootPose, right: FootPose];
  face: { brow: number; frown: number; smile: number; jaw: number; lids: number };
}

const arm = (): ArmPose => ({ swing: 0, out: 0.1, twist: 0, elbow: 0.12, hand: null, elbowTo: [0.3, -0.6, -0.6], wrist: [0, 0, 0] });
const foot = (yaw: number): FootPose => ({ at: [0, 0, 0], pitch: 0, yaw });

export function restPose(): Pose {
  return {
    hips: [0, 0, 0], hipsTurn: [0, 0, 0], spine: [0, 0, 0], chest: [0, 0, 0], neck: [0, 0, 0], head: [0, 0, 0],
    arms: [arm(), arm()], feet: [foot(0.12), foot(-0.12)], face: { brow: 0, frown: 0, smile: 0, jaw: 0, lids: 0 },
  };
}

const euler = new Euler();
const v1 = new Vector3();
const v2 = new Vector3();
const v3 = new Vector3();
const aim = new Vector3();
const side = new Vector3();
const bend = new Vector3();
const q1 = new Quaternion();
const q2 = new Quaternion();
const q3 = new Quaternion();

const turn = (out: Quaternion, [x, y, z]: Triple) => out.setFromEuler(euler.set(x, y, z, "YXZ"));

/** A rotation that points a limb hanging along -y towards `direction`, with its front facing `front`. */
function pointLimb(out: Quaternion, direction: Vector3, front: Vector3): Quaternion {
  const up = v1.copy(direction).negate().normalize();
  const x = v2.crossVectors(up, front).normalize();
  const z = v3.crossVectors(x, up);
  // The columns x, up, z written out as a quaternion.
  const m00 = x.x, m10 = x.y, m20 = x.z, m01 = up.x, m11 = up.y, m21 = up.z, m02 = z.x, m12 = z.y, m22 = z.z;
  const trace = m00 + m11 + m22;
  if (trace > 0) {
    const s = 0.5 / Math.sqrt(trace + 1);
    return out.set((m21 - m12) * s, (m02 - m20) * s, (m10 - m01) * s, 0.25 / s);
  }
  if (m00 > m11 && m00 > m22) {
    const s = 2 * Math.sqrt(1 + m00 - m11 - m22);
    return out.set(0.25 * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s);
  }
  if (m11 > m22) {
    const s = 2 * Math.sqrt(1 + m11 - m00 - m22);
    return out.set((m01 + m10) / s, 0.25 * s, (m12 + m21) / s, (m02 - m20) / s);
  }
  const s = 2 * Math.sqrt(1 + m22 - m00 - m11);
  return out.set((m02 + m20) / s, (m12 + m21) / s, 0.25 * s, (m10 - m01) / s);
}

/**
 * Bends a two-part limb so that its end reaches `target`, measured from its first joint. `pole` is where the middle
 * joint points; `forward` is +1 for a knee, whose front faces the pole, and -1 for an elbow, whose back does.
 */
function reach(upper: Quaternion, lower: Quaternion, a: number, b: number, target: Vector3, pole: Vector3, forward: 1 | -1) {
  const distance = Math.min(Math.max(target.length(), Math.abs(a - b) + 1e-3), (a + b) * 0.9995);
  aim.copy(target).normalize();
  bend.copy(pole).addScaledVector(aim, -pole.dot(aim)).normalize();
  const cos = (a * a + distance * distance - b * b) / (2 * a * distance);
  const sin = Math.sqrt(Math.max(0, 1 - cos * cos));
  const middle = side.copy(aim).multiplyScalar(a * cos).addScaledVector(bend, a * sin);
  const front = bend.multiplyScalar(forward).clone();
  const end = aim.multiplyScalar(distance).sub(middle);
  pointLimb(upper, middle, front);
  pointLimb(q3, end, front);
  lower.copy(upper).invert().multiply(q3);
}

const target = new Vector3();
const pole = new Vector3();

/** Turns a pose into bone rotations for a body with these joints. */
export function solve(pose: Pose, rest: readonly Vector3[], out: Frame): Frame {
  const r = out.rotations as Quaternion[];
  const at = (i: number) => rest[i] as Vector3;
  const rot = (i: number) => r[i] as Quaternion;

  out.root.set(...pose.hips);
  turn(rot(B.hips), pose.hipsTurn);
  turn(rot(B.spine), pose.spine);
  turn(rot(B.chest), pose.chest);
  turn(rot(B.neck), pose.neck);
  turn(rot(B.head), pose.head);

  pose.arms.forEach((a, i) => {
    const s = i === 0 ? 1 : -1;
    const [upper, lower, hand] = i === 0 ? [B.armL, B.foreL, B.handL] : [B.armR, B.foreR, B.handR];
    if (a.hand) {
      target.set(...a.hand).sub(at(upper)).add(at(B.chest));
      pole.set(a.elbowTo[0] * s, a.elbowTo[1], a.elbowTo[2]);
      reach(rot(upper), rot(lower), UPPER_ARM, FOREARM, target, pole, -1);
    } else {
      rot(upper).setFromEuler(euler.set(-a.swing, a.twist * s, a.out * s, "ZXY"));
      rot(lower).setFromEuler(euler.set(-a.elbow, 0, 0));
    }
    turn(rot(hand), [a.wrist[0], a.wrist[1] * s, a.wrist[2] * s]);
  });

  pose.feet.forEach((f, i) => {
    const [thigh, shin, ankle] = i === 0 ? [B.thighL, B.shinL, B.footL] : [B.thighR, B.shinR, B.footR];
    // The ankle's goal and the hip joint, both in body space, then turned into the space of the hips.
    q1.copy(rot(B.hips));
    target.copy(at(thigh)).sub(at(B.hips)).applyQuaternion(q1).add(at(B.hips)).add(out.root);
    pole.set(...f.at).add(at(ankle)).sub(target);
    target.copy(pole).applyQuaternion(q2.copy(q1).invert());
    pole.set(Math.sin(f.yaw), 0.15, Math.cos(f.yaw)).applyQuaternion(q2);
    reach(rot(thigh), rot(shin), THIGH, SHIN, target, pole, 1);
    // The foot keeps its own direction in the world, whatever the leg does.
    q1.multiply(rot(thigh)).multiply(rot(shin)).invert();
    rot(ankle).copy(q1).multiply(turn(q2, [f.pitch, f.yaw, 0]));
  });

  Object.assign(out.face, pose.face);
  return out;
}

/** Position and rotation of every bone in body space. Used by tests and to bake crowd animation. */
export function worldPose(frame: Frame, rest: readonly Vector3[]): { position: Vector3[]; rotation: Quaternion[] } {
  const position: Vector3[] = [];
  const rotation: Quaternion[] = [];
  BONES.forEach((_, i) => {
    const parent = PARENT[i] as number;
    const own = frame.rotations[i] as Quaternion;
    if (parent < 0) {
      position.push((rest[i] as Vector3).clone().add(frame.root));
      rotation.push(own.clone());
      return;
    }
    const turned = rotation[parent] as Quaternion;
    position.push((rest[i] as Vector3).clone().sub(rest[parent] as Vector3).applyQuaternion(turned).add(position[parent] as Vector3));
    rotation.push(turned.clone().multiply(own));
  });
  return { position, rotation };
}

