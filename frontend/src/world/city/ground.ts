/** Everything flat: streets, pavements, yards, squares, the canal with its quays and bridges, the harbour and the hills around. */
import { BufferGeometry, Float32BufferAttribute } from "three";
import type { Point } from "../contract.ts";
import { add, inset, lerp, scale, sub, unit, type Quad } from "../layout/geometry.ts";
import { ROAD, type Cell, type Plan } from "../layout/plan.ts";
import { Builder, tint } from "./builder.ts";
import { GROUND } from "./palette.ts";

export const ROAD_Y = -0.12;
export const WATER_Y = -1.7;
const ORIGIN: Point = [0, 0];

export interface GroundMeshes {
  asphalt: BufferGeometry;
  paving: BufferGeometry;
  plaza: BufferGeometry;
  grass: BufferGeometry;
  /** Kerbs, markings, quay walls, parapets. */
  solid: BufferGeometry;
  terrain: BufferGeometry;
}

export function drawGround(plan: Plan): GroundMeshes {
  const b = { asphalt: new Builder(), paving: new Builder(), plaza: new Builder(), grass: new Builder(), solid: new Builder() };
  for (const x of Object.values(b)) x.at(ORIGIN, 0);
  for (const cell of plan.cells) {
    const quad = cornersOf(plan, cell);
    // The street around the cell, half its width on each side.
    for (let i = 0; i < 4; i += 1) {
      const j = (i + 1) % 4;
      b.asphalt.ground([quad[i]!, quad[j]!, cell.kerb[j]!, cell.kerb[i]!], ROAD_Y, GROUND.asphalt);
      b.solid.wall(cell.kerb[i]!, cell.kerb[j]!, ROAD_Y - 0.02, 0, GROUND.kerb);
    }
    const lip = inset(cell.kerb, [0.32, 0.32, 0.32, 0.32]);
    ring(b.solid, cell.kerb, lip, 0.004, GROUND.kerb);
    ring(b.paving, lip, cell.build, 0, GROUND.paving);
    if (cell.use === "canal") canal(b.solid, cell);
    else if (cell.use === "park") {
      b.grass.ground(cell.build, 0.03, GROUND.grass);
      parkPaths(b.plaza, cell);
    }
    else if (cell.use === "square") b.plaza.ground(cell.build, 0.004, GROUND.plaza);
    else {
      b.plaza.ground(cell.build, -0.01, GROUND.yard);
      const garden = inset(cell.build, [12.5, 0.6, 12.5, 0.6]);
      const industrial = plan.lots.some((l) => l.cell === cell.index && ["factory", "workshop", "supplier"].includes(l.kind));
      if (!industrial) b.grass.ground(garden, 0.02, "#7d8a52");
    }
  }
  crossings(b.plaza, b.solid, plan);
  markings(b.solid, plan);
  edge(b, plan);
  return {
    asphalt: b.asphalt.build(), paving: b.paving.build(), plaza: b.plaza.build(), grass: b.grass.build(), solid: b.solid.build(), terrain: terrain(plan),
  };
}

export function cornersOf(plan: Plan, cell: Cell): Quad {
  const at = (c: number, r: number) => plan.nodes[r * (plan.cols + 1) + c]!;
  return [at(cell.col, cell.row), at(cell.col + 1, cell.row), at(cell.col + 1, cell.row + 1), at(cell.col, cell.row + 1)];
}

function ring(b: Builder, outer: Quad, inner: Quad, y: number, colour: string) {
  for (let i = 0; i < 4; i += 1) {
    const j = (i + 1) % 4;
    b.ground([outer[i]!, outer[j]!, inner[j]!, inner[i]!], y, colour);
  }
}

/** Gravel from the middle of every side to a round path, with the lawn inside it. */
function parkPaths(b: Builder, cell: Cell) {
  const [gravel, y] = ["#cbb994", 0.045];
  const strip = (u0: number, v0: number, u1: number, v1: number) =>
    b.ground([middleOf(cell, u0, v0), middleOf(cell, u1, v0), middleOf(cell, u1, v1), middleOf(cell, u0, v1)], y, gravel);
  const [r0, r1] = [0.15, 0.185];
  const flat = Math.hypot(...sub(cell.build[1], cell.build[0])) / Math.hypot(...sub(cell.build[3], cell.build[0]));
  const on = (t: number, r: number) => middleOf(cell, 0.5 + Math.sin(t) * r, 0.5 - Math.cos(t) * r * flat);
  strip(0.485, 0, 0.515, 0.5 - r0 * flat);
  strip(0.485, 0.5 + r0 * flat, 0.515, 1);
  strip(0, 0.5 - 0.015 * flat, 0.5 - r0, 0.5 + 0.015 * flat);
  strip(0.5 + r0, 0.5 - 0.015 * flat, 1, 0.5 + 0.015 * flat);
  for (let i = 0; i < 36; i += 1) {
    const [t, u] = [(i / 36) * 2 * Math.PI, ((i + 1) / 36) * 2 * Math.PI];
    b.ground([on(t, r1), on(u, r1), on(u, r0), on(t, r0)], y + 0.002, gravel);
  }
}

