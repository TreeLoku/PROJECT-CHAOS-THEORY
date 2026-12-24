import { useEffect, useState } from "react";
import type { WorldClock } from "../clock.ts";
import type { PlaceId } from "../contract.ts";
import type { CityState } from "../data.ts";
import { activity, clockTime } from "./names.ts";
import { stage } from "./stage.ts";

/** What somebody is seen doing in the street, in words. */
export interface Now {
  text: string;
  /** Set while they are on their way. */
  going: { place: PlaceId; arrives: string; byCar: boolean } | null;
}

function read(key: string, city: CityState, clock: WorldClock): Now | null {
  const person = stage.people.get(key);
  const step = person?.step;
  if (!step) return null;
  const now = clock.read();
  const going = step.doing === "travel" && now < step.end;
  return { text: activity(step, city, now), going: going ? { place: step.place, arrives: clockTime(step.end), byCar: person.state === "ride" } : null };
}

/** Follows `ceo:3` or `resident:40`, a few times a second. Null until the characters are in the scene. */
export function useNow(key: string, city: CityState, clock: WorldClock): Now | null {
  const [now, setNow] = useState(() => read(key, city, clock));
  useEffect(() => {
    const refresh = () => setNow((before) => {
      const next = read(key, city, clock);
      return JSON.stringify(next) === JSON.stringify(before) ? before : next;
    });
    refresh();
    const timer = setInterval(refresh, 400);
    return () => clearInterval(timer);
  }, [key, city, clock]);
  return now;
}
