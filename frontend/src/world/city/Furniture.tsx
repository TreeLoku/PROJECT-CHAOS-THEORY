import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import { AdditiveBlending, CanvasTexture, SRGBColorSpace, MeshBasicMaterial, PlaneGeometry, type Group } from "three";
import type { Point } from "../contract.ts";
import { add, dist, heading, lerp, randomFor, scale, sub, unit } from "../layout/geometry.ts";
import type { Plan } from "../layout/plan.ts";
import { Builder } from "./builder.ts";
import { landHeight, middleOf, rim, WATER_Y } from "./ground.ts";
import { Copies, type Copy } from "./instances.tsx";
import { night, solid } from "./materials.ts";

const shape = (draw: (b: Builder) => void) => {
  const b = new Builder().at([0, 0], 0);
  draw(b);
  return b.build();
};

const SHAPES = {
  lamp: () => shape((b) => {
    b.cylinder(0, 0, 0, 0.13, 0.1, 0.7, "#2f3a3b", 8).cylinder(0, 0.7, 0, 0.055, 0.045, 3.5, "#2f3a3b", 6);
    b.box(0, 4.2, 0, 0.44, 0.06, 0.44, "#2f3a3b").box(0, 4.26, 0, 0.32, 0.42, 0.32, "#f6e6c4", { lamp: "street", skip: "" }).cylinder(0, 4.68, 0, 0.3, 0.02, 0.26, "#2f3a3b", 4);
  }),
  bench: () => shape((b) => {
    for (const z of [-0.14, 0.02, 0.18]) b.box(0, 0.42, z, 1.8, 0.05, 0.13, "#a87c4f", { skip: "" });
    for (const y of [0.62, 0.8]) b.box(0, y, -0.27, 1.8, 0.13, 0.05, "#a87c4f", { skip: "" });
    for (const x of [-0.72, 0.72]) b.box(x, 0, 0, 0.07, 0.42, 0.46, "#2f3a3b").box(x, 0.42, -0.24, 0.07, 0.5, 0.06, "#2f3a3b");
  }),
  bin: () => shape((b) => b.cylinder(0, 0, 0, 0.24, 0.27, 0.85, "#3e4f47", 10).cylinder(0, 0.85, 0, 0.29, 0.24, 0.08, "#2c3834", 10)),
  bollard: () => shape((b) => b.cylinder(0, 0, 0, 0.13, 0.1, 0.6, "#2f3436", 8).cylinder(0, 0.6, 0, 0.17, 0.12, 0.14, "#2f3436", 8)),
  bike: () => shape((b) => {
    // Wheels, frame, saddle and handlebar; enough to read as a bicycle.
    for (const x of [-0.52, 0.52]) for (let i = 0; i < 12; i += 1) {
      const [u, v] = [(i / 12) * 2 * Math.PI, ((i + 1) / 12) * 2 * Math.PI];
      const p = (t: number, r: number) => [x + Math.cos(t) * r, 0.34 + Math.sin(t) * r, 0] as const;
      b.quad(p(u, 0.34), p(v, 0.34), p(v, 0.28), p(u, 0.28), "#22282a").quad(p(v, 0.34), p(u, 0.34), p(u, 0.28), p(v, 0.28), "#22282a");
    }
    b.box(0, 0.62, 0, 0.72, 0.045, 0.04, "#ffffff", { skip: "" }).box(-0.2, 0.34, 0, 0.04, 0.55, 0.04, "#ffffff", { skip: "" }).box(0.4, 0.34, 0, 0.04, 0.66, 0.04, "#ffffff", { skip: "" });
    b.box(-0.2, 0.9, 0, 0.24, 0.05, 0.13, "#2a2522", { skip: "" }).box(0.38, 1.0, 0, 0.05, 0.04, 0.5, "#2a2522", { skip: "" }).box(-0.55, 0.72, 0, 0.42, 0.03, 0.16, "#2a2522", { skip: "" });
  }),
  boat: () => shape((b) => {
    const [l, w, h] = [3.6, 1.15, 0.85];
    const rail = [[-l, -w], [-l, w], [l * 0.45, w], [l, 0], [l * 0.45, -w]] as const;
    rail.forEach((p, i) => {
      const q = rail[(i + 1) % rail.length]!;
      b.quad([p[0] * 0.94, -0.25, p[1] * 0.7], [q[0] * 0.94, -0.25, q[1] * 0.7], [q[0], h, q[1]], [p[0], h, p[1]], "#ffffff");
      b.quad([q[0], h, q[1]], [q[0], h - 0.4, q[1]], [p[0], h - 0.4, p[1]], [p[0], h, p[1]], "#8c7657");
    });
    b.quad([-l, h - 0.4, w], [l * 0.45, h - 0.4, w], [l * 0.45, h - 0.4, -w], [-l, h - 0.4, -w], "#b08d62");
    b.box(-1.3, h - 0.4, 0, 2.6, 1.15, 1.5, "#e9e0cc").box(-1.3, h + 0.75, 0, 2.9, 0.1, 1.75, "#5d3f33").box(0.02, h, 0, 0.03, 0.45, 1.1, "#33434c", { skip: "" });
  }),
  crate: () => shape((b) => b.box(0, 0, 0, 1.2, 0.9, 1.2, "#ffffff").box(0, 0.9, 0, 1.28, 0.07, 1.28, "#e8e0d0")),
  crane: () => shape((b) => {
    const c = "#c9a13a";
    for (const x of [-4, 4]) for (const z of [-3, 3]) b.box(x, 0, z, 0.7, 15, 0.7, c);
    b.box(0, 14, 3, 9, 1, 0.8, c).box(0, 14, -3, 9, 1, 0.8, c).box(4, 14, 0, 0.8, 1, 7, c).box(-4, 14, 0, 0.8, 1, 7, c);
    b.box(0, 15, 0, 6, 3.4, 5, "#e4ddcc").box(0, 18.4, 0, 6.4, 0.3, 5.4, "#4a4f51").box(0, 17, 12, 1.1, 1.3, 26, c, { skip: "" }).box(0, 18.3, -5, 2.6, 2.2, 3, "#6b6f70").cylinder(0, 18, 0, 0.3, 0.2, 9, c, 6);
    b.box(0, 8, 21, 0.08, 9, 0.08, "#2f3436", { skip: "" }).box(0, 6.8, 21, 2.4, 1.3, 1.6, "#7a5a3a", { skip: "" });
  }),
  sail: () => shape((b) => {
    b.box(0, -0.3, 0, 1.6, 1.1, 5.4, "#f2ece0", { skip: "" }).box(0, 0.8, 0, 0.1, 9, 0.1, "#cbb691").triangle([0.02, 1.6, -0.3], [0.02, 1.6, -2.9], [0.02, 9, -0.1], "#f7f1e4").triangle([-0.02, 1.6, -2.9], [-0.02, 1.6, -0.3], [-0.02, 9, -0.1], "#f7f1e4");
    b.triangle([0.02, 1.4, 2.7], [0.02, 1.4, 0.2], [0.02, 8, 0.1], "#d9805c").triangle([-0.02, 1.4, 0.2], [-0.02, 1.4, 2.7], [-0.02, 8, 0.1], "#d9805c");
  }),
  table: () => shape((b) => b.cylinder(0, 0, 0, 0.04, 0.04, 0.72, "#2f3a3b", 6).cylinder(0, 0.72, 0, 0.4, 0.4, 0.04, "#e6dcc6", 12)
    .box(0.62, 0.42, 0, 0.4, 0.05, 0.4, "#8f5a3c", { skip: "" }).box(0.8, 0.45, 0, 0.05, 0.42, 0.4, "#8f5a3c", { skip: "" }).box(0.62, 0, 0, 0.3, 0.42, 0.3, "#3a3330")
    .box(-0.62, 0.42, 0, 0.4, 0.05, 0.4, "#8f5a3c", { skip: "" }).box(-0.8, 0.45, 0, 0.05, 0.42, 0.4, "#8f5a3c", { skip: "" }).box(-0.62, 0, 0, 0.3, 0.42, 0.3, "#3a3330")),
  parasol: () => shape((b) => b.cylinder(0, 0, 0, 0.04, 0.04, 2.5, "#d9d0bd", 6).cylinder(0, 2.15, 0, 1.5, 0.05, 0.6, "#ffffff", 8)),
  fountain: () => shape((b) => b.cylinder(0, 0, 0, 3.4, 3.4, 0.5, "#c9bda6", 20).cylinder(0, 0.38, 0, 3.05, 3.05, 0.14, "#4d7480", 20).cylinder(0, 0.4, 0, 0.55, 0.4, 1.3, "#c9bda6", 10).cylinder(0, 1.7, 0, 0.5, 1.4, 0.35, "#c9bda6", 14).cylinder(0, 2.02, 0, 1.25, 1.25, 0.05, "#4d7480", 14).cylinder(0, 2.0, 0, 0.18, 0.1, 0.9, "#c9bda6", 8)),
} as const;
type Shape = keyof typeof SHAPES;

