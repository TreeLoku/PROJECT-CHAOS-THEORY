import { Canvas } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import { ACESFilmicToneMapping, PCFShadowMap } from "three";
import { Rig } from "./camera/Rig.tsx";
import { Buildings } from "./city/Buildings.tsx";
import { Furniture } from "./city/Furniture.tsx";
import { Ground } from "./city/Ground.tsx";
import { Labels } from "./city/Labels.tsx";
import { releaseMaterials } from "./city/materials.ts";
import { Nature } from "./city/Nature.tsx";
import { Sky, type Focus } from "./city/Sky.tsx";
import { Vehicles } from "./city/Vehicles.tsx";
import type { WorldClock } from "./clock.ts";
import type { PeopleState } from "./data.ts";
import type { City } from "./layout/map.ts";
import { signature } from "./contract.ts";
import { FollowCamera, getPersonPose, People, releaseShared } from "./people/index.tsx";
import { poseOf, setPoseSource } from "./poses.ts";
import { actions, useView } from "./store.ts";
import { TestHook } from "./TestHook.tsx";
import { setCameraSource, setMinimapSource } from "./ui/Hud.tsx";

export function Scene({ state, city, clock }: { state: PeopleState; city: City; clock: WorldClock }) {
  const quality = useView((v) => v.quality);
  const focus = useMemo<Focus>(() => ({ x: 0, z: 0, distance: 300, heading: 0 }), []);
  const labels = useRef<HTMLDivElement>(null);
  const { ceos } = state.city;
  useEffect(() => () => {
    releaseMaterials();
    releaseShared();
  }, []);
  useEffect(() => {
    setPoseSource(getPersonPose);
    return () => setPoseSource(null);
  }, []);
  useEffect(() => {
    setMinimapSource(() => ceos.flatMap((ceo) => {
      const pose = poseOf(`ceo:${ceo.id}`);
      return pose ? [{ x: pose.x, z: pose.z, colour: signature(ceo.name) }] : [];
    }));
    return () => setMinimapSource(() => []);
  }, [ceos]);
  useEffect(() => {
    setCameraSource(() => ({ x: focus.x, z: focus.z, heading: focus.heading }));
    return () => setCameraSource(() => null);
  }, [focus]);
  return (
    <>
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
      <Buildings state={state.city} city={city} clock={clock} />
      <Nature plan={city.plan} />
      <Furniture plan={city.plan} />
      <People state={state} map={city} clock={clock} />
      <FollowCamera map={city} />
      <Vehicles state={state} city={city} clock={clock} />
      <Labels state={state.city} city={city} layer={labels} />
      <TestHook city={city} clock={clock} />
    </Canvas>
    <div ref={labels} className="pointer-events-none absolute inset-0 overflow-hidden" />
    </>
  );
}
