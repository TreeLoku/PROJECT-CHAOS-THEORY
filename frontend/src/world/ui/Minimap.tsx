import { memo, useEffect, useMemo, useState } from "react";
import { signature, type Point, type Selection } from "../contract.ts";
import type { CityState } from "../data.ts";
import type { City } from "../layout/map.ts";
import type { Cell, Lot } from "../layout/plan.ts";
import { actions, useView } from "../store.ts";
import { PANEL } from "./parts.tsx";
import { readMinimap } from "./sources.ts";

const CLOSE = 110;
const MARGIN = 8;

const GROUND: Record<Cell["use"], string> = { block: "fill-line", park: "fill-s3/30", square: "fill-rest", canal: "fill-s1/35" };

const path = (points: readonly Point[]) => points.map(([x, z]) => `${x.toFixed(1)},${z.toFixed(1)}`).join(" ");

function footprint({ front, heading, width, depth }: Lot): Point[] {
  const [ox, oz] = [Math.sin(heading), Math.cos(heading)];
  const at = (side: number, back: number): Point => [front[0] + oz * side - ox * back, front[1] - ox * side - oz * back];
  return [at(-width / 2, 0), at(width / 2, 0), at(width / 2, depth), at(-width / 2, depth)];
}

const Ground = memo(function Ground({ city, tenants }: { city: City; tenants: ReadonlyMap<string, string> }) {
  const { cells, lots } = city.plan;
  const businesses = lots.filter((lot) => tenants.has(lot.key));
  // Leased buildings last, so that a neighbour never covers their edge.
  const order = [...businesses.filter((l) => !tenants.get(l.key)), ...businesses.filter((l) => tenants.get(l.key))];
  return (
    <>
      {cells.map((cell) => <polygon key={cell.index} points={path(cell.kerb)} className={GROUND[cell.use]} />)}
      {order.map((lot) => {
        const ceo = tenants.get(lot.key);
        const colour = ceo ? signature(ceo) : undefined;
        return (
          <polygon
            key={lot.key} points={path(footprint(lot))} className={ceo ? undefined : "fill-line-strong"}
            {...(colour && { fill: colour, stroke: colour, strokeWidth: 7 })}
          />
        );
      })}
    </>
  );
});

function Moving() {
  const [{ markers, camera }, setNow] = useState(readMinimap);
  useEffect(() => {
    const timer = setInterval(() => setNow(readMinimap()), 250);
    return () => clearInterval(timer);
  }, []);
  return (
    <>
      {camera && (
        // The tip is the camera, the wide side is what it looks at. A heading of 0 faces +z, which is down on the map.
        <polygon
          points="0,0 -45,75 45,75" className="fill-ink/15 stroke-ink" strokeWidth={2}
          transform={`translate(${camera.x} ${camera.z}) rotate(${(-camera.heading * 180) / Math.PI})`}
        />
      )}
      {markers.map((m, i) => <circle key={i} cx={m.x} cy={m.z} r={8} fill={m.colour} className="stroke-ground" strokeWidth={3} />)}
    </>
  );
}

function selectedPoint(state: CityState, city: City, selected: Selection | null): Point | null {
  if (selected?.type === "place") return city.place(selected.id)?.centre ?? null;
  const to = selected?.type === "delivery" ? state.deliveries.find((d) => d.id === selected.id)?.place : null;
  return (to && city.place(to)?.centre) || null;
}

export function Minimap({ state, city }: { state: CityState; city: City }) {
  const selected = useView((v) => v.selected);
  // Building to CEO, or to nothing while it is vacant.
  const tenants = useMemo(() => {
    const ceo = new Map(state.companies.map((c) => [c.id, c.ceo_name]));
    return new Map(state.properties.map((p) => [`property:${p.id}`, (p.company_id !== null && ceo.get(p.company_id)) || ""]));
  }, [state]);
  const { west, east, north, south } = city.plan.bounds;
  const box = { x: west - MARGIN, z: north - MARGIN, width: east - west + 2 * MARGIN, depth: south - north + 2 * MARGIN };
  const mark = selectedPoint(state, city, selected);

  function fly(event: React.MouseEvent<HTMLButtonElement>) {
    const { left, top, width, height } = event.currentTarget.getBoundingClientRect();
    // Pressing Enter has no position; it shows the middle of the city.
    const byMouse = event.detail > 0 && width > 0;
    const [u, v] = byMouse ? [(event.clientX - left) / width, (event.clientY - top) / height] : [0.5, 0.5];
    actions.flyTo([box.x + u * box.width, box.z + v * box.depth], CLOSE);
  }

  return (
    <div className={`${PANEL} mt-auto w-60 shrink-0 self-end max-lg:hidden`}>
      <button type="button" onClick={fly} aria-label="Map of the city. Click to fly there." className="block w-full">
        <svg viewBox={`${box.x} ${box.z} ${box.width} ${box.depth}`} aria-hidden className="block w-full">
          <Ground city={city} tenants={tenants} />
          <Moving />
          {mark && <circle cx={mark[0]} cy={mark[1]} r={20} fill="none" className="stroke-amber" strokeWidth={6} />}
        </svg>
      </button>
    </div>
  );
}
