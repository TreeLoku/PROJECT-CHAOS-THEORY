/**
 * Everyone except the twelve founders. A crowd is drawn as a few instanced meshes: each person is one instance with their own
 * clothes, hair and moment in an animation. The animations are baked into a texture, so the graphics card moves the bodies.
 */
import {
  Color, DataTexture, DynamicDrawUsage, FloatType, InstancedBufferAttribute, InstancedMesh, Matrix4, MeshDepthMaterial, MeshStandardMaterial, NearestFilter, Quaternion,
  RGBADepthPacking, RGBAFormat, Vector3, type BufferGeometry, type Material, type WebGLProgramParametersWithUniforms,
} from "three";
import { BodyMaker } from "./body.ts";
import type { Look } from "./looks.ts";
import { MeshBuilder } from "./mesh.ts";
import { ORDINARY, poseOf, strideLength, type Act, type Manner } from "./poses.ts";
import { AVERAGE, BODY_BONES, Frame, joints, solve, worldPose } from "./rig.ts";
import { trait } from "./journeys.ts";

export type CrowdAct = "stand" | "walk" | "run" | "talk" | "listen" | "phone" | "sit" | "work";
interface Clip {
  first: number;
  frames: number;
  /** Seconds, or strides for walking. */
  length: number;
}

const MANNERS: Manner[] = [ORDINARY];
const WALK_SPEED = 1.5;
const RUN_SPEED = 3.1;
/** Metres per stride in the baked walks, for a person of average height. */
export const STRIDE = { walk: strideLength(WALK_SPEED, ORDINARY), run: strideLength(RUN_SPEED, ORDINARY) };

const REST = joints(AVERAGE);

function clipFrame(act: CrowdAct, share: number): Frame {
  const manner = MANNERS[0]!;
  if (act === "walk" || act === "run") {
    return solve(poseOf("walk", 0, manner, 0.3, { phase: share, speed: act === "walk" ? WALK_SPEED : RUN_SPEED }), REST, new Frame());
  }
  const length = SECONDS[act];
  const at = (t: number) => solve(poseOf(act as Act, t, manner, 0.3), REST, new Frame());
  // The last part flows back into the beginning, so the loop has no seam.
  const t = share * length;
  const fade = 0.18 * length;
  const frame = at(t + 3);
  return t > length - fade ? frame.blend(at(t + 3 - length), (t - length + fade) / fade) : frame;
}

const SECONDS: Record<Exclude<CrowdAct, "walk" | "run">, number> = { stand: 10, talk: 8, listen: 9, phone: 9, sit: 10, work: 8 };

/** Three texels per bone (a 3x4 matrix), one row per frame. */
export function bakeClips(): { texture: DataTexture; clips: Record<CrowdAct, Clip> } {
  const plan: [CrowdAct, number, number][] = [
    ["stand", 40, SECONDS.stand], ["walk", 32, 1], ["run", 24, 1], ["talk", 64, SECONDS.talk], ["listen", 40, SECONDS.listen], ["phone", 48, SECONDS.phone], ["sit", 32, SECONDS.sit], ["work", 64, SECONDS.work],
  ];
  const rows = plan.reduce((sum, [, frames]) => sum + frames, 0);
  const width = BODY_BONES * 3;
  const data = new Float32Array(width * rows * 4);
  const clips = {} as Record<CrowdAct, Clip>;
  const matrix = new Matrix4();
  const back = new Matrix4();
  const one = new Vector3(1, 1, 1);
  let row = 0;
  for (const [act, frames, length] of plan) {
    clips[act] = { first: row, frames, length };
    for (let f = 0; f < frames; f += 1, row += 1) {
      const { position, rotation } = worldPose(clipFrame(act, f / frames), REST);
      for (let b = 0; b < BODY_BONES; b += 1) {
        const rest = REST[b]!;
        matrix.compose(position[b]!, rotation[b]!, one).multiply(back.makeTranslation(-rest.x, -rest.y, -rest.z));
        const e = matrix.elements;
        for (let r = 0; r < 3; r += 1) data.set([e[r]!, e[4 + r]!, e[8 + r]!, e[12 + r]!], (row * width + b * 3 + r) * 4);
      }
    }
  }
  const texture = new DataTexture(data, width, rows, RGBAFormat, FloatType);
  texture.minFilter = texture.magFilter = NearestFilter;
  texture.needsUpdate = true;
  return { texture, clips };
}

