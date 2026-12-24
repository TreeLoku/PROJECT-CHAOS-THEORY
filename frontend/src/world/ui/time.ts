import { useEffect, useState } from "react";
import type { Schema } from "../../api/client.ts";
import { hour } from "../../lib/format.ts";
import { dayOf, hourOf, targetTime, type WorldClock } from "../clock.ts";
import type { Hours } from "../contract.ts";

type Status = Schema<"WorldStatus">;

export const HOUR = 1;
export const MINUTE = 1 / 60;

/** The time on screen. Until the first frame is drawn the clock stands at zero, so the books give the time. */
export const readTime = (clock: WorldClock, status: Status): Hours => clock.read() || targetTime(status, Date.now());

/** The world's time in whole steps, read five times a second. A component renders again only when a step has passed. */
export function useWorldTime(clock: WorldClock, status: Status, step: number): Hours {
  // The small margin keeps 14:00 from reading as 13:59 after the division.
  const read = () => Math.floor(readTime(clock, status) / step + 1e-6) * step;
  const [time, setTime] = useState(read);
  useEffect(() => {
    const timer = setInterval(() => setTime(Math.floor(readTime(clock, status) / step + 1e-6) * step), 200);
    return () => clearInterval(timer);
  }, [clock, status, step]);
  return time;
}

export function clockTime(time: Hours): string {
  const minutes = Math.floor(hourOf(time) * 60 + 1e-6);
  return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

export const moment = (tick: number): string => `Day ${dayOf(tick)}, ${hour(Math.floor(hourOf(tick)))}`;
