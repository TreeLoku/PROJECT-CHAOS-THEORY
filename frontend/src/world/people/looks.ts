import { AVERAGE, type Build } from "./rig.ts";

export type HairStyle =
  | "fade" | "crop" | "bald" | "slick" | "messy" | "wavy" | "bun" | "bob" | "sidebob" | "curls" | "updo" | "ponytail" | "long";

export interface Outer {
  color: string;
  lining?: string;
  /** Height of the lower edge, in metres. 0.8 is a jacket, 0.5 reaches the knee. */
  hem: number;
  /** Half width of the opening in radians: at the collar, and below the button. */
  neckline: number;
  open: number;
  /** Height where the front closes. Above it the opening widens towards the collar. */
  button: number;
  flare?: number;
  lapel?: "notch" | "peak" | "shawl" | "none";
  collar?: boolean;
  sleeves: "full" | "rolled" | "none";
  double?: boolean;
  /** A contrasting band around chest and sleeves. */
  stripe?: string;
  pockets?: boolean;
  /** Tails: the front is cut away and the back hangs down to `hem`. */
  tails?: boolean;
  buttons?: string;
}

export interface Look {
  build: Build;
  skin: string;
  lips?: string;
  eyes: string;
  hair: { style: HairStyle; color: string };
  brow?: number;
  beard?: { style: "full" | "trimmed" | "stubble"; color: string };
  /** Older faces get cheek and forehead lines. */
  age?: number;
  glasses?: { shape: "round" | "square"; color: string };
  top: { kind: "tee" | "shirt" | "turtleneck" | "blouse"; color: string; check?: string };
  tie?: { color: string; bow?: boolean };
  outer?: Outer;
  /** A waistcoat under the jacket. */
  vest?: string;
  lower: { kind: "trousers" | "wide" | "skirt" | "longskirt"; color: string; stripe?: string; cuff?: string };
  belt?: string;
  shoes: { kind: "oxford" | "trainer" | "heel" | "boot"; color: string; sole?: string };
  extras?: readonly ("headphones" | "backpack" | "trilby" | "tophat" | "scarf" | "earrings" | "pearls" | "handkerchief" | "badge" | "pencil" | "watch")[];
  accent?: string;
}

const build = (changes: Partial<Build>): Build => ({ ...AVERAGE, ...changes });

/**
 * How the twelve founders look, by name. Each has one signature colour and a silhouette that can be told apart from
 * across a street. They are invented people; none is modelled on a real one.
 */