/** Parts a person may or may not have. A person's choice is a set of these. */
const PART = { crop: 1, long: 2, bun: 3, bob: 4, messy: 5, ponytail: 6, jacket: 7, trousers: 8, skirt: 9, cardigan: 10 } as const;

const SKINS = ["#f3d0b8", "#eac0a0", "#d9a67e", "#c08a5f", "#9a6a45", "#7a4d32", "#5c3a26"];
const HAIRS = ["#17120f", "#2b1d14", "#4a3020", "#6e4a2c", "#a5713c", "#c9a063", "#8c8a88", "#b9b7b4", "#7c3a1e"];
/** Quiet clothes: only the founders wear strong colours. */
const TOPS = ["#e9e4d8", "#cfd4d6", "#8b98a1", "#5b6b78", "#a69a86", "#7f8b77", "#b9a79a", "#4b5560", "#d8cdbb", "#93a4a8", "#9c8580"];
const OUTERS = ["#3c444c", "#5a5348", "#4c5a63", "#6d6457", "#2f363d", "#7b7f7c", "#54604f", "#5f4f4a", "#80786b"];
const LOWERS = ["#2c333a", "#3d4650", "#4a4438", "#5b5f62", "#6a5f4e", "#28303a", "#48566a"];
const SHOES = ["#1c1a19", "#3b2a20", "#58504a", "#d9d5cc", "#2f3540"];

const walkerLook = (soft: boolean): Look => ({
  build: soft ? { ...AVERAGE, height: 1, shoulders: 1, chest: 0.94, waist: 0.92, hips: 1.04, limbs: 0.9, bust: 0.018, jaw: 0.2 } : { ...AVERAGE, waist: 1.02, jaw: 0.5 },
  skin: "#eac0a0", eyes: "#2b1d16", hair: { style: "bald", color: "#4a3020" },
  top: { kind: "tee", color: "#e9e4d8" }, lower: { kind: "trousers", color: "#3d4650" }, shoes: { kind: "oxford", color: "#1c1a19" },
});

function crowdGeometry(soft: boolean, detail: number): BufferGeometry {
  const mesh = new MeshBuilder(detail);
  const geometry = new BodyMaker(walkerLook(soft), false, mesh).walker(PART);
  geometry.deleteAttribute("uv");
  return geometry;
}

const HEAD_CODE = /* glsl */ `
attribute vec4 skinIndex;
attribute vec4 skinWeight;
attribute float slot;
attribute float variant;
/** Two rows of the animation texture, the share of the second, and the clothes this person wears as a bit set. */
attribute vec4 aFrame;
/** The clip being left: its row and how much of it is still there. */
attribute vec2 aBlend;
attribute vec4 aColorA;
attribute vec2 aColorB;
uniform highp sampler2D uClips;
mat4 clipBone(int bone, int row) {
  vec4 a = texelFetch(uClips, ivec2(bone * 3, row), 0);
  vec4 b = texelFetch(uClips, ivec2(bone * 3 + 1, row), 0);
  vec4 c = texelFetch(uClips, ivec2(bone * 3 + 2, row), 0);
  return mat4(a.x, b.x, c.x, 0.0, a.y, b.y, c.y, 0.0, a.z, b.z, c.z, 0.0, a.w, b.w, c.w, 1.0);
}
mat4 clipSkin(int row) {
  // Two bones are enough at this size.
  float total = skinWeight.x + skinWeight.y;
  return (clipBone(int(skinIndex.x), row) * skinWeight.x + clipBone(int(skinIndex.y), row) * skinWeight.y) / total;
}
vec3 unpackColor(float v) {
  vec3 c = vec3(floor(v / 65536.0), mod(floor(v / 256.0), 256.0), mod(v, 256.0)) / 255.0;
  return pow(c, vec3(2.2));
}
`;
const SKIN_CODE = /* glsl */ `
mat4 body = clipSkin(int(aFrame.x)) * (1.0 - aFrame.z) + clipSkin(int(aFrame.y)) * aFrame.z;
if (aBlend.y > 0.0) body = body * (1.0 - aBlend.y) + clipSkin(int(aBlend.x)) * aBlend.y;
bool worn = variant < 0.5 || mod(floor(aFrame.w / exp2(variant)), 2.0) > 0.5;
`;

