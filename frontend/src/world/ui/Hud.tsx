import type { Schema } from "../../api/client.ts";
import type { WorldClock } from "../clock.ts";
import type { PeopleState } from "../data.ts";
import type { City } from "../layout/map.ts";
import { Browse } from "./Browse.tsx";
import { CameraBar } from "./CameraBar.tsx";
import { InfoPanel } from "./InfoPanel.tsx";
import { useEscape } from "./keys.ts";
import { Minimap } from "./Minimap.tsx";
import { TopStrip } from "./TopStrip.tsx";

export { CeoPanel } from "./CeoPanel.tsx";
export { setCameraSource, setMinimapSource, type MinimapCamera, type MinimapMarkers } from "./sources.ts";

export interface HudProps {
  state: PeopleState;
  city: City;
  clock: WorldClock;
  status: Schema<"WorldStatus">;
}

/** Lies over the canvas and lets the mouse through everywhere except on its own panels. */
export function Hud({ state, city, clock, status }: HudProps) {
  useEscape();
  return (
    <div className="pointer-events-none absolute inset-0 flex flex-col gap-2 p-2">
      <TopStrip state={state.city} clock={clock} status={status} />
      <div className="flex min-h-0 flex-1 justify-between gap-2 max-md:flex-col">
        <Browse state={state.city} city={city} clock={clock} status={status} />
        <div className="flex min-h-0 flex-col gap-2 max-md:max-h-[48%] md:w-78">
          <InfoPanel state={state} city={city} clock={clock} status={status} />
          <Minimap state={state.city} city={city} />
        </div>
      </div>
      <div className="flex justify-center md:absolute md:bottom-2 md:left-1/2 md:-translate-x-1/2">
        <CameraBar state={state.city} />
      </div>
    </div>
  );
}
