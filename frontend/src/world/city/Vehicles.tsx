import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import { Color, InstancedMesh, MeshStandardMaterial, Object3D, SphereGeometry } from "three";
import { hourOf, type WorldClock } from "../clock.ts";
import { signature } from "../contract.ts";
import type { PeopleState } from "../data.ts";
import { lengthOf, randomFor } from "../layout/geometry.ts";
import type { City } from "../layout/map.ts";
import { poseOf } from "../poses.ts";
import { actions, useView } from "../store.ts";
import { Builder } from "./builder.ts";
import { ROAD_Y } from "./ground.ts";
import { solid } from "./materials.ts";
import { along, commuting, vanAt, vansOf } from "./vehicles.ts";

function wheels(b: Builder, front: number, rear: number, half: number) {
  for (const z of [front, rear]) for (const s of [-1, 1]) {
    for (let i = 0; i < 10; i += 1) {
      const [u, v] = [(i / 10) * 2 * Math.PI, ((i + 1) / 10) * 2 * Math.PI];
      const p = (t: number, x: number, r = 0.34) => [x, 0.34 + Math.cos(t) * r, z + Math.sin(t) * r] as const;
      const out = s * half;
      b.quad(p(u, out - s * 0.2), p(v, out - s * 0.2), p(v, out), p(u, out), "#1d2022").quad(p(v, out - s * 0.2), p(u, out - s * 0.2), p(u, out), p(v, out), "#1d2022");
      const face = (x: number, r: number, colour: string) => (s > 0 ? b.triangle([x, 0.34, z], p(u, x, r), p(v, x, r), colour) : b.triangle([x, 0.34, z], p(v, x, r), p(u, x, r), colour));
      face(out, 0.34, "#1d2022");
      face(out + s * 0.01, 0.2, "#8d9396");
    }
  }
}

/** White parts take the colour of the instance. */
const CAR = () => {
  const b = new Builder().at([0, 0], 0);
  b.box(0, 0.3, 0, 1.72, 0.62, 4.1, "#ffffff", { skip: "" });
  const [w, t] = [0.8, 0.66];
  // Cabin with slanted windows
  b.quad([-w, 0.92, 1.0], [w, 0.92, 1.0], [t, 1.44, 0.35], [-t, 1.44, 0.35], "#2d3a41").quad([w, 0.92, -1.75], [-w, 0.92, -1.75], [-t, 1.44, -1.25], [t, 1.44, -1.25], "#2d3a41");
  b.quad([w, 0.92, 1.0], [w, 0.92, -1.75], [t, 1.44, -1.25], [t, 1.44, 0.35], "#2d3a41").quad([-w, 0.92, -1.75], [-w, 0.92, 1.0], [-t, 1.44, 0.35], [-t, 1.44, -1.25], "#2d3a41");
  b.quad([-t, 1.445, 0.35], [t, 1.445, 0.35], [t, 1.445, -1.25], [-t, 1.445, -1.25], "#ffffff");
  for (const s of [-1, 1]) b.box(s * 0.6, 0.62, 2.05, 0.34, 0.16, 0.05, "#fff3d8", { lamp: "street", skip: "b" }).box(s * 0.62, 0.62, -2.05, 0.3, 0.14, 0.05, "#b3261e", { skip: "" });
  wheels(b, 1.25, -1.3, 0.88);
  return b.build();
};
const VAN = () => {
  const b = new Builder().at([0, 0], 0);
  b.box(0, 0.38, -0.7, 2, 1.95, 3.9, "#ffffff", { skip: "" }).box(0, 0.38, 1.75, 1.9, 0.75, 1.5, "#ffffff", { skip: "" });
  b.quad([-0.95, 1.13, 2.5], [0.95, 1.13, 2.5], [0.88, 2.0, 1.75], [-0.88, 2.0, 1.75], "#2d3a41").quad([-0.88, 2.0, 1.75], [0.88, 2.0, 1.75], [0.88, 2.0, 1.2], [-0.88, 2.0, 1.2], "#ffffff");
  b.quad([0.95, 1.13, 2.5], [0.95, 1.13, 1.2], [0.88, 2.0, 1.2], [0.88, 2.0, 1.75], "#2d3a41").quad([-0.95, 1.13, 1.2], [-0.95, 1.13, 2.5], [-0.88, 2.0, 1.75], [-0.88, 2.0, 1.2], "#2d3a41");
  b.box(0, 1.1, -0.7, 2.03, 0.28, 3.92, "#f1ece0", { skip: "tu" });
  for (const s of [-1, 1]) b.box(s * 0.68, 0.68, 2.5, 0.34, 0.18, 0.05, "#fff3d8", { lamp: "street", skip: "b" }).box(s * 0.8, 0.7, -2.66, 0.24, 0.3, 0.05, "#b3261e", { skip: "" });
  wheels(b, 1.75, -1.75, 0.98);
  return b.build();
};