function patch(material: Material, clips: DataTexture, coloured: boolean) {
  material.onBeforeCompile = (shader: WebGLProgramParametersWithUniforms) => {
    shader.uniforms.uClips = { value: clips };
    shader.vertexShader = shader.vertexShader
      .replace("#include <common>", `#include <common>\n${HEAD_CODE}`)
      .replace("#include <begin_vertex>", `${coloured ? "" : SKIN_CODE}\nvec3 transformed = worn ? (body * vec4(position, 1.0)).xyz : vec3(0.0);`);
    if (coloured) {
      shader.vertexShader = shader.vertexShader
        .replace("#include <beginnormal_vertex>", `${SKIN_CODE}\nvec3 objectNormal = mat3(body) * normal;`)
        .replace("#include <color_vertex>", `#include <color_vertex>
          int part = int(slot + 0.5);
          if (slot > -0.5) vColor.rgb = unpackColor(part == 0 ? aColorA.x : part == 1 ? aColorA.y : part == 2 ? aColorA.z : part == 3 ? aColorA.w : part == 4 ? aColorB.x : aColorB.y);`);
    }
  };
  material.customProgramCacheKey = () => `novara-crowd-${coloured}`;
}

/** How one person of the crowd looks: always the same for the same id. */
export interface Costume {
  soft: boolean;
  height: number;
  parts: number;
  colors: [skin: number, hair: number, top: number, lower: number, shoes: number, outer: number];
}

const pick = <T,>(list: readonly T[], share: number) => list[Math.min(list.length - 1, Math.floor(share * list.length))]!;
const packed = (value: string) => new Color(value).getHex();

export function costumeOf(id: number, style: { segment?: string; role?: string | null } = {}): Costume {
  const t = (salt: number) => trait(id, 100 + salt);
  const soft = t(1) < 0.5;
  const older = t(2) > 0.86;
  const hair = soft ? pick([PART.long, PART.bun, PART.bob, PART.ponytail, PART.crop], t(3)) : pick([PART.crop, PART.crop, PART.messy, 0], t(3));
  const smart = style.segment === "professional" || style.segment === "affluent";
  const outer = t(4) < (smart ? 0.85 : 0.45) ? (smart || !soft ? PART.jacket : PART.cardigan) : 0;
  const lower = soft && t(5) < 0.35 ? PART.skirt : PART.trousers;
  const bits = [hair, outer, lower].filter((part) => part > 0).reduce((sum, part) => sum + 2 ** part, 0);
  return {
    soft, height: (soft ? 0.94 : 1) + (t(6) - 0.5) * 0.09, parts: bits,
    colors: [
      packed(pick(SKINS, t(7))), packed(older ? pick(["#8c8a88", "#b9b7b4", "#d6d4d0"], t(8)) : pick(HAIRS, t(8) * 0.999)), packed(pick(TOPS, t(9))), packed(pick(LOWERS, t(10))),
      packed(pick(SHOES, t(11))), packed(pick(OUTERS, t(12))),
    ],
  };
}

const matrix = new Matrix4();
const place = new Vector3();
const turn = new Quaternion();
const size = new Vector3();
const UP = new Vector3(0, 1, 0);

class Batch {
  readonly mesh: InstancedMesh;
  private readonly frame: InstancedBufferAttribute;
  private readonly blend: InstancedBufferAttribute;
  private readonly colorA: InstancedBufferAttribute;
  private readonly colorB: InstancedBufferAttribute;

