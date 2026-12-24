/** What the visitor is looking at. Kept outside React, because the frame loop reads it too. */
import { useSyncExternalStore } from "react";
import type { FollowMode, PlaceId, Point, Selection } from "./contract.ts";

/** city: from above. street: on foot with WASD. follow: behind a CEO (the camera in `people/` drives). */
export type CameraMode = "city" | "street" | "follow";
export type Quality = "high" | "low";

export interface View {
  mode: CameraMode;
  follow: { id: number; mode: FollowMode } | null;
  selected: Selection | null;
  hovered: Selection | null;
  quality: Quality;
  labels: boolean;
}

/** Where the camera should travel. `n` makes the same target twice in a row a new request. */
export interface Flight {
  n: number;
  to: Point;
  distance: number;
}

let view: View = { mode: "city", follow: null, selected: null, hovered: null, quality: savedQuality(), labels: true };
let flight: Flight | null = null;
const listeners = new Set<() => void>();

function savedQuality(): Quality {
  try {
    return localStorage.getItem("novara.quality") === "low" ? "low" : "high";
  } catch {
    return "high";
  }
}

function set(change: Partial<View>) {
  view = { ...view, ...change };
  for (const listener of listeners) listener();
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

export const getView = () => view;
export const getFlight = () => flight;
export const useView = <T,>(pick: (view: View) => T): T => useSyncExternalStore(subscribe, () => pick(view));

export const actions = {
  select: (selected: Selection | null) => set({ selected }),
  hover: (hovered: Selection | null) => {
    if (hovered?.type !== view.hovered?.type || hovered?.id !== view.hovered?.id) set({ hovered });
  },
  setMode: (mode: Exclude<CameraMode, "follow">) => set({ mode, follow: null }),
  follow: (id: number, mode: FollowMode = "close") => set({ mode: "follow", follow: { id, mode }, selected: { type: "ceo", id } }),
  /** Back to the city, from wherever the camera is. */
  stopFollowing: () => set({ mode: "city", follow: null }),
  flyTo: (to: Point, distance = 90) => {
    flight = { n: (flight?.n ?? 0) + 1, to, distance };
    if (view.mode === "follow") set({ mode: "city", follow: null });
  },
  setQuality: (quality: Quality) => {
    try {
      localStorage.setItem("novara.quality", quality);
    } catch {
      // Private windows may refuse storage; the choice then lasts for this visit.
    }
    set({ quality });
  },
  toggleLabels: () => set({ labels: !view.labels }),
  /** The page was closed. */
  reset: () => {
    flight = null;
    set({ mode: "city", follow: null, selected: null, hovered: null });
  },
};

export const isPlace = (s: Selection | null, id: PlaceId) => s?.type === "place" && s.id === id;
