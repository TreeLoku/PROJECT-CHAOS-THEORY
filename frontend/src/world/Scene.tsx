import type { WorldClock } from "./clock.ts";
import type { PeopleState } from "./data.ts";
import type { City } from "./layout/map.ts";

export function Scene(props: { state: PeopleState; city: City; clock: WorldClock }) {
  void props;
  return null;
}