const BIKES = ["#a34a3a", "#2f4f5f", "#2c2f30", "#5d7a4a", "#c9a13a", "#d9d4c6"];
const HULLS = ["#2f4b57", "#7b3a2f", "#e4ddcc", "#3f5a45", "#23303a"];

export function furnish(plan: Plan): Record<Shape, Copy[]> {
  const out = Object.fromEntries(Object.keys(SHAPES).map((k) => [k, [] as Copy[]])) as unknown as Record<Shape, Copy[]>;
  const put = (kind: Shape, at: Point, more: Partial<Copy> = {}) => out[kind].push({ x: at[0], z: at[1], ...more });
  for (const bench of plan.benches) put("bench", bench.at, { heading: bench.heading });
  for (const cell of plan.cells) {
    const random = randomFor("street", cell.index);
    for (let i = 0; i < 4; i += 1) {
      const [a, b] = [cell.kerb[i]!, cell.kerb[(i + 1) % 4]!];
      const long = i % 2 === 0;
      if (cell.use === "canal" && long) continue; // the bridges have a parapet
      const along = unit(sub(b, a));
      const inward: Point = [-along[1], along[0]];
      const at = (t: number, d: number) => add(lerp(a, b, t), scale(inward, d));
      for (const t of long ? [0.1, 0.5, 0.9] : [0.14, 0.5, 0.86]) put("lamp", at(t, 0.55));
      if (cell.use === "canal") {
        for (let t = 0.12; t < 0.9; t += 0.095) put("bollard", at(t, 3.1));
        for (const t of [0.3, 0.62]) if (random() < 0.8) {
          const middle = at(t, 5.6);
          put("boat", middle, { y: WATER_Y + 0.05, heading: heading(along) + Math.PI / 2, colour: HULLS[Math.floor(random() * HULLS.length)]!, scale: 0.8 + random() * 0.35 });
        }
        continue;
      }
      if (long) {
        put("bin", at(0.335, 0.6));
        for (const t of [0.26, 0.55, 0.74]) {
          if (random() < 0.45) continue;
          const n = 2 + Math.floor(random() * 5);
          for (let k = 0; k < n; k += 1) put("bike", add(at(t, 1.05), scale(along, k * 0.55)), { heading: heading(along), colour: BIKES[Math.floor(random() * BIKES.length)]!, scale: 0.95 + random() * 0.1 });
        }
      }
    }
    if (cell.use === "square") {
      put("fountain", middleOf(cell, 0.5, 0.72));
      for (const u of [0.12, 0.2, 0.28, 0.72, 0.8, 0.88]) for (const v of [0.53, 0.62]) {
        const at = middleOf(cell, u, v);
        put("table", at, { heading: random() * 3 });
        if (v === 0.53) put("parasol", add(at, [0.4, 0.8]), { colour: random() < 0.5 ? "#e8dcc0" : "#b9583f" });
      }
      for (const u of [0.02, 0.35, 0.65, 0.98]) put("lamp", middleOf(cell, u, 0.96));
    }
    if (cell.use === "park") for (const [u, v] of [[0.35, 0.5], [0.65, 0.5], [0.5, 0.2], [0.5, 0.8]] as const) put("lamp", middleOf(cell, u, v));
  }
  // The harbour: cranes and cargo by the industrial quarter, sails further out.
  const quay = rim(plan).filter((p) => p.side === "south");
  const random = randomFor("harbour");
  const industry = plan.districts.find((d) => d.key === "ironvale")?.centre;
  const berths = industry ? [...quay].sort((a, b) => dist(a.at, industry) - dist(b.at, industry)).slice(0, 3) : [];
  berths.forEach((p, i) => {
    const at = add(p.at, scale(p.out, 9.6));
    if (i < 2) put("crane", at, { heading: heading(p.out) });
    for (let k = 0; k < 12; k += 1) {
      const spot = add(add(p.at, scale(p.out, 8 + random() * 5)), [12 + random() * 24, 0]);
      put("crate", spot, { y: random() < 0.3 ? 0.97 : 0, heading: random() * 0.3, scale: 1 + random() * 0.5, colour: ["#a9824f", "#5f7480", "#8f4b38", "#7d8a6a"][k % 4]! });
    }
  });
  for (let i = 0; i < 9; i += 1) put("sail", [plan.bounds.west + random() * (plan.bounds.east - plan.bounds.west), plan.bounds.south + 60 + random() * 260], { y: WATER_Y, heading: random() * 6.28, scale: 0.9 + random() * 0.5 });
  return out;
}

