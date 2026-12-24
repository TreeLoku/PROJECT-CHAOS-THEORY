import type { Schema } from "../../api/client.ts";
import { mix, smooth } from "./mesh.ts";
import { restPose, type ArmPose, type Pose, type Triple } from "./rig.ts";

/** What a body can be seen doing. The simulation's activities are mapped onto these in `journeys.ts`. */
export type Act =
  | "stand" | "walk" | "sit" | "talk" | "listen" | "work" | "phone" | "think" | "greet" | "celebrate" | "badnews" | "browse" | "read" | "drink";

export type Mood = Schema<"Mind">["mood"];

/** How one person moves. Everything is relative to an ordinary walk or stance. */
export interface Manner {
  /** Steps are longer and slower above 1, short and quick below. */
  stride: number;
  swing: number;
  /** Lean of the trunk in radians: forwards is positive. */
  lean: number;
  bounce: number;
  sway: number;
  /** Turn of the feet and distance between them. */
  stance: number;
  chin: number;
  /** What the hands do when they have nothing to do. */
  rest: "sides" | "pockets" | "behind" | "folded" | "hips" | "crossed" | "tablet" | "thumbs";
  /** What the arms do in a walk. */
  carry: "free" | "tablet" | "pocket" | "behind" | "poised";
  /** How large gestures are, and how fast. */
  gesture: number;
  tempo: number;
  smile: number;
  frown: number;
}

export const ORDINARY: Manner = {
  stride: 1, swing: 1, lean: 0.02, bounce: 1, sway: 1, stance: 1, chin: 0, rest: "sides", carry: "free", gesture: 1, tempo: 1, smile: 0.25, frown: 0,
};

/** The body language of the twelve, from their personalities in the simulation's catalogue. */
export const CEO_MANNERS: Record<string, Manner> = {
  // Impatient and forceful: leans into every step.
  Marcus: { ...ORDINARY, stride: 1.14, swing: 1.35, lean: 0.085, bounce: 1.1, stance: 1.3, chin: -0.03, rest: "hips", gesture: 1.4, tempo: 1.35, frown: 0.25, smile: 0.2 },
  // Calm and methodical, never without her figures.
  Sophia: { ...ORDINARY, stride: 0.95, swing: 0.55, lean: 0.01, bounce: 0.6, sway: 0.9, stance: 0.8, rest: "tablet", carry: "tablet", gesture: 0.6, tempo: 0.8, smile: 0.15 },
  // Restless and curious: loose arms, always looking around.
  Alex: { ...ORDINARY, stride: 1.02, swing: 1.2, bounce: 1.5, sway: 1.1, stance: 1.05, rest: "thumbs", gesture: 1.35, tempo: 1.2, smile: 0.6 },
  // A rower who takes up room.
  Victor: { ...ORDINARY, stride: 1.12, swing: 0.95, lean: 0.03, bounce: 0.7, sway: 1.25, stance: 1.5, chin: -0.07, rest: "crossed", gesture: 1.05, tempo: 0.9, smile: -0.3, frown: 0.65 },
  // Small, even steps.
  Isabella: { ...ORDINARY, stride: 0.84, swing: 0.5, lean: -0.01, bounce: 0.5, sway: 0.7, stance: 0.6, rest: "folded", gesture: 0.45, tempo: 0.8, smile: 0.12 },
  // Strolls as if the day is his.
  Daniel: { ...ORDINARY, stride: 1.05, swing: 1.1, lean: -0.035, bounce: 1.3, sway: 1.35, stance: 1.1, chin: -0.04, rest: "pockets", carry: "pocket", gesture: 1.2, tempo: 1.05, smile: 0.8 },
  // Open arms and an easy pace.
  Elena: { ...ORDINARY, stride: 0.94, swing: 0.95, bounce: 0.9, sway: 1.3, stance: 0.8, rest: "folded", gesture: 1.15, tempo: 0.9, smile: 0.9 },
  // Short, heavy, straight ahead.
  Oliver: { ...ORDINARY, stride: 0.88, swing: 1.15, lean: 0.05, bounce: 0.85, sway: 1.5, stance: 1.55, rest: "thumbs", gesture: 0.9, tempo: 1.05, smile: 0.05, frown: 0.45 },
  // Glides.
  Victoria: { ...ORDINARY, stride: 1.06, swing: 0.5, lean: -0.03, bounce: 0.35, sway: 1.45, stance: 0.35, chin: -0.07, rest: "folded", carry: "poised", gesture: 0.75, tempo: 0.75, smile: 0.35 },
  // Hands behind his back, watching.
  Ethan: { ...ORDINARY, stride: 0.98, swing: 0.5, lean: 0.025, bounce: 0.6, sway: 0.8, stance: 0.95, chin: 0.03, rest: "behind", carry: "behind", gesture: 0.6, tempo: 0.7, smile: 0.05 },
  // Half walking, half on stage.
  Charlotte: { ...ORDINARY, stride: 1.05, swing: 1.55, lean: -0.02, bounce: 2.1, sway: 1.7, stance: 0.8, chin: -0.06, rest: "hips", gesture: 1.7, tempo: 1.3, smile: 1 },
  // As even as a machine.
  Adrian: { ...ORDINARY, stride: 1, swing: 0.7, lean: 0, bounce: 0.35, sway: 0.35, stance: 0.8, rest: "tablet", carry: "free", gesture: 0.5, tempo: 1, smile: 0, frown: 0.1 },
};

