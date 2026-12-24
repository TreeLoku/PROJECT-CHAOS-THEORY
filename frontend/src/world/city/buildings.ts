/** Draws every kind of building in the plan. What a building shows (tenant, stock, shutters) comes from the simulation. */
import type { Point } from "../contract.ts";
import { add, randomFor, scale } from "../layout/geometry.ts";
import { FLOOR, type Lot } from "../layout/plan.ts";
import { Builder, tint, type Lamp, type Rgb } from "./builder.ts";
import { GLASS, STYLES, styleOf, VACANT, type Style } from "./palette.ts";

export interface Sign {
  text: string;
  /** Board and letters. */
  board: string;
  ink: string;
  origin: Point;
  heading: number;
  x: number;
  y: number;
  z: number;
  height: number;
  /** Longest the sign may become; the letters shrink to fit. */
  width: number;
}

export interface Tenant {
  /** null for a home or a public building. */
  colour: string | null;
  label: string;
  vacant: boolean;
  /** Goods on the shelves, 0 to 1, from the real stock. */
  stock: number;
  market: string | null;
  /** 0 to 3, from the company's value: roof terrace, flags, an extra floor. */
  prosperity: number;
  distressed: boolean;
  /** Set when the last tenant left: the closed business. */
  closed: string | null;
}

export const NOBODY: Tenant = { colour: null, label: "", vacant: false, stock: 0, market: null, prosperity: 0, distressed: false, closed: null };

export interface BlockMeshes {
  solid: Builder;
  glass: Builder;
  pane: Builder;
  /** Small things that are only drawn when the camera is near. */
  near: Builder;
  signs: Sign[];
}

interface Frame {
  origin: Point;
  heading: number;
}

const pick = <T,>(list: readonly T[], roll: number): T => list[Math.floor(roll * list.length) % list.length]!;

/** One building, seen as four walls. Local x runs along a wall, y up, z out of the wall. */
class House {
  readonly m: BlockMeshes;
  readonly front: Frame;
  readonly w: number;
  readonly d: number;
  readonly random: () => number;
  constructor(m: BlockMeshes, front: Frame, w: number, d: number, name: string) {
    [this.m, this.front, this.w, this.d] = [m, front, w, d];
    this.random = randomFor("house", name);
  }

  private frame(side: "front" | "back" | "left" | "right"): Frame {
    const { origin, heading } = this.front;
    const out: Point = [Math.sin(heading), Math.cos(heading)];
    const left: Point = [out[1], -out[0]];
    if (side === "front") return this.front;
    if (side === "back") return { origin: add(origin, scale(out, -this.d)), heading: heading + Math.PI };
    const middle = add(origin, scale(out, -this.d / 2));
    return side === "left"
      ? { origin: add(middle, scale(left, this.w / 2)), heading: heading + Math.PI / 2 }
      : { origin: add(middle, scale(left, -this.w / 2)), heading: heading - Math.PI / 2 };
  }

  /** Places all builders on one wall. */
  on(side: "front" | "back" | "left" | "right"): BlockMeshes {
    const { origin, heading } = this.frame(side);
    for (const b of [this.m.solid, this.m.glass, this.m.pane, this.m.near]) b.at(origin, heading);
    return this.m;
  }

  window(x: number, y: number, w: number, h: number, frame: string, lamp: Lamp, options: { sill?: string; cross?: boolean; shutters?: string } = {}) {
    const { solid, glass, near } = this.m;
    const t = 0.09;
    glass.quad([x - w / 2, y, 0.03], [x + w / 2, y, 0.03], [x + w / 2, y + h, 0.03], [x - w / 2, y + h, 0.03], GLASS, { lamp, roll: this.random() });
    solid.box(x, y + h, 0.05, w + 2 * t, t, 0.1, frame, { skip: "b" });
    solid.box(x - w / 2 - t / 2, y, 0.05, t, h, 0.1, frame, { skip: "btu" });
    solid.box(x + w / 2 + t / 2, y, 0.05, t, h, 0.1, frame, { skip: "btu" });
    solid.box(x, y - t, 0.1, w + 0.3, t, 0.2, options.sill ?? frame, { skip: "b" });
    if (options.cross ?? true) {
      near.box(x, y, 0.045, 0.05, h, 0.04, frame, { skip: "btu" });
      if (h > 1.3) near.box(x, y + h * 0.66, 0.045, w, 0.05, 0.04, frame, { skip: "blr" });
    }
    if (options.shutters) {
      for (const s of [-1, 1]) solid.box(x + s * (w / 2 + 0.36), y - 0.02, 0.04, 0.5, h + 0.06, 0.07, options.shutters, { skip: "b" });
    }
  }

  door(x: number, colour: string, trim: string, w = 1.05, h = 2.25) {
    const { solid, glass, near } = this.m;
    solid.box(x, 0, 0.02, w, h, 0.08, colour, { skip: "bu" });
    solid.box(x, h, 0.08, w + 0.36, 0.22, 0.2, trim, { skip: "b" });
    for (const s of [-1, 1]) solid.box(x + s * (w / 2 + 0.09), 0, 0.06, 0.18, h, 0.14, trim, { skip: "bu" });
    glass.quad([x - w * 0.3, h - 0.55, 0.075], [x + w * 0.3, h - 0.55, 0.075], [x + w * 0.3, h - 0.15, 0.075], [x - w * 0.3, h - 0.15, 0.075], GLASS, { lamp: "home", roll: this.random() });
    near.box(x, 0, 0.45, w + 0.5, 0.14, 0.7, "#b3aea2");
    near.box(x + w * 0.36, 1.05, 0.1, 0.05, 0.05, 0.1, "#c9b27a");
  }