function canal(b: Builder, cell: Cell) {
  const [nw, ne, se, sw] = cell.build;
  // Quay walls on both banks, and arches under the bridges at either end.
  for (const [p, q] of [[ne, se], [sw, nw]] as const) {
    b.wall(q, p, WATER_Y - 1, 0, GROUND.quay);
  }
  for (const [p, q] of [[nw, ne], [se, sw]] as const) {
    b.wall(q, p, -0.75, 0, tint(GROUND.brick, 0.9));
    // Parapet with a stone cap
    const along = unit(sub(q, p));
    const inward: Point = [-along[1], along[0]];
    strip(b, p, q, inward, 0.35, 0, 0.95, GROUND.brick);
    strip(b, add(p, scale(inward, -0.06)), add(q, scale(inward, -0.06)), inward, 0.47, 0.95, 1.07, "#d6cbb5");
  }
  for (const [p, q] of [[ne, se], [sw, nw]] as const) {
    const along = unit(sub(q, p));
    const inward: Point = [-along[1], along[0]];
    strip(b, add(p, scale(inward, -0.5)), add(q, scale(inward, -0.5)), inward, 0.6, 0, 0.16, "#b9b09d");
  }
}

/** A low wall from p to q with some thickness. */
function strip(b: Builder, p: Point, q: Point, side: Point, thick: number, y0: number, y1: number, colour: string) {
  const [r, s] = [add(q, scale(side, thick)), add(p, scale(side, thick))];
  b.wall(q, p, y0, y1, colour).wall(s, r, y0, y1, colour).wall(p, s, y0, y1, colour).wall(r, q, y0, y1, colour);
  b.quad([p[0], y1, p[1]], [s[0], y1, s[1]], [r[0], y1, r[1]], [q[0], y1, q[1]], colour);
}

/** Crossings are raised to pavement height, so people walk on level brick and traffic slows down. */
function crossings(b: Builder, solid: Builder, plan: Plan) {
  const cellAt = (c: number, r: number) => (c >= 0 && r >= 0 && c < plan.cols && r < plan.rows ? plan.cells[r * plan.cols + c] : undefined);
  const Y = -0.008;
  const reach = 4;
  for (let r = 0; r <= plan.rows; r += 1) {
    for (let c = 0; c <= plan.cols; c += 1) {
      const [nw, ne, se, sw] = [cellAt(c - 1, r - 1)?.kerb, cellAt(c, r - 1)?.kerb, cellAt(c, r)?.kerb, cellAt(c - 1, r)?.kerb];
      const node = plan.nodes[r * (plan.cols + 1) + c]!;
      // Kerb corners around this crossing; at the rim of the city the missing ones are mirrored.
      const mirror = (p: Point): Point => sub(scale(node, 2), p);
      const a = nw?.[2] ?? (se ? mirror(se[0]) : null);
      const d = se?.[0] ?? (nw ? mirror(nw[2]) : null);
      const e = ne?.[3] ?? (sw ? mirror(sw[1]) : d && a ? [d[0], a[1]] as Point : null);
      const f = sw?.[1] ?? (ne ? mirror(ne[3]) : d && a ? [a[0], d[1]] as Point : null);
      const corners = a && d ? [a, e, d, f] : e && f ? [mirror(f), e, mirror(e), f] : null;
      if (!corners || corners.some((p) => !p)) continue;
      const [A, E, D, F] = corners as [Point, Point, Point, Point];
      b.ground([A, E, D, F], Y, GROUND.brick);
      // One arm per street that really leaves from here.
      const arms: [Point, Point, Point, boolean][] = [
        [A, E, [0, -1], r > 0], [E, D, [1, 0], c < plan.cols], [D, F, [0, 1], r < plan.rows], [F, A, [-1, 0], c > 0],
      ];
      for (const [p, q, , exists] of arms) {
        if (!exists) continue;
        const across = unit(sub(q, p));
        const out: Point = [across[1], -across[0]];
        const [p2, q2] = [add(p, scale(out, reach)), add(q, scale(out, reach))];
        b.ground([p2, q2, q, p], Y, GROUND.brick);
        b.ground([add(p2, scale(out, 0.9)), add(q2, scale(out, 0.9)), q2, p2], (Y + ROAD_Y) / 2 - 0.02, tint(GROUND.brick, 0.8));
        // Zebra
        const width = Math.hypot(q[0] - p[0], q[1] - p[1]);
        for (let s = 0.45; s < width - 0.3; s += 1) {
          const m = add(p, scale(across, s));
          const [i, j] = [add(m, scale(out, 0.9)), add(m, scale(out, 3.3))];
          solid.ground([j, add(j, scale(across, 0.5)), add(i, scale(across, 0.5)), i], Y + 0.006, GROUND.marking);
        }
      }
    }
  }
}