export const CEO_LOOKS: Record<string, Look> = {
  Marcus: {
    build: build({ height: 1.03, shoulders: 1.1, chest: 1.08, waist: 0.96, limbs: 1.06, jaw: 0.75 }),
    skin: "#8a5638", lips: "#7a4336", eyes: "#3a2415", hair: { style: "fade", color: "#17120f" }, brow: 1.2, beard: { style: "stubble", color: "#241a15" },
    top: { kind: "tee", color: "#1c1f24" },
    outer: { color: "#c8322b", lining: "#5e1216", hem: 0.83, neckline: 0.62, open: 0.24, button: 1.1, lapel: "notch", sleeves: "full", pockets: true, buttons: "#3a0d0f" },
    lower: { kind: "trousers", color: "#24272d" }, belt: "#111111", shoes: { kind: "trainer", color: "#f1efe9", sole: "#c8322b" },
    extras: ["watch"], accent: "#c8322b",
  },
  Sophia: {
    build: build({ height: 0.985, shoulders: 0.88, chest: 0.9, waist: 0.85, hips: 0.98, limbs: 0.86, bust: 0.018, jaw: 0.15 }),
    skin: "#eac4a4", lips: "#b9696a", eyes: "#2b1d16", hair: { style: "bun", color: "#15131a" }, brow: 0.8, glasses: { shape: "round", color: "#2a2a30" },
    top: { kind: "turtleneck", color: "#0f8a80" },
    outer: { color: "#8fa3b0", lining: "#5d707c", hem: 0.62, neckline: 0.55, open: 0.42, button: 1.02, flare: 0.05, lapel: "shawl", sleeves: "full", pockets: true },
    lower: { kind: "trousers", color: "#26333b" }, shoes: { kind: "oxford", color: "#3b2a24", sole: "#1c1512" }, accent: "#0f8a80",
  },
  Alex: {
    build: build({ height: 0.995, shoulders: 0.98, chest: 0.94, waist: 0.92, limbs: 0.92, jaw: 0.35 }),
    skin: "#f0c8ac", lips: "#c07f72", eyes: "#3f7a5c", hair: { style: "messy", color: "#b4572a" }, brow: 1,
    top: { kind: "tee", color: "#f0eee7" },
    outer: { color: "#e0a320", lining: "#8a610f", hem: 0.86, neckline: 0.42, open: 0.4, button: 0.95, lapel: "none", collar: true, sleeves: "rolled", pockets: true },
    lower: { kind: "trousers", color: "#3d5a78", cuff: "#87a2bd" }, shoes: { kind: "trainer", color: "#2c3a48", sole: "#f0eee7" },
    extras: ["headphones", "backpack"], accent: "#e0a320",
  },
  Victor: {
    build: build({ height: 1.07, shoulders: 1.2, chest: 1.2, waist: 1.12, hips: 1.05, limbs: 1.16, jaw: 1 }),
    skin: "#e3b391", lips: "#a96a5c", eyes: "#5d7f98", hair: { style: "slick", color: "#5b5652" }, brow: 1.4, age: 0.5,
    top: { kind: "shirt", color: "#f3f1ec" }, tie: { color: "#8c1f38" },
    outer: { color: "#15161a", lining: "#2b2d33", hem: 0.82, neckline: 0.34, open: 0.0, button: 1.12, lapel: "peak", sleeves: "full", double: true, pockets: true, buttons: "#8c1f38" },
    lower: { kind: "trousers", color: "#15161a" }, shoes: { kind: "oxford", color: "#0d0d0f", sole: "#070708" }, extras: ["handkerchief", "watch"], accent: "#8c1f38",
  },
  Isabella: {
    build: build({ height: 0.94, shoulders: 0.88, chest: 0.98, waist: 1.0, hips: 1.08, limbs: 0.92, bust: 0.022, jaw: 0.2 }),
    skin: "#dcae8c", lips: "#a24450", eyes: "#4a3325", hair: { style: "bob", color: "#c9ccd1" }, brow: 0.7, age: 0.8,
    top: { kind: "blouse", color: "#f4efe6" },
    outer: { color: "#23457f", lining: "#142749", hem: 0.86, neckline: 0.34, open: 0, button: 1.18, flare: 0.1, lapel: "none", sleeves: "full", buttons: "#d9d5c8" },
    lower: { kind: "skirt", color: "#23457f" }, shoes: { kind: "heel", color: "#142749", sole: "#0c1730" }, extras: ["pearls", "earrings"], accent: "#23457f",
  },
  Daniel: {
    build: build({ height: 1.01, shoulders: 1.02, chest: 1, waist: 0.94, limbs: 0.98, jaw: 0.55 }),
    skin: "#c98d62", lips: "#a55f4c", eyes: "#3b2a1a", hair: { style: "wavy", color: "#2a1a12" }, brow: 1.1, beard: { style: "stubble", color: "#3a281c" },
    top: { kind: "shirt", color: "#e8832a" },
    outer: { color: "#eee3cb", lining: "#c8b78f", hem: 0.82, neckline: 0.55, open: 0.34, button: 1.02, lapel: "notch", sleeves: "rolled", pockets: true, buttons: "#8b6b40" },
    lower: { kind: "trousers", color: "#d9caa8", cuff: "#eee3cb" }, belt: "#7a4a26", shoes: { kind: "oxford", color: "#8b5630", sole: "#3c2413" },
    extras: ["trilby"], accent: "#e8832a",
  },
  Elena: {
    build: build({ height: 0.96, shoulders: 0.9, chest: 1, waist: 0.95, hips: 1.1, limbs: 0.92, bust: 0.024, jaw: 0.1 }),
    skin: "#f1c9ae", lips: "#c4605a", eyes: "#4d7a4a", hair: { style: "curls", color: "#8c3b1f" }, brow: 0.8,
    top: { kind: "blouse", color: "#f6e7d3" },
    outer: { color: "#cb7280", lining: "#8f4552", hem: 0.6, neckline: 0.5, open: 0.5, button: 0.95, flare: 0.2, lapel: "shawl", sleeves: "full" },
    lower: { kind: "longskirt", color: "#4f6b45" }, shoes: { kind: "boot", color: "#6b3d24", sole: "#2f1a0f" }, extras: ["scarf"], accent: "#cb7280",
  },
  Oliver: {
    build: build({ height: 0.95, shoulders: 1.12, chest: 1.16, waist: 1.3, hips: 1.12, limbs: 1.12, belly: 0.05, jaw: 0.6 }),
    skin: "#efbd9e", lips: "#b87062", eyes: "#4b7396", hair: { style: "bald", color: "#b5622b" }, brow: 1.3, beard: { style: "full", color: "#b5622b" }, age: 0.3,
    top: { kind: "shirt", color: "#e8e2d2", check: "#b04a3a" },
    outer: { color: "#2f7d43", lining: "#1d4526", hem: 0.86, neckline: 0.36, open: 0.05, button: 1.24, lapel: "none", collar: false, sleeves: "none", pockets: true, buttons: "#d7c79a" },
    lower: { kind: "trousers", color: "#6b5a43" }, belt: "#3a2616", shoes: { kind: "boot", color: "#5a3b22", sole: "#24170c" }, extras: ["pencil"], accent: "#2f7d43",
  },
  Victoria: {
    build: build({ height: 1.02, shoulders: 0.92, chest: 0.92, waist: 0.84, hips: 1.0, limbs: 0.86, bust: 0.02, jaw: 0.25 }),
    skin: "#6b4129", lips: "#8a2f3d", eyes: "#2a1810", hair: { style: "updo", color: "#120d0c" }, brow: 0.9,
    top: { kind: "blouse", color: "#f5f0ea" },
    outer: { color: "#6a3a9a", lining: "#c9a24a", hem: 0.34, neckline: 0.4, open: 0.12, button: 1.08, flare: 0.16, lapel: "peak", sleeves: "full", buttons: "#c9a24a" },
    lower: { kind: "trousers", color: "#ece6dd" }, belt: "#c9a24a", shoes: { kind: "heel", color: "#c9a24a", sole: "#5a441a" }, extras: ["earrings"], accent: "#6a3a9a",
  },
  Ethan: {
    build: build({ height: 1.0, shoulders: 1, chest: 1.02, waist: 1.02, limbs: 0.98, jaw: 0.55 }),
    skin: "#d6a57c", lips: "#9a6152", eyes: "#55616a", hair: { style: "crop", color: "#6d6a68" }, brow: 1.15, beard: { style: "trimmed", color: "#77736f" }, age: 0.6,
    top: { kind: "shirt", color: "#dfe6ee" }, tie: { color: "#26323f" }, vest: "#475564",
    outer: { color: "#56677a", lining: "#3d4a59", hem: 0.81, neckline: 0.5, open: 0.3, button: 0.98, lapel: "notch", sleeves: "full", pockets: true, buttons: "#3f464d" },
    lower: { kind: "trousers", color: "#475564" }, shoes: { kind: "oxford", color: "#5a2a20", sole: "#25110c" }, accent: "#56677a",
  },
  Charlotte: {
    build: build({ height: 0.975, shoulders: 0.9, chest: 0.94, waist: 0.86, hips: 1.0, limbs: 0.88, bust: 0.018, jaw: 0.15 }),
    skin: "#f6d3bf", lips: "#d3245f", eyes: "#3d6fb0", hair: { style: "sidebob", color: "#e0409a" }, brow: 0.9,
    top: { kind: "shirt", color: "#fbf7ef" }, tie: { color: "#e0409a", bow: true },
    outer: { color: "#2348c4", lining: "#e0409a", hem: 0.5, neckline: 0.44, open: 0.2, button: 1.12, lapel: "peak", sleeves: "full", tails: true, buttons: "#f4c542" },
    lower: { kind: "wide", color: "#f4f0e8", stripe: "#1c1c22" }, belt: "#1c1c22", shoes: { kind: "boot", color: "#f4c542", sole: "#1c1c22" }, extras: ["tophat", "earrings"], accent: "#e0409a",
  },
  Adrian: {
    build: build({ height: 1.025, shoulders: 0.96, chest: 0.92, waist: 0.88, limbs: 0.9, jaw: 0.65 }),
    skin: "#b57b54", lips: "#8f5746", eyes: "#2f2118", hair: { style: "fade", color: "#201916" }, brow: 0.9, glasses: { shape: "square", color: "#b2cf2f" },
    top: { kind: "shirt", color: "#3a4148" },
    outer: { color: "#e9ecee", lining: "#b9c0c5", hem: 0.8, neckline: 0.2, open: 0.0, button: 1.4, lapel: "none", collar: true, sleeves: "full", stripe: "#b2cf2f", pockets: true },
    lower: { kind: "trousers", color: "#4a525a" }, shoes: { kind: "trainer", color: "#30363c", sole: "#b2cf2f" }, extras: ["badge"], accent: "#b2cf2f",
  },
};

/** The signature colour, also used for the marker above a CEO and on the panel. */
export const ceoColor = (name: string) => CEO_LOOKS[name]?.accent ?? "#98a3ac";
