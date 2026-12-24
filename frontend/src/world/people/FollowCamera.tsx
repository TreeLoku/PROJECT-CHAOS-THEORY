import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import { MathUtils, Vector3 } from "three";
import type { FollowMode, Point, Pose } from "../contract.ts";
import { furnish } from "../city/Furniture.tsx";
import { plantTrees } from "../city/Nature.tsx";
import type { City } from "../layout/map.ts";
import type { Lot } from "../layout/plan.ts";
import { useView } from "../store.ts";
import { stage } from "./stage.ts";

const { damp, euclideanModulo, smoothstep } = MathUtils;
const turnTo = (from: number, to: number) => euclideanModulo(to - from + Math.PI, Math.PI * 2) - Math.PI;

const PLANTER = 1.9;

/** The buildings, sorted into squares, to keep the camera out of them. */
export class Walls {
  private readonly squares = new Map<string, Lot[]>();
  private readonly posts = new Map<string, Point[]>();
  /** `posts` are the thin things in the street: lamps and trees. */
  constructor(lots: readonly Lot[], posts: readonly Point[] = []) {
    for (const at of posts) {
      const key = `${Math.round(at[0] / 8)}:${Math.round(at[1] / 8)}`;
      this.posts.set(key, [...(this.posts.get(key) ?? []), at]);
    }
    for (const lot of lots) {
      if (lot.kind === "garden") continue;
      const [x, z] = [lot.front[0] - (Math.sin(lot.heading) * lot.depth) / 2, lot.front[1] - (Math.cos(lot.heading) * lot.depth) / 2];
      const key = `${Math.round(x / 40)}:${Math.round(z / 40)}`;
      this.squares.set(key, [...(this.squares.get(key) ?? []), lot]);
    }
  }

  /** The height of the building at a point, or 0 in the open. `room` is kept free around walls. */
  heightAt([x, z]: Point, room = 0.35): number {
    const [cx, cz] = [Math.round(x / 40), Math.round(z / 40)];
    for (let i = cx - 1; i <= cx + 1; i += 1) {
      for (let j = cz - 1; j <= cz + 1; j += 1) {
        for (const lot of this.squares.get(`${i}:${j}`) ?? []) {
          const [dx, dz] = [x - lot.front[0], z - lot.front[1]];
          const [ox, oz] = [Math.sin(lot.heading), Math.cos(lot.heading)];
          const deep = -(dx * ox + dz * oz);
          const aside = Math.abs(dx * oz - dz * ox);
          // By the corners of many front walls stand planters and crates; they hide a person as well as a wall does.
          if (deep < 0 && deep > -1.8 && Math.abs(aside - lot.width / 2 + 1.2) < 0.7) return PLANTER;
          if (deep > -room && deep < lot.depth + room && aside < lot.width / 2 + room) return lot.floors * 3.3 + 1.5;
        }
      }
    }
    return 0;
  }

  private post(x: number, z: number): boolean {
    const [cx, cz] = [Math.round(x / 8), Math.round(z / 8)];
    for (let i = cx - 1; i <= cx + 1; i += 1) {
      for (let j = cz - 1; j <= cz + 1; j += 1) if (this.posts.get(`${i}:${j}`)?.some((p) => Math.hypot(p[0] - x, p[1] - z) < 0.42)) return true;
    }
    return false;
  }

  /** How far one can go from a point in a direction before a wall is in the way, up to `far`. */
  free(from: Vector3, x: number, y: number, z: number, far: number, posts = false): number {
    for (let d = 0.6; d < far; d += 0.35) {
      if (from.y + y * d < this.heightAt([from.x + x * d, from.z + z * d]) || (posts && this.post(from.x + x * d, from.z + z * d))) return Math.max(0.9, d - 0.35);
    }
    return far;
  }

  /**
   * The smallest turn away from `around` that gives a free view of at least four fifths of `far`, or else the turn with the freest
   * one. `now` is the turn in use; it is kept while it still works, so the camera does not swing between two good places.
   * Lamps and trees count only when asked: walking past them, one sees them go by.
   * `first` is tried before the others: the same view from the other side.
   */
  dodge(from: Vector3, around: number, rise: number, far: number, now: number, first = 0, posts = false): number {
    const clear = (turn: number) => this.free(from, Math.sin(around + turn), rise, Math.cos(around + turn), far, posts);
    if (Math.abs(now) > 0.05 && clear(now) >= far * 0.8 && clear(0) < far) return now;
    let best = 0;
    let most = 0;
    for (const turn of [0, first, ...DODGES]) {
      const room = clear(turn);
      if (room >= far * 0.8) return turn;
      if (room > most + 0.4) [best, most] = [turn, room];
    }
    return best;
  }
}

