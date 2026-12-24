/**
 * Everybody on their feet: turns each person's day into a place in the street, a heading and an act, sixty times a second.
 * No React state is involved; the camera and the panels read from here.
 */
import { MathUtils } from "three";
import type { Hours, Place, PlaceId, Pose, Route, WorldMap } from "../contract.ts";
import type { CityState, PeopleState, Resident } from "../data.ts";
import { along, ceoDay, residentDay, stepAt, trait, type Ceo, type OnTheWay, type Step } from "./journeys.ts";
import { CEO_MANNERS, ORDINARY, type Act, type Manner } from "./poses.ts";

export interface Person {
  key: string;
  id: number;
  kind: "ceo" | "resident";
  steps: Step[];
  step: Step | null;
  day: number;
  /** What the day was worked out from. When this changes, the day is worked out again. */
  basis: string;
  x: number;
  z: number;
  heading: number;
  speed: number;
  state: Pose["state"];
  act: Act;
  /** Seconds since the act began. */
  since: number;
  before: Act;
  beforeSince: number;
  strides: number;
  placed: boolean;
  manner: Manner;
  route: Route | null;
  seed: number;
  /** Where they were heading in the frame before. */
  goal: { x: number; z: number };
}

/** A jump farther than this is not walked but simply made, for instance after the page was hidden for hours. */
const LEAP = 16;
const TURN = 9;
const SOFT_CHANGE = 0.35;

interface Target {
  x: number;
  z: number;
  heading: number;
  state: Pose["state"];
  act: Act;
}

const angle = (from: number, to: number) => MathUtils.euclideanModulo(to - from + Math.PI, Math.PI * 2) - Math.PI;

/** What a CEO is seen doing during a stay. The list rotates, so an hour does not pass in one gesture. */
const ACTS: Record<string, Act[]> = {
  supplier: ["read", "talk", "think", "phone"], bank: ["read", "think", "stand"], city_hall: ["read", "stand", "phone"], premises: ["browse", "think", "read"],
  campaign: ["talk", "browse", "talk"], own_site: ["read", "phone", "think"], look: ["browse", "think", "browse"], observe: ["browse", "think", "browse"], books: ["read", "think"], meeting: ["talk", "listen"],
};
const OFFICE_ACTS: Act[] = ["read", "phone", "think", "stand", "sit"];
const TURN_SECONDS = 9;

export class Stage {
  readonly people = new Map<string, Person>();
  private state: PeopleState | null = null;
  private map: WorldMap | null = null;
  private residents = new Map<number, Resident>();
  private ceos = new Map<number, Ceo>();
  private purchases = new Map<number, CityState["purchases"]>();
  private stale: Person[] = [];
  private lastTime: Hours | null = null;
  /** Seconds of movement so far. Stands still while the world is paused. */
  private seconds = 0;
  private readonly way: OnTheWay = { x: 0, z: 0, heading: 0, mode: "walk" };
  private readonly target: Target = { x: 0, z: 0, heading: 0, state: "inside", act: "stand" };

  sync(state: PeopleState, map: WorldMap) {
    if (map !== this.map) for (const p of this.people.values()) p.placed = false;
    this.state = state;
    this.map = map;
    this.residents = new Map(state.residents.map((r) => [r.id, r]));
    this.ceos = new Map(state.city.ceos.map((c) => [c.id, c]));
    this.purchases = new Map();
    for (const p of state.city.purchases) this.purchases.set(p.customer_id, [...(this.purchases.get(p.customer_id) ?? []), p]);
    const present = new Set<string>();
    for (const ceo of state.city.ceos) present.add(this.person("ceo", ceo.id, CEO_MANNERS[ceo.name] ?? ORDINARY).key);
    for (const r of state.residents) present.add(this.person("resident", r.id, ORDINARY).key);
    for (const key of this.people.keys()) if (!present.has(key)) this.people.delete(key);
    this.stale = [...this.people.values()];
  }

  private person(kind: Person["kind"], id: number, manner: Manner): Person {
    const key = `${kind}:${id}`;
    let p = this.people.get(key);
    if (!p) {
      p = {
        key, id, kind, steps: [], step: null, day: -1, basis: "", x: 0, z: 0, heading: 0, speed: 0, state: "inside", act: "stand", since: trait(id, 21) * 20,
        before: "stand", beforeSince: 0, strides: trait(id, 22), placed: false, manner, route: null, seed: trait(id, 23) * 10, goal: { x: 0, z: 0 },
      };
      this.people.set(key, p);
    }
    return p;
  }

