import { useEffect, useMemo } from "react";
import { BufferGeometry, Color, Float32BufferAttribute, IcosahedronGeometry, MeshStandardMaterial, Vector3 } from "three";
import { mergeGeometries, mergeVertices } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import type { Point } from "../contract.ts";
import { add, lerp, randomFor, scale, sub, unit } from "../layout/geometry.ts";
import type { Plan } from "../layout/plan.ts";
import { landHeight, middleOf, outside, rim } from "./ground.ts";
import { Copies, type Copy } from "./instances.tsx";
import { night } from "./materials.ts";

/** Leaves lighten towards the top and the outside, which reads as depth even without shadows. */
function crown(name: string, lumps: readonly (readonly [number, number, number, number])[], detail: number): BufferGeometry {
  const random = randomFor("crown", name);
  const parts = lumps.map(([x, y, z, r]) => {
    const g = mergeVertices(new IcosahedronGeometry(r, detail).deleteAttribute("uv").deleteAttribute("normal"));
    const p = g.getAttribute("position");
    const v = new Vector3();
    for (let i = 0; i < p.count; i += 1) {
      v.fromBufferAttribute(p, i).multiplyScalar(0.86 + random() * 0.26);
      p.setXYZ(i, v.x + x, v.y * 0.9 + y, v.z + z);
    }
    g.computeVertexNormals();
    return g;
  });
  const g = mergeGeometries(parts);
  const p = g.getAttribute("position");
  const [low, high] = lumps.reduce(([a, b], [, y, , r]) => [Math.min(a, y - r), Math.max(b, y + r)], [Infinity, -Infinity]);
  const colours: number[] = [];
  for (let i = 0; i < p.count; i += 1) {
    const k = 0.5 + 0.6 * ((p.getY(i) - low) / (high - low));
    colours.push(k * (0.96 + random() * 0.1), k, k * 0.92);
  }
  g.setAttribute("color", new Float32BufferAttribute(colours, 3));
  return g;
}

const CROWNS = {
  round: () => crown("round", [[0, 4.6, 0, 1.9], [1.1, 4.1, 0.5, 1.35], [-1.0, 4.2, -0.6, 1.4], [0.2, 4.0, -1.2, 1.25], [-0.3, 4.1, 1.2, 1.3], [0.1, 5.8, 0.1, 1.25]], 1),
  tall: () => crown("tall", [[0, 3.6, 0, 1.0], [0.1, 5.0, 0, 1.15], [0, 6.5, 0.1, 1.0], [0, 7.8, 0, 0.7]], 1),
  pine: () => crown("pine", [[0, 2.2, 0, 1.6], [0, 3.6, 0, 1.25], [0, 4.9, 0, 0.9], [0, 6.0, 0, 0.5]], 1),
  /** For the hills: one lump is enough from half a kilometre away. */
  far: () => crown("far", [[0, 4, 0, 3.4], [2.4, 3.4, 1, 2.4]], 0),
};

function foliage(): MeshStandardMaterial {
  const material = new MeshStandardMaterial({ vertexColors: true, roughness: 0.95, envMapIntensity: 0.7 });
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uTime = night.time;
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", "#include <common>\nuniform float uTime;")
      .replace("#include <begin_vertex>", `#include <begin_vertex>
        #ifdef USE_INSTANCING
          float phase = instanceMatrix[3].x * 0.13 + instanceMatrix[3].z * 0.17;
          float bend = max(position.y - 1.5, 0.0) * 0.012;
          transformed.x += (sin(uTime * 1.1 + phase) + 0.4 * sin(uTime * 2.7 + phase * 2.0 + position.z)) * bend;
          transformed.z += cos(uTime * 0.9 + phase * 1.3) * bend * 0.7;
        #endif`);
  };
  return material;
}

