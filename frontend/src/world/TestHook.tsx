import { useThree } from "@react-three/fiber";
import { useEffect } from "react";
import type { WorldClock } from "./clock.ts";
import type { Pose } from "./contract.ts";
import type { City } from "./layout/map.ts";
import { poseOf } from "./poses.ts";
import { getView } from "./store.ts";

/** Read-only answers for automated tests: what does the page show right now? */
export interface Novara {
  ready: boolean;
  clock(): number;
  camera(): { mode: string; follow: unknown; position: number[] };
  selection(): unknown;
  render(): { calls: number; triangles: number; geometries: number; textures: number; programs: number };
  place(id: string): unknown;
  /** Where somebody is on screen: `ceo:3` or `resident:40`. */
  person(id: string): Pose | null;
}

declare global {
  interface Window {
    __novara?: Novara;
  }
}

export function TestHook({ city, clock }: { city: City; clock: WorldClock }) {
  const { gl, camera } = useThree();
  useEffect(() => {
    window.__novara = {
      ready: true,
      clock: clock.read,
      camera: () => ({ mode: getView().mode, follow: getView().follow, position: camera.position.toArray() }),
      selection: () => getView().selected,
      render: () => ({
        calls: gl.info.render.calls, triangles: gl.info.render.triangles, geometries: gl.info.memory.geometries,
        textures: gl.info.memory.textures, programs: gl.info.programs?.length ?? 0,
      }),
      place: (id) => city.place(id),
      person: (id) => {
        const pose = poseOf(id);
        return pose ? { ...pose } : null;
      },
    };
    return () => {
      delete window.__novara;
    };
  }, [city, clock, gl, camera]);
  return null;
}
