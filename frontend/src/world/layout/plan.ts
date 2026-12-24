/**
 * The street plan of Novara: one harbour city whose five districts are the five regions of the simulation.
 *
 * The plan is a pure function of what exists in the database. Every studio, workshop, factory, outlet, supplier and home has one
 * lot, at the same address for the whole life of the world. Streets come from a gently bent grid of cells; a cell is a city block,
 * a park, or a stretch of the canal. More residents means more cells, never smaller ones.
 */
import type { Place, PlaceId, Point, Spot } from "../contract.ts";
import { add, centroid, dist, heading, inset, lerp, randomFor, rounded, scale, sub, unit, type Quad } from "./geometry.ts";

export type Trade = "studio" | "workshop" | "factory" | "outlet";
export type LotKind = Trade | "supplier" | "arcade" | "bank" | "city_hall" | "home" | "garden";

export interface CityFacts {
  regions: readonly { id: number; key: string }[];
  properties: readonly { id: number; region_id: number; kind: string }[];
  suppliers: readonly { id: number; region_id: number }[];
  residents: readonly { id: number; region_id: number }[];
}

export interface Lot {
  /** The place that stands here; homes hold several residents and have their own key. */
  key: string;
  kind: LotKind;
  regionId: number;
  style: string;
  cell: number;
  /** Middle of the front wall, on the building line. */
  front: Point;
  /** Direction from the front wall to the street. */
  heading: number;
  width: number;
  depth: number;
  floors: number;
}

export type CellUse = "block" | "park" | "square" | "canal";

export interface Cell {
  index: number;
  col: number;
  row: number;
  use: CellUse;
  regionId: number;
  /** Kerb line, walking line and building line. */
  kerb: Quad;
  walk: Quad;
  build: Quad;
  centre: Point;
}

export interface Plan {
  cols: number;
  rows: number;
  /** (cols + 1) x (rows + 1) crossings, row by row. */
  nodes: readonly Point[];
  cells: readonly Cell[];
  lots: readonly Lot[];
  benches: readonly Spot[];
  canalCol: number;
  places: ReadonlyMap<PlaceId, Place & { cell: number; side: Side }>;
  /** For a home building: the residents who live there. */
  homes: ReadonlyMap<string, readonly number[]>;
  bounds: { west: number; east: number; north: number; south: number };
  districts: readonly { regionId: number; key: string; centre: Point }[];
}

/** Which side of its cell a building faces. */
export type Side = "north" | "south";

export const ROAD = 7;
export const PAVEMENT = 4;
const WALK_LINE = 2.1;
const UNIT = 12;
const UNITS_PER_SIDE = 4;
const CELL_X = UNIT * UNITS_PER_SIDE + 2 * PAVEMENT + ROAD;
const CELL_Z = 57;
const CANAL_X = 32;
const RESIDENTS_PER_HOME = 7;

const UNITS: Record<LotKind, number> = {
  studio: 1, outlet: 1, home: 1, garden: 1, workshop: 2, bank: 2, factory: 4, supplier: 4, arcade: 4, city_hall: 4,
};
const DEPTH: Record<LotKind, number> = {
  studio: 11, outlet: 12, home: 11, garden: 11, workshop: 14, bank: 14, factory: 16, supplier: 16, arcade: 15, city_hall: 15,
};

/** Where each district lies, from north-west (0, 0) to south-east (1, 1). The sea is south, the hills are north. */
const ANCHORS: Record<string, Point> = {
  northreach: [0.12, 0.0], kessler: [0.78, 0.0], meridia: [0.0, 0.85], solhaven: [0.52, 0.95], ironvale: [1.0, 0.85],
};
const CAPITAL = "solhaven";

interface Item {
  key: string;
  kind: LotKind;
}