/** A mood changes how somebody carries themselves; who they are stays visible. */
const MOODS: Partial<Record<Mood, Partial<Record<"stride" | "swing" | "lean" | "bounce" | "chin" | "gesture" | "tempo" | "smile" | "frown", number>>>> = {
  cheerful: { bounce: 1.3, swing: 1.1, chin: -0.03, gesture: 1.1, tempo: 1.1, smile: 0.45 },
  content: { smile: 0.2 },
  focused: { lean: 0.02, tempo: 1.05, frown: 0.12 },
  confident: { stride: 1.05, lean: -0.02, chin: -0.06, gesture: 1.1, smile: 0.12 },
  restless: { stride: 1.05, swing: 1.2, gesture: 1.1, tempo: 1.3 },
  lonely: { stride: 0.94, swing: 0.75, bounce: 0.8, chin: 0.09, gesture: 0.8, smile: -0.5, frown: -0.3 },
  tired: { stride: 0.88, swing: 0.7, lean: 0.06, bounce: 0.5, chin: 0.11, gesture: 0.7, tempo: 0.72, smile: -0.2 },
  worried: { stride: 0.96, lean: 0.03, chin: 0.06, smile: -0.45, frown: -0.5 },
  angry: { stride: 1.08, swing: 1.2, lean: 0.035, gesture: 1.2, tempo: 1.25, smile: -0.7, frown: 0.75 },
  gloomy: { stride: 0.9, swing: 0.65, lean: 0.06, bounce: 0.55, chin: 0.14, gesture: 0.65, tempo: 0.7, smile: -0.8, frown: -0.45 },
};
/** These come on top; the others multiply. */
const ADDED = new Set(["lean", "chin", "smile", "frown"]);

export function inMood(manner: Manner, mood: Mood | null): Manner {
  const change = mood && MOODS[mood];
  if (!change) return manner;
  const out = { ...manner };
  for (const [key, by] of Object.entries(change) as [keyof typeof change, number][]) out[key] = ADDED.has(key) ? out[key] + by : out[key] * by;
  if (mood === "angry" && manner.rest !== "tablet") out.rest = "crossed";
  return out;
}

const TAU = Math.PI * 2;
/** A slow wander between -1 and 1 that does not visibly repeat. */
const drift = (t: number, seed: number) => (Math.sin(t * 0.83 + seed * 7.1) + Math.sin(t * 0.37 + seed * 3.7) * 0.8 + Math.sin(t * 1.71 + seed) * 0.35) / 2.15;
/** Rises and falls once per `every` seconds, staying at zero most of the time. */
const now = (t: number, every: number, share: number, seed: number) => {
  const at = ((t / every + seed * 0.618) % 1) / share;
  return at < 1 ? Math.sin(at * Math.PI) ** 0.7 : 0;
};

const hand = (arm: ArmPose, at: Triple, elbowTo: Triple, wrist: Triple = [0, 0, 0]) => Object.assign(arm, { hand: at, elbowTo, wrist });
const hang = (arm: ArmPose, swing: number, out: number, elbow: number, twist = 0) => Object.assign(arm, { hand: null, swing, out, elbow, twist });