  /** Rows of windows on one wall from the first floor up, or from the ground. */
  rows(side: "front" | "back" | "left" | "right", from: number, floors: number, frame: string, lamp: Lamp, options: { bay?: number; w?: number; h?: number; skipMiddle?: boolean; shutters?: string; cross?: boolean } = {}) {
    this.on(side);
    const wide = side === "front" || side === "back" ? this.w : this.d;
    const n = Math.max(1, Math.floor((wide - 0.8) / (options.bay ?? 2.1)));
    const step = wide / n;
    for (let f = from; f < floors; f += 1) {
      for (let i = 0; i < n; i += 1) {
        if (options.skipMiddle && f === 0 && i === Math.floor(n / 2)) continue;
        const h = options.h ?? (f === from ? 1.75 : 1.55);
        this.window((i + 0.5) * step - wide / 2, f * FLOOR + 0.95, options.w ?? 1.05, h, frame, lamp, {
          ...(options.shutters !== undefined && { shutters: options.shutters }), ...(options.cross !== undefined && { cross: options.cross }),
        });
      }
    }
  }

  walls(height: number, colour: string | Rgb, from = 0, z = 0, d = this.d) {
    this.on("front").solid.box(0, from, z - d / 2, this.w, height - from, d, colour, { skip: "tu" });
  }

  gable(height: number, rise: number, wall: string | Rgb, roof: string, over = 0.35) {
    // Ridge from front to back, triangle to the street.
    const { solid } = this.on("front");
    const [h, w, d] = [height, this.w / 2, this.d];
    solid.triangle([-w, h, 0], [w, h, 0], [0, h + rise, 0], wall);
    solid.triangle([w, h, -d], [-w, h, -d], [0, h + rise, -d], wall);
    const drop = (rise / w) * over;
    for (const s of [-1, 1]) {
      const a = [s * (w + over), h - drop, over] as const;
      const b = [s * (w + over), h - drop, -d - over] as const;
      const [top, back] = [[0, h + rise, over], [0, h + rise, -d - over]] as const;
      if (s > 0) solid.quad(a, b, back, top, roof);
      else solid.quad(b, a, top, back, roof);
      // The edge of the roof has thickness.
      const [t, up] = [0.2, 0.2];
      const e = (p: readonly [number, number, number]) => [p[0], p[1] - t, p[2]] as const;
      if (s > 0) solid.quad(e(a), a, top, e(top), tint(roof, 0.7)).quad(e(a), e(b), b, a, tint(roof, 0.7));
      else solid.quad(a, e(a), e(top), top, tint(roof, 0.7)).quad(e(b), e(a), a, b, tint(roof, 0.7));
      void up;
    }
  }

  ridge(height: number, rise: number, wall: string | Rgb, roof: string, over = 0.4) {
    // Ridge along the street.
    const { solid } = this.on("front");
    const [h, w, d] = [height, this.w / 2, this.d];
    solid.triangle([w, h, 0], [w, h, -d], [w, h + rise, -d / 2], wall);
    solid.triangle([-w, h, -d], [-w, h, 0], [-w, h + rise, -d / 2], wall);
    const drop = (rise / (d / 2)) * over;
    solid.quad([-w, h - drop, over], [w, h - drop, over], [w, h + rise, -d / 2], [-w, h + rise, -d / 2], roof);
    solid.quad([w, h - drop, -d - over], [-w, h - drop, -d - over], [-w, h + rise, -d / 2], [w, h + rise, -d / 2], roof);
    solid.box(0, h - drop - 0.16, over - 0.02, this.w, 0.18, 0.14, tint(roof, 0.65));
    solid.box(0, h + rise - 0.06, -d / 2, this.w, 0.14, 0.3, tint(roof, 0.8));
  }

  flat(height: number, wall: string | Rgb, roof: string, parapet = 0.55) {
    const { solid } = this.on("front");
    const [w, d] = [this.w, this.d];
    solid.quad([-w / 2, height, 0], [w / 2, height, 0], [w / 2, height, -d], [-w / 2, height, -d], roof);
    const c = tint("#ffffff", 0.62);
    void wall;
    for (const [x, z, bw, bd] of [[0, -0.12, w, 0.24], [0, -d + 0.12, w, 0.24], [w / 2 - 0.12, -d / 2, 0.24, d], [-w / 2 + 0.12, -d / 2, 0.24, d]] as const) {
      solid.box(x, height, z, bw, parapet, bd, c);
    }
  }

  chimney(x: number, z: number, y: number, h: number, colour: string) {
    const { solid } = this.on("front");
    solid.box(x, y, z, 0.7, h, 0.55, colour);
    solid.box(x, y + h, z, 0.82, 0.12, 0.67, tint(colour, 0.7));
    solid.cylinder(x, y + h + 0.12, z, 0.13, 0.11, 0.35, "#9c5a43", 6);
  }
}

/** Steps up the front of a gable, as on old merchants' houses. */
function stepped(house: House, height: number, rise: number, wall: string, trim: string) {
  const { solid } = house.on("front");
  const steps = 5;
  for (let i = 0; i < steps; i += 1) {
    const w = house.w * (1 - i / steps);
    const h = (rise + 0.7) / steps;
    solid.box(0, height + i * h, -0.12, w, h, 0.34, wall);
    solid.box(0, height + (i + 1) * h, -0.12, w * (i === steps - 1 ? 1 : 1) + 0.1, 0.1, 0.44, trim);
  }
}

/** A terrace of narrow homes on one lot. */
export function drawHome(m: BlockMeshes, lot: Lot, ends: Ends) {
  const style = styleOf(lot.style);
  const random = randomFor("home", lot.key);
  const halves = lot.style === "kessler" && random() < 0.6 ? 1 : 2;
  const out: Point = [Math.sin(lot.heading), Math.cos(lot.heading)];
  const left: Point = [out[1], -out[0]];
  for (let i = 0; i < halves; i += 1) {
    const w = lot.width / halves;
    const setback = lot.style === "meridia" || lot.style === "northreach" ? 1.2 * Math.floor(random() * 2) : 0;
    const origin = add(add(lot.front, scale(left, (i - (halves - 1) / 2) * w)), scale(out, -setback));
    const house = new House(m, { origin, heading: lot.heading }, w, lot.depth - setback, `${lot.key}/${i}`);
    const floors = Math.max(2, lot.floors - (random() < 0.4 ? 1 : 0));
    dwelling(house, style, floors, ends.left && i === halves - 1, ends.right && i === 0, lot.style);
    if (setback) {
      const { near } = house.on("front");
      near.box(-w / 4 - 0.4, 0, 0.6, w / 2 - 0.8, 0.55, 0.7, "#5d7a44");
      near.box(w / 4 + 0.5, 0, 0.6, w / 2 - 1.2, 0.35, 0.7, "#7b8f55");
    }
  }
}