  /** Works out a person's day again, but only when something they depend on has changed. */
  private plan(p: Person, time: Hours) {
    const { state, map } = this;
    if (!state || !map) return;
    const day = Math.floor(time / 24);
    if (p.kind === "ceo") {
      const ceo = this.ceos.get(p.id);
      if (!ceo) return;
      const company = state.city.companies.find((c) => c.id === ceo.company_id);
      const guests = state.city.ceos.filter((c) => c.visits.some((v) => v.other_ceo_id === ceo.id));
      const basis = JSON.stringify([ceo.home_region_id, company?.home_property_id, company?.status, ceo.visits, guests.map((g) => g.visits)]);
      if (basis !== p.basis || day !== p.day) p.steps = ceoDay(ceo, state.city, time, map);
      p.basis = basis;
    } else {
      const r = this.residents.get(p.id);
      if (!r) return;
      const own = this.purchases.get(p.id) ?? [];
      const basis = `${r.workplace}|${r.shift_start}|${r.shift_end}|${own.map((b) => `${b.tick}@${b.place}`).join()}`;
      if (basis !== p.basis || day !== p.day) p.steps = residentDay(r, own, time, map);
      p.basis = basis;
    }
    p.day = day;
    p.step = null;
  }

  /** Moves everyone to where they are at `time`. `dt` is in real seconds. */
  update(time: Hours, dt: number) {
    if (!this.map) return;
    const moving = this.lastTime !== null && time !== this.lastTime;
    this.lastTime = time;
    if (moving) this.seconds += dt;
    // A new hour concerns a few dozen people; the check for the others is spread over frames.
    const until = performance.now() + 5;
    while (this.stale.length && performance.now() < until) this.plan(this.stale.pop()!, time);
    const day = Math.floor(time / 24);
    for (const p of this.people.values()) {
      if (p.day !== day && p.steps.length === 0) continue;
      if (p.day !== day && performance.now() < until) this.plan(p, time);
      const step = p.step && time >= p.step.start && time < p.step.end ? p.step : stepAt(p.steps, p.day === day ? time : p.steps.at(-1)!.end);
      if (step !== p.step) {
        p.step = step;
        p.route = step?.from ? this.map.route(step.from, step.place) : null;
      }
      if (step) this.move(p, this.aim(p, step, time), dt, moving);
    }
  }

  private aim(p: Person, step: Step, time: Hours): Target {
    const t = this.target;
    t.act = "stand";
    if (step.doing === "travel" && p.route) {
      along(p.route, (time - step.start) / (step.end - step.start), this.way);
      [t.x, t.z, t.heading] = [this.way.x, this.way.z, this.way.heading];
      t.state = this.way.mode === "ride" ? "ride" : "walk";
      return t;
    }
    const place = this.map!.place(step.place);
    if (!place) {
      t.state = "inside";
      return t;
    }
    [t.x, t.z] = place.door.at;
    t.heading = place.door.heading;
    t.state = "inside";
    if (p.kind === "ceo" && step.doing !== "home") this.receive(p, step, place, time, t);
    return t;
  }

  /** CEOs do their business in front of the building, where they can be seen. */
  private receive(p: Person, step: Step, place: Place, time: Hours, t: Target) {
    t.state = "still";
    const mood = this.moodAct(p, time);
    const turn = Math.floor(this.seconds / TURN_SECONDS + p.seed);
    if (step.other !== null && place.standing[0]) {
      const other = this.people.get(`ceo:${step.other}`);
      const host = step.doing === "host";
      // Both walk to the same spot and stop one step apart, face to face.
      const spot = place.standing[0];
      const [ax, az] = [Math.cos(spot.heading), -Math.sin(spot.heading)];
      const side = host ? 0.52 : -0.52;
      t.x = spot.at[0] + ax * side;
      t.z = spot.at[1] + az * side;
      t.heading = Math.atan2(-ax * side, -az * side);
      const together = other?.state === "still" && other.step?.place === step.place && Math.hypot(other.x - p.x, other.z - p.z) < 1.5;
      if (!together) t.act = "stand";
      else if (p.act === "greet" ? p.since < 3.2 : !MET.has(p.act)) t.act = "greet";
      else t.act = (Math.floor(this.seconds / TURN_SECONDS) + Number(host)) % 2 ? "talk" : "listen";
      return;
    }
    const acts = step.visit ? (ACTS[step.visit.kind] ?? OFFICE_ACTS) : OFFICE_ACTS;
    // Someone to talk to is only there when the simulation says so; alone, a CEO speaks on the phone.
    const wanted = acts[turn % acts.length]!;
    const lonely: Act = wanted === "talk" && step.visit?.kind !== "campaign" ? "phone" : wanted;
    const seat = place.seats[p.id % Math.max(1, place.seats.length)];
    const nearby = seat && Math.hypot(seat.at[0] - place.door.at[0], seat.at[1] - place.door.at[1]) < 25;
    // Sitting down and getting up takes a walk, so it is decided per half hour and not per gesture.
    // Good or bad news is taken standing up.
    const sits = !step.visit && !this.news(p, time) && nearby && trait(p.id, 40 + (Math.floor(time * 2) % 48)) < 0.4;
    if (sits) {
      [t.x, t.z] = seat.at;
      t.heading = seat.heading;
      t.act = "sit";
      return;
    }
    const spot = place.standing[(1 + (p.id % 3)) % Math.max(1, place.standing.length)] ?? place.door;
    [t.x, t.z] = spot.at;
    t.heading = spot.heading + (trait(p.id, 31) - 0.5) * 0.7 + (lonely === "browse" ? Math.PI : 0);
    t.act = mood ?? (lonely === "sit" ? "stand" : lonely);
  }