export function Furniture({ plan }: { plan: Plan }) {
  const placed = useMemo(() => furnish(plan), [plan]);
  const shapes = useMemo(() => Object.fromEntries((Object.keys(SHAPES) as Shape[]).map((k) => [k, SHAPES[k]()])) as unknown as Record<Shape, ReturnType<Builder["build"]>>, []);
  useEffect(() => () => Object.values(shapes).forEach((g) => g.dispose()), [shapes]);
  return (
    <group>
      {(Object.keys(SHAPES) as Shape[]).map((k) => <Copies key={k} of={placed[k]} geometry={shapes[k]} material={solid} castShadow={k !== "bollard" && k !== "bin"} />)}
      <Pools of={placed.lamp} />
      <Turbines plan={plan} />
    </group>
  );
}

/** Light on the ground under every street lamp. Hundreds of real lights would be too slow. */
function Pools({ of }: { of: readonly Copy[] }) {
  const material = useMemo(() => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 128;
    const c = canvas.getContext("2d");
    if (c) {
      const g = c.createRadialGradient(64, 64, 2, 64, 64, 63);
      g.addColorStop(0, "rgba(255,196,120,0.75)");
      g.addColorStop(0.35, "rgba(255,170,90,0.28)");
      g.addColorStop(1, "rgba(255,150,70,0)");
      c.fillStyle = g;
      c.fillRect(0, 0, 128, 128);
    }
    const map = new CanvasTexture(canvas);
    map.colorSpace = SRGBColorSpace;
    return new MeshBasicMaterial({ map, transparent: true, blending: AdditiveBlending, depthWrite: false, fog: false, opacity: 0 });
  }, []);
  const geometry = useMemo(() => new PlaneGeometry(13, 13).rotateX(-Math.PI / 2), []);
  const spots = useMemo(() => of.map(({ x, z }) => ({ x, z, y: 0.05 })), [of]);
  const group = useRef<Group>(null);
  useEffect(() => () => {
    material.map?.dispose();
    material.dispose();
    geometry.dispose();
  }, [material, geometry]);
  useFrame(() => {
    const on = night.lit.value[3] * night.dark.value;
    // eslint-disable-next-line react-hooks/immutability -- a material is changed per frame on purpose
    material.opacity = 0.5 * on;
    if (group.current) group.current.visible = on > 0.01;
  });
  return <group ref={group}><Copies of={spots} geometry={geometry} material={material} castShadow={false} receiveShadow={false} /></group>;
}