const DODGES = [0.3, 0.6, 0.9, 1.2, 1.5, 1.9, 2.3, 2.7, 3.1].flatMap((turn) => [turn, -turn]);

/** Longer lenses and wider ones, high and low: what a film crew would do. */
const SHOTS = [
  { angle: 0.75, distance: 6.5, height: 1.5, drift: 0.035, look: 1.35 },
  { angle: Math.PI - 0.5, distance: 7.5, height: 1.15, drift: -0.03, look: 1.4 },
  { angle: -1.35, distance: 11, height: 4.6, drift: 0.045, look: 1.1 },
  { angle: Math.PI + 0.65, distance: 5, height: 1.75, drift: 0.03, look: 1.5 },
  { angle: 0.15, distance: 15, height: 8.5, drift: 0.05, look: 0.9 },
];
const SHOT_SECONDS = 13;

interface Rig {
  id: number | null;
  mode: FollowMode;
  heading: number;
  angle: number;
  distance: number;
  height: number;
  look: number;
  /** Turned aside by this much to see past a wall; `aside` is where it is going. */
  dodge: number;
  aside: number;
  checked: number;
  focus: Vector3;
  time: number;
}

/**
 * Follows a CEO. Close: behind and slightly above, turning along softly. Cinematic: a sequence of slow shots around them. Dragging
 * turns the view and the wheel changes the distance, in both. Active only while the store's mode is "follow".
 */
export function FollowCamera({ map }: { map: City }) {
  const { camera, gl } = useThree();
  const follow = useView((view) => (view.mode === "follow" ? view.follow : null));
  const walls = useMemo(() => new Walls(map.plan.lots, [...furnish(map.plan).lamp, ...plantTrees(map.plan)].map(({ x, z }): Point => [x, z])), [map]);
  const rig = useRef<Rig>({ id: null, mode: "close", heading: 0, angle: 0, distance: 5, height: 2.2, look: 1.4, dodge: 0, aside: 0, checked: 0, focus: new Vector3(), time: 0 });
  const hand = useRef({ turn: 0, tilt: 0, zoom: 1, dragging: false, rested: 0 });
  const scratch = useMemo(() => ({ goal: new Vector3(), eye: new Vector3(), focus: new Vector3() }), []);
  const active = follow !== null;

  useEffect(() => {
    if (!active) return;
    const canvas = gl.domElement;
    const follower = rig.current;
    const h = hand.current;
    Object.assign(h, { turn: 0, tilt: 0, zoom: 1, dragging: false });
    const down = () => (h.dragging = true);
    const up = () => (h.dragging = false);
    const move = (event: PointerEvent) => {
      if (!h.dragging) return;
      h.turn -= event.movementX * 0.006;
      h.tilt = MathUtils.clamp(h.tilt + event.movementY * 0.005, -0.25, 0.95);
      h.rested = 0;
    };
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      h.zoom = MathUtils.clamp(h.zoom * Math.exp(event.deltaY * 0.001), 0.45, 6);
    };
    canvas.addEventListener("pointerdown", down);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointermove", move);
    canvas.addEventListener("wheel", wheel, { passive: false });
    return () => {
      canvas.removeEventListener("pointerdown", down);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointermove", move);
      canvas.removeEventListener("wheel", wheel);
      follower.id = null;
    };
  }, [active, gl]);

  useFrame((_, delta) => {
    if (!follow) return;
    const pose = stage.pose(`ceo:${follow.id}`);
    if (!pose) return;
    const dt = Math.min(delta, 0.1);
    const r = rig.current;
    const h = hand.current;
    const { goal, eye, focus } = scratch;
    const arriving = r.id !== follow.id;
    if (arriving) {
      Object.assign(r, { id: follow.id, heading: pose.heading, time: 0, angle: 0, dodge: 0, aside: 0, checked: -1 });
      r.focus.set(pose.x, 1.4, pose.z);
    }
    if (r.mode !== follow.mode) Object.assign(r, { mode: follow.mode, time: 0, checked: -1 });
    r.time += dt;
    h.rested += dt;
    // While walking in close mode the view slowly returns to behind the CEO.
    if (!h.dragging && h.rested > 4 && pose.state === "walk" && follow.mode === "close") h.turn = damp(turnTo(0, h.turn), 0, 0.7, dt);

    const partner = company(follow.id);
    const shot = view(pose, follow.mode, r.time, partner !== null);
    r.heading += turnTo(r.heading, pose.heading) * (1 - Math.exp(-dt * (follow.mode === "close" ? 1.9 : 0.8)));
    r.angle += turnTo(r.angle, shot.angle) * (1 - Math.exp(-dt * 1.4));
    r.distance = damp(r.distance, shot.distance, 1.6, dt);
    r.height = damp(r.height, shot.height, 1.6, dt);
    r.look = damp(r.look, shot.look, 2, dt);

    const [fx, fz] = partner ? [(pose.x + partner.x) / 2, (pose.z + partner.z) / 2] : [pose.x, pose.z];
    const hold = pose.state === "still" ? 3 : 9;
    r.focus.x = damp(r.focus.x, fx, hold, dt);
    r.focus.z = damp(r.focus.z, fz, hold, dt);
    focus.set(r.focus.x, r.look, r.focus.z);
    const away = r.distance * h.zoom;
    const rise = (r.height - r.look) * Math.sqrt(h.zoom);
    const pitch = MathUtils.clamp(Math.atan2(rise, away) + h.tilt, -0.12, 1.35);
    const straight = r.heading + r.angle + h.turn;
    const reach = Math.hypot(away, rise);
    if (r.time - r.checked > 0.3 || r.checked < 0) {
      r.checked = r.time;
      r.aside = pose.state === "inside" || h.dragging ? 0 : walls.dodge(focus, straight, Math.tan(pitch), reach, r.aside, partner ? turnTo(shot.angle, -shot.angle) : 0, pose.state === "still");
    }
    r.dodge += turnTo(r.dodge, r.aside) * (1 - Math.exp(-dt * 1.8));
    const around = straight + r.dodge;
    const [x, y, z] = [Math.sin(around) * Math.cos(pitch), Math.sin(pitch), Math.cos(around) * Math.cos(pitch)];
    const clear = pose.state === "inside" ? reach : walls.free(focus, x, y, z, reach);
    // Too close to a wall to see the whole person: look from higher up instead.
    const lift = pose.state === "inside" ? 0 : smoothstep(1 - clear / reach, 0.45, 0.9) * 1.3;
    goal.set(focus.x + x * clear, Math.max(0.5, focus.y + y * clear + lift), focus.z + z * clear);

    // The first second and a half is a flight from wherever the camera was; far away it goes faster, never by a cut.
    const settle = arriving ? 0 : smoothstep(r.time, 0, 2.2);
    const speed = MathUtils.lerp(2.2, 11, settle);
    eye.copy(camera.position).lerp(goal, 1 - Math.exp(-dt * speed));
    camera.position.copy(eye);
    camera.lookAt(focus);
  }, 0);
  return null;
}

