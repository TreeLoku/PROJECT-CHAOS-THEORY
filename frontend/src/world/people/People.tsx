import { useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import {
  type Camera, CanvasTexture, Group, MathUtils, Mesh, MeshBasicMaterial, Object3D, Raycaster, RingGeometry, Sprite, SpriteMaterial, SRGBColorSpace, Vector3, type Intersection, type Quaternion,
} from "three";
import type { Selection } from "../contract.ts";
import type { WorldClock } from "../clock.ts";
import type { PeopleState } from "../data.ts";
import type { City } from "../layout/map.ts";
import { actions, getView, type View } from "../store.ts";
import { Character } from "./character.ts";
import { costumeOf, Crowd, STRIDE, type Costume, type CrowdAct } from "./crowd.ts";
import { CEO_LOOKS, ceoColor, type Look } from "./looks.ts";
import { poseOf, strideLength, type Act } from "./poses.ts";
import { Passers } from "./passers.ts";
import { Frame, solve } from "./rig.ts";
import { measureStrides, Stage, stage, type Person } from "./stage.ts";

/** A founder who joins the world later gets an ordinary look with an own colour. */
const STRANGER: Look = { ...CEO_LOOKS.Ethan! };

const RUNNING = 2.5;
const heightOf = (p: Person) => (p.kind === "ceo" ? (CEO_LOOKS[stage.ceo(p.id)?.name ?? ""] ?? STRANGER).build.height : 1);
measureStrides((p) => (p.kind === "ceo" ? strideLength(p.speed, p.manner) * heightOf(p) : p.speed > RUNNING ? STRIDE.run : STRIDE.walk));

const CROWD_ACTS: Partial<Record<Act, CrowdAct>> = { walk: "walk", talk: "talk", listen: "listen", phone: "phone", sit: "sit", work: "work" };

function nameTag(name: string, color: string): Sprite {
  const canvas = document.createElement("canvas");
  [canvas.width, canvas.height] = [512, 128];
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  const draw = () => {
    const c = canvas.getContext("2d");
    if (!c) return;
    c.clearRect(0, 0, 512, 128);
    c.font = "600 46px 'Archivo Variable', system-ui, sans-serif";
    const width = c.measureText(name).width + 74;
    const left = (512 - width) / 2;
    c.fillStyle = "rgba(13, 17, 20, 0.86)";
    c.fillRect(left, 14, width, 70);
    c.fillStyle = color;
    c.fillRect(left, 14, 12, 70);
    c.beginPath();
    c.moveTo(238, 84);
    c.lineTo(274, 84);
    c.lineTo(256, 108);
    c.fillStyle = "rgba(13, 17, 20, 0.86)";
    c.fill();
    c.fillStyle = "#e9e4d8";
    c.textBaseline = "middle";
    c.fillText(name, left + 42, 51);
    texture.needsUpdate = true;
  };
  draw();
  void document.fonts?.ready.then(draw);
  const sprite = new Sprite(new SpriteMaterial({ map: texture, depthTest: false, depthWrite: false, transparent: true, sizeAttenuation: false, toneMapped: false, fog: false }));
  sprite.center.set(0.5, 0.16);
  sprite.renderOrder = 20;
  sprite.raycast = () => undefined;
  return sprite;
}

interface Founder {
  person: Person;
  character: Character;
  tag: Sprite;
  /** What is on screen now, and what was there when the act changed. */
  shown: Frame;
  goal: Frame;
  from: Frame;
  act: Act;
}

const world = new Vector3();
const feet = new Vector3();
const near = new Vector3();
const SMOOTH = 14;

/** Everything about people that lives in the scene, kept out of React so that a frame costs no rendering. */
class Cast {
  readonly root = new Group();
  readonly picker: Object3D;
  private readonly crowd: Crowd;
  private readonly passers: Passers;
  private readonly founders = new Map<string, Founder>();
  private readonly costumes = new Map<string, Costume>();
  private readonly tags: { tag: Sprite; x: number; y: number; high: number }[] = [];
  private readonly selectedRing = ring("#f0b23e", 0.95);
  private readonly hoverRing = ring("#e9e4d8", 0.6);

  constructor(residents: number, city: City) {
    this.crowd = new Crowd(Math.max(64, residents + 160));
    this.passers = new Passers(city);
    this.root.add(...this.crowd.meshes, this.selectedRing, this.hoverRing);
    this.picker = new Object3D();
    this.picker.raycast = (raycaster, hits) => this.pick(raycaster, hits);
  }

  private founder(person: Person): Founder {
    let f = this.founders.get(person.key);
    if (!f) {
      const name = stage.ceo(person.id)?.name ?? "";
      const character = new Character(CEO_LOOKS[name] ?? STRANGER);
      f = { person, character, tag: nameTag(name, ceoColor(name)), shown: new Frame(), goal: new Frame(), from: new Frame(), act: person.act };
      this.root.add(character.mesh, f.tag);
      this.founders.set(person.key, f);
    }
    f.person = person;
    return f;
  }

  private costume(p: Person): Costume {
    let costume = this.costumes.get(p.key);
    if (!costume) {
      const r = stage.resident(p.id);
      this.costumes.set(p.key, (costume = costumeOf(p.id, r ? { segment: r.segment, role: r.role } : {})));
    }
    return costume;
  }

  frame(clock: WorldClock, dt: number, camera: Camera) {
    const time = clock.read();
    stage.update(time, dt);
    const view = getView();
    const eye = camera.getWorldPosition(world);
    this.crowd.begin();
    let selected: Person | null = null;
    let hovered: Person | null = null;
    for (const p of stage.people.values()) {
      if (view.selected?.type === p.kind && view.selected.id === p.id) selected = p;
      if (view.hovered?.type === p.kind && view.hovered.id === p.id) hovered = p;
      if (p.kind === "ceo") this.showFounder(this.founder(p), dt, eye, view, view.selected?.type === "ceo" && view.selected.id === p.id);
      else if (p.placed && (p.state === "walk" || p.state === "still")) {
        const act: CrowdAct = p.act === "walk" && p.speed > RUNNING ? "run" : (CROWD_ACTS[p.act] ?? "stand");
        this.crowd.add({
          x: p.x, z: p.z, heading: p.heading, act, moment: act === "walk" || act === "run" ? p.strides : p.since + p.seed, costume: this.costume(p),
          before: CROWD_ACTS[p.before] ?? "stand", beforeMoment: p.before === "walk" ? p.strides : p.beforeSince + p.seed, left: Stage.leaving(p),
        }, Math.hypot(p.x - eye.x, p.z - eye.z, eye.y));
      }
    }
    this.passers.frame(this.crowd, time, dt, eye);
    this.crowd.end();
    this.spread(camera);
    this.place(this.selectedRing, selected);
    this.place(this.hoverRing, hovered === selected ? null : hovered);
    for (const [key, f] of this.founders) {
      if (stage.people.has(key)) continue;
      f.character.dispose();
      f.tag.removeFromParent();
      this.founders.delete(key);
    }
  }

  /** Name tags that would cover each other move apart: the farther one goes up. */
  private spread(camera: Camera) {
    const taken = this.tags;
    taken.length = 0;
    const lens = camera.projectionMatrix.elements;
    const list = [...this.founders.values()].filter((f) => f.tag.visible);
    list.sort((a, b) => camera.position.distanceToSquared(a.tag.position) - camera.position.distanceToSquared(b.tag.position));
    for (const { tag } of list) {
      const depth = -feet.copy(tag.position).applyMatrix4(camera.matrixWorldInverse).z;
      if (depth <= 0) continue;
      const at = near.copy(tag.position).project(camera);
      // Sizes on screen, in the same units as the projected position. A tag fills about two thirds of its picture.
      const high = tag.scale.y * lens[5]! * 0.68;
      const wide = tag.scale.x * lens[0]! * 0.5;
      let y = at.y;
      for (const t of taken) if (Math.abs(t.x - at.x) < wide && y < t.y + t.high && y + high > t.y) y = t.y + t.high;
      taken.push({ tag, x: at.x, y, high });
      tag.position.y += ((y - at.y) * depth) / lens[5]!;
    }
  }

  private place(marker: Mesh, p: Person | null) {
    marker.visible = p !== null && p.placed && (p.state === "walk" || p.state === "still");
    if (p) marker.position.set(p.x, 0.035, p.z);
  }

  private showFounder(f: Founder, dt: number, eye: Vector3, view: View, selected: boolean) {
    const { person: p, character, tag } = f;
    const outside = p.placed && (p.state === "walk" || p.state === "still");
    character.mesh.visible = outside;
    const distance = Math.hypot(p.x - eye.x, eye.y - 1, p.z - eye.z);
    const top = p.state === "ride" ? 2.3 : p.state === "inside" ? 5 : (p.act === "sit" ? 1.42 : 1.95) * character.look.build.height;
    // From above the tags help to find people. In the street only those nearby count, and who is followed close up needs none.
    const above = view.mode === "city";
    const followed = view.mode === "follow" && view.follow?.id === p.id && view.follow.mode === "close" && outside;
    tag.visible = p.placed && !followed && (selected || (view.labels && distance < (above ? (outside ? 420 : 160) : outside ? 40 : 0)));
    if (tag.visible) {
      tag.position.set(p.x, top, p.z);
      const scale = MathUtils.lerp(0.062, 0.046, MathUtils.smoothstep(distance, 60, 300)) * (selected ? 1.12 : 1);
      tag.scale.set(scale * 4, scale, 1);
      tag.material.opacity = p.state === "inside" ? 0.62 : 1;
    }
    if (!outside) return;
    const { mesh } = character;
    mesh.position.set(p.x, 0, p.z);
    mesh.rotation.y = p.heading;
    mesh.castShadow = distance < 140;
    character.detail(distance);
    if (distance > 260 && !selected) return;
    if (f.act !== p.act) {
      f.from.copy(f.shown);
      f.act = p.act;
    }
    solve(poseOf(p.act, p.act === "greet" ? p.since : p.since + p.seed, p.manner, p.seed, { phase: p.strides, speed: Math.max(0.5, p.speed) }), character.rest, f.goal);
    const left = Stage.leaving(p);
    if (left > 0) f.shown.copy(f.goal).blend(f.from, left);
    // Even within an act nothing snaps: gestures start and stop softly. Walking is exact, or the feet would slide.
    else if (p.act === "walk" || dt > 0.2) f.shown.copy(f.goal);
    else ease(f.shown, f.goal, 1 - Math.exp(-dt * SMOOTH));
    character.apply(f.shown);
    character.hold(p.act, p.manner);
  }

  /** People are thin, so the farther away, the more generous the click. */
  private pick(raycaster: Raycaster, hits: Intersection[]) {
    for (const p of stage.people.values()) {
      if (!p.placed || (p.state !== "walk" && p.state !== "still")) continue;
      feet.set(p.x, 0.15, p.z);
      const away = raycaster.ray.origin.distanceTo(feet);
      const reach = Math.max(0.34, away * (p.kind === "ceo" ? 0.014 : 0.007));
      const d = raycaster.ray.distanceSqToSegment(feet, world.set(p.x, 1.65, p.z), near);
      if (d > reach * reach) continue;
      hits.push({ distance: Math.max(0, away - 0.5), point: near.clone(), object: this.picker, userData: undefined, person: { type: p.kind, id: p.id } } as Intersection);
    }
  }

  dispose() {
    this.crowd.dispose();
    for (const f of this.founders.values()) {
      f.character.dispose();
      f.tag.material.map?.dispose();
      f.tag.material.dispose();
      f.tag.removeFromParent();
    }
    // React may mount the same cast again; its founders are then made anew.
    this.founders.clear();
    for (const marker of [this.selectedRing, this.hoverRing]) {
      marker.geometry.dispose();
      (marker.material as MeshBasicMaterial).dispose();
    }
  }
}

function ease(shown: Frame, goal: Frame, share: number) {
  shown.rotations.forEach((q, i) => q.slerp(goal.rotations[i] as Quaternion, share));
  shown.root.lerp(goal.root, share);
  const quick = Math.min(1, share * 2.5);
  shown.face.lids += (goal.face.lids - shown.face.lids) * quick;
  shown.face.jaw += (goal.face.jaw - shown.face.jaw) * quick;
  shown.face.brow += (goal.face.brow - shown.face.brow) * share;
  shown.face.frown += (goal.face.frown - shown.face.frown) * share;
  shown.face.smile += (goal.face.smile - shown.face.smile) * share;
}

function ring(color: string, opacity: number): Mesh {
  const mesh = new Mesh(new RingGeometry(0.5, 0.55, 48), new MeshBasicMaterial({ color, transparent: true, opacity, depthWrite: false, toneMapped: false }));
  mesh.rotation.x = -Math.PI / 2;
  mesh.renderOrder = 5;
  mesh.raycast = () => undefined;
  mesh.visible = false;
  return mesh;
}

const chosen = (event: ThreeEvent<MouseEvent | PointerEvent>) => (event.intersections.find((hit) => "person" in hit) as { person?: Selection } | undefined)?.person ?? null;

/** Mount once inside the Canvas. Reads the selection from the store and writes to it. */
export function People({ state, map, clock }: { state: PeopleState; map: City; clock: WorldClock }) {
  const camera = useThree((three) => three.camera);
  const residents = state.residents.length;
  const cast = useMemo(() => new Cast(residents, map), [residents, map]);

  useEffect(() => stage.sync(state, map), [state, map]);
  useEffect(() => () => cast.dispose(), [cast]);
  useEffect(() => () => void (document.body.style.cursor = ""), []);
  useFrame((_, dt) => cast.frame(clock, Math.min(dt, 0.5), camera));

  return (
    <>
      <primitive object={cast.root} />
      <primitive
        object={cast.picker}
        onClick={(event: ThreeEvent<MouseEvent>) => {
          const person = chosen(event);
          // Turning the camera is not a click.
          if (!person || event.delta > 5) return;
          event.stopPropagation();
          actions.select(person);
        }}
        onPointerMove={(event: ThreeEvent<PointerEvent>) => {
          const person = chosen(event);
          if (!person) return;
          event.stopPropagation();
          actions.hover(person);
          document.body.style.cursor = "pointer";
        }}
        onPointerOut={() => {
          const { hovered } = getView();
          if (hovered?.type === "ceo" || hovered?.type === "resident") actions.hover(null);
          document.body.style.cursor = "";
        }}
      />
    </>
  );
}