export interface Ends {
  left: boolean;
  right: boolean;
}

function dwelling(house: House, style: Style, floors: number, openLeft: boolean, openRight: boolean, quarter: string) {
  const { random, w, d } = house;
  const wall = pick(style.walls, random());
  const roof = pick(style.roofs, random());
  const height = floors * FLOOR;
  house.walls(height, wall);
  const { solid, near } = house.on("front");
  solid.box(0, 0, 0.04, w - 0.02, 0.5, 0.12, tint(wall, 0.62), { skip: "bu" });
  const shutters = quarter === "meridia" ? style.frames : undefined;
  const bay = w > 8 ? 2.4 : w / 2;
  house.rows("front", 1, floors, style.frames, "home", { bay, ...(shutters && { shutters }) });
  house.on("front");
  const doorAt = -w / 2 + 1.25;
  house.door(doorAt, pick(style.doors, random()), style.trim);
  const wide = Math.min(2.1, w - 3.6);
  house.window(doorAt + 1.2 + (w - 1.25 - 1.2) / 2 - 0.25, 0.85, wide, 1.75, style.frames, "home");
  if (w > 8) house.window(w / 2 - 1.6, 0.85, 1.6, 1.75, style.frames, "home");
  house.rows("back", 0, floors, style.frames, "home", { bay: 2.6, cross: false });
  if (openLeft) house.rows("left", 1, floors, style.frames, "home", { bay: 4.2, cross: false });
  if (openRight) house.rows("right", 1, floors, style.frames, "home", { bay: 4.2, cross: false });
  house.on("front");
  const rise = style.roof === "gable" ? (w / 2) * style.pitch : (d / 2) * style.pitch * 0.72;
  if (style.roof === "gable") {
    house.gable(height, rise, wall, roof);
    if (quarter === "solhaven" && random() < 0.65) stepped(house, height, rise, wall, style.trim);
    else if (quarter === "solhaven") house.on("front").solid.box(0, height - 0.12, 0.1, w, 0.28, 0.3, style.trim);
    house.on("front");
    house.window(0, height + 0.3, 0.8, Math.min(1.2, rise * 0.4), style.frames, "home", { cross: false });
    if (quarter === "solhaven") near.box(0, height + rise + 0.3, 0.5, 0.12, 0.14, 1.1, "#4b3b2c"); // the hoisting beam
  } else if (style.roof === "ridge") {
    house.ridge(height, rise, wall, roof);
    if (random() < 0.6) dormer(house, height, rise, d, style, roof);
  } else {
    house.flat(height, wall, roof);
    roofGarden(house, height);
  }
  if (style.roof !== "flat") {
    const y = style.roof === "gable" ? height + rise * 0.45 : height + rise * 0.7;
    house.chimney(style.roof === "gable" ? w * 0.22 : w * 0.36, -d * 0.55, y, rise * 0.55 + 0.9, tintHex(wall));
  }
}

const tintHex = (wall: string) => (wall.startsWith("#e") || wall.startsWith("#f") ? "#a8866c" : wall);

function dormer(house: House, height: number, rise: number, d: number, style: Style, roof: string) {
  const { solid } = house.on("front");
  const [w, h, z] = [1.5, 1.35, -d * 0.13];
  const y = height + rise * 0.18;
  solid.box(0, y, z - 0.9, w, h, 1.8, style.trim, { skip: "bu" });
  solid.box(0, y + h, z - 0.8, w + 0.4, 0.14, 2.1, roof);
  const { glass } = house.m;
  glass.quad([-w / 2 + 0.2, y + 0.3, z + 0.02], [w / 2 - 0.2, y + 0.3, z + 0.02], [w / 2 - 0.2, y + h - 0.15, z + 0.02], [-w / 2 + 0.2, y + h - 0.15, z + 0.02], GLASS, { lamp: "home", roll: house.random() });
}

function roofGarden(house: House, height: number) {
  const { solid, near } = house.on("front");
  const { w, d, random } = house;
  solid.box(-w * 0.18, height, -d * 0.3, w * 0.45, 0.28, d * 0.38, "#7d8a5a");
  for (let i = 0; i < 5; i += 1) near.box(-w * 0.18 + (random() - 0.5) * w * 0.36, height + 0.2, -d * 0.3 + (random() - 0.5) * d * 0.3, 0.6, 0.3 + random() * 0.6, 0.6, pick(["#60784a", "#869a5c", "#a7a05a"], random()));
  solid.box(w * 0.25, height, -d * 0.68, 2.3, 2.2, 2.6, "#b9b6ad");
  solid.box(w * 0.25, height + 2.2, -d * 0.68, 2.6, 0.14, 2.9, "#6b6f70");
}

function sign(m: BlockMeshes, lot: Lot, text: string, board: string, ink: string, y: number, height: number, width: number, z = 0.2, x = 0) {
  if (text) m.signs.push({ text, board, ink, origin: lot.front, heading: lot.heading, x, y, z, height, width });
}