/** One walking step with each foot takes this many metres at a speed in metres per second, for a person of average height. */
export function strideLength(speed: number, manner: Manner): number {
  return mix(0.95, 1.95, smooth(0.4, 3.2, speed)) * manner.stride;
}

/**
 * Walking and, above about 2.4 m/s, jogging. `phase` counts strides, so it has to grow by distance / strideLength: the foot
 * on the ground then moves back exactly as fast as the body moves forward and never slides.
 */
function walk(p: Pose, phase: number, speed: number, m: Manner) {
  const stride = strideLength(speed, m);
  const run = smooth(2.2, 3.1, speed);
  const contact = mix(0.62, 0.4, run);
  const step = stride * contact;
  const swing = TAU * phase;
  p.feet.forEach((f, i) => {
    const s = i === 0 ? 1 : -1;
    const t = (((phase + (i === 0 ? 0 : 0.5)) % 1) + 1) % 1;
    const narrow = -0.035 * s * mix(1.3, 0.2, smooth(0.3, 1.5, m.stance));
    f.yaw = s * 0.1 * m.stance;
    if (t < contact) {
      const u = t / contact;
      const toe = smooth(0.68, 1, u);
      const land = smooth(0.14, 0, u);
      f.at = [narrow, 0.062 * toe + 0.012 * land, step * (0.5 - u) + 0.05 * toe];
      f.pitch = 0.62 * toe - 0.3 * land;
    } else {
      const u = (t - contact) / (1 - contact);
      const ease = u - Math.sin(u * TAU) / TAU * 0.55;
      f.at = [narrow, 0.062 * (1 - u) ** 2 + (0.075 + 0.1 * run) * Math.sin(u * Math.PI) ** 1.2 * mix(0.85, 1.2, m.bounce / 2) + 0.012 * u ** 4, step * (-0.5 + ease) + 0.05 * (1 - smooth(0, 0.6, u))];
      f.pitch = mix(0.62, -0.3, smooth(0, 0.8, u));
    }
  });
  const bob = Math.cos(swing * 2 + 0.55);
  p.hips = [0.021 * m.sway * Math.sin(swing + 0.4), -0.028 - 0.026 * run - 0.017 * m.bounce * bob * mix(1, 1.6, run) - 0.03 * smooth(1, 2, speed), 0];
  p.hipsTurn = [m.lean * 0.4 + 0.07 * run, 0.1 * Math.cos(swing) * mix(0.7, 1, m.sway), 0.04 * m.sway * Math.sin(swing + 0.4)];
  p.spine = [m.lean * 0.5 + 0.06 * run, -0.08 * Math.cos(swing), -0.05 * m.sway * Math.sin(swing + 0.4)];
  p.chest = [m.lean * 0.4, -0.09 * Math.cos(swing) * m.swing, -0.015 * m.sway * Math.sin(swing + 0.4)];
  p.neck = [-m.lean * 0.5 - 0.04 * run, 0.04 * Math.cos(swing), 0];
  p.head = [m.chin - m.lean * 0.6 + 0.012 * bob, 0.05 * Math.cos(swing) * m.swing, 0.015 * m.sway * Math.sin(swing)];
  p.arms.forEach((a, i) => {
    const s = i === 0 ? 1 : -1;
    // An arm swings with the leg on the other side.
    const forward = -s * Math.cos(swing + 0.12) * m.swing * mix(0.75, 1.15, smooth(0.8, 2.4, speed));
    hang(a, 0.03 + 0.42 * forward + 0.1 * run, 0.1 + 0.02 * m.sway, mix(0.24, 1.45, run) + 0.22 * Math.max(0, forward), 0);
    if (m.carry === "tablet" && i === 0) hand(a, [0.13, -0.03, 0.18], [0.5, -0.8, -0.1], [-0.2, 0.8, 0.1]);
    if (m.carry === "pocket" && i === 0) pocket(a, 0.015 * Math.cos(swing));
    if (m.carry === "behind") behind(a, i);
    if (m.carry === "poised" && i === 0) hand(a, [0.09, -0.1 + 0.006 * bob, 0.19], [0.8, -0.5, -0.4], [0.2, 0.3, 0.9]);
  });
}

function pocket(a: ArmPose, shift = 0) {
  hand(a, [0.205, -0.235, 0.035 + shift], [0.75, 0.1, -0.7], [0.25, 0, -0.25]);
}

