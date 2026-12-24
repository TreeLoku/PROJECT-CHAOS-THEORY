/**
 * Background walkers. They are decoration and nothing else: they are not in the simulation, buy nothing, have no name and cannot be
 * selected. There are more of them when the city is awake, and they stand still when the world is paused.
 */
import { Vector3 } from "three";
import type { Route } from "../contract.ts";
import type { City } from "../layout/map.ts";
import { costumeOf, STRIDE, type Costume, type Crowd } from "./crowd.ts";
import { along, trait, type OnTheWay } from "./journeys.ts";

const MOST = 70;
/** Share of them on the street by hour of the day. */
const BUSY = [0.02, 0.01, 0.01, 0.01, 0.02, 0.08, 0.25, 0.55, 0.8, 0.8, 0.75, 0.85, 1, 1, 0.85, 0.8, 0.9, 1, 0.9, 0.7, 0.55, 0.4, 0.2, 0.08];

interface Passer {
  route: Route;
  walked: number;
  pace: number;
  costume: Costume;
  trip: number;
  x: number;
  z: number;
}

export class Passers {
  private readonly passers: (Passer | null)[] = Array.from({ length: MOST }, () => null);
  private readonly doors: string[];
  private readonly way: OnTheWay = { x: 0, z: 0, heading: 0, mode: "walk" };
  private last = -1;

  constructor(private readonly city: City) {
    this.doors = [...city.plan.places.keys()].filter((id) => !id.startsWith("home:") || id.length % 2 === 0);
  }

  private start(n: number, trip: number, first: boolean): Passer | null {
    const pick = (salt: number) => this.doors[Math.floor(trait(n * 997 + trip, salt) * this.doors.length)];
    // Somewhere within walking distance.
    for (let salt = 1; salt < 14; salt += 1) {
      const [from, to] = [pick(salt), pick(salt + 20)];
      const route = from && to && from !== to ? this.city.route(from, to) : null;
      if (route?.legs.length === 1 && route.length > 40) {
        return { route, walked: first ? trait(n, 50) * route.length : 0, pace: 1.15 + trait(n, 51) * 0.5, costume: costumeOf(1_000_000 + n * 131 + trip), trip, x: 0, z: 0 };
      }
    }
    return null;
  }

  frame(crowd: Crowd, time: number, dt: number, eye: Vector3) {
    const moving = time !== this.last;
    this.last = time;
    const hour = ((time % 24) + 24) % 24;
    const count = MOST * BUSY[Math.floor(hour)]!;
    for (let n = 0; n < MOST; n += 1) {
      let p = this.passers[n] ?? null;
      if (!p) {
        // One new route per frame at most, so opening the page does not stall on it.
        if (n >= count || !moving) continue;
        p = this.passers[n] = this.start(n, Math.floor(time), true);
        if (!p) continue;
      }
      if (moving) p.walked += p.pace * dt;
      if (p.walked >= p.route.length) {
        // Who has arrived goes in; a new walk starts only while the street is this busy.
        this.passers[n] = n < count ? this.start(n, p.trip + 1, false) : null;
        continue;
      }
      along(p.route, p.walked / p.route.length, this.way);
      // Keep to the building side, so they do not walk through the people who matter.
      const [sx, sz] = [Math.cos(this.way.heading) * 0.55, -Math.sin(this.way.heading) * 0.55];
      crowd.add({
        x: this.way.x + sx, z: this.way.z + sz, heading: this.way.heading, act: "walk", moment: p.walked / (STRIDE.walk * p.costume.height), before: "walk", beforeMoment: 0, left: 0, costume: p.costume,
      }, Math.hypot(this.way.x - eye.x, this.way.z - eye.z, eye.y));
    }
  }
}
