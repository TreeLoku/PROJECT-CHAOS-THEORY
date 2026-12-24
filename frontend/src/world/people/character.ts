import { Bone as ThreeBone, Matrix4, MeshStandardMaterial, Skeleton, SkinnedMesh, Sphere, Vector3, Mesh, type BufferGeometry, type Quaternion } from "three";
import { buildPerson } from "./body.ts";
import { MeshBuilder } from "./mesh.ts";
import type { Act, Manner } from "./poses.ts";
import type { Look } from "./looks.ts";
import { B, BONES, Frame, joints, PARENT } from "./rig.ts";

/** One material for all twelve: their colours are in the geometry. */
let shared: MeshStandardMaterial | undefined;
export function personMaterial(): MeshStandardMaterial {
  shared ??= new MeshStandardMaterial({ vertexColors: true, roughness: 0.82, metalness: 0 });
  return shared;
}

/** From this distance a founder is drawn with fewer points; from the next one with fewer still. */
const LEVELS = [{ from: 0, detail: 1 }, { from: 16, detail: 0.5 }, { from: 50, detail: 0.22 }] as const;
const geometries = LEVELS.map(() => new Map<Look, BufferGeometry>());

function geometryOf(look: Look, level: number): BufferGeometry {
  const known = geometries[level] as Map<Look, BufferGeometry>;
  let geometry = known.get(look);
  if (!geometry) {
    geometry = buildPerson(look, LEVELS[level]!.detail);
    geometry.deleteAttribute("slot");
    geometry.deleteAttribute("variant");
    known.set(look, geometry);
  }
  return geometry;
}

type Prop = "tablet" | "phone" | "cup";

/** Things people hold, made in the space of the hand: fingers along -y, palm towards the body. */
function prop(kind: Prop): BufferGeometry {
  const mesh = new MeshBuilder();
  const none = () => [[0, 1]] as const;
  if (kind === "phone") {
    mesh.box([0.018, -0.085, 0.004], [0.009, 0.145, 0.07], { color: "#17191d" }, none);
    mesh.box([0.0145, -0.085, 0.004], [0.004, 0.13, 0.06], { color: "#8fd0ff" }, none);
  } else if (kind === "cup") {
    // Upright when the forearm points forwards: the cup stands along the direction of the thumb.
    const upright = new Matrix4().makeRotationX(Math.PI / 2).setPosition(0.047, -0.078, 0.01);
    const ring = (y: number, r: number) => ({ at: [0, y, 0] as [number, number, number], x: r, front: r });
    mesh.tube([ring(-0.052, 0.027), ring(0.05, 0.037)], { color: "#f1ece0" }, none, { around: 14, matrix: upright });
    mesh.tube([ring(0.05, 0.039), ring(0.058, 0.037)], { color: "#3b2a22" }, none, { around: 14, matrix: upright });
  } else {
    mesh.box([-0.034, -0.1, 0.045], [0.009, 0.185, 0.25], { color: "#2b3036" }, none);
    mesh.box([-0.0375, -0.1, 0.045], [0.004, 0.165, 0.228], { color: "#d9ecf5" }, none);
    // A few bars of a chart, so it reads as figures.
    [0.05, 0.085, 0.06, 0.11].forEach((tall, i) => mesh.box([-0.0395, -0.165 + tall / 2, -0.035 + i * 0.048], [0.002, tall, 0.028], { color: ["#338ced", "#e76624", "#00a888", "#d28e05"][i] as string }, none, undefined, 2));
  }
  return mesh.build();
}
const props = new Map<string, BufferGeometry>();

/** Shapes and cloth are kept for the next visit, but they must let go of the renderer that drew them. */
export function releaseShared() {
  shared?.dispose();
  for (const g of [...geometries.flatMap((level) => [...level.values()]), ...props.values()]) g.dispose();
}

/** A person seen from close by, with a skeleton of their own. */
export class Character {
  readonly mesh: SkinnedMesh;
  readonly rest: readonly Vector3[];
  readonly bones: ThreeBone[];
  private level = 2;
  private readonly held: Record<Prop, Mesh>;