/** Northreach makes the country's energy: wind turbines on the hills behind it. */
function Turbines({ plan }: { plan: Plan }) {
  const group = useRef<Group>(null);
  const [mast, blades] = useMemo(() => [
    shape((b) => b.cylinder(0, 0, 0, 1.3, 0.7, 46, "#eceae3", 12).box(0, 46, 0.6, 2, 2, 4.4, "#eceae3", { skip: "" })),
    shape((b) => {
      b.cylinder(0, -0.1, 0, 0.9, 0.9, 0.2, "#dcd9d0", 10);
      for (let i = 0; i < 3; i += 1) {
        const a = (i / 3) * 2 * Math.PI;
        const p = (r: number, w: number) => [Math.sin(a) * r + Math.cos(a) * w, Math.cos(a) * r - Math.sin(a) * w, 0] as const;
        b.quad(p(0.5, -0.9), p(0.5, 0.9), p(21, 0.16), p(21, -0.1), "#f3f1ea").quad(p(0.5, 0.9), p(0.5, -0.9), p(21, -0.1), p(21, 0.16), "#dcd9d0");
      }
    }),
  ], []);
  const spots = useMemo(() => {
    const { west, north, east } = plan.bounds;
    return Array.from({ length: 5 }, (_, i) => {
      const x = west + (east - west) * (0.02 + i * 0.105);
      const z = north - 150 - (i % 2) * 55;
      return [x, landHeight(plan, x, z) - 1, z] as const;
    });
  }, [plan]);
  useEffect(() => () => {
    mast.dispose();
    blades.dispose();
  }, [mast, blades]);
  useFrame(({ clock }) => {
    group.current?.children.forEach((c, i) => {
      const rotor = c.children[1];
      if (rotor) rotor.rotation.z = -clock.elapsedTime * (0.75 + i * 0.06) - i;
    });
  });
  return (
    <group ref={group}>
      {spots.map((p, i) => (
        <group key={i} position={[p[0], p[1], p[2]]} rotation-y={0.35}>
          <mesh geometry={mast} material={solid} raycast={() => null} />
          <mesh geometry={blades} material={solid} position={[0, 47, 3]} raycast={() => null} />
        </group>
      ))}
    </group>
  );
}