type Kind = keyof typeof CROWNS;
interface Tree extends Copy {
  kind: Kind;
}
const GREENS: Record<Kind, readonly string[]> = {
  round: ["#6f8f45", "#7d9a4c", "#658441", "#8c9a48"], tall: ["#6f8a4a", "#7f9450"], pine: ["#4b6a4a", "#557352", "#44604a"], far: ["#5b7446", "#667d4a", "#526b42"],
};

export function plantTrees(plan: Plan): Tree[] {
  const trees: Tree[] = [];
  const northern = plan.districts.find((d) => d.key === "northreach")?.regionId;
  const plant = (at: Point, kind: Kind, random: () => number, size = 1, y = 0) => trees.push({
    x: at[0], z: at[1], y, kind, heading: random() * 6.28, scale: size * (0.8 + random() * 0.45), colour: GREENS[kind][Math.floor(random() * GREENS[kind].length)]!,
  });
  for (const cell of plan.cells) {
    const random = randomFor("trees", cell.index);
    if (cell.use === "canal") {
      // Limes along both quays.
      for (const [a, b] of [[cell.kerb[1], cell.kerb[2]], [cell.kerb[3], cell.kerb[0]]] as const) {
        const inward = unit(sub(cell.centre, lerp(a, b, 0.5)));
        for (const t of [0.24, 0.41, 0.59, 0.76]) plant(add(lerp(a, b, t), scale(inward, 0.95)), "round", random, 0.8);
      }
      continue;
    }
    // No tree in front of a shop window.
    const shops = plan.lots.filter((l) => l.cell === cell.index && l.kind === "outlet");
    const shopfront = (p: Point) => shops.some((l) => Math.hypot(p[0] - l.front[0], p[1] - l.front[1]) < l.width / 2 + 1);
    const kind: Kind = cell.regionId === northern ? "pine" : "round";
    // Street trees stand between the lamps and the benches.
    for (const [a, b] of [[cell.kerb[0], cell.kerb[1]], [cell.kerb[2], cell.kerb[3]]] as const) {
      const inward = unit(sub(cell.centre, lerp(a, b, 0.5)));
      for (const t of [0.2, 0.4, 0.6, 0.8]) if (random() < 0.72 && !shopfront(add(lerp(a, b, t), scale(inward, 0.9)))) plant(add(lerp(a, b, t), scale(inward, 0.9)), kind === "pine" && random() < 0.5 ? "pine" : "round", random, 0.72);
    }
    if (cell.use === "park") {
      for (let i = 0; i < 34; i += 1) {
        const [u, v] = [0.05 + random() * 0.9, 0.05 + random() * 0.9];
        const centre = Math.hypot(u - 0.5, (v - 0.5) * 0.8);
        if (centre < 0.2 || Math.abs(u - 0.5) < 0.05 || Math.abs(v - 0.5) < 0.06) continue; // the paths and the lawn
        plant(middleOf(cell, u, v), random() < 0.2 ? "tall" : random() < 0.25 ? "pine" : kind, random, 1.15);
      }
    } else if (cell.use === "square") {
      for (const u of [0.06, 0.2, 0.8, 0.94]) for (const v of [0.56, 0.88]) plant(middleOf(cell, u, v), "round", random, 0.85);
    } else {
      const industrial = plan.lots.some((l) => l.cell === cell.index && ["factory", "workshop", "supplier"].includes(l.kind));
      for (let i = 0; i < (industrial ? 1 : 5); i += 1) plant(middleOf(cell, 0.08 + random() * 0.84, 0.44 + random() * 0.12), kind, random, 0.85);
    }
  }
  for (const lot of plan.lots) {
    if (lot.kind !== "garden") continue;
    const random = randomFor("garden", lot.key);
    const back = (d: number, s: number): Point => [lot.front[0] - Math.sin(lot.heading) * d + Math.cos(lot.heading) * s, lot.front[1] - Math.cos(lot.heading) * d - Math.sin(lot.heading) * s];
    plant(back(5 + random() * 3, (random() - 0.5) * 6), lot.regionId === northern ? "pine" : "round", random, 1);
  }
  // A belt of trees outside the ring road, then woods on the hills.
  const line = rim(plan);
  line.forEach((p, i) => {
    if (p.side === "south") return;
    const random = randomFor("belt", i);
    const q = line[(i + 1) % line.length]!;
    for (let k = 0; k < 7; k += 1) plant(add(lerp(p.at, q.at, random()), scale(p.out, 10 + random() * 13)), random() < 0.3 ? "tall" : "round", random, 1.1);
  });
  const random = randomFor("woods");
  const { west, east, north, south } = plan.bounds;
  for (let i = 0; i < 5200 && trees.length < 3600; i += 1) {
    const x = west - 500 + random() * (east - west + 1000);
    const z = north - 620 + random() * (south - north + 760);
    const y = landHeight(plan, x, z);
    if (outside(plan, x, z) < 40 || y < 1) continue;
    // Woods grow together, higher up more often.
    const grove = Math.sin(x * 0.021 + 1) * Math.cos(z * 0.024) + Math.sin(x * 0.047 - z * 0.031) * 0.5;
    if (grove + y * 0.012 < 0.35 + random() * 0.4) continue;
    plant([x, z], "far", random, 1.35, y - 0.6);
  }
  return trees;
}