function markings(b: Builder, plan: Plan) {
  const width = plan.cols + 1;
  const dash = (p: Point, q: Point) => {
    const along = unit(sub(q, p));
    const side: Point = [-along[1], along[0]];
    const length = Math.hypot(q[0] - p[0], q[1] - p[1]);
    for (let s = 10; s < length - 11; s += 4.5) {
      const [i, j] = [add(p, scale(along, s)), add(p, scale(along, s + 2))];
      const w = 0.07;
      b.ground([add(i, scale(side, -w)), add(j, scale(side, -w)), add(j, scale(side, w)), add(i, scale(side, w))], ROAD_Y + 0.006, GROUND.marking);
    }
  };
  plan.nodes.forEach((node, i) => {
    if (i % width < plan.cols) dash(node, plan.nodes[i + 1]!);
    if (i + width < plan.nodes.length) dash(node, plan.nodes[i + width]!);
  });
}

/** The nodes around the rim, clockwise from the north-west, with the outward direction at each. */
export function rim(plan: Plan): { at: Point; out: Point; side: "north" | "east" | "south" | "west" }[] {
  const at = (c: number, r: number) => plan.nodes[r * (plan.cols + 1) + c]!;
  const line: { at: Point; side: "north" | "east" | "south" | "west" }[] = [];
  for (let c = 0; c < plan.cols; c += 1) line.push({ at: at(c, 0), side: "north" });
  for (let r = 0; r < plan.rows; r += 1) line.push({ at: at(plan.cols, r), side: "east" });
  for (let c = plan.cols; c > 0; c -= 1) line.push({ at: at(c, plan.rows), side: "south" });
  for (let r = plan.rows; r > 0; r -= 1) line.push({ at: at(0, r), side: "west" });
  return line.map((p, i) => {
    const n = line.length;
    const [before, after] = [unit(sub(p.at, line[(i + n - 1) % n]!.at)), unit(sub(line[(i + 1) % n]!.at, p.at))];
    const [u, v]: [Point, Point] = [[before[1], -before[0]], [after[1], -after[0]]];
    const mid = unit(add(u, v));
    return { ...p, out: scale(mid, 1 / Math.max(0.5, mid[0] * v[0] + mid[1] * v[1])) };
  });
}

/** Outside the last street: a verge on land, a promenade and a quay on the sea side. */
function edge(b: Record<"asphalt" | "paving" | "grass" | "solid", Builder>, plan: Plan) {
  const line = rim(plan);
  const n = line.length;
  for (let i = 0; i < n; i += 1) {
    const [p, q] = [line[i]!, line[(i + 1) % n]!];
    const at = (r: typeof p, d: number) => add(r.at, scale(r.out, d));
    const band = (d0: number, d1: number): Point[] => [at(p, d1), at(q, d1), at(q, d0), at(p, d0)];
    b.asphalt.ground(band(0, ROAD / 2), ROAD_Y, GROUND.asphalt);
    b.solid.wall(at(q, ROAD / 2), at(p, ROAD / 2), ROAD_Y - 0.02, 0, GROUND.kerb);
    b.solid.ground(band(ROAD / 2, ROAD / 2 + 0.32), 0.004, GROUND.kerb);
    const sea = p.side === "south";
    if (sea) {
      b.paving.ground(band(ROAD / 2 + 0.32, 15), 0, "#b3aa99");
      b.solid.ground(band(14.4, 15.2), 0.16, "#c9bfab");
      b.solid.wall(at(q, 15.2), at(p, 15.2), WATER_Y - 2, 0.16, GROUND.quay).wall(at(p, 14.4), at(q, 14.4), 0, 0.16, "#c9bfab");
    } else {
      b.paving.ground(band(ROAD / 2 + 0.32, 7.2), 0, GROUND.paving);
      b.grass.ground(band(7.2, 24), 0.0, GROUND.grass);
      if (line[(i + 1) % n]!.side === "south" || p.side === "south") b.solid.wall(at(q, 24), at(p, 24), WATER_Y - 2, 0, GROUND.quay);
    }
  }
}