function itemsOf(facts: CityFacts, regionId: number, capital: boolean) {
  const own = facts.properties.filter((p) => p.region_id === regionId);
  const of = (kind: Trade): Item[] => own.filter((p) => p.kind === kind).map((p) => ({ key: `property:${p.id}`, kind }));
  const people = facts.residents.filter((r) => r.region_id === regionId).map((r) => r.id);
  const count = Math.max(3, Math.ceil(people.length / RESIDENTS_PER_HOME));
  const homes = Array.from({ length: count }, (_, i): Item => ({ key: `homes:${regionId}:${i}`, kind: "home" }));
  const residents = homes.map((_, i) => people.filter((_, n) => n % count === i));
  const centre: Item[] = [{ key: `arcade:${regionId}`, kind: "arcade" }];
  if (capital) centre.push({ key: "city_hall", kind: "city_hall" }, { key: "bank", kind: "bank" });
  // Shops near the square, then studios between homes, then a quieter edge.
  const light = weave(of("outlet"), of("studio"), 1);
  return {
    centre,
    light: weave(light, homes, light.length / Math.max(1, homes.length)),
    heavy: [
      ...of("workshop"), ...of("factory"),
      ...facts.suppliers.filter((s) => s.region_id === regionId).map((s): Item => ({ key: `supplier:${s.id}`, kind: "supplier" })),
    ],
    homes: homes.map((h, i) => [h.key, residents[i]!] as const),
  };
}

/** Mixes two lists evenly: `ratio` items of the first for each one of the second. */
function weave(a: readonly Item[], b: readonly Item[], ratio: number): Item[] {
  const out: Item[] = [];
  let [i, j, credit] = [0, 0, 0];
  while (i < a.length || j < b.length) {
    credit += ratio;
    while ((credit >= 1 || j >= b.length) && i < a.length) {
      out.push(a[i++]!);
      credit -= 1;
    }
    if (j < b.length) out.push(b[j++]!);
  }
  return out;
}

const unitsOf = (items: readonly Item[]) => items.reduce((n, i) => n + UNITS[i.kind], 0);
/** Heavy buildings do not share a side with light ones, so each kind rounds up to whole sides. */
const sidesOf = (items: ReturnType<typeof itemsOf>) =>
  Math.ceil(unitsOf(items.light) / UNITS_PER_SIDE) + packed(items.heavy).length + packed(items.centre).length;

/** Fills sides of four units in order. */
function packed(items: readonly Item[]): Item[][] {
  const sides: Item[][] = [];
  for (const item of items) {
    const side = sides.at(-1);
    if (side && unitsOf(side) + UNITS[item.kind] <= UNITS_PER_SIDE) side.push(item);
    else sides.push([item]);
  }
  return sides;
}

