import { useFrame } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import { BoxGeometry, MeshStandardMaterial, Object3D, type Group, type InstancedMesh, type Mesh } from "three";
import type { WorldClock } from "../clock.ts";
import type { CityState } from "../data.ts";
import { dist } from "../layout/geometry.ts";
import type { City } from "../layout/map.ts";
import { FLOOR, type Cell, type Lot, type Plan } from "../layout/plan.ts";
import { actions, useView } from "../store.ts";
import { Builder } from "./builder.ts";
import {
  drawArcade, drawCivic, drawGarden, drawHall, drawHome, drawOutlet, drawStudio, NOBODY, type BlockMeshes, type Ends, type Sign, type Tenant,
} from "./buildings.ts";
import { glass, pane, solid } from "./materials.ts";
import { drawSigns } from "./signs.ts";
import { tenantsOf } from "./tenants.ts";

/** Beyond this distance shelves, glazing bars and planters are not drawn. */
const NEAR = 190;

export function drawBlock(cell: Cell, lots: readonly Lot[], tenants: ReadonlyMap<string, Tenant>, brands: readonly string[]): BlockMeshes {
  const m: BlockMeshes = { solid: new Builder(), glass: new Builder(), pane: new Builder(), near: new Builder(), signs: [] };
  for (const lot of lots) {
    const tenant = tenants.get(lot.key) ?? NOBODY;
    // Local +x is to the left when looking out of the front door.
    const reach = lot.width / 2 + 1;
    const corner = (s: number) => [lot.front[0] + Math.cos(lot.heading) * s * reach, lot.front[1] - Math.sin(lot.heading) * s * reach] as const;
    const open = (s: number) => cell.build.some((p) => dist(p, corner(s)) < 2) || !lots.some((o) => o !== lot && o.kind !== "garden" && dist(o.front, corner(s)) < o.width / 2 + 0.6);
    const ends: Ends = { left: open(1), right: open(-1) };
    if (lot.kind === "home") drawHome(m, lot, ends);
    else if (lot.kind === "studio") drawStudio(m, lot, tenant, ends);
    else if (lot.kind === "outlet") drawOutlet(m, lot, tenant, ends);
    else if (lot.kind === "arcade") drawArcade(m, lot, brands, ends);
    else if (lot.kind === "bank") drawCivic(m, lot, "Bank of Novara", false, false);
    else if (lot.kind === "city_hall") drawCivic(m, lot, "City Hall", true, true);
    else if (lot.kind === "garden") drawGarden(m, lot);
    else drawHall(m, lot, tenant, ends);
  }
  return m;
}

function Block({ cell, lots, tenants, brands, version, onSigns }: {
  cell: Cell; lots: readonly Lot[]; tenants: ReadonlyMap<string, Tenant>; brands: readonly string[]; version: string;
  onSigns: (cell: number, signs: readonly Sign[]) => void;
}) {
  const near = useRef<Mesh>(null);
  const drawn = useMemo(() => {
    const m = drawBlock(cell, lots, tenants, brands);
    return { solid: m.solid.build(), glass: m.glass.build(), pane: m.pane.empty ? null : m.pane.build(), near: m.near.build(), signs: m.signs };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `version` says everything about the tenants that can be seen
  }, [cell, lots, version, brands]);
  useEffect(() => {
    onSigns(cell.index, drawn.signs);
    return () => {
      for (const g of [drawn.solid, drawn.glass, drawn.pane, drawn.near]) g?.dispose();
    };
  }, [drawn, cell, onSigns]);
  useFrame(({ camera }) => {
    if (near.current) near.current.visible = Math.hypot(camera.position.x - cell.centre[0], camera.position.y, camera.position.z - cell.centre[1]) < NEAR;
  });
  return (
    <>
      <mesh geometry={drawn.solid} material={solid} castShadow receiveShadow raycast={() => null} />
      <mesh geometry={drawn.glass} material={glass} receiveShadow raycast={() => null} />
      <mesh ref={near} geometry={drawn.near} material={solid} receiveShadow raycast={() => null} />
      {drawn.pane && <mesh geometry={drawn.pane} material={pane} raycast={() => null} />}
    </>
  );
}