function behind(a: ArmPose, i: number) {
  hand(a, [i === 0 ? 0.015 : -0.035, -0.17 + i * 0.03, -0.185], [0.9, 0.1, -0.5], [-0.4, 0, i === 0 ? -1.1 : -1.25]);
}

/** Arms at rest, each person's own way. */
function resting(p: Pose, t: number, m: Manner, seed: number) {
  const breath = 0.004 * Math.sin(t * 1.7 + seed);
  const [left, right] = p.arms;
  switch (m.rest) {
    case "pockets":
      pocket(left, breath);
      pocket(right, breath);
      break;
    case "behind":
      behind(left, 0);
      behind(right, 1);
      break;
    case "folded":
      hand(left, [0.025, -0.13 + breath, 0.195], [0.85, -0.5, -0.3], [0.1, 0.5, 1.0]);
      hand(right, [-0.03, -0.115 + breath, 0.205], [0.85, -0.5, -0.3], [0.1, 0.5, 1.0]);
      break;
    case "hips":
      hand(left, [0.2, -0.13, 0.05], [1, 0.1, -0.35], [0.5, 0.4, -0.9]);
      hand(right, [-0.2, -0.13, 0.05], [1, 0.1, -0.35], [0.5, 0.4, -0.9]);
      break;
    case "crossed":
      hand(left, [-0.085, 0.05 + breath, 0.215], [0.8, -0.6, 0.1], [0, 0, -0.85]);
      hand(right, [0.085, 0.0 + breath, 0.24], [0.8, -0.6, 0.1], [0, 0, -0.85]);
      break;
    case "tablet":
      hand(left, [0.12, -0.02 + breath, 0.2], [0.6, -0.8, -0.1], [-0.2, 1.0, 0.1]);
      hang(right, 0.05, 0.1, 0.28);
      break;
    case "thumbs":
      pocket(left, breath);
      hang(right, 0.05 + 0.03 * drift(t, seed), 0.12, 0.25);
      break;
    default:
      hang(left, 0.03 + 0.02 * drift(t, seed), 0.1, 0.2);
      hang(right, 0.03 + 0.02 * drift(t, seed + 1), 0.1, 0.2);
  }
}

/** Weight resting on one leg, changing sides now and then, with a glance around. */
function stand(p: Pose, t: number, m: Manner, seed: number, looking = 1) {
  const slow = t * mix(0.7, 1.2, m.tempo / 1.5);
  const side = Math.tanh(3 * Math.sin(slow * 0.31 + seed * 5));
  const breath = Math.sin(t * 1.7 + seed);
  const w = 0.045 * (m.stance - 0.6);
  p.hips = [0.026 * side, -0.008 - 0.003 * breath, 0];
  p.hipsTurn = [0, 0.03 * drift(slow, seed), 0.035 * side * m.sway];
  p.spine = [m.lean * 0.4 + 0.006 * breath, 0, -0.03 * side * m.sway];
  p.chest = [-0.012 * breath, 0.05 * drift(slow, seed + 2), -0.01 * side];
  p.neck = [-m.lean * 0.3, 0.12 * drift(slow * 0.8, seed + 4) * looking, 0];
  p.head = [m.chin + 0.03 * drift(slow, seed + 5), 0.3 * drift(slow * 0.8, seed + 4) * looking, 0.03 * drift(slow, seed + 6)];
  p.feet.forEach((f, i) => {
    const s = i === 0 ? 1 : -1;
    f.at = [s * w, 0, i === 0 ? 0.015 : -0.02];
    f.yaw = s * (0.12 + 0.14 * m.stance);
  });
  resting(p, t, m, seed);
}

/** Seated on something 0.45 m high, the way of the feet being +z. */
function sit(p: Pose, t: number, m: Manner, seed: number, height = 0.45) {
  const breath = Math.sin(t * 1.6 + seed);
  p.hips = [0, height + 0.115 - 0.955, -0.06];
  p.hipsTurn = [-0.08, 0, 0];
  p.spine = [0.07 + m.lean, 0, 0];
  p.chest = [0.03 - 0.01 * breath, 0.05 * drift(t, seed), 0];
  p.neck = [0, 0.1 * drift(t * 0.7, seed + 3), 0];
  p.head = [m.chin, 0.25 * drift(t * 0.7, seed + 3), 0.02 * drift(t, seed)];
  p.feet.forEach((f, i) => {
    const s = i === 0 ? 1 : -1;
    f.at = [s * (0.02 + 0.03 * m.stance), 0, 0.36 + (i === 0 ? 0.03 : -0.03)];
    f.yaw = s * 0.1 * (0.4 + m.stance);
  });
  p.arms.forEach((a, i) => hand(a, [(i === 0 ? 1 : -1) * 0.12, -0.21, 0.27], [0.8, -0.3, -0.6], [-1.0, 0, 0.25]));
}

