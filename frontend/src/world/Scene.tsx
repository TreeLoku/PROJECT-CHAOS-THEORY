import { Canvas } from "@react-three/fiber";
import { useMemo } from "react";
import { ACESFilmicToneMapping, PCFShadowMap } from "three";
import { Rig } from "./camera/Rig.tsx";
import { Buildings } from "./city/Buildings.tsx";
import { Furniture } from "./city/Furniture.tsx";
import { Ground } from "./city/Ground.tsx";
import { Nature } from "./city/Nature.tsx";
import { Sky, type Focus } from "./city/Sky.tsx";
import type { WorldClock } from "./clock.ts";
import type { PeopleState } from "./data.ts";
import type { City } from "./layout/map.ts";
import { actions, useView } from "./store.ts";
import { TestHook } from "./TestHook.tsx";

export function Scene({ state, city, clock }: { state: PeopleState; city: City; clock: WorldClock }) {
  const quality = useView((v) => v.quality);
  const focus = useMemo<Focus>(() => ({ x: 0, z: 0, distance: 300 }), []);
  return (
    <Canvas
      className="absolute! inset-0"
      style={{ touchAction: "none" }}
      shadows={{ type: PCFShadowMap }}
      dpr={quality === "high" ? [1, 2] : 1}
      gl={{ antialias: true, toneMapping: ACESFilmicToneMapping, powerPreference: "high-performance" }}
      camera={{ fov: 42, near: 0.3, far: 6000, position: [0, 300, 300] }}
      onPointerMissed={(e) => {
        if (e.type === "click") actions.select(null);
      }}
    >
      <Sky clock={clock} focus={focus} />
      <Rig city={city} focus={focus} />
      <Ground plan={city.plan} />
      <Buildings state={state.city} city={city} />
      <Nature plan={city.plan} />
      <Furniture plan={city.plan} />
      <TestHook city={city} clock={clock} />
    </Canvas>
  );
}