function Signs({ source }: { source: { signs: Map<number, readonly Sign[]>; dirty: boolean } }) {
  const mesh = useRef<Mesh>(null);
  const material = useMemo(() => new MeshStandardMaterial({ roughness: 0.7, emissiveIntensity: 0.55 }), []);
  useFrame(() => {
    if (!source.dirty || !mesh.current) return;
    source.dirty = false;
    const { geometry, texture } = drawSigns([...source.signs.values()].flat());
    mesh.current.geometry.dispose();
    material.map?.dispose();
    mesh.current.geometry = geometry;
    material.map = material.emissiveMap = texture;
    material.emissive.set("#ffffff");
    material.needsUpdate = true;
  });
  useEffect(() => {
    // The first drawing may have used a fallback typeface.
    void document.fonts?.load("700 40px \"Archivo Variable\"").then(() => (source.dirty = true));
    return () => {
      material.map?.dispose();
      material.dispose();
    };
  }, [material, source]);
  return <mesh ref={mesh} material={material} frustumCulled={false} raycast={() => null} />;
}

/** Invisible boxes that catch the pointer: one test per building instead of one per triangle. */
function Hitboxes({ plan }: { plan: Plan }) {
  const lots = useMemo(() => plan.lots.filter((l) => l.kind !== "garden"), [plan]);
  const box = useRef<InstancedMesh>(null);
  useEffect(() => {
    const o = new Object3D();
    lots.forEach((lot, i) => {
      const h = lot.floors * FLOOR + (lot.kind === "city_hall" ? 14 : lot.kind === "home" ? 3 : 5);
      o.position.set(lot.front[0] - Math.sin(lot.heading) * (lot.depth / 2), h / 2, lot.front[1] - Math.cos(lot.heading) * (lot.depth / 2));
      o.rotation.y = lot.heading;
      o.scale.set(lot.width, h, lot.depth);
      o.updateMatrix();
      box.current?.setMatrixAt(i, o.matrix);
    });
    box.current?.computeBoundingSphere();
  }, [lots]);
  const at = (index: number | undefined) => (index === undefined ? null : lots[index]?.key ?? null);
  return (
    <instancedMesh
      ref={box} args={[undefined, undefined, lots.length]}
      onClick={(e) => {
        if (e.delta > 5) return;
        e.stopPropagation();
        const id = at(e.instanceId);
        if (id) actions.select({ type: "place", id });
      }}
      onPointerMove={(e) => {
        if (e.buttons) return;
        const id = at(e.instanceId);
        actions.hover(id ? { type: "place", id } : null);
      }}
      onPointerOut={() => actions.hover(null)}
    >
      <boxGeometry />
      <meshBasicMaterial colorWrite={false} depthWrite={false} />
    </instancedMesh>
  );
}

/** An amber line on the ground around the building that is selected or under the pointer. */
function Outline({ plan, which }: { plan: Plan; which: "selected" | "hovered" }) {
  const chosen = useView((v) => v[which]);
  const id = chosen?.type === "place" ? chosen.id : null;
  const mesh = useRef<Mesh>(null);
  const place = id ? plan.places.get(id) : null;
  // A resident's home is part of a shared building.
  const lot = place && plan.lots.find((l) => l.key === id || (l.cell === place.cell && Math.hypot(l.front[0] - place.door.at[0], l.front[1] - place.door.at[1]) < 1));
  const geometry = useMemo(() => {
    if (!lot) return null;
    const b = new Builder().at(lot.front, lot.heading);
    const [w, d, t] = [lot.width + 0.5, lot.depth + 0.5, which === "selected" ? 0.34 : 0.18];
    b.box(0, 0, 0.35, w + t, 0.24, t, "#f0b23e").box(0, 0, -d, w + t, 0.24, t, "#f0b23e");
    b.box(w / 2, 0, 0.35 - d / 2, t, 0.24, d, "#f0b23e").box(-w / 2, 0, 0.35 - d / 2, t, 0.24, d, "#f0b23e");
    return b.build();
  }, [lot, which]);
  useEffect(() => () => geometry?.dispose(), [geometry]);
  if (!geometry) return null;
  return <mesh ref={mesh} geometry={geometry} raycast={() => null}><meshBasicMaterial color={which === "selected" ? "#ffc04a" : "#c9a25a"} toneMapped={false} /></mesh>;
}