/** The other founder, while two of them stand together. */
function company(id: number): Pose | null {
  const me = stage.people.get(`ceo:${id}`);
  const other = me?.step?.other;
  if (!me || me.state !== "still" || other === null || other === undefined) return null;
  const pose = stage.pose(`ceo:${other}`);
  return pose?.state === "still" && Math.hypot(pose.x - me.x, pose.z - me.z) < 1.6 ? pose : null;
}

/** Where the camera wants to be, relative to the direction the CEO faces. */
function view(pose: Pose, mode: FollowMode, time: number, together: boolean) {
  if (pose.state === "inside") return { angle: 0.5 + time * 0.05 + Math.PI, distance: 24, height: 13, look: 4 };
  if (pose.state === "ride") return { angle: Math.PI + (mode === "close" ? 0 : 0.6), distance: mode === "close" ? 9 : 14, height: mode === "close" ? 4 : 6.5, look: 1.2 };
  // Two people facing each other are filmed from the side, over a shoulder now and then.
  if (together) {
    if (mode === "close") return { angle: 1.15, distance: 3.5, height: 1.75, look: 1.3 };
    const n = Math.floor(time / SHOT_SECONDS) % 3;
    return { angle: [1.45, 2.5, 0.65][n]! + (time % SHOT_SECONDS) * 0.02, distance: [4.6, 3.1, 3.1][n]!, height: [1.5, 1.75, 1.75][n]!, look: 1.35 };
  }
  if (mode === "close") {
    // Standing still, the camera comes round to the front, so the face and gestures can be seen.
    return pose.state === "walk" ? { angle: Math.PI, distance: 4.1, height: 2.25, look: 1.45 } : { angle: 0.65, distance: 3.6, height: 1.85, look: 1.32 };
  }
  const shot = SHOTS[Math.floor(time / SHOT_SECONDS) % SHOTS.length]!;
  return { ...shot, angle: shot.angle + (time % SHOT_SECONDS) * shot.drift };
}
