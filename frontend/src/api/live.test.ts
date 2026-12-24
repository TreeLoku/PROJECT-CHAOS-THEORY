import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createRefresher, REFRESH_MS } from "./live.tsx";

let kinds: unknown[];
let hidden: boolean;
const client = {
  invalidateQueries: vi.fn((filter?: { queryKey?: readonly unknown[] }) => {
    kinds.push(filter?.queryKey?.[0]);
    return Promise.resolve();
  }),
};

beforeEach(() => {
  vi.useFakeTimers();
  kinds = [];
  hidden = false;
});
afterEach(() => vi.useRealTimers());

it("refetches at most once per interval however fast the clock runs", () => {
  const refresher = createRefresher(client, () => hidden);
  for (let i = 0; i < 100; i += 1) {
    refresher.receive({ type: "tick" });
    vi.advanceTimersByTime(REFRESH_MS / 50);
  }
  expect(kinds).toEqual(["hour", "hour", "hour"]) // at 0, 1 and 2 intervals;
});

it("refetches daily figures only when a day closes and settings only when the world changes", () => {
  const refresher = createRefresher(client, () => hidden);
  refresher.receive({ type: "tick", day_closed: true });
  vi.runAllTimers();
  expect(kinds.splice(0)).toEqual(["hour", "day"]);
  refresher.receive({ type: "world" });
  vi.runAllTimers();
  expect(kinds).toEqual(["hour", "day", "fixed"]);
});

it("waits while the tab is hidden, then catches up", () => {
  const refresher = createRefresher(client, () => hidden);
  hidden = true;
  refresher.receive({ type: "tick", day_closed: true });
  vi.runAllTimers();
  expect(kinds).toEqual([]);
  hidden = false;
  refresher.schedule();
  vi.runAllTimers();
  expect(kinds).toEqual(["hour", "day"]);
});
