import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import { Vector3 } from "three";
import { signature, type PlaceId } from "../contract.ts";
import type { CityState } from "../data.ts";
import type { City } from "../layout/map.ts";
import { actions, useView } from "../store.ts";

interface Label {
  key: string;
  text: string;
  at: Vector3;
  colour: string | null;
  place: PlaceId | null;
  /** Shown while the camera is between these heights. */
  from: number;
  to: number;
}

/** Centre and half sizes on the screen. */
type Box = [x: number, y: number, w: number, h: number];

const point = new Vector3();

/** Names over the city: districts from far away, the headquarters of the twelve companies closer by. */
export function Labels({ state, city, layer }: { state: CityState; city: City; layer: React.RefObject<HTMLDivElement | null> }) {
  const { camera, size } = useThree();
  const visible = useView((v) => v.labels && v.mode === "city");
  const labels = useMemo<Label[]>(() => {
    const names = new Map(state.regions.map((r) => [r.id, r.name]));
    const districts = city.plan.districts.map((d): Label => ({
      key: `d${d.regionId}`, text: names.get(d.regionId) ?? "", at: new Vector3(d.centre[0], 34, d.centre[1]), colour: null, place: null, from: 130, to: 900,
    }));
    const companies = state.companies.flatMap((company): Label[] => {
      const place = company.home_property_id ? city.place(`property:${company.home_property_id}`) : null;
      return place ? [{ key: `c${company.id}`, text: company.name, at: new Vector3(place.centre[0], place.height + 5, place.centre[1]), colour: signature(company.ceo_name), place: place.id, from: 0, to: 320 }] : [];
    });
    return [...districts, ...companies];
  }, [state.regions, state.companies, city]);
  const nodes = useRef(new Map<string, HTMLElement>());

  useEffect(() => {
    const root = layer.current;
    if (!root) return;
    const made = nodes.current;
    for (const label of labels) {
      const node = document.createElement(label.place ? "button" : "div");
      node.className = label.place
        ? "pointer-events-auto absolute top-0 left-0 border border-line-strong bg-ground/85 px-1.5 py-0.5 text-sm whitespace-nowrap text-ink hover:border-amber"
        : "wide absolute top-0 left-0 text-lg font-semibold whitespace-nowrap text-ink";
      if (label.place) {
        node.setAttribute("type", "button");
        node.style.borderBottom = `3px solid ${label.colour}`;
        node.addEventListener("click", () => actions.select({ type: "place", id: label.place! }));
      } else node.style.textShadow = "0 0 6px #0d1114, 0 0 2px #0d1114";
      node.textContent = label.text;
      node.style.display = "none";
      root.append(node);
      made.set(label.key, node);
    }
    return () => {
      for (const node of made.values()) node.remove();
      made.clear();
    };
  }, [labels, layer]);

  const panels = useRef({ checked: -1, boxes: [] as Box[] });
  useFrame(({ clock }) => {
    if (clock.elapsedTime - panels.current.checked > 0.5) {
      const origin = layer.current?.getBoundingClientRect();
      panels.current = {
        checked: clock.elapsedTime,
        boxes: [...document.querySelectorAll(".hud-panel")].map((panel) => {
          const b = panel.getBoundingClientRect();
          return [(b.left + b.right) / 2 - (origin?.left ?? 0), (b.top + b.bottom) / 2 - (origin?.top ?? 0) + 14, b.width / 2, b.height / 2];
        }),
      };
    }
    const taken: Box[] = [...panels.current.boxes];
    for (const label of labels) {
      const node = nodes.current.get(label.key);
      if (!node) continue;
      const height = camera.position.y;
      point.copy(label.at).project(camera);
      const [x, y] = [((point.x + 1) / 2) * size.width, ((1 - point.y) / 2) * size.height];
      let show = visible && height > label.from && height < label.to && point.z < 1 && x > 0 && y > 0 && x < size.width && y < size.height;
      if (show) {
        // Names never cover each other or slip under a panel; the first one wins.
        const [w, h] = [label.text.length * 4.3 + 12, 14];
        if (taken.some(([a, b, c, d]) => Math.abs(a - x) < w + c && Math.abs(b - y) < h + d)) show = false;
        else taken.push([x, y, w, h]);
      }
      node.style.display = show ? "" : "none";
      if (show) node.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -100%)`;
    }
  });
  return null;
}