  constructor(geometry: BufferGeometry, clips: DataTexture, capacity: number, shadows: boolean) {
    const material = new MeshStandardMaterial({ vertexColors: true, roughness: 0.85 });
    patch(material, clips, true);
    this.mesh = new InstancedMesh(geometry, material, capacity);
    this.mesh.instanceMatrix.setUsage(DynamicDrawUsage);
    const attribute = (name: string, width: number) => {
      const made = new InstancedBufferAttribute(new Float32Array(capacity * width), width);
      made.setUsage(DynamicDrawUsage);
      geometry.setAttribute(name, made);
      return made;
    };
    this.frame = attribute("aFrame", 4);
    this.blend = attribute("aBlend", 2);
    this.colorA = attribute("aColorA", 4);
    this.colorB = attribute("aColorB", 2);
    this.mesh.count = 0;
    // The people are spread over the whole city; each frame decides who is in it.
    this.mesh.frustumCulled = false;
    this.mesh.castShadow = shadows;
    this.mesh.receiveShadow = shadows;
    this.mesh.raycast = () => undefined;
    if (shadows) {
      const depth = new MeshDepthMaterial({ depthPacking: RGBADepthPacking });
      patch(depth, clips, false);
      this.mesh.customDepthMaterial = depth;
    }
  }

  add(at: Matrix4, frame: readonly [number, number, number], costume: Costume, leaving: number, left: number) {
    const i = this.mesh.count;
    if (i >= this.mesh.instanceMatrix.count) return;
    this.mesh.count = i + 1;
    this.mesh.setMatrixAt(i, at);
    this.frame.setXYZW(i, frame[0], frame[1], frame[2], costume.parts);
    this.blend.setXY(i, leaving, left);
    const c = costume.colors;
    this.colorA.setXYZW(i, c[0], c[1], c[2], c[3]);
    this.colorB.setXY(i, c[4], c[5]);
  }

  finish() {
    for (const made of [this.mesh.instanceMatrix, this.frame, this.blend, this.colorA, this.colorB]) {
      made.clearUpdateRanges();
      made.addUpdateRange(0, this.mesh.count * made.itemSize);
      made.needsUpdate = true;
    }
    this.mesh.visible = this.mesh.count > 0;
  }

  dispose() {
    this.mesh.geometry.dispose();
    (this.mesh.material as Material).dispose();
    this.mesh.customDepthMaterial?.dispose();
    this.mesh.dispose();
  }
}

export interface Walker {
  x: number;
  z: number;
  heading: number;
  act: CrowdAct;
  /** Seconds into the act, or strides taken when walking. */
  moment: number;
  /** The act before this one and how much of it still shows, for a soft change. */
  before: CrowdAct;
  beforeMoment: number;
  left: number;
  costume: Costume;
}

/** Farther away than this, a simpler body is drawn. */
const NEAR = 28;
/** Farther still, a figure of a few hundred points without a shadow of its own. */
const FAR = 75;

export class Crowd {
  private readonly texture: DataTexture;
  private readonly clips: Record<CrowdAct, Clip>;
  /** Soft and square bodies, for each of the three distances. */
  private readonly batches: Batch[];

  constructor(capacity: number) {
    const baked = bakeClips();
    this.texture = baked.texture;
    this.clips = baked.clips;
    this.batches = [0.42, 0.2, 0.08].flatMap((detail, far) => [true, false].map((soft) => new Batch(crowdGeometry(soft, detail), this.texture, capacity, far < 2)));
  }

  get meshes(): InstancedMesh[] {
    return this.batches.map((b) => b.mesh);
  }

  begin() {
    for (const batch of this.batches) batch.mesh.count = 0;
  }

  private rows(act: CrowdAct, moment: number): [number, number, number] {
    const clip = this.clips[act];
    const at = ((((moment / clip.length) % 1) + 1) % 1) * clip.frames;
    const row = Math.floor(at) % clip.frames;
    return [clip.first + row, clip.first + ((row + 1) % clip.frames), at - Math.floor(at)];
  }

  add(w: Walker, distance: number) {
    const batch = this.batches[(distance > FAR ? 4 : distance > NEAR ? 2 : 0) + (w.costume.soft ? 0 : 1)]!;
    matrix.compose(place.set(w.x, 0, w.z), turn.setFromAxisAngle(UP, w.heading), size.setScalar(w.costume.height));
    batch.add(matrix, this.rows(w.act, w.moment), w.costume, w.left > 0 ? this.rows(w.before, w.beforeMoment)[0] : 0, w.left);
  }

  end() {
    for (const batch of this.batches) batch.finish();
  }

  dispose() {
    this.texture.dispose();
    for (const batch of this.batches) batch.dispose();
  }
}
