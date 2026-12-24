import type { Schema } from "../../api/client.ts";
import type { WorldClock } from "../clock.ts";
import type { PeopleState } from "../data.ts";
import type { City } from "../layout/map.ts";

export interface HudProps {
  state: PeopleState;
  city: City;
  clock: WorldClock;
  status: Schema<"WorldStatus">;
}

export function Hud(props: HudProps) {
  void props;
  return null;
}