/** Goods to look at through a shop window. */
const GOODS: Record<string, readonly string[]> = {
  food: ["#c8573d", "#dba63f", "#7f9a48", "#e8d9b5", "#a5673f"], fashion: ["#4a5d78", "#b9836d", "#d8cfc0", "#7c3b47", "#69725c"],
  electronics: ["#2e3438", "#c9ced0", "#5b7c93", "#1d2225"], mobility: ["#b94a35", "#35607a", "#d9d4c6", "#3b3f42"],
  home: ["#b98d5f", "#d8c7a8", "#7a8a80", "#8c5b45"], wellness: ["#d9b7ad", "#a9c4b4", "#efe7da", "#c08f7c"],
  entertainment: ["#7a4d8c", "#d9a441", "#c44f5c", "#3f6b8a"], software: ["#4a86a8", "#e0e4e4", "#3c4a5c"],
  education: ["#a34a3a", "#d9bd7c", "#3f6b5c", "#465a7a"], energy: ["#e0b53c", "#39474f", "#8fa6a0"],
};

/** The open ground floor of a shop or hall: a lit room behind glass with real shelves. */
function shopfront(house: House, tenant: Tenant, style: Style, wall: string, deep = 4.2) {
  const { solid, pane, near } = house.on("front");
  const { w, random } = house;
  const h = 2.95;
  const inner = tenant.vacant ? tint("#b9b2a4", 0.5) : tint("#f1e4cc", 0.9);
  const lit = tenant.vacant ? {} : ({ lamp: "shop", roll: 0.05 } as const);
  // Room
  solid.quad([-w / 2 + 0.25, 0.02, -deep], [w / 2 - 0.25, 0.02, -deep], [w / 2 - 0.25, h, -deep], [-w / 2 + 0.25, h, -deep], inner, lit);
  solid.quad([-w / 2 + 0.25, 0.02, 0], [-w / 2 + 0.25, 0.02, -deep], [-w / 2 + 0.25, h, -deep], [-w / 2 + 0.25, h, 0], inner, lit);
  solid.quad([w / 2 - 0.25, 0.02, -deep], [w / 2 - 0.25, 0.02, 0], [w / 2 - 0.25, h, 0], [w / 2 - 0.25, h, -deep], inner, lit);
  solid.quad([-w / 2, 0.03, 0], [w / 2, 0.03, 0], [w / 2, 0.03, -deep], [-w / 2, 0.03, -deep], "#a98c69", lit);
  solid.quad([-w / 2, h, -deep], [w / 2, h, -deep], [w / 2, h, 0], [-w / 2, h, 0], "#d8d2c4", lit);
  // Frame: piers, riser and a doorway in the middle
  for (const x of [-w / 2 + 0.2, w / 2 - 0.2]) solid.box(x, 0, -0.12, 0.4, h, 0.3, wall, { skip: "u" });
  for (const s of [-1, 1]) {
    const [a, b] = [s * 0.75, s * (w / 2 - 0.4)];
    const [x, width] = [(a + b) / 2, Math.abs(b - a)];
    solid.box(x, 0, 0, width, 0.5, 0.16, style.doors[0]!, { skip: "u" });
    pane.quad([x - width / 2, 0.5, 0], [x + width / 2, 0.5, 0], [x + width / 2, h, 0], [x - width / 2, h, 0], "#ffffff");
    const bars = Math.max(1, Math.round(width / 2));
    for (let i = 0; i <= bars; i += 1) solid.box(x - width / 2 + (i / bars) * width, 0.5, 0, 0.07, h - 0.5, 0.1, style.frames, { skip: "tu" });
  }
  if (tenant.vacant) {
    // Shutters down
    for (const s of [-1, 1]) {
      const [a, b] = [s * 0.75, s * (w / 2 - 0.4)];
      solid.box((a + b) / 2, 0.5, 0.05, Math.abs(b - a), h - 0.5, 0.05, VACANT, { skip: "b" });
      for (let y = 0.7; y < h; y += 0.3) near.box((a + b) / 2, y, 0.09, Math.abs(b - a), 0.04, 0.03, tint(VACANT, 0.7), { skip: "b" });
    }
    solid.box(0, 0, 0.02, 1.5, h, 0.06, tint(VACANT, 0.85), { skip: "b" });
    return;
  }
  // Shelves along the back and a table in each window; how full they are is the company's real stock.
  const goods = GOODS[tenant.market ?? ""] ?? ["#b98d5f", "#7a8a80", "#d8c7a8"];
  for (let level = 0; level < 4; level += 1) {
    const y = 0.35 + level * 0.6;
    near.box(0, y, -deep + 0.3, w - 1.2, 0.05, 0.5, "#8a6b49", { skip: "b" });
    for (let x = -w / 2 + 0.9; x < w / 2 - 0.8; x += 0.42) {
      if (random() > tenant.stock) continue;
      near.box(x, y + 0.05, -deep + 0.32, 0.3, 0.2 + random() * 0.26, 0.3, pick(goods, random()), { skip: "bu", lamp: "shop", roll: 0.05 });
    }
  }
  for (const s of [-1, 1]) {
    const x = s * (w / 4 + 0.2);
    near.box(x, 0, -0.9, w / 2 - 2, 0.75, 0.8, "#9a7750");
    for (let i = 0; i < 5; i += 1) {
      if (random() > tenant.stock + 0.15) continue;
      near.box(x + (i - 2) * ((w / 2 - 2.4) / 5), 0.75, -0.9, 0.34, 0.25 + random() * 0.4, 0.34, pick(goods, random()), { skip: "u", lamp: "shop", roll: 0.05 });
    }
  }
}

function awning(house: House, colour: string, y = 2.95, reach = 1.5) {
  const { solid } = house.on("front");
  const w = house.w - 0.5;
  const n = Math.round(w / 0.75);
  for (let i = 0; i < n; i += 1) {
    const [a, b] = [-w / 2 + (i / n) * w, -w / 2 + ((i + 1) / n) * w];
    const c = i % 2 ? "#f1ece0" : colour;
    solid.quad([a, y - 0.55, reach], [b, y - 0.55, reach], [b, y + 0.15, 0.1], [a, y + 0.15, 0.1], c);
    solid.quad([b, y - 0.57, reach], [a, y - 0.57, reach], [a, y + 0.13, 0.1], [b, y + 0.13, 0.1], tint(typeof c === "string" ? c : "#ffffff", 0.6));
    solid.quad([a, y - 0.8, reach], [b, y - 0.8, reach], [b, y - 0.55, reach], [a, y - 0.55, reach], c);
  }
}