const PAINT = ["#c9cdcb", "#3c4448", "#8b9aa0", "#5a6f7d", "#a59a86", "#6d4a42", "#e4e1d8", "#46594d"];
const MAX_VANS = 64;
const o = new Object3D();
const c = new Color();

function put(mesh: InstancedMesh, i: number, x: number, z: number, heading: number, y = ROAD_Y) {
  o.position.set(x, y, z);
  o.rotation.set(0, heading, 0);
  o.scale.setScalar(1);
  o.updateMatrix();
  mesh.setMatrixAt(i, o.matrix);
}
const finish = (mesh: InstancedMesh, count: number) => {
  mesh.count = count;
  mesh.instanceMatrix.needsUpdate = true;
  if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
};

export function Vehicles({ state, city, clock }: { state: PeopleState; city: City; clock: WorldClock }) {
  const shapes = useMemo(() => ({ car: CAR(), van: VAN() }), []);
  useEffect(() => () => {
    shapes.car.dispose();
    shapes.van.dispose();
  }, [shapes]);
  const vans = useMemo(() => vansOf(state.city, city), [state.city, city]);
  const colours = useMemo(() => new Map(state.city.companies.map((company) => [company.id, signature(company.ceo_name)])), [state.city.companies]);
  const vanMesh = useRef<InstancedMesh>(null);
  const rideMesh = useRef<InstancedMesh>(null);
  const shown = useRef<number[]>([]);
  const selected = useView((v) => (v.selected?.type === "delivery" ? v.selected.id : null));

  useFrame(() => {
    const time = clock.read();
    const mesh = vanMesh.current;
    if (mesh) {
      let n = 0;
      for (const van of vans) {
        const at = vanAt(van, time);
        if (!at || n >= MAX_VANS) continue;
        put(mesh, n, at.x, at.z, at.heading);
        mesh.setColorAt(n, c.set(selected === van.delivery.id ? "#ffc04a" : colours.get(van.delivery.company_id) ?? "#c9cdcb"));
        shown.current[n] = van.delivery.id;
        n += 1;
      }
      finish(mesh, n);
      if (n) mesh.computeBoundingSphere();
    }
    const rides = rideMesh.current;
    if (rides) {
      let n = 0;
      for (const ceo of state.city.ceos) {
        const pose = poseOf(`ceo:${ceo.id}`);
        if (pose?.state !== "ride") continue;
        put(rides, n, pose.x, pose.z, pose.heading);
        rides.setColorAt(n, c.set(signature(ceo.name)));
        n += 1;
      }
      finish(rides, n);
    }
  });
  return (
    <group>
      <instancedMesh
        ref={vanMesh} args={[shapes.van, solid, MAX_VANS]} castShadow receiveShadow frustumCulled={false}
        onClick={(e) => {
          const id = e.instanceId === undefined ? undefined : shown.current[e.instanceId];
          if (id === undefined || e.delta > 5) return;
          e.stopPropagation();
          actions.select({ type: "delivery", id });
        }}
      />
      <instancedMesh ref={rideMesh} args={[shapes.car, solid, 12]} castShadow receiveShadow frustumCulled={false} raycast={() => null} />
      <Traffic state={state} city={city} clock={clock} shape={shapes.car} />
      <Smoke state={state} city={city} clock={clock} />
    </group>
  );
}

