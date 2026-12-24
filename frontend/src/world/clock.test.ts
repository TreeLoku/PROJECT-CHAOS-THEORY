import { describe, expect, it } from "vitest";
import { dayOf, hourOf, WorldClock, type TimeSource } from "./clock.ts";

const START = Date.parse("2026-01-01T00:00:00Z");
function setup(source: TimeSource) {
  let now = START;
  const clock = new WorldClock(() => now);
  clock.sync(source);
  clock.advance();
  const run = (seconds: number) => {
    const values: number[] = [];
    for (let i = 0; i < seconds * 60; i += 1) {
      now += 1000 / 60;
      clock.advance();
      values.push(clock.read());
    }
    return values;
  };
  return { clock, run, at: (ms: number) => new Date(now + ms).toISOString() };
}
const running = (tick: number, inMs: number, speed = 1): TimeSource => ({
  current_tick: tick, status: "running", speed, next_tick_at: new Date(START + inMs).toISOString(),
});

describe("the clock of the world", () => {
  it("lies between the recorded hour and the next", () => {
    const { clock, run } = setup(running(37, 30_000));
    expect(clock.read()).toBeCloseTo(37.5);
    run(15);
    expect(clock.read()).toBeCloseTo(37.75, 2);
    run(60);
    expect(clock.read()).toBeLessThan(38); // the worker is late: the hour is not over
    expect(clock.read()).toBeGreaterThan(37.99);
  });

  it("never runs backwards when a new hour arrives", () => {
    const { clock, run, at } = setup(running(10, 1000));
    let values = run(1);
    clock.sync({ ...running(11, 0), next_tick_at: at(59_000) });
    values = [...values, ...run(10)];
    values.forEach((v, i) => i > 0 && expect(v).toBeGreaterThanOrEqual(values[i - 1]!));
    expect(clock.read()).toBeCloseTo(11 + 11 / 60, 1);
  });

  it("stands still while paused, and plays a step", () => {
    const { clock, run } = setup({ current_tick: 5, status: "paused", speed: 1, next_tick_at: null });
    const before = clock.read();
    run(5);
    expect(clock.read()).toBe(before);
    clock.sync({ current_tick: 6, status: "paused", speed: 1, next_tick_at: null });
    run(2);
    expect(clock.read()).toBeGreaterThan(before);
    run(6);
    expect(clock.read()).toBe(6.5);
  });

  it("starts again with a new world", () => {
    const { clock, run } = setup(running(400, 30_000));
    clock.sync({ current_tick: -1, status: "paused", speed: 1, next_tick_at: null });
    run(1);
    expect(clock.read()).toBe(0.5);
  });

  it.each([[600, 4.5], [600, 10], [40, 0.66]])("plays the booked hours at speed %i when %f are booked a second, never ahead of them", (speed, perSecond) => {
    const { clock, run } = setup(running(100, 0, speed));
    let tick = 100;
    let still = 0;
    for (let answer = 1; answer <= 12; answer += 1) {
      tick = 100 + Math.floor(answer * 2 * perSecond);
      clock.sync(running(tick, 0, speed));
      const values = run(2);
      expect(Math.max(...values)).toBeLessThan(tick + 1);
      if (answer > 5) still += values.filter((v, i) => i > 0 && v === values[i - 1]).length;
    }
    expect(clock.read()).toBeGreaterThan(tick - 4 * perSecond - 2);
    expect(still).toBeLessThan(7 * 120 * 0.1); // it keeps moving between two answers
    clock.sync(running(tick, 0, 1));
    expect(Math.max(...run(6))).toBeLessThan(tick + 1);
  });

  it("knows the day and the hour", () => {
    expect([dayOf(0), dayOf(23.9), dayOf(24), hourOf(25.5)]).toEqual([1, 1, 2, 1.5]);
  });
});