  /** Good or bad news shows for a few seconds at a time, as long as the simulation says it is fresh. */
  private moodAct(p: Person, time: Hours): Act | null {
    const mood = this.news(p, time);
    if (!mood) return null;
    return (this.seconds + p.seed) % 26 < 6 ? (mood === "good" ? "celebrate" : "badnews") : null;
  }

  private news(p: Person, time: Hours): "good" | "bad" | null {
    const ceo = this.ceos.get(p.id);
    return ceo?.mood && ceo.mood_event && time - ceo.mood_event.tick <= 7 ? ceo.mood : null;
  }

  private move(p: Person, t: Target, dt: number, moving: boolean) {
    const dx = t.x - p.x;
    const dz = t.z - p.z;
    const distance = Math.hypot(dx, dz);
    const goalPace = p.placed && dt > 0 ? Math.hypot(t.x - p.goal.x, t.z - p.goal.z) / dt : 0;
    [p.goal.x, p.goal.z] = [t.x, t.z];
    const fresh = !p.placed || distance > LEAP || t.state === "ride" || p.state === "ride";
    if (fresh) {
      const speed = p.placed && t.state === "ride" && dt > 0 ? Math.min(30, distance / dt) : 0;
      [p.x, p.z, p.speed, p.placed] = [t.x, t.z, speed, true];
      p.heading += t.state === "ride" ? angle(p.heading, t.heading) * Math.min(1, dt * TURN) : angle(p.heading, t.heading);
      p.state = t.state;
      this.perform(p, t.state === "walk" ? "walk" : t.act, dt, moving);
      return;
    }
    if (!moving) return;
    // Walkers keep up with their goal along the route and catch up softly; the last metres to a spot are walked at an ordinary pace.
    const pace = t.state === "walk" ? Math.max(1.5, Math.min(goalPace, 40) + distance * 0.8) : 1.45;
    const step = Math.min(distance, pace * dt);
    if (distance > 1e-4) {
      p.x += (dx / distance) * step;
      p.z += (dz / distance) * step;
    }
    const speed = dt > 0 ? step / dt : 0;
    p.speed += (speed - p.speed) * Math.min(1, dt * 8);
    const arrived = distance < 0.06;
    const walking = t.state === "walk" || !arrived;
    const wanted = !walking || distance < 0.03 ? t.heading : Math.atan2(dx, dz);
    p.heading += angle(p.heading, wanted) * Math.min(1, dt * TURN);
    p.state = walking ? "walk" : t.state;
    // A small step sideways does not need a whole walk.
    const settling = !walking || (t.state !== "walk" && distance < 0.1);
    this.perform(p, settling ? t.act : "walk", dt, moving, step);
  }

  private perform(p: Person, act: Act, dt: number, moving: boolean, distance = 0) {
    if (act !== p.act) {
      p.before = p.act;
      p.beforeSince = p.since;
      p.act = act;
      p.since = 0;
    }
    if (!moving) return;
    p.since += dt;
    p.beforeSince += dt;
    // Legs do not turn faster than legs can, however quickly the simulation runs.
    p.strides += Math.min(distance / strideOf(p), dt * 1.9);
  }

  /** How much of the act before this one still shows, from 1 to 0. */
  static leaving(p: Person): number {
    return p.since < SOFT_CHANGE ? 1 - MathUtils.smoothstep(p.since, 0, SOFT_CHANGE) : 0;
  }

  pose(key: string): Pose | null {
    const p = this.people.get(key);
    return p?.placed ? { x: p.x, z: p.z, heading: p.heading, speed: p.speed, state: p.state } : null;
  }

  ceo(id: number): Ceo | undefined {
    return this.ceos.get(id);
  }

  resident(id: number): Resident | undefined {
    return this.residents.get(id);
  }

  placeOf(id: PlaceId): Place | null {
    return this.map?.place(id) ?? null;
  }
}

const MET: ReadonlySet<Act> = new Set(["greet", "talk", "listen"]);

/** Set by the renderer, which knows the size of a body. */
let strideOf: (p: Person) => number = () => 1.4;
export function measureStrides(measure: (p: Person) => number) {
  strideOf = measure;
}

/** The one stage of the page. */
export const stage = new Stage();

export const getPersonPose = (key: string): Pose | null => stage.pose(key);