/** Speaking with the hands, in phrases with pauses. */
function talk(p: Pose, t: number, m: Manner, seed: number) {
  stand(p, t, m, seed, 0.15);
  const beat = t * 2.6 * m.tempo;
  const phrase = smooth(-0.35, 0.25, Math.sin(t * 0.72 * m.tempo + seed * 4));
  const g = m.gesture;
  p.arms.forEach((a, i) => {
    const s = i === 0 ? 1 : -1;
    const lead = i === 1 ? 1 : smooth(-0.2, 0.6, Math.sin(t * 0.5 + seed));
    const lift = phrase * lead;
    const x = s * (0.15 + 0.07 * g * Math.sin(beat + i * 1.1) * lift + 0.03 * g);
    hand(a, [x, mix(-0.13, 0.03 + 0.05 * g * Math.sin(beat * 1.3 + i * 2), lift), 0.2 + 0.07 * lift * g], [0.75, -0.7, -0.4], [-0.35 * lift, 0.2 - 0.5 * lift, mix(0.8, 0.15, lift)]);
  });
  p.chest[1] += 0.06 * g * Math.sin(beat * 0.5) * phrase;
  p.spine[0] += 0.03 * g * phrase;
  p.head = [m.chin + 0.05 * Math.sin(beat) * phrase * g, 0.08 * Math.sin(beat * 0.4 + 1), 0.05 * Math.sin(beat * 0.6) * phrase];
  p.face.jaw = phrase * (0.35 + 0.35 * Math.sin(t * 11 + seed) + 0.25 * Math.sin(t * 17.3)) * 0.8;
  p.face.brow = 0.6 * phrase * Math.max(0, Math.sin(beat * 0.5));
}

function listen(p: Pose, t: number, m: Manner, seed: number) {
  stand(p, t, m, seed, 0.15);
  const nod = now(t, 4.2, 0.28, seed);
  p.head = [m.chin + 0.12 * nod * Math.abs(Math.sin(t * 5.5)), 0.05 * drift(t, seed), 0.06 * drift(t * 0.6, seed + 2)];
  p.face.brow = 0.3 * nod;
}

/** Standing at a bench or counter: both hands busy, eyes on them. */
function work(p: Pose, t: number, m: Manner, seed: number) {
  stand(p, t, m, seed, 0.1);
  const beat = t * 3.1 * m.tempo;
  p.spine[0] += 0.1;
  p.chest[0] += 0.07;
  p.neck[0] += 0.12;
  p.head = [0.22 + 0.03 * Math.sin(beat * 0.5), 0.14 * Math.sin(t * 0.7 + seed), 0];
  const reach = now(t, 5.5, 0.3, seed);
  hand(p.arms[0], [0.13 + 0.035 * Math.sin(beat), -0.13 + 0.015 * Math.sin(beat * 2), 0.32 + 0.03 * Math.cos(beat)], [0.8, -0.5, -0.4], [-1.1, 0.2, 0.3]);
  hand(p.arms[1], [-0.12 - 0.12 * reach + 0.03 * Math.cos(beat * 1.1), -0.13 + 0.09 * reach + 0.02 * Math.sin(beat * 1.7), 0.33 + 0.07 * reach], [0.8, -0.5, -0.4], [-1.1, 0.2, 0.3]);
}