/** Distance to the rim of the city, negative inside; good enough for hills. */
export function outside(plan: Plan, x: number, z: number): number {
  const u = x - 7 * Math.sin(z / 78 + 0.6);
  const v = z - 6 * Math.sin(x / 105) - 2.5 * Math.sin(x / 47 + 1);
  const { west, east, north, south } = plan.bounds;
  const dx = Math.max(west + 8 - u, u - east + 8);
  const dz = Math.max(north + 6 - v, v - south + 6);
  return dx > 0 && dz > 0 ? Math.hypot(dx, dz) : Math.max(dx, dz);
}

function noise(x: number, z: number): number {
  return Math.sin(x * 0.011 + 1.3) * Math.cos(z * 0.013 - 0.4) + 0.5 * Math.sin(x * 0.027 + z * 0.021) + 0.25 * Math.sin(x * 0.061 - z * 0.053 + 2);
}

/** Height of the land around the city: hills in the north, fields at the sides, the sea in the south. */
export function landHeight(plan: Plan, x: number, z: number): number {
  const d = outside(plan, x, z);
  if (d < 14) return -5;
  // The harbour lies open in front of the city; the coast bends out on both sides of it.
  const beside = Math.min(1, Math.max(0, (Math.max(plan.bounds.west - x, x - plan.bounds.east) - 10) / 160));
  const shore = plan.bounds.south - 14 + beside * (60 + 26 * Math.sin(x / 90) + 10 * Math.sin(x / 31));
  const inland = shore - z;
  const rise = Math.max(0, d - 14);
  const northward = Math.min(1, Math.max(0, (plan.bounds.north + 60 - z) / 420));
  // Long, round ridges: the ground is drawn coarsely far away, so short waves would turn into spikes.
  const ridge = 120 * northward * (1 - Math.exp(-rise / 430)) * (0.85 + 0.38 * noise(x * 0.36, z * 0.36));
  const hills = rise * 0.03 * (1 + 0.4 * noise(x * 0.7, z * 0.7)) + ridge;
  return Math.min(hills - 0.1, inland * 0.09 - 0.4 + hills * Math.min(1, Math.max(0, inland / 140)));
}

function terrain(plan: Plan): BufferGeometry {
  const { west, east, north, south } = plan.bounds;
  const [cx, cz] = [(west + east) / 2, (north + south) / 2];
  // Fine near the city, coarse towards the horizon.
  const axis = (half: number) => {
    const out: number[] = [];
    for (let i = -46; i <= 46; i += 1) {
      const t = i / 46;
      out.push(Math.sign(t) * (Math.abs(t) * (half + 60) * 0.75 + Math.abs(t) ** 5 * 1500));
    }
    return out;
  };
  const [xs, zs] = [axis((east - west) / 2).map((x) => x + cx), axis((south - north) / 2).map((z) => z + cz)];
  const [positions, colors, uvs, index]: [number[], number[], number[], number[]] = [[], [], [], []];
  const tones = { grass: tint("#7b8a50", 1), rock: tint("#8b8778", 1), sand: tint("#c8b78e", 1), forest: tint("#4f6540", 1) };
  for (const z of zs) for (const x of xs) {
    const y = landHeight(plan, x, z);
    positions.push(x, y, z);
    uvs.push(x, z);
    const base = y < 0.5 ? tones.sand : y > 85 ? tones.rock : tones.grass;
    const other = y > 85 ? tones.rock : tones.forest;
    const mix = Math.min(1, Math.max(0, (y - 6) / 45 + 0.25 * noise(x * 1.7, z * 1.7)));
    const c = [0, 1, 2].map((i) => base[i]! + (other[i]! - base[i]!) * mix) as [number, number, number];
    const k = 0.9 + 0.12 * noise(x * 2, z * 2);
    colors.push(c[0] * k, c[1] * k, c[2] * k);
  }
  const w = xs.length;
  for (let j = 0; j + 1 < zs.length; j += 1) for (let i = 0; i + 1 < w; i += 1) {
    const a = j * w + i;
    index.push(a, a + w, a + 1, a + 1, a + w, a + w + 1);
  }
  const geometry = new BufferGeometry();
  geometry.setAttribute("position", new Float32BufferAttribute(positions, 3));
  geometry.setAttribute("color", new Float32BufferAttribute(colors, 3));
  geometry.setAttribute("uv", new Float32BufferAttribute(uvs, 2));
  geometry.setIndex(index);
  geometry.computeVertexNormals();
  return geometry;
}

export const middleOf = (cell: Cell, u: number, v: number): Point =>
  lerp(lerp(cell.build[0], cell.build[1], u), lerp(cell.build[3], cell.build[2], u), v);