export function Nature({ plan }: { plan: Plan }) {
  const trees = useMemo(() => {
    const all = plantTrees(plan);
    return (Object.keys(CROWNS) as Kind[]).map((kind) => ({ kind, copies: all.filter((t) => t.kind === kind) }));
  }, [plan]);
  const shapes = useMemo(() => Object.fromEntries((Object.keys(CROWNS) as Kind[]).map((k) => [k, CROWNS[k]()])) as unknown as Record<Kind, BufferGeometry>, []);
  const materials = useMemo(() => ({ leaves: foliage(), bark: new MeshStandardMaterial({ color: new Color("#6d5a45"), roughness: 1 }) }), []);
  useEffect(() => () => {
    for (const g of Object.values(shapes)) g.dispose();
    materials.leaves.dispose();
    materials.bark.dispose();
  }, [shapes, materials]);
  const trunks = useMemo(() => trees.filter((t) => t.kind !== "far").flatMap((t) => t.copies.map(({ x, z, y, scale: s, heading }): Copy => ({ x, z, y: y ?? 0, heading: heading ?? 0, scale: s ?? 1 }))), [trees]);
  return (
    <group>
      {trees.map(({ kind, copies }) => <Copies key={kind} of={copies} geometry={shapes[kind]} material={materials.leaves} castShadow={kind !== "far"} receiveShadow={kind !== "far"} />)}
      <Trunks of={trunks} material={materials.bark} />
    </group>
  );
}

function Trunks({ of, material }: { of: readonly Copy[]; material: MeshStandardMaterial }) {
  const geometry = useMemo(() => {
    const [positions, normals]: [number[], number[]] = [[], []];
    const sides = 6;
    for (let i = 0; i < sides; i += 1) {
      const [a, b] = [(i / sides) * 2 * Math.PI, ((i + 1) / sides) * 2 * Math.PI];
      const at = (t: number, r: number, y: number) => [Math.sin(t) * r, y, Math.cos(t) * r];
      const [p, q, r, s] = [at(a, 0.2, 0), at(b, 0.2, 0), at(b, 0.12, 3.6), at(a, 0.12, 3.6)];
      positions.push(...p, ...q, ...r, ...p, ...r, ...s);
      for (const t of [a, b, b, a, b, a]) normals.push(Math.sin(t), 0, Math.cos(t));
    }
    const g = new BufferGeometry();
    g.setAttribute("position", new Float32BufferAttribute(positions, 3));
    g.setAttribute("normal", new Float32BufferAttribute(normals, 3));
    return g;
  }, []);
  useEffect(() => () => geometry.dispose(), [geometry]);
  return <Copies of={of} geometry={geometry} material={material} />;
}