  constructor(readonly look: Look) {
    this.rest = joints(look.build);
    this.bones = BONES.map((name) => Object.assign(new ThreeBone(), { name }));
    this.bones.forEach((bone, i) => {
      const parent = PARENT[i] as number;
      const at = this.rest[i] as Vector3;
      if (parent < 0) bone.position.copy(at);
      else {
        bone.position.copy(at).sub(this.rest[parent] as Vector3);
        (this.bones[parent] as ThreeBone).add(bone);
      }
    });
    this.mesh = new SkinnedMesh(geometryOf(look, 2), personMaterial());
    this.mesh.add(this.bones[0] as ThreeBone);
    this.mesh.bind(new Skeleton(this.bones, this.rest.map((at) => new Matrix4().makeTranslation(-at.x, -at.y, -at.z))), new Matrix4());
    this.mesh.castShadow = true;
    this.mesh.receiveShadow = true;
    this.mesh.scale.setScalar(look.build.height);
    const carry = (kind: Prop, bone: number) => {
      if (!props.has(kind)) props.set(kind, prop(kind));
      const mesh = new Mesh(props.get(kind), personMaterial());
      mesh.castShadow = true;
      mesh.visible = false;
      (this.bones[bone] as ThreeBone).add(mesh);
      return mesh;
    };
    this.held = { tablet: carry("tablet", B.handL), phone: carry("phone", B.handR), cup: carry("cup", B.handR) };
    // A fixed sphere that holds every pose, so three never has to skin the points to cull or to pick.
    this.mesh.boundingSphere = new Sphere(new Vector3(0, 0.95, 0), 1.3);
  }

  /** Fewer points when farther away. A small margin keeps the body from switching back and forth. */
  detail(distance: number) {
    const level = distance > LEVELS[2].from ? 2 : distance > LEVELS[1].from ? 1 : 0;
    if (level === this.level || Math.abs(distance - (LEVELS[Math.max(level, this.level)]?.from ?? 0)) < 1) return;
    this.level = level;
    this.mesh.geometry = geometryOf(this.look, level);
  }

  apply(frame: Frame) {
    this.bones.forEach((bone, i) => bone.quaternion.copy(frame.rotations[i] as Quaternion));
    (this.bones[0] as ThreeBone).position.copy(this.rest[0] as Vector3).add(frame.root);
    const { brow, frown, smile, jaw, lids } = frame.face;
    this.shift(B.browL, frown * -0.003, brow * 0.007 - frown * 0.004, 0, frown * 0.32 - brow * 0.12);
    this.shift(B.browR, frown * 0.003, brow * 0.007 - frown * 0.004, 0, -(frown * 0.32 - brow * 0.12));
    this.shift(B.smileL, smile * 0.0045, smile * 0.0062, -Math.abs(smile) * 0.0018);
    this.shift(B.smileR, smile * -0.0045, smile * 0.0062, -Math.abs(smile) * 0.0018);
    this.shift(B.jaw, 0, jaw * -0.011, jaw * -0.002);
    (this.bones[B.lids] as ThreeBone).position.y = (this.rest[B.lids] as Vector3).y - (this.rest[B.head] as Vector3).y;
    (this.bones[B.lids] as ThreeBone).rotation.set(lids * 0.85, 0, 0);
  }

  /** Shows what belongs in the hands during an act. */
  hold(act: Act, manner: Manner) {
    this.held.cup.visible = act === "drink";
    this.held.phone.visible = act === "phone";
    this.held.tablet.visible = act === "read" || (act === "walk" && manner.carry === "tablet") || (manner.rest === "tablet" && (act === "stand" || act === "listen"));
  }

  private shift(index: number, x: number, y: number, z: number, roll = 0) {
    const bone = this.bones[index] as ThreeBone;
    bone.position.copy(this.rest[index] as Vector3).sub(this.rest[B.head] as Vector3);
    bone.position.x += x;
    bone.position.y += y;
    bone.position.z += z;
    bone.rotation.set(0, 0, roll);
  }

  dispose() {
    this.mesh.skeleton.dispose();
    this.mesh.removeFromParent();
  }
}

