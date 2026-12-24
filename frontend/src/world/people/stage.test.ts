import { Vector3 } from "three";
import { beforeEach, describe, expect, it } from "vitest";
import { Walls } from "./FollowCamera.tsx";
import { ceoDay, stepAt, type Ceo, type Outing } from "./journeys.ts";
import { activity, clockTime } from "./names.ts";
import { CEO_MANNERS, inMood } from "./poses.ts";
import { sampleState } from "./sample.ts";
import { Stage } from "./stage.ts";

const FRAME = 1 / 30;
/** One virtual hour is a minute at speed 1. */
const HOURS_PER_FRAME = FRAME / 60;

function run(stage: Stage, from: number, seconds: number, each?: (time: number) => void) {
  let time = from;
  for (let i = 0; i < seconds / FRAME; i += 1) {
    time += HOURS_PER_FRAME;
    stage.update(time, FRAME);
    each?.(time);
  }
  return time;
}

describe("Stage", () => {
  const { state, map } = sampleState(120, 3, 12);
  const start = state.city.tick;
  let stage: Stage;
  beforeEach(() => {
    stage = new Stage();
    stage.sync(state, map);
    stage.update(start, 0);
    // The days are worked out over several frames.
    for (let i = 0; i < 50; i += 1) stage.update(start, 0);
  });

  it("puts every founder and resident of the simulation on the stage, and nobody else", () => {
    expect(stage.people.size).toBe(state.city.ceos.length + state.residents.length);
    for (const ceo of state.city.ceos) expect(stage.pose(`ceo:${ceo.id}`)).not.toBeNull();
    expect(stage.pose("ceo:999")).toBeNull();
  });

  it("moves people without jumps, except for the part that is driven", () => {
    const last = new Map<string, { x: number; z: number; state: string }>();
    let longest = 0;
    run(stage, start, 60, () => {
      for (const p of stage.people.values()) {
        const before = last.get(p.key);
        if (before && before.state === "walk" && p.state === "walk") longest = Math.max(longest, Math.hypot(p.x - before.x, p.z - before.z));
        last.set(p.key, { x: p.x, z: p.z, state: p.state });
      }
    });
    expect(longest).toBeGreaterThan(0);
    expect(longest / FRAME).toBeLessThan(12);
  });

  it("lets nobody jump when the purchases of an hour come in late", () => {
    const early = new Stage();
    early.sync({ ...state, city: { ...state.city, purchases: [] } }, map);
    for (let i = 0; i < 50; i += 1) early.update(start, 0);
    const last = new Map<string, { x: number; z: number; state: string }>();
    const buyers = new Set(state.city.purchases.filter((p) => p.tick === start).map((p) => `resident:${p.customer_id}`));
    let [longest, shoppers] = [0, 0];
    const watch = () => {
      for (const key of buyers) {
        const p = early.people.get(key)!;
        const before = last.get(key);
        if (before && before.state !== "ride" && p.state !== "ride") longest = Math.max(longest, Math.hypot(p.x - before.x, p.z - before.z));
        last.set(key, { x: p.x, z: p.z, state: p.state });
      }
    };
    const time = run(early, start, 15, watch);
    early.sync(state, map);
    run(early, time, 40, watch);
    for (const key of buyers) if (early.people.get(key)!.step?.doing === "shop") shoppers += 1;
    expect(shoppers).toBeGreaterThan(0);
    expect(longest / FRAME).toBeLessThan(14);
  });

  it("stands still while the world is paused", () => {
    const time = run(stage, start, 10);
    const before = [...stage.people.values()].map((p) => [p.x, p.z, p.since, p.strides]);
    for (let i = 0; i < 60; i += 1) stage.update(time, FRAME);
    expect([...stage.people.values()].map((p) => [p.x, p.z, p.since, p.strides])).toEqual(before);
  });

  it("lets two founders with an appointment stand face to face", () => {
    let met = 0;
    run(stage, start, 58, () => {
      for (const p of stage.people.values()) {
        const other = p.step?.other != null ? stage.people.get(`ceo:${p.step.other}`) : undefined;
        if (!other || p.state !== "still" || other.state !== "still" || p.act !== "talk" || other.act !== "listen") continue;
        met += 1;
        const facing = Math.sin(p.heading) * (other.x - p.x) + Math.cos(p.heading) * (other.z - p.z);
        const distance = Math.hypot(other.x - p.x, other.z - p.z);
        expect(distance).toBeGreaterThan(0.8);
        expect(distance).toBeLessThan(1.5);
        if (p.since > 1) expect(facing / distance).toBeGreaterThan(0.85);
      }
    });
    expect(met).toBeGreaterThan(0);
  });

  it("shows talking only to someone who is there", () => {
    run(stage, start, 58, () => {
      for (const p of stage.people.values()) {
        if (p.act === "listen" || p.act === "greet") expect(p.step?.other).not.toBeNull();
      }
    });
  });

  it("forgets people who are no longer in the simulation", () => {
    stage.sync({ ...state, residents: state.residents.slice(1) }, map);
    expect(stage.pose(`resident:${state.residents[0]!.id}`)).toBeNull();
  });
});