export function planCity(facts: CityFacts): Plan {
  const regions = [...facts.regions].sort((a, b) => a.id - b.id);
  const capital = regions.find((r) => r.key === CAPITAL) ?? regions[0];
  const programme = new Map(regions.map((r) => [r.id, itemsOf(facts, r.id, r === capital)]));
  // One side of the square stays open, and every district has at least one park.
  const wanted = new Map(regions.map((r) => {
    const cells = Math.ceil((sidesOf(programme.get(r.id)!) + 1) / 2);
    return [r.id, cells + Math.max(1, Math.round(cells / 9))];
  }));
  const total = [...wanted.values()].reduce((a, b) => a + b, 0);
  const cityCols = Math.max(3, Math.round(Math.sqrt(total * 1.5)));
  const rows = Math.max(2, Math.ceil(total / cityCols));
  const cols = cityCols + 1; // one more for the canal
  const canalCol = Math.max(1, Math.round(cityCols * 0.4));

  const nodes = lattice(cols, rows, canalCol);
  const node = (c: number, r: number) => nodes[r * (cols + 1) + c]!;
  const owner = shareOut(regions, wanted, cityCols, rows);

  const cells: Cell[] = [];
  for (let row = 0; row < rows; row += 1) {
    for (let col = 0; col < cols; col += 1) {
      const quad: Quad = [node(col, row), node(col + 1, row), node(col + 1, row + 1), node(col, row + 1)];
      const ring = (d: number) => inset(quad, [d, d, d, d]);
      const canal = col === canalCol;
      const land = col > canalCol ? col - 1 : col;
      cells.push({
        index: cells.length, col, row, use: canal ? "canal" : "park",
        regionId: canal ? 0 : owner[row * cityCols + land]!,
        kerb: ring(ROAD / 2), walk: ring(ROAD / 2 + WALK_LINE), build: ring(ROAD / 2 + PAVEMENT), centre: centroid(quad),
      });
    }
  }

  const lots: Lot[] = [];
  const homes = new Map<string, readonly number[]>();
  const districts: Plan["districts"][number][] = [];
  const middle = centroid([node(0, 0), node(cols, 0), node(cols, rows), node(0, rows)]);
  for (const region of regions) {
    const items = programme.get(region.id)!;
    for (const [key, ids] of items.homes) homes.set(key, ids);
    const own = cells.filter((c) => c.regionId === region.id && c.use !== "canal");
    const heart = scale(own.reduce<Point>((a, c) => add(a, c.centre), [0, 0]), 1 / Math.max(1, own.length));
    own.sort((a, b) => dist(a.centre, heart) - dist(b.centre, heart) || a.index - b.index);
    const square = own.shift();
    if (!square) continue;
    districts.push({ regionId: region.id, key: region.key, centre: square.centre });
    square.use = "square";
    const place = (side: Item[], cell: Cell, face: Side) => lots.push(...layOut(side, cell, face, region));

    const [arcade, ...civic] = packed(items.centre);
    place(arcade!, square, "north");
    // Industry goes to the rim of the city, away from the square.
    const rim = [...own].sort((a, b) => dist(b.centre, middle) - dist(a.centre, middle) || a.index - b.index);
    const heavy = packed(items.heavy);
    while (heavy.length) {
      const cell = rim.shift()!;
      cell.use = "block";
      place(heavy.shift()!, cell, "north");
      place(heavy.shift() ?? [], cell, "south");
    }
    const quiet = own.filter((c) => c.use !== "block");
    const light = [...civic, ...packed(items.light)];
    const needed = Math.ceil(light.length / 2);
    // The park sits among the homes: as soon as there is a cell to spare, the third one.
    const parks = new Set(quiet.length > needed ? [Math.min(2, quiet.length - 1)] : []);
    quiet.forEach((cell, i) => {
      if (parks.has(i) || !light.length) return;
      cell.use = "block";
      place(light.shift()!, cell, "north");
      place(light.shift() ?? [], cell, "south");
    });
  }

  const benches = benchesOf(cells);
  const west = Math.min(...nodes.map((n) => n[0]));
  const east = Math.max(...nodes.map((n) => n[0]));
  const north = Math.min(...nodes.map((n) => n[1]));
  const south = Math.max(...nodes.map((n) => n[1]));
  return {
    cols, rows, nodes, cells, lots, benches, canalCol, homes, districts, bounds: { west, east, north, south },
    places: new Map([...placesOf(lots, homes, benches), ...parksOf(cells, benches, regions)]),
  };
}

/** Crossings of a grid that bends a little, so that streets curve and no two blocks are quite the same. */
function lattice(cols: number, rows: number, canalCol: number): Point[] {
  const width = (cols - 1) * CELL_X + CANAL_X;
  const depth = rows * CELL_Z;
  const nodes: Point[] = [];
  for (let r = 0; r <= rows; r += 1) {
    for (let c = 0; c <= cols; c += 1) {
      const x = c * CELL_X - (c > canalCol ? CELL_X - CANAL_X : 0) - width / 2;
      const z = r * CELL_Z - depth / 2;
      nodes.push([x + 7 * Math.sin(z / 78 + 0.6), z + 6 * Math.sin(x / 105) + 2.5 * Math.sin(x / 47 + 1)]);
    }
  }
  return nodes;
}