const boardOf = (tenant: Tenant) => (tenant.vacant ? "#5f6463" : tenant.colour ?? "#2f3a3f");
const labelOf = (tenant: Tenant) => (tenant.vacant ? (tenant.closed ? `${tenant.closed}: closed` : "To let") : tenant.label);
export function inkOn(hex: string): string {
  const v = parseInt(hex.slice(1), 16);
  return ((v >> 16) * 0.3 + ((v >> 8) & 255) * 0.59 + (v & 255) * 0.11) > 150 ? "#22282b" : "#f6f0e2";
}

function flags(house: House, y: number, colour: string) {
  const { solid } = house.on("front");
  for (const s of [-1, 1]) {
    const x = s * house.w * 0.3;
    solid.cylinder(x, y, -0.6, 0.05, 0.04, 4.2, "#d9d4c6", 6);
    solid.box(x + 0.75, y + 2.9, -0.6, 1.4, 1, 0.04, colour, { skip: "" });
  }
}

export function drawOutlet(m: BlockMeshes, lot: Lot, tenant: Tenant, ends: Ends) {
  const style = styleOf(lot.style);
  const house = new House(m, { origin: lot.front, heading: lot.heading }, lot.width, lot.depth, lot.key);
  const wall = pick(style.walls, house.random());
  const roof = pick(style.roofs, house.random());
  const floors = lot.floors;
  const height = floors * FLOOR + 0.3;
  house.walls(height, wall, 3.1);
  house.walls(3.1, wall, 0, -4.3, lot.depth - 4.3);
  const { solid } = house.on("front");
  for (const s of [-1, 1]) solid.box(s * (lot.width / 2 - 0.12), 0, -2.15, 0.24, 3.1, 4.3, wall, { skip: "tu" });
  shopfront(house, tenant, style, wall);
  house.on("front").solid.box(0, 3.0, 0.08, lot.width, 0.75, 0.24, boardOf(tenant));
  sign(m, lot, labelOf(tenant), boardOf(tenant), inkOn(boardOf(tenant)), 3.38, 0.56, lot.width - 1, 0.215);
  if (!tenant.vacant && tenant.colour) awning(house, tenant.colour);
  house.rows("front", 1, floors, style.frames, tenant.vacant ? "none" : "home", { bay: 2.9, w: 1.5 });
  house.rows("back", 0, floors, style.frames, "none", { bay: 3, cross: false });
  if (ends.left) house.rows("left", 1, floors, style.frames, "none", { bay: 4 });
  if (ends.right) house.rows("right", 1, floors, style.frames, "none", { bay: 4 });
  topOff(house, style, height, wall, roof);
  if (tenant.prosperity >= 2 && tenant.colour) flags(house, height, tenant.colour);
}

function topOff(house: House, style: Style, height: number, wall: string, roof: string) {
  if (style.roof === "flat") {
    house.flat(height, wall, roof);
    roofGarden(house, height);
  } else {
    const rise = (house.d / 2) * Math.min(0.62, style.pitch * 0.6);
    house.ridge(height, rise, wall, roof);
    house.on("front").solid.box(0, height - 0.2, 0.12, house.w, 0.24, 0.34, style.trim);
  }
}

/** A studio: a small headquarters with tall north-light windows and a showroom door. */
export function drawStudio(m: BlockMeshes, lot: Lot, tenant: Tenant, ends: Ends) {
  const style = styleOf(lot.style);
  const house = new House(m, { origin: lot.front, heading: lot.heading }, lot.width, lot.depth, lot.key);
  const wall = pick(style.walls, house.random());
  const floors = lot.floors + (tenant.prosperity >= 3 ? 1 : 0);
  const height = floors * FLOOR;
  const lamp: Lamp = tenant.vacant ? "none" : "work";
  house.walls(height, wall);
  const { solid } = house.on("front");
  solid.box(0, 0, 0.05, lot.width - 0.02, 0.6, 0.14, tint(wall, 0.6), { skip: "bu" });
  for (const x of [-3.9, 3.9]) house.window(x, 0.8, 2.6, 2.0, style.frames, lamp);
  house.door(0, tenant.vacant ? "#6d7170" : style.doors[0]!, style.trim, 1.7, 2.45);
  for (const s of [-1, 1]) solid.box(s * 1.75, 0, 0.12, 0.32, FLOOR - 0.35, 0.28, style.trim, { skip: "bu" });
  solid.box(0, FLOOR - 0.35, 0.16, lot.width, 0.62, 0.32, boardOf(tenant));
  sign(m, lot, labelOf(tenant), boardOf(tenant), inkOn(boardOf(tenant)), FLOOR - 0.04, 0.48, lot.width - 1.2, 0.335);
  house.rows("front", 1, floors, style.frames, lamp, { bay: 2.35, w: 1.7, h: 2.0 });
  house.rows("back", 0, floors, style.frames, lamp, { bay: 3, w: 1.4, cross: false });
  if (ends.left) house.rows("left", 0, floors, style.frames, lamp, { bay: 3.2, cross: false });
  if (ends.right) house.rows("right", 0, floors, style.frames, lamp, { bay: 3.2, cross: false });
  house.flat(height, wall, "#6f7272");
  const top = house.on("front");
  top.solid.box(0, height + 0.42, 0.05, lot.width + 0.2, 0.2, 0.5, style.trim);
  // A rooftop studio with a slanted skylight
  top.solid.box(-lot.width * 0.12, height, -lot.depth * 0.55, lot.width * 0.55, 1.5, lot.depth * 0.45, tint(wall, 0.85));
  const [x0, x1, y0, z0, z1] = [-lot.width * 0.395, lot.width * 0.155, height + 1.5, -lot.depth * 0.325, -lot.depth * 0.775];
  top.glass.quad([x0, y0, z0], [x1, y0, z0], [x1, y0 + 1.4, z1], [x0, y0 + 1.4, z1], GLASS, { lamp, roll: house.random() });
  top.solid.quad([x1, y0, z1], [x0, y0, z1], [x0, y0 + 1.4, z1], [x1, y0 + 1.4, z1], tint(wall, 0.85));
  top.solid.triangle([x1, y0, z0], [x1, y0, z1], [x1, y0 + 1.4, z1], tint(wall, 0.85));
  top.solid.triangle([x0, y0, z1], [x0, y0, z0], [x0, y0 + 1.4, z1], tint(wall, 0.85));
  if (tenant.colour && !tenant.vacant) {
    if (tenant.prosperity >= 1) flags(house, height, tenant.colour);
    house.on("front").near.box(lot.width / 2 - 0.65, 0, 0.6, 0.9, 0.6, 0.9, "#6b5a45").box(lot.width / 2 - 0.65, 0.6, 0.6, 0.7, 0.8, 0.7, "#5f7b48");
  }
}