/** A phone at the ear, the other hand joining in now and then, and a few steps on the spot. */
function phone(p: Pose, t: number, m: Manner, seed: number) {
  stand(p, t, m, seed, 0.6);
  const talking = smooth(-0.1, 0.3, Math.sin(t * 0.55 + seed * 3));
  hand(p.arms[1], [-0.125, 0.315, 0.05], [0.75, -0.75, 0.25], [0.1, -0.25, -0.12]);
  p.head[2] = -0.1;
  p.head[1] *= 0.5;
  const lift = talking * now(t, 3.4 / m.tempo, 0.7, seed);
  if (lift > 0.01) hand(p.arms[0], [0.2 + 0.05 * Math.sin(t * 4), mix(-0.2, 0.02, lift), mix(0.1, 0.27, lift)], [0.8, -0.7, -0.4], [-0.3, -0.3 * lift, 0.2]);
  else resting(p, t, { ...m, rest: "pockets" }, seed);
  hand(p.arms[1], [-0.125, 0.315, 0.05], [0.75, -0.75, 0.25], [0.1, -0.25, -0.12]);
  p.face.jaw = talking * (0.35 + 0.35 * Math.sin(t * 10.3 + seed)) * 0.8;
}

/** Hand at the chin, the other arm across, looking up from time to time. */
function think(p: Pose, t: number, m: Manner, seed: number) {
  stand(p, t, m, seed, 0.3);
  const up = smooth(-0.2, 0.5, Math.sin(t * 0.42 + seed * 2));
  const tap = 0.006 * Math.max(0, Math.sin(t * 5)) * (1 - up);
  hand(p.arms[1], [-0.035, 0.165 + tap, 0.185], [0.35, -0.95, 0.35], [0.25, 0.5, -0.35]);
  hand(p.arms[0], [-0.07, 0.0, 0.215], [0.75, -0.6, 0.2], [0, 0, -0.5]);
  p.head = [mix(0.1, -0.16, up), mix(0.06, 0.3, up), -0.06];
  p.face.brow = 0.5 * up;
  p.face.frown = m.frown + 0.35 * (1 - up);
}

/** Stepping up to someone for a handshake, then letting go. Runs once; `t` starts at 0. */
function greet(p: Pose, t: number, m: Manner, seed: number) {
  stand(p, t, m, seed, 0);
  const out = smooth(0.15, 0.7, t) * smooth(3, 2.3, t);
  const shake = Math.sin(t * 13) * smooth(0.7, 0.9, t) * smooth(2.3, 1.9, t);
  hang(p.arms[0], 0.03, 0.1, 0.2);
  hand(p.arms[1], [mix(-0.2, -0.045, out), mix(-0.27, -0.045, out) + 0.025 * shake, mix(0.05, 0.43, out)], [0.6, -0.9, -0.3], [-0.12, 0, mix(0.1, -0.15, out)]);
  p.spine[0] += 0.08 * out;
  p.head = [m.chin + 0.1 * now(t, 3.4, 0.6, 0) * out, 0, 0];
  p.face.smile = Math.max(m.smile, 0.7 * out);
  p.face.brow = 0.6 * out;
}

/** Fists up, a jump or two for the exuberant, a small pump for the reserved. */
function celebrate(p: Pose, t: number, m: Manner, seed: number) {
  stand(p, t, m, seed, 0.2);
  const g = m.gesture;
  const beat = t * 5.4 * mix(0.85, 1.1, g / 1.5);
  const big = smooth(0.8, 1.2, g);
  const up = Math.abs(Math.sin(beat));
  const jump = big * Math.max(0, Math.sin(beat)) ** 1.2 * 0.13 * (g - 0.5);
  p.hips[1] += jump - 0.05 * big * (1 - up);
  p.feet.forEach((f, i) => {
    f.at[1] += Math.max(0, jump - 0.015);
    f.pitch = jump > 0.02 ? 0.5 : 0;
    f.at[0] += (i === 0 ? 1 : -1) * 0.03 * big;
  });
  p.arms.forEach((a, i) => {
    const s = i === 0 ? 1 : -1;
    if (big > 0.5 || i === 1) {
      const top = mix(0.2, 0.5, big);
      hand(a, [s * mix(0.17, 0.27, big), top - 0.1 + 0.12 * up, mix(0.24, 0.1, big)], [0.8, -0.6, 0.1], [-0.3, 0, -0.1]);
    }
  });
  p.chest[0] -= 0.09 * big;
  p.head = [-0.14 * big + 0.05 * up, 0.12 * Math.sin(beat * 0.25), 0];
  p.face.smile = 1.25;
  p.face.jaw = 0.55 * big;
  p.face.brow = 0.8;
  p.face.frown = 0;
}