/** Gives every district a compact group of cells around its own corner of the map. */
function shareOut(regions: CityFacts["regions"], wanted: ReadonlyMap<number, number>, cols: number, rows: number): number[] {
  const owner = new Array<number>(cols * rows).fill(0);
  const left = new Map(wanted);
  const at = (i: number): Point => [((i % cols) + 0.5) / cols, (Math.floor(i / cols) + 0.5) / rows];
  const anchor = (r: { key: string }, i: number): Point =>
    ANCHORS[r.key] ?? [0.5 + 0.5 * Math.cos((i / regions.length) * 2 * Math.PI), 0.5 + 0.5 * Math.sin((i / regions.length) * 2 * Math.PI)];
  for (let n = 0; n < owner.length; n += 1) {
    // The district furthest behind its share picks next; once all have what they need, the rest become parks.
    const region = [...regions].sort((a, b) =>
      (left.get(b.id)! / wanted.get(b.id)!) - (left.get(a.id)! / wanted.get(a.id)!) || a.id - b.id)[0]!;
    const home = anchor(region, regions.indexOf(region));
    let best = -1;
    let nearest = Infinity;
    owner.forEach((taken, i) => {
      if (taken) return;
      const d = Math.hypot((at(i)[0] - home[0]) * 1.5, at(i)[1] - home[1]);
      if (d < nearest) [best, nearest] = [i, d];
    });
    owner[best] = region.id;
    left.set(region.id, left.get(region.id)! - 1);
  }
  return owner;
}

function layOut(items: Item[], cell: Cell, side: Side, region: { id: number; key: string }): Lot[] {
  const [a, b] = side === "north" ? [cell.build[0], cell.build[1]] : [cell.build[2], cell.build[3]];
  const along = unit(sub(b, a));
  const length = dist(a, b);
  const out: Point = [along[1], -along[0]];
  const filled = [...items];
  while (unitsOf(filled) < UNITS_PER_SIDE) filled.push({ key: `garden:${cell.index}:${side}:${filled.length}`, kind: "garden" });
  const step = length / UNITS_PER_SIDE;
  let used = 0;
  // The hall on the square stands along the north street but opens to the square.
  const turned = cell.use === "square";
  return filled.map((item) => {
    const units = UNITS[item.kind];
    const from = used * step;
    used += units;
    const random = randomFor(item.key);
    const street = add(a, scale(along, from + (units * step) / 2));
    return {
      key: item.key, kind: item.kind, regionId: region.id, style: region.key, cell: cell.index,
      front: turned ? add(street, scale(out, -DEPTH[item.kind])) : street, heading: heading(turned ? scale(out, -1) : out),
      width: units * step, depth: DEPTH[item.kind], floors: floorsOf(item.kind, region.key, random()),
    };
  });
}

function floorsOf(kind: LotKind, style: string, roll: number): number {
  const tall = style === CAPITAL ? 2 : style === "kessler" ? 1 : 0;
  switch (kind) {
    case "home": return 2 + Math.floor(roll * 2) + tall;
    case "studio": return 2 + Math.floor(roll * 2) + tall;
    case "outlet": return 2 + Math.floor(roll * 1.6);
    case "city_hall": case "bank": return 3;
    case "arcade": case "workshop": return 2;
    default: return 1;
  }
}

/** Two benches on each long side, near the kerb with their backs to the road; squares and parks have more, facing in. */
function benchesOf(cells: readonly Cell[]): Spot[] {
  const spots: Spot[] = [];
  for (const cell of cells) {
    if (cell.use === "canal") continue;
    const kerb = cell.kerb;
    for (const [a, b] of [[kerb[0], kerb[1]], [kerb[2], kerb[3]]] as const) {
      const along = unit(sub(b, a));
      const inward: Point = [-along[1], along[0]];
      for (const t of [0.3, 0.7]) spots.push({ at: add(lerp(a, b, t), scale(inward, 0.75)), heading: heading(inward) });
    }
    if (cell.use === "block") continue;
    const south = cell.use === "square" ? 0.72 : 0.5;
    for (const [u, v] of [[0.3, south - 0.14], [0.5, south - 0.14], [0.7, south - 0.14], [0.3, south + 0.14], [0.5, south + 0.14], [0.7, south + 0.14]] as const) {
      const at = lerp(lerp(cell.build[0], cell.build[1], u), lerp(cell.build[3], cell.build[2], u), v);
      const middle = lerp(lerp(cell.build[0], cell.build[1], u), lerp(cell.build[3], cell.build[2], u), south);
      spots.push({ at, heading: heading(sub(middle, at)) });
    }
  }
  return spots;
}