/** Workshops and factories: brick halls with saw-tooth roofs, big steel windows, loading doors and a chimney. */
export function drawHall(m: BlockMeshes, lot: Lot, tenant: Tenant, ends: Ends) {
  const industrial = STYLES.ironvale!;
  const style = lot.style === "ironvale" ? industrial : { ...styleOf(lot.style), frames: industrial.frames };
  const house = new House(m, { origin: lot.front, heading: lot.heading }, lot.width, lot.depth, lot.key);
  const wall = lot.kind === "supplier" ? pick(["#8f8b80", "#7d8a8c", "#a08a6d"], house.random()) : pick(style.walls, house.random());
  const height = lot.kind === "workshop" ? 6.2 : 7.6;
  const lamp: Lamp = tenant.vacant ? "none" : "work";
  const { w, d } = house;
  house.walls(height, wall);
  const { solid } = house.on("front");
  // Brick piers divide the long wall
  const bays = Math.max(3, Math.round(w / 6));
  for (let i = 0; i <= bays; i += 1) solid.box(-w / 2 + (i / bays) * w, 0, 0.12, 0.55, height, 0.28, tint(wall, 0.86), { skip: "u" });
  const middle = Math.floor(bays / 2);
  for (let i = 0; i < bays; i += 1) {
    const x = -w / 2 + ((i + 0.5) / bays) * w;
    const bw = w / bays - 1.4;
    if (i === middle) {
      house.door(x, tenant.vacant ? VACANT : tenant.colour ?? "#38586b", style.trim, 1.9, 2.5);
      house.window(x, 3.4, bw, height - 4.6, style.frames, lamp);
    } else if (i % 2 === (middle + 1) % 2) {
      // Loading door with a ramp in front
      solid.box(x, 0, 0.03, bw, 3.6, 0.1, tenant.vacant ? VACANT : "#b8b3a5", { skip: "bu" });
      for (let y = 0.4; y < 3.6; y += 0.4) house.m.near.box(x, y, 0.1, bw, 0.05, 0.05, "#8e897c", { skip: "b" });
      solid.box(x, 3.6, 0.6, bw + 0.8, 0.16, 1.3, "#4a4f51");
      house.window(x, 4.4, bw, height - 5.5, style.frames, lamp);
    } else {
      house.window(x, 1.1, bw, height - 2.6, style.frames, lamp);
      for (const k of [0.25, 0.5, 0.75]) house.m.near.box(x - bw / 2 + k * bw, 1.1, 0.045, 0.06, height - 2.6, 0.05, style.frames, { skip: "btu" });
    }
  }
  house.rows("back", 0, 2, style.frames, lamp, { bay: 4, w: 2.4, h: 1.6, cross: false });
  if (ends.left) house.rows("left", 0, 2, style.frames, lamp, { bay: 4.5, w: 2.2, h: 1.6 });
  if (ends.right) house.rows("right", 0, 2, style.frames, lamp, { bay: 4.5, w: 2.2, h: 1.6 });
  sawtooth(house, height, tint(wall, 0.92), "#5a6063", lamp);
  const board = boardOf(tenant);
  house.on("front").solid.box(0, height - 0.95, 0.2, Math.min(w - 2, 15), 1.05, 0.2, board);
  sign(m, lot, labelOf(tenant), board, inkOn(board), height - 0.42, 0.8, Math.min(w - 3, 14), 0.315);
  if (lot.kind === "factory") {
    const c = house.on("front").solid;
    const x = w * 0.36;
    c.cylinder(x, 0, -d + 2.2, 1.25, 0.85, 21, tint("#9c5a43", 1), 14).cylinder(x, 19.4, -d + 2.2, 1.0, 1.0, 0.5, "#d9cfba", 14).cylinder(x, 21, -d + 2.2, 0.98, 0.9, 0.35, "#3c3f41", 14);
  }
  if (lot.kind === "supplier") {
    // Goods wait outside a supplier: crates and drums
    const { near } = house.on("front");
    for (let i = 0; i < 9; i += 1) {
      const x = -w / 2 + 2 + house.random() * (w - 4);
      if (Math.abs(x) < 2.6) continue;
      if (house.random() < 0.6) near.box(x, 0, 0.9, 1, 0.75, 0.9, pick(["#a9824f", "#94703f", "#7d6a4a"], house.random()));
      else near.cylinder(x, 0, 0.9, 0.36, 0.36, 0.95, pick(["#3f6478", "#a34a3a", "#5d6a5a"], house.random()));
    }
  }
}