describe("Walls", () => {
  const { map } = sampleState(1, 3, 12);
  const walls = new Walls(map.plan.lots);
  const lot = map.plan.lots.find((l) => l.kind !== "garden")!;
  const [ox, oz] = [Math.sin(lot.heading), Math.cos(lot.heading)];
  const street = new Vector3(lot.front[0] + ox * 1.5, 1.4, lot.front[1] + oz * 1.5);

  it("knows the inside of a building from the street", () => {
    expect(walls.heightAt([lot.front[0] - ox * 2, lot.front[1] - oz * 2])).toBeGreaterThan(3);
    expect(walls.heightAt([street.x, street.z])).toBe(0);
  });

  it("stops the camera before a wall", () => {
    expect(walls.free(street, -ox, 0, -oz, 5)).toBeLessThan(1.6);
  });

  it("looks past a lamp when somebody stands still", () => {
    const out = lot.heading;
    const lamp = new Walls([], [[street.x + ox * 2, street.z + oz * 2]]);
    expect(lamp.dodge(street, out, 0, 4, 0)).toBe(0);
    expect(lamp.dodge(street, out, 0, 4, 0, 0, true)).not.toBe(0);
  });

  it("turns the camera away from a wall, to a place with a free view", () => {
    const turn = walls.dodge(street, lot.heading + Math.PI, 0, 4, 0);
    expect(turn).not.toBe(0);
    const at = lot.heading + Math.PI + turn;
    expect(walls.free(street, Math.sin(at), 0, Math.cos(at), 4)).toBeGreaterThan(3);
    expect(walls.dodge(street, lot.heading, 0, 1.5, 0)).toBe(0);
  });
});

describe("names", () => {
  it("writes a virtual time as a clock", () => {
    expect(clockTime(3 * 24 + 9.5)).toBe("09:30");
  });
});

describe("private life", () => {
  const { state: plain, map } = sampleState(20, 3, 6);
  const region = 1;
  const outing = (start_hour: number, end_hour: number, activity: Outing["activity"], place: string, other: number | null = null): Outing => (
    { start_hour, end_hour, activity, place, with_company_id: other, reason: "I want to" });
  const mind = (day: number, today: Outing[], mood: "calm" | "gloomy" = "calm") => ({ day, mood, today, feelings: [], thoughts: [], goal: null }) as unknown as NonNullable<Ceo["mind"]>;
  const plans: Record<number, Outing[]> = {
    1: [outing(6, 7, "run", `park:${region}`), outing(19, 20, "walk", `park:${region}`, 2)],
    2: [outing(7, 8, "coffee", `arcade:${region}`), outing(19, 20, "walk", `park:${region}`, 1)],
    3: [outing(20, 23, "drinks", `arcade:${region}`, 4)],
    4: [outing(6, 8, "sleep_in", "home:ceo:4"), outing(20, 23, "drinks", `arcade:${region}`, 3)],
  };
  const ceos = plain.city.ceos.map((c) => ({ ...c, home_region_id: region, visits: [], mood: null, mood_event: null, mind: mind(2, plans[c.id] ?? []) }));
  const state = { ...plain, city: { ...plain.city, ceos } };
  const begin = (hour: number) => {
    const stage = new Stage();
    stage.sync(state, map);
    for (let i = 0; i < 50; i += 1) stage.update(48 + hour, 0);
    return stage;
  };

  it("runs round the park and comes back to where it began", () => {
    const stage = begin(5);
    const [door, seen] = [map.place(`park:${region}`)!.door.at, [] as number[]];
    run(stage, 53, 125, (time) => {
      if (time > 54.05 && time < 54.95) {
        expect(stage.people.get("ceo:1")!.state).toBe("walk");
        seen.push(Math.hypot(stage.pose("ceo:1")!.x - door[0], stage.pose("ceo:1")!.z - door[1]));
      }
      if (Math.abs(time - 55) < HOURS_PER_FRAME) expect(Math.hypot(stage.pose("ceo:1")!.x - door[0], stage.pose("ceo:1")!.z - door[1])).toBeLessThan(4);
    });
    expect(Math.max(...seen)).toBeGreaterThan(25);
  });

  it("lets two friends walk side by side", () => {
    const stage = begin(18.5);
    let side = 0;
    run(stage, 66.5, 85, (time) => {
      if (time < 67.2) return;
      const [a, b] = [stage.pose("ceo:1")!, stage.pose("ceo:2")!];
      expect(Math.hypot(a.x - b.x, a.z - b.z)).toBeLessThan(2);
      side += 1;
    });
    expect(side).toBeGreaterThan(500);
  });

  it("does not end an evening when the plan of the next day arrives an hour before midnight", () => {
    const stage = begin(21);
    run(stage, 69, 119);
    expect(stage.people.get("ceo:3")!.step).toMatchObject({ doing: "leisure", other: 4 });
    stage.sync({ ...state, city: { ...state.city, tick: 71, ceos: ceos.map((c) => ({ ...c, mind: mind(3, []) })) } }, map);
    const before = stage.pose("ceo:3")!;
    run(stage, 71, 0.5);
    const after = stage.pose("ceo:3")!;
    expect(stage.people.get("ceo:3")!.step).toMatchObject({ doing: "travel", place: "home:ceo:3" });
    expect(Math.hypot(after.x - before.x, after.z - before.z)).toBeLessThan(8);
  });

  it("says what they do, and with whom", () => {
    const steps = ceoDay(ceos[2]!, state.city, 60, map);
    expect(activity(steps.find((s) => s.doing === "leisure")!, state.city, 69)).toBe("Out for drinks with Victor");
    expect(activity(stepAt(ceoDay(ceos[3]!, state.city, 60, map), 55)!, state.city, 55)).toBe("Sleeping in");
  });

  it("changes how somebody walks with their mood, and leaves who they are", () => {
    const [plainWalk, gloomy] = [inMood(CEO_MANNERS.Charlotte!, "calm"), inMood(CEO_MANNERS.Charlotte!, "gloomy")];
    expect(plainWalk).toEqual(CEO_MANNERS.Charlotte);
    expect(gloomy.stride).toBeLessThan(plainWalk.stride);
    expect(gloomy.rest).toBe(plainWalk.rest);
  });
});