/** The clock on the city hall shows the time of the simulation. */
function TowerClock({ lot, clock }: { lot: Lot; clock: WorldClock }) {
  const group = useRef<Group>(null);
  const hand = useMemo(() => new BoxGeometry(1, 1, 0.05).translate(0, 0.42, 0), []);
  useEffect(() => () => hand.dispose(), [hand]);
  useFrame(() => {
    const hour = clock.read() % 24;
    group.current?.children.forEach((face) => {
      const [short, long] = face.children;
      if (short) short.rotation.z = (-hour / 12) * 2 * Math.PI;
      if (long) long.rotation.z = -hour * 2 * Math.PI;
    });
  });
  const back = lot.depth * 0.42;
  return (
    <group
      ref={group} rotation-y={lot.heading}
      position={[lot.front[0] - Math.sin(lot.heading) * back, 3 * FLOOR + 1 + 10, lot.front[1] - Math.cos(lot.heading) * back]}
    >
      {[0, 1, 2, 3].map((i) => (
        <group key={i} rotation-y={(i * Math.PI) / 2}>
          {[[0.16, 1.05], [0.1, 1.5]].map(([w, h], k) => (
            <mesh key={k} geometry={hand} position={[0, 0, 2.8]} scale={[w!, h!, 1]} raycast={() => null}><meshStandardMaterial color="#2b2622" /></mesh>
          ))}
        </group>
      ))}
    </group>
  );
}

export function Buildings({ state, city, clock }: { state: CityState; city: City; clock: WorldClock }) {
  const { plan } = city;
  const hall = plan.lots.find((l) => l.kind === "city_hall");
  const tenants = useMemo(() => tenantsOf(state), [state]);
  const blocks = useMemo(() => plan.cells
    .map((cell) => ({ cell, lots: plan.lots.filter((l) => l.cell === cell.index) }))
    .filter((b) => b.lots.length > 0), [plan]);
  const names = state.brands.map((b) => b.name).join("|");
  const brands = useMemo(() => {
    // Every hall shows its own part of the brands, so together they show them all.
    const all = names.split("|");
    return plan.districts.map((d, i) => ({ regionId: d.regionId, names: Array.from({ length: 8 }, (_, k) => all[(i * 6 + k) % Math.max(1, all.length)] ?? "") }));
  }, [names, plan]);
  const none = useMemo<string[]>(() => [], []);
  const source = useMemo(() => ({ signs: new Map<number, readonly Sign[]>(), dirty: true }), []);
  const onSigns = useMemo(() => (cell: number, signs: readonly Sign[]) => {
    source.signs.set(cell, signs);
    source.dirty = true;
  }, [source]);
  return (
    <group>
      {blocks.map(({ cell, lots }) => (
        <Block
          key={cell.index} cell={cell} lots={lots} tenants={tenants} onSigns={onSigns}
          brands={cell.use === "square" ? brands.find((b) => b.regionId === cell.regionId)?.names ?? none : none}
          version={JSON.stringify(lots.map((l) => tenants.get(l.key) ?? 0))}
        />
      ))}
      {hall && <TowerClock lot={hall} clock={clock} />}
      <Signs source={source} />
      <Hitboxes plan={plan} />
      <Outline plan={plan} which="hovered" />
      <Outline plan={plan} which="selected" />
    </group>
  );
}