function sawtooth(house: House, height: number, wall: Rgb, roof: string, lamp: Lamp) {
  const { solid, glass } = house.on("front");
  const n = Math.max(2, Math.round(house.w / 6));
  const [step, d] = [house.w / n, house.d];
  for (let i = 0; i < n; i += 1) {
    const [x0, x1, y0, y1] = [-house.w / 2 + i * step, -house.w / 2 + (i + 1) * step, height, height + 2.6];
    solid.quad([x0, y0, 0.2], [x1, y1, 0.2], [x1, y1, -d - 0.2], [x0, y0, -d - 0.2], roof);
    glass.quad([x1, y0 + 0.3, 0], [x1, y0 + 0.3, -d], [x1, y1 - 0.1, -d], [x1, y1 - 0.1, 0], GLASS, { lamp, roll: house.random() });
    solid.box(x1, y1 - 0.12, -d / 2, 0.3, 0.2, d + 0.4, tint(roof, 0.7)).box(x1, y0, -d / 2, 0.2, 0.3, d, wall);
    for (let k = 1; k < 6; k += 1) solid.box(x1 + 0.02, y0 + 0.3, (-d * k) / 6, 0.07, 2.2, 0.08, "#2e3336", { skip: "tu" });
    solid.triangle([x0, y0, 0], [x1, y0, 0], [x1, y1, 0], wall);
    solid.triangle([x1, y0, -d], [x0, y0, -d], [x1, y1, -d], wall);
  }
}

/** The covered hall where the established brands sell: a long glass barrel over open stalls. */
export function drawArcade(m: BlockMeshes, lot: Lot, brands: readonly string[], ends: Ends) {
  const style = styleOf(lot.style);
  const house = new House(m, { origin: lot.front, heading: lot.heading }, lot.width, lot.depth, lot.key);
  const wall = style.walls[0]!;
  const { w, d } = house;
  const height = 6.4;
  const bays = 8;
  const { solid } = house.on("front");
  house.walls(height, wall, 3.6);
  house.walls(3.6, wall, 0, -5, d - 5);
  house.on("front");
  for (const s of [-1, 1]) solid.box(s * (w / 2 - 0.2), 0, -2.5, 0.4, 3.6, 5, wall, { skip: "tu" });
  solid.quad([-w / 2, 0.03, 0], [w / 2, 0.03, 0], [w / 2, 0.03, -5], [-w / 2, 0.03, -5], "#b9a88c", { lamp: "shop", roll: 0.05 });
  solid.quad([-w / 2, 3.6, -5], [w / 2, 3.6, -5], [w / 2, 3.6, 0], [-w / 2, 3.6, 0], "#d8cfbd", { lamp: "shop", roll: 0.05 });
  const colours = ["#5d7a78", "#8a5a44", "#6d6a86", "#7f7a4a", "#4f6a86", "#86604f", "#5f7f5a", "#7a5566"];
  for (let i = 0; i <= bays; i += 1) {
    const x = -w / 2 + (i / bays) * w;
    solid.box(Math.min(w / 2 - 0.3, Math.max(-w / 2 + 0.3, x)), 0, -0.2, 0.6, 3.6, 0.6, style.trim, { skip: "u" });
    solid.box(x, 3.6, 0.1, 0.5, height - 3.6, 0.3, tint(wall, 0.9), { skip: "u" });
  }
  for (let i = 0; i < bays; i += 1) {
    const x = -w / 2 + ((i + 0.5) / bays) * w;
    const colour = colours[i]!;
    // A stall per bay. The brands' names stand in plain letters; no logos.
    solid.box(x, 0, -3.4, w / bays - 1.4, 1, 0.9, tint(colour, 0.8), { lamp: "shop", roll: 0.05 });
    solid.quad([x - w / bays / 2 + 0.3, 1.2, -4.95], [x + w / bays / 2 - 0.3, 1.2, -4.95], [x + w / bays / 2 - 0.3, 3, -4.95], [x - w / bays / 2 + 0.3, 3, -4.95], colour, { lamp: "shop", roll: 0.05 });
    for (let k = 0; k < 6; k += 1) house.m.near.box(x - 1.8 + k * 0.7, 1, -3.4, 0.45, 0.2 + house.random() * 0.3, 0.5, pick(["#d9bd7c", "#b9836d", "#7f9a7a", "#d8cfc0"], house.random()), { lamp: "shop", roll: 0.05, skip: "u" });
    const name = brands[i];
    if (name) {
      solid.box(x, 2.95, -0.1, w / bays - 0.8, 0.6, 0.2, "#3a4144");
      sign(m, lot, name, "#3a4144", "#f0e9da", 3.25, 0.44, w / bays - 1.1, 0.02, x);
    }
    house.window(x, 4.3, w / bays - 1.8, 1.4, style.frames, "shop");
  }
  house.rows("back", 0, 2, style.frames, "work", { bay: 4, w: 1.6, cross: false });
  if (ends.left) house.rows("left", 1, 2, style.frames, "work", { bay: 4 });
  if (ends.right) house.rows("right", 1, 2, style.frames, "work", { bay: 4 });
  const top = house.on("front");
  top.solid.box(0, height, 0.1, w + 0.3, 0.35, 0.6, style.trim).box(0, height, -d - 0.1, w + 0.3, 0.35, 0.6, style.trim);
  // Glass barrel roof
  const arcs = 9;
  for (let i = 0; i < arcs; i += 1) {
    const [a, b] = [(i / arcs) * Math.PI, ((i + 1) / arcs) * Math.PI];
    const point = (t: number) => [-d / 2 + Math.cos(t) * (d / 2), height + 0.35 + Math.sin(t) * 4.2] as const;
    const [p, q] = [point(a), point(b)];
    top.glass.quad([-w / 2, p[1], p[0]], [w / 2, p[1], p[0]], [w / 2, q[1], q[0]], [-w / 2, q[1], q[0]], i % 2 ? "#8fa8ab" : "#88a1a5", {});
    for (let k = 0; k <= 16; k += 1) {
      const x = -w / 2 + (k / 16) * w;
      top.solid.quad([x - 0.07, p[1] + 0.05, p[0] + 0.03], [x + 0.07, p[1] + 0.05, p[0] + 0.03], [x + 0.07, q[1] + 0.05, q[0] + 0.03], [x - 0.07, q[1] + 0.05, q[0] + 0.03], "#4c5a58");
    }
  }
  const semi = 14;
  for (const s of [-1, 1]) for (let i = 0; i < semi; i += 1) {
    const at = (t: number) => [s * (w / 2), height + 0.35 + Math.sin(t) * 4.2, -d / 2 + Math.cos(t) * (d / 2)] as const;
    const [p, q] = [at((i / semi) * Math.PI), at(((i + 1) / semi) * Math.PI)];
    const c = [s * (w / 2), height + 0.35, -d / 2] as const;
    if (s > 0) top.solid.triangle(c, p, q, wall); else top.solid.triangle(c, q, p, wall);
    if (s > 0) top.solid.triangle(p, c, q, wall); 
  }
}

