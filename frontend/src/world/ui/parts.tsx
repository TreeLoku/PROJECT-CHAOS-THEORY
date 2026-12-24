import type { ReactNode } from "react";
import { signature, type PlaceId } from "../contract.ts";
import type { CityState } from "../data.ts";
import type { City } from "../layout/map.ts";
import { placeName } from "./facts.ts";
import { goToPlace } from "./go.ts";

export const PANEL = "hud-panel pointer-events-auto border border-line bg-ground/95";

/** The CEO's colour, the same one as on their buildings. The name always stands beside it. */
export function Swatch({ ceo }: { ceo: string }) {
  return <span aria-hidden className="inline-block size-2.5 shrink-0" style={{ backgroundColor: signature(ceo) }} />;
}

/** Looks like a link, but shows something in the city instead of opening a page. */
export function ShowButton({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" onClick={onClick} className="text-left underline decoration-line-strong underline-offset-3 hover:decoration-amber">
      {children}
    </button>
  );
}

export function PlaceButton({ state, city, place }: { state: CityState; city: City; place: PlaceId | null }) {
  if (!place) return "No building left";
  return <ShowButton onClick={() => goToPlace(city, place)}>{placeName(state, place)}</ShowButton>;
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="border-t border-line px-3 py-2.5">
      <h3 className="mb-1 font-semibold">{title}</h3>
      {children}
    </section>
  );
}

export function Toggle({ pressed, onClick, children }: { pressed: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      onClick={onClick}
      className="border-b-2 border-transparent py-1 text-sm whitespace-nowrap text-muted hover:text-ink aria-pressed:border-amber aria-pressed:text-ink"
    >
      {children}
    </button>
  );
}