export const FLOOR = 3.3;

function placesOf(
  lots: readonly Lot[], homes: ReadonlyMap<string, readonly number[]>, benches: readonly Spot[],
): Plan["places"] {
  const places = new Map<PlaceId, Place & { cell: number; side: Side }>();
  const homeLots = new Map<number, Lot[]>();
  for (const lot of lots) {
    if (lot.kind === "garden") continue;
    if (lot.kind === "home") homeLots.set(lot.regionId, [...(homeLots.get(lot.regionId) ?? []), lot]);
    const out: Point = [Math.sin(lot.heading), Math.cos(lot.heading)];
    const along: Point = [out[1], -out[0]];
    const at = (side: number, forward: number) => add(lot.front, add(scale(along, side), scale(out, forward)));
    // In front of a wide hall people stay near the door.
    const reach = Math.min(8, lot.width / 2 - 1.5);
    const standing = [-0.55, 0.55, -0.85, 0.85].map((k): Spot => ({ at: at(reach * k, 0.75), heading: lot.heading }));
    const place = {
      regionId: lot.regionId, cell: lot.cell, side: Math.cos(lot.heading) < 0 ? "north" as const : "south" as const,
      door: { at: at(0, 0.7), heading: lot.heading + Math.PI }, standing,
      seats: [...benches].sort((a, b) => dist(a.at, lot.front) - dist(b.at, lot.front)).slice(0, 3),
      centre: at(0, -lot.depth / 2), height: lot.floors * FLOOR + 2,
    };
    const residents = homes.get(lot.key);
    if (residents) for (const id of residents) places.set(`home:${id}`, { ...place, id: `home:${id}` });
    places.set(lot.key, { ...place, id: lot.key });
  }
  return places;
}

/** One park per district, the one nearest to its square. A district without a green has its square instead. */
function parksOf(cells: readonly Cell[], benches: readonly Spot[], regions: CityFacts["regions"]): [PlaceId, Place & { cell: number; side: Side }][] {
  return regions.flatMap((region) => {
    const own = cells.filter((c) => c.regionId === region.id);
    const square = own.find((c) => c.use === "square");
    if (!square) return [];
    const [cell = square] = own.filter((c) => c.use === "park").sort((a, b) => dist(a.centre, square.centre) - dist(b.centre, square.centre) || a.index - b.index);
    const [nw, ne, se, sw] = cell.walk;
    const at = lerp(nw, ne, 0.5);
    const inward = unit(sub(cell.centre, at));
    const aside: Point = [inward[1], -inward[0]];
    const id = `park:${region.id}`;
    return [[id, {
      id, regionId: region.id, cell: cell.index, side: "north", door: { at, heading: heading(inward) },
      standing: [-4, 4, -7, 7].map((k): Spot => ({ at: add(at, scale(aside, k)), heading: heading(inward) })),
      seats: [...benches].sort((a, b) => dist(a.at, cell.centre) - dist(b.at, cell.centre)).slice(0, 3),
      centre: cell.centre, height: 3, loop: rounded([at, ne, se, sw, nw, at], 2),
    }]];
  });
}

/** A CEO lives in one of the homes of a district, always the same one for the same district. */
export function ceoHome(plan: Plan, ceoId: number, regionId: number | null): string | null {
  const regions = plan.districts.map((d) => d.regionId);
  const region = regionId ?? regions[ceoId % Math.max(1, regions.length)];
  const keys = [...plan.homes.keys()].filter((k) => k.startsWith(`homes:${region}:`));
  return keys[Math.floor(randomFor("ceo-home", ceoId)() * keys.length)] ?? null;
}
