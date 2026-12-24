import { Vector3 } from "three";
import { beforeEach, describe, expect, it } from "vitest";
import { Walls } from "./FollowCamera.tsx";
import { clockTime } from "./names.ts";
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