/** The bank and the city hall: stone, columns, a pediment; the hall also has a clock tower. */
export function drawCivic(m: BlockMeshes, lot: Lot, label: string, tower: boolean, clock: boolean) {
  const house = new House(m, { origin: lot.front, heading: lot.heading }, lot.width, lot.depth, lot.key);
  const stone = tower ? "#d9cdb4" : "#c9c6bb";
  const roof = "#5f8c7c"; // copper
  const { w, d } = house;
  const height = 3 * FLOOR + 1;
  house.walls(height, stone);
  house.rows("front", 0, 3, "#efe8d8", "work", { bay: 3, w: 1.3, h: 2, skipMiddle: true });
  house.rows("back", 0, 3, "#efe8d8", "work", { bay: 3, w: 1.3, cross: false });
  house.rows("left", 0, 3, "#efe8d8", "work", { bay: 3, w: 1.3 });
  house.rows("right", 0, 3, "#efe8d8", "work", { bay: 3, w: 1.3 });
  const { solid } = house.on("front");
  solid.box(0, 0, 0.1, w, 0.8, 0.3, tint(stone, 0.7), { skip: "u" });
  house.door(0, "#3b3029", "#efe8d8", 1.9, 3);
  const portico = Math.min(12, w * 0.6);
  for (let i = 0; i < 6; i += 1) {
    const x = -portico / 2 + (i / 5) * portico;
    if (Math.abs(x) < 1.1) continue;
    solid.cylinder(x, 0, 0.75, 0.36, 0.3, height - 2.4, "#e9e1cf", 12).box(x, height - 2.4, 0.75, 0.85, 0.25, 0.85, "#efe8d8");
  }
  solid.box(0, height - 2.15, 0.6, portico + 1.2, 1.1, 1.3, "#e9e1cf");
  sign(m, lot, label, "#e9e1cf", "#3b3029", height - 1.6, 0.7, portico, 1.26);
  for (const s of [1, -1]) solid.triangle([-portico / 2 - 0.6, height - 1.05, s > 0 ? 1.2 : 0], [portico / 2 + 0.6, height - 1.05, s > 0 ? 1.2 : 0], [0, height + 1.4, s > 0 ? 1.2 : 0], "#e0d7c3");
  solid.quad([portico / 2 + 0.8, height - 1.1, 1.3], [portico / 2 + 0.8, height - 1.1, -0.2], [0, height + 1.5, -0.2], [0, height + 1.5, 1.3], roof);
  solid.quad([-portico / 2 - 0.8, height - 1.1, -0.2], [-portico / 2 - 0.8, height - 1.1, 1.3], [0, height + 1.5, 1.3], [0, height + 1.5, -0.2], roof);
  solid.box(0, height - 0.1, -d / 2, w + 0.7, 0.4, d + 0.7, "#e0d7c3");
  house.ridge(height + 0.3, 3.4, stone, roof);
  if (!tower) return;
  const t = house.on("front");
  const z = -d * 0.42;
  t.solid.box(0, height, z, 5.4, 13, 5.4, stone, { skip: "u" }).box(0, height + 13, z, 6.2, 0.5, 6.2, "#efe8d8");
  t.solid.box(0, height + 13.5, z, 4.2, 3, 4.2, "#e9e1cf");
  t.solid.cylinder(0, height + 16.5, z, 3.3, 0.05, 6.5, roof, 4);
  if (clock) for (const s of [0, 1, 2, 3]) {
    const a = (s * Math.PI) / 2;
    const n = [Math.sin(a), Math.cos(a)] as const;
    const p = (r: number, k: number): readonly [number, number, number] => [n[0] * 2.74 + n[1] * Math.sin(k) * r, height + 10 + Math.cos(k) * r, z + n[1] * 2.74 - n[0] * Math.sin(k) * r];
    for (let i = 0; i < 20; i += 1) {
      const [u, v] = [(i / 20) * 2 * Math.PI, ((i + 1) / 20) * 2 * Math.PI];
      t.solid.quad(p(1.75, u), p(0, 0), p(0, 0), p(1.75, v), "#f4ecd8", { lamp: "street" });
    }
  }
}

/** Open ground between buildings: a hedge, a small lawn. The trees are planted by nature.tsx. */
export function drawGarden(m: BlockMeshes, lot: Lot) {
  const { solid, near } = new House(m, { origin: lot.front, heading: lot.heading }, lot.width, lot.depth, lot.key).on("front");
  solid.box(0, 0.02, -lot.depth / 2, lot.width - 0.6, 0.05, lot.depth - 0.6, "#76884c");
  for (const s of [-1, 1]) solid.box(s * (lot.width / 4 + 0.6), 0, -0.4, lot.width / 2 - 1.8, 0.95, 0.6, "#55703f");
  near.box(0, 0.03, -lot.depth / 4, 1.3, 0.05, lot.depth / 2, "#b0a48c");
}