/** Shoulders down, a hand to the forehead, a slow shake of the head. */
function badnews(p: Pose, t: number, m: Manner, seed: number) {
  stand(p, t, { ...m, rest: "sides" }, seed, 0);
  const cover = smooth(-0.3, 0.3, Math.sin(t * 0.45 + 0.6));
  p.spine[0] += 0.16;
  p.chest[0] += 0.14;
  p.neck[0] += 0.16;
  p.head = [0.24, 0.12 * Math.sin(t * 1.9) * (1 - cover), 0.03];
  hang(p.arms[0], 0.12, 0.05, 0.25);
  if (cover > 0.01) hand(p.arms[1], [mix(-0.2, -0.045, cover), mix(-0.25, 0.33, cover), mix(0.1, 0.225, cover)], [0.55, -0.8, 0.35], [0.1, 0.8, -0.2]);
  p.hips[1] -= 0.012;
  p.face.smile = -1.1;
  p.face.brow = 0.5;
  p.face.frown = -0.7;
  p.face.lids = 0.3;
}

/** Looking along a shelf or a window, now and then picking something up. */
function browse(p: Pose, t: number, m: Manner, seed: number) {
  stand(p, t, { ...m, rest: "sides" }, seed, 1);
  const pick = now(t, 6, 0.42, seed);
  if (pick > 0.01) {
    hand(p.arms[1], [mix(-0.2, -0.08, pick), mix(-0.25, 0.09, pick), mix(0.06, 0.38, pick)], [0.7, -0.8, -0.2], [-0.5, 0.1, 0.4]);
    p.head = [0.15 * pick, -0.12 * pick, 0.05];
    p.spine[0] += 0.05 * pick;
  }
}

/** Reading from a tablet or a sheet held in the left hand. */
function read(p: Pose, t: number, m: Manner, seed: number) {
  stand(p, t, m, seed, 0.1);
  const point = now(t, 3.8, 0.4, seed);
  hand(p.arms[0], [0.11, 0.0, 0.24], [0.6, -0.8, -0.05], [-0.25, 1.25, 0.1]);
  hand(p.arms[1], [-0.075 + 0.03 * Math.sin(t * 2.2) * point, 0.035 + 0.05 * point, 0.24], [0.7, -0.7, -0.2], [-0.7, 0.2, 0.9]);
  p.neck[0] += 0.14;
  p.head = [0.24 + 0.02 * Math.sin(t * 0.9), 0.05 + 0.05 * Math.sin(t * 0.8), 0.02];
  p.face.frown = m.frown + 0.15;
}

/** A cup in the right hand, held at the chest and raised now and then. */
function drink(p: Pose, t: number, m: Manner, seed: number) {
  stand(p, t, { ...m, rest: "pockets" }, seed, 0.5);
  const sip = now(t, 6.5, 0.32, seed);
  hand(p.arms[1], [mix(-0.13, -0.05, sip), mix(-0.06, 0.235, sip), mix(0.24, 0.2, sip)], [0.6, -0.9, -0.1], [-0.1, 0, 0]);
  p.head[0] += -0.14 * sip;
  p.head[1] *= 1 - sip;
}

/**
 * The pose of one person at one moment. `t` is in real seconds since the act began, `phase` counts strides, and `seed`
 * keeps two people from moving in step.
 */
export function poseOf(act: Act, t: number, m: Manner, seed: number, gait: { phase: number; speed: number } = { phase: 0, speed: 1.4 }): Pose {
  const p = restPose();
  p.face.smile = m.smile;
  p.face.frown = m.frown;
  switch (act) {
    case "walk": walk(p, gait.phase, gait.speed, m); break;
    case "sit": sit(p, t, m, seed); break;
    case "talk": talk(p, t, m, seed); break;
    case "listen": listen(p, t, m, seed); break;
    case "work": work(p, t, m, seed); break;
    case "phone": phone(p, t, m, seed); break;
    case "think": think(p, t, m, seed); break;
    case "greet": greet(p, t, m, seed); break;
    case "celebrate": celebrate(p, t, m, seed); break;
    case "badnews": badnews(p, t, m, seed); break;
    case "browse": browse(p, t, m, seed); break;
    case "drink": drink(p, t, m, seed); break;
    case "read": read(p, t, m, seed); break;
    default: stand(p, t, m, seed);
  }
  // Nobody stares: a blink every few seconds.
  p.face.lids = Math.max(p.face.lids, now(t, 3.7 + (seed % 1) * 1.6, 0.05, seed) > 0.25 ? 1 : 0);
  return p;
}