/** Nameless cars. How many drive follows how many residents are on their way; they stand for nobody in particular. */
function Traffic({ state, city, clock, shape }: { state: PeopleState; city: City; clock: WorldClock; shape: ReturnType<typeof CAR> }) {
  const mesh = useRef<InstancedMesh>(null);
  const loops = useMemo(() => {
    const doors = city.plan.lots.filter((l) => l.kind !== "garden").map((l) => l.key);
    const count = Math.min(90, Math.max(12, Math.round(city.plan.cells.length * 1.1)));
    return Array.from({ length: count }, (_, i) => {
      const random = randomFor("traffic", i);
      const stops = Array.from({ length: 5 }, () => doors[Math.floor(random() * doors.length)]!);
      const legs = stops.map((s, k) => {
        const points = city.drive(s, stops[(k + 1) % stops.length]!) ?? [];
        return { points, length: lengthOf(points) };
      }).filter((l) => l.length > 20);
      return { legs, total: legs.reduce((sum, l) => sum + l.length, 0), offset: random(), pace: 6.5 + random() * 2.5, colour: PAINT[Math.floor(random() * PAINT.length)]! };
    }).filter((l) => l.legs.length);
  }, [city]);
  const run = useRef({ travelled: 0, wanted: 0 });
  useEffect(() => {
    loops.forEach((l, i) => mesh.current?.setColorAt(i, c.set(l.colour)));
  }, [loops]);
  useFrame((_, delta) => {
    const m = mesh.current;
    if (!m) return;
    const r = run.current;
    if (clock.rate() > 0) r.travelled += Math.min(delta, 0.1);
    const share = 0.1 + commuting(state.residents, hourOf(clock.read())) * 3;
    r.wanted += (Math.min(1, share) * loops.length - r.wanted) * Math.min(1, delta * 0.5);
    const n = Math.max(1, Math.round(r.wanted));
    for (let i = 0; i < Math.min(n, loops.length); i += 1) {
      const loop = loops[i]!;
      let metres = (loop.offset * loop.total + r.travelled * loop.pace) % loop.total;
      let leg = loop.legs[0]!;
      for (leg of loop.legs) {
        if (metres <= leg.length) break;
        metres -= leg.length;
      }
      const at = along(leg.points, metres);
      put(m, i, at.x, at.z, at.heading);
    }
    finish(m, Math.min(n, loops.length));
  });
  return <instancedMesh key={loops.length} ref={mesh} args={[shape, solid, loops.length]} castShadow receiveShadow frustumCulled={false} raycast={() => null} />;
}

/** Smoke above a factory on a day its company really produced something, during the production shift. */
function Smoke({ state, city, clock }: { state: PeopleState; city: City; clock: WorldClock }) {
  const mesh = useRef<InstancedMesh>(null);
  const [shape, material] = useMemo(() => [new SphereGeometry(1, 10, 8), new MeshStandardMaterial({ color: "#e9e6df", transparent: true, opacity: 0.34, depthWrite: false, roughness: 1 })], []);
  useEffect(() => () => {
    shape.dispose();
    material.dispose();
  }, [shape, material]);
  const chimneys = useMemo(() => {
    const active = new Set(state.city.companies.filter((x) => x.produced_today > 0).map((x) => x.id));
    return state.city.properties.filter((p) => p.kind === "factory" && p.company_id !== null && active.has(p.company_id)).slice(0, 24).flatMap((p) => {
      const lot = city.plan.lots.find((l) => l.key === `property:${p.id}`);
      if (!lot) return [];
      const [x, z] = [lot.width * 0.36, -lot.depth + 2.2];
      return [[lot.front[0] + x * Math.cos(lot.heading) + z * Math.sin(lot.heading), lot.front[1] - x * Math.sin(lot.heading) + z * Math.cos(lot.heading)] as const];
    });
  }, [state.city, city]);
  const PUFFS = 9;
  useFrame(({ clock: real }) => {
    const m = mesh.current;
    if (!m) return;
    const hour = hourOf(clock.read());
    const on = hour >= 6 && hour < 15;
    let n = 0;
    if (on) chimneys.forEach(([x, z], k) => {
      for (let i = 0; i < PUFFS; i += 1) {
        const t = (real.elapsedTime * 0.11 + i / PUFFS + k * 0.37) % 1;
        o.position.set(x + t * 9 + Math.sin(i * 5 + k) * t, 21.6 + t * 13, z + t * 3);
        o.rotation.set(0, i, 0);
        o.scale.setScalar((0.7 + t * 3) * Math.min(1, (1 - t) * 3));
        o.updateMatrix();
        m.setMatrixAt(n++, o.matrix);
      }
    });
    m.count = n;
    m.instanceMatrix.needsUpdate = true;
  });
  return <instancedMesh ref={mesh} args={[shape, material, 24 * PUFFS]} frustumCulled={false} raycast={() => null} />;
}
