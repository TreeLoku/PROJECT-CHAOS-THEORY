import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import { MeshStandardMaterial, PlaneGeometry } from "three";
import type { Plan } from "../layout/plan.ts";
import { drawGround, WATER_Y } from "./ground.ts";
import { night, solid, surface } from "./materials.ts";
import { patterns } from "./textures.ts";

function water(): MeshStandardMaterial {
  const material = new MeshStandardMaterial({ color: "#2f5560", roughness: 0.14, metalness: 0.15, envMapIntensity: 1.25 });
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uTime = night.time;
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nvarying vec3 vWorld;")
      .replace("#include <begin_vertex>", "#include <begin_vertex>\nvWorld = (modelMatrix * vec4(position, 1.0)).xyz;");
    shader.fragmentShader = shader.fragmentShader
      .replace("#include <common>", `#include <common>
        varying vec3 vWorld; uniform float uTime;
        vec2 ripple(vec2 p, float t) {
          vec2 g = vec2(0.0);
          for (int i = 0; i < 6; i++) {
            float a = float(i) * 1.13 + 0.4; vec2 d = vec2(cos(a), sin(a)); float f = 0.35 * pow(1.55, float(i));
            g += d * cos(dot(d, p) * f + t * (0.7 + 0.25 * float(i)) + float(i) * 2.1) * 0.05;
          }
          return g; }`)
      .replace("#include <normal_fragment_maps>", `#include <normal_fragment_maps>
        float away = clamp(1.0 - length(vWorld - cameraPosition) / 900.0, 0.06, 1.0);
        vec2 r = ripple(vWorld.xz, uTime) * away;
        normal = normalize((viewMatrix * vec4(normalize(vec3(-r.x, 1.0, -r.y)), 0.0)).xyz);`);
  };
  return material;
}

export function Ground({ plan }: { plan: Plan }) {
  const drawn = useMemo(() => drawGround(plan), [plan]);
  const materials = useMemo(() => {
    const tex = { asphalt: patterns.asphalt(), paving: patterns.paving(), plaza: patterns.plaza(), grass: patterns.grass() };
    return { asphalt: surface(tex.asphalt, 0.92), paving: surface(tex.paving), plaza: surface(tex.plaza), grass: surface(tex.grass, 1), water: water() };
  }, []);
  const sea = useMemo(() => new PlaneGeometry(6000, 6000).rotateX(-Math.PI / 2), []);
  useEffect(() => () => {
    for (const g of Object.values(drawn)) g.dispose();
  }, [drawn]);
  useEffect(() => () => {
    for (const m of Object.values(materials)) {
      m.map?.dispose();
      m.dispose();
    }
    sea.dispose();
  }, [materials, sea]);
  useFrame(({ clock }) => {
    night.time.value = clock.elapsedTime;
  });
  const no = () => null;
  return (
    <group>
      <mesh geometry={drawn.asphalt} material={materials.asphalt} receiveShadow raycast={no} />
      <mesh geometry={drawn.paving} material={materials.paving} receiveShadow raycast={no} />
      <mesh geometry={drawn.plaza} material={materials.plaza} receiveShadow raycast={no} />
      <mesh geometry={drawn.grass} material={materials.grass} receiveShadow raycast={no} />
      <mesh geometry={drawn.solid} material={solid} receiveShadow castShadow raycast={no} />
      <mesh geometry={drawn.terrain} material={materials.grass} receiveShadow raycast={no} />
      <mesh geometry={sea} material={materials.water} position-y={WATER_Y} receiveShadow raycast={no} />
    </group>
  );
}
